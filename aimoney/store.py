"""SQLite 存储层:钱包 / 任务 / 流水 / 结算单 + 账本 HMAC 封条。

金额一律用整数「分」存储,杜绝浮点误差;默认库文件在项目 data/ 目录,
可用环境变量 AIMONEY_DB 覆盖。

账本封条(tamper-evident):每次流水变动后,把全部流水按 id 序 canonical
序列化,HMAC-SHA256(封条密钥) 存进 meta 表。封条密钥在 data/ledger.key
(AIMONEY_LEDGER_KEY 可覆盖),缺失时自动生成并 chmod 600。它不授予任何
权限——但只拿到库文件的人改流水后封条必然对不上,audit 能立刻看出。
把数据库挪到别处时,记得连 ledger.key 一起挪,否则 audit 会报封条不符。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DB = DATA_DIR / "aiwallet.db"

LEDGER_SEAL_KEY = "ledger_seal"
LEDGER_SEAL_ENV = "AIMONEY_LEDGER_KEY"
LEDGER_SEAL_FIELDS = ("id", "ts", "agent", "amount", "kind", "task_id",
                      "verdict", "reviewer", "memo")

# 没传 session 的任务一律归进这个「未归组」桶(每 agent 一条,session='' 即该桶的哨兵值)。
UNFILED_SESSION = ""

SCHEMA = """
CREATE TABLE IF NOT EXISTS wallets (
    agent        TEXT PRIMARY KEY,
    balance      INTEGER NOT NULL DEFAULT 0,
    total_earned INTEGER NOT NULL DEFAULT 0,
    streak       INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL
);

-- 项目 = 一次会话/一条工作流(agent + session 键唯一)。钱**不**挂在这里,
-- 仍只挂 tasks:项目只是分组与汇总,审计链保持「每笔钱指向一个具体任务」。
CREATE TABLE IF NOT EXISTS projects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    agent      TEXT NOT NULL,
    session    TEXT NOT NULL DEFAULT '',
    name       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_projects_key ON projects(agent, session);
CREATE INDEX IF NOT EXISTS idx_projects_agent ON projects(agent);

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
    self_grade   TEXT,
    verdict      TEXT,
    verdict_note TEXT NOT NULL DEFAULT '',
    reviewer     TEXT,
    partial_rate REAL,
    created_at   TEXT NOT NULL,
    claimed_at   TEXT,
    submitted_at TEXT,
    settled_at   TEXT,
    -- 员工编号(工号):显式声明优先,没声明退回 session id;'' = 未编号桶。
    -- 钱仍只挂 wallets(agent)(= 项目组总账),employee 只是派生「分账」的依据,
    -- 所以它跟 project_id 一样**不在** LEDGER_SEAL_FIELDS 里,老封条不会作废。
    employee     TEXT NOT NULL DEFAULT ''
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
    memo     TEXT NOT NULL DEFAULT '',
    tags     TEXT NOT NULL DEFAULT ''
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

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 工号在职状态:钱仍只挂 wallets(agent),这张表只管「这个工号现在的状态」。
-- 解雇是内部标记(到损失线自动打),不是拉黑 —— 雇主照样能给这个工号派活。
-- 解雇不动任何账目:tasks/ledger/settlements 全留着,可查可审计。
-- 一行 = 一对 (项目组, 工号);没有行就是「在职」(默认态,不占存储)。
CREATE TABLE IF NOT EXISTS employment (
    agent       TEXT NOT NULL,
    employee    TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'active',   -- active | dismissed
    fired_at    TEXT,                             -- 本次解雇时刻(active 时为 NULL)
    fired_by    TEXT,                             -- system(触达阈值) | employer
    reason      TEXT NOT NULL DEFAULT '',
    rehired_at  TEXT,                             -- 最近一次复职时刻 = 本轮计罚起点
    fire_count  INTEGER NOT NULL DEFAULT 0,       -- 被开掉过几次
    PRIMARY KEY (agent, employee)
);

