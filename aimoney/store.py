"""SQLite 存储层:钱包 / 任务 / 流水 / 结算单。

金额一律用整数「分」存储,杜绝浮点误差;默认库文件在项目 data/ 目录,
可用环境变量 AIMONEY_DB 覆盖。
"""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DB = DATA_DIR / "aiwallet.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS wallets (
    agent        TEXT PRIMARY KEY,
    balance      INTEGER NOT NULL DEFAULT 0,
    total_earned INTEGER NOT NULL DEFAULT 0,
    streak       INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    desc         TEXT NOT NULL DEFAULT '',
    category     TEXT NOT NULL DEFAULT '其他',
    bounty       INTEGER NOT NULL,
    penalty      INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'open',
    assignee     TEXT,
    submission   TEXT NOT NULL DEFAULT '',
    deliverable  TEXT NOT NULL DEFAULT '',
    verdict      TEXT,
    verdict_note TEXT NOT NULL DEFAULT '',
    reviewer     TEXT,
    partial_rate REAL,
    created_at   TEXT NOT NULL,
    claimed_at   TEXT,
    submitted_at TEXT,
    settled_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);

CREATE TABLE IF NOT EXISTS ledger (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    ts       TEXT NOT NULL,
    agent    TEXT NOT NULL,
    amount   INTEGER NOT NULL,
    kind     TEXT NOT NULL,
    task_id  INTEGER,
    verdict  TEXT,
    reviewer TEXT NOT NULL DEFAULT '',
    memo     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ledger_agent ON ledger(agent);

CREATE TABLE IF NOT EXISTS settlements (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    agent        TEXT NOT NULL,
    task_id      INTEGER NOT NULL,
    amount       INTEGER NOT NULL,
    verdict      TEXT NOT NULL,
    verdict_note TEXT NOT NULL DEFAULT '',
    reviewer     TEXT NOT NULL DEFAULT '',
    body         TEXT NOT NULL,
    read         INTEGER NOT NULL DEFAULT 0,
    ledger_id    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_settlements_agent ON settlements(agent, read);
"""


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def db_path() -> Path:
    env = os.environ.get("AIMONEY_DB")
    if env:
        return Path(env).expanduser().resolve()
    return DEFAULT_DB


class Store:
    """每个方法一把连接,写操作走 BEGIN IMMEDIATE 事务,进程内/多进程并发都安全。"""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.path.parent, 0o700)  # 尽力而为的目录降权
        except OSError:
            pass
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            # 旧库迁移:tasks 补 category 列(CREATE IF NOT EXISTS 不会改老表)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
            if "category" not in cols:
                conn.execute(
                    "ALTER TABLE tasks ADD COLUMN category TEXT NOT NULL DEFAULT '其他'")
            # 旧库迁移:settlements 补 ledger_id(流水编辑/删除时同步工资条)
            scols = {r[1] for r in conn.execute("PRAGMA table_info(settlements)")}
            if "ledger_id" not in scols:
                conn.execute("ALTER TABLE settlements ADD COLUMN ledger_id INTEGER")
            # 回填(幂等):同一任务下按写入顺序配对未关联的流水/结算单
            # —— 两者在同一事务里成对写入,顺序天然一致
            nulls = conn.execute(
                "SELECT id, task_id FROM settlements WHERE ledger_id IS NULL"
                " ORDER BY id").fetchall()
            for srow in nulls:
                led = conn.execute(
                    "SELECT id FROM ledger WHERE task_id=? ORDER BY id",
                    (srow["task_id"],)).fetchall()
                sets = conn.execute(
                    "SELECT id FROM settlements WHERE task_id=? ORDER BY id",
                    (srow["task_id"],)).fetchall()
                idx = next(i for i, x in enumerate(sets) if x["id"] == srow["id"])
                if idx < len(led):
                    conn.execute(
                        "UPDATE settlements SET ledger_id=? WHERE id=?",
                        (led[idx]["id"], srow["id"]))

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def tx(self):
        """写事务:BEGIN IMMEDIATE,异常自动回滚,结束后关闭连接。"""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self):
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.read() as conn:
            return conn.execute(sql, args).fetchall()

    def q1(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None