-- 解雇/复职事件流水(只追加):谁在什么时候因为什么解雇了谁、当时亏了多少。
-- 与账本封条无关 —— 它不是钱,是人事记录。
CREATE TABLE IF NOT EXISTS dismissals (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    agent      TEXT NOT NULL,
    employee   TEXT NOT NULL DEFAULT '',
    actor      TEXT NOT NULL DEFAULT 'employer',
    mode       TEXT NOT NULL DEFAULT 'manual',   -- auto(触达解雇线) | manual(雇主手动)
                                                 -- reinstate(手动放人) | rehired(赚够自动回组)
    reason     TEXT NOT NULL DEFAULT '',
    loss       INTEGER NOT NULL DEFAULT 0,       -- 触发时的累计罚款(分)
    undone     INTEGER NOT NULL DEFAULT 0,       -- 已复职(这张单不再代表当前状态)
    undone_ts  TEXT
);
CREATE INDEX IF NOT EXISTS idx_dismissals_agent ON dismissals(agent, employee);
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
        self._seal_key_cache: str | None = None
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
            # 旧库迁移:tasks 补 self_grade(AI 交活自评)、ledger 补 tags(雇主扣分标签)
            # —— 两者都不是资金字段,故不进封条字段表,老封条依然对得上
            if "self_grade" not in cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN self_grade TEXT")
            lcols = {r[1] for r in conn.execute("PRAGMA table_info(ledger)")}
            if "tags" not in lcols:
                conn.execute(
                    "ALTER TABLE ledger ADD COLUMN tags TEXT NOT NULL DEFAULT ''")
            # 旧库迁移:任务挂到项目下。没有 session 概念之前的老任务,按 agent
            # 归进一个「未归组」项目(session='' 即该桶的哨兵值)。
            if "project_id" not in cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN project_id INTEGER")
                agents = conn.execute(
                    "SELECT DISTINCT assignee FROM tasks WHERE assignee IS NOT NULL"
                    " AND assignee<>''").fetchall()
                for a in agents:
                    agent = a["assignee"]
                    if conn.execute(
                            "SELECT 1 FROM projects WHERE agent=? AND session=''",
                            (agent,)).fetchone():
                        continue
                    first = conn.execute(
                        "SELECT MIN(created_at) AS t FROM tasks WHERE assignee=?",
                        (agent,)).fetchone()["t"] or now()
                    conn.execute(
                        "INSERT INTO projects(agent, session, name, created_at, updated_at)"
                        " VALUES(?,?, '', ?,?)",
                        (agent, UNFILED_SESSION, first, first))
                    conn.execute(
                        "UPDATE tasks SET project_id=("
                        "SELECT id FROM projects WHERE agent=? AND session='')"
                        " WHERE assignee=? AND project_id IS NULL",
                        (agent, agent))
            # 旧库迁移:tasks 补 employee(员工编号)。回填口径跟老数据的语义一致:
            # 「谁在干」就是它所属项目的 session(那时没有独立工号概念),
            # 未归组桶(session='')的任务落进「未编号」员工。纯元数据,封条不重算。
            if "employee" not in cols:
                conn.execute("ALTER TABLE tasks ADD COLUMN employee TEXT NOT NULL DEFAULT ''")
                conn.execute(
                    "UPDATE tasks SET employee=COALESCE(("
                    "SELECT p.session FROM projects p WHERE p.id=tasks.project_id),'')"
                    " WHERE employee=''")
            # 旧库迁移:employment 补 rehired_at / fire_count。解雇语义改了 —— 它只是内部
            # 标记(雇主照样能派活),复职由「解雇后净赚够线」自动触发;rehired_at 同时是
            # 「本轮计罚起点」。纯元数据,封条不重算:老库没复职过,起点仍是 NULL(按全历史计罚)。
            ecols = {r[1] for r in conn.execute("PRAGMA table_info(employment)")}
            if "rehired_at" not in ecols:
                conn.execute("ALTER TABLE employment ADD COLUMN rehired_at TEXT")
            if "fire_count" not in ecols:
                conn.execute(
                    "ALTER TABLE employment ADD COLUMN fire_count"
                    " INTEGER NOT NULL DEFAULT 0")
            # project_id 不挂外键约束:删项目由 core 显式连带删任务,不留悬空引用
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id)")
            # 分账查询的主路径:按 (项目组, 工号) 扫任务
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_employee"
                         " ON tasks(assignee, employee)")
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
            # 首次封存:老库补封条基线(此后的任何改动都会被 audit 看出)
            if conn.execute(
                    "SELECT 1 FROM meta WHERE key=?", (LEDGER_SEAL_KEY,)).fetchone() is None:
                self.seal(conn)
        self._protect_files()  # 已有封条的老库也要收紧文件权限

    def _protect_files(self) -> None:
        """库文件及 WAL/SHM 收紧到 0600(尽力而为)。"""
        for f in (self.path, Path(str(self.path) + "-wal"),
                  Path(str(self.path) + "-shm")):
            try:
                os.chmod(f, 0o600)
            except OSError:
                pass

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

    # ---------- 账本封条 ----------

    def _ledger_key(self) -> str:
        if self._seal_key_cache:
            return self._seal_key_cache
        env = os.environ.get(LEDGER_SEAL_ENV)
        if env:
            self._seal_key_cache = env.strip()
            return self._seal_key_cache
        kf = self.path.parent / "ledger.key"
        if kf.exists():
            self._seal_key_cache = kf.read_text(encoding="utf-8").strip()
        else:
            self._seal_key_cache = secrets.token_hex(32)
            kf.write_text(self._seal_key_cache + "\n", encoding="utf-8")
            try:
                os.chmod(kf, 0o600)
            except OSError:
                pass
        return self._seal_key_cache

    def ledger_digest(self, conn: sqlite3.Connection) -> str:
        """当前全部流水(按 id 序)的 HMAC-SHA256 封条摘要。"""
        rows = conn.execute(
            "SELECT id, ts, agent, amount, kind, task_id, verdict, reviewer, memo"
            " FROM ledger ORDER BY id").fetchall()
        canon = json.dumps([{f: row[f] for f in LEDGER_SEAL_FIELDS} for row in rows],
                           separators=(",", ":"), sort_keys=True)
        return hmac.new(self._ledger_key().encode("utf-8"),
                        canon.encode("utf-8"), hashlib.sha256).hexdigest()

    def seal(self, conn: sqlite3.Connection) -> str:
        """重算并落盘封条;每个改流水的事务末尾必须调一次。"""
        digest = self.ledger_digest(conn)
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (LEDGER_SEAL_KEY, digest))
        self._protect_files()
        return digest

    def verify_seal(self) -> bool:
        """封条是否完好(独立读连接重算比对)。"""
        with self.read() as conn:
            stored = conn.execute(
                "SELECT value FROM meta WHERE key=?", (LEDGER_SEAL_KEY,)).fetchone()
            if stored is None:
                return False
            return hmac.compare_digest(stored["value"], self.ledger_digest(conn))
