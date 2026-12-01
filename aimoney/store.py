"""SQLite 存储层:钱包 / 任务 / 流水 / 结算单 + 账本 HMAC 封条。

金额一律用整数「分」存储,杜绝浮点误差;默认库文件在项目 data/ 目录,
可用环境变量 AIMONEY_DB 覆盖。

账本封条(tamper-evident):流水按 id 序 canonical 序列化后逐条接进一条
HMAC-SHA256 **哈希链**(封条密钥 → 链头存 meta 的 ledger_chain)。热路径上
「记一笔」只要 O(新行数),不再全表重算 —— 老实现每笔都要重算全库,几万条
流水时一次记账要几百毫秒,100 个 agent 并发就直接把写锁排队排爆。
链头仍然只有持有密钥的人算得出:改库(改/删/塞流水)后全量重走链必然对不上,
audit 能立刻看出。把数据库挪到别处时记得连 ledger.key 一起挪,否则 audit 报封条不符。

老库兼容:meta 里还有 `ledger_seal`(旧版全表摘要)。升级时先按老摘要核对一次,
核对得过才建链;核对不过**不建链**(不洗白),继续走老校验路径。摘要本身只在
`audit(refresh_seal=True)`(CLI)里重算刷新 —— 记账与记账台的热路径不做 O(全库)的活。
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

LEDGER_SEAL_KEY = "ledger_seal"        # 旧版全表 HMAC 摘要(兼容层,audit 刷新)
LEDGER_CHAIN_KEY = "ledger_chain"      # 哈希链链头(热路径唯一要写的东西)
LEDGER_CHAIN_ROWS = "ledger_chain_rows"  # 已接进链的流水条数
LEDGER_CHAIN_LAST = "ledger_chain_last"  # 链尾流水的 id(纯追加时下一个 id = last+1)
LEDGER_CHAIN_ALARM = "ledger_chain_alarm"  # 链与库里流水对不上的原因(疑似越权改库)
LEDGER_SEAL_ENV = "AIMONEY_LEDGER_KEY"
LEDGER_SEAL_FIELDS = ("id", "ts", "agent", "amount", "kind", "task_id",
                      "verdict", "reviewer", "memo")
# 封条要覆盖的列(不含 tags:它在 0.5 之后才加,老封条不能作废)
LEDGER_QUERY = ("SELECT id, ts, agent, amount, kind, task_id, verdict,"
                " reviewer, memo FROM ledger")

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
-- 记账热路径每笔都要算「该任务账户的净额/笔数」;没有这个索引就是一次全表扫描,
-- 流水上万条时它比哈希还贵(和封条一起把写事务拖到秒级)。
CREATE INDEX IF NOT EXISTS idx_ledger_task ON ledger(task_id);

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
            # 封条基线(幂等):新库建链并落一份 legacy 摘要;老库(只有 legacy 摘要)
            # 先按老口径核对一次 —— 核对得过才建链,核对不过**不建链**(不洗白篡改),
            # verify_seal 会继续走 legacy 路径并报「封条不符」。建链本身是 O(全库),
            # 只在升级那一次发生,之后热路径走增量。
            if self._chain_state(conn) is None:
                legacy = conn.execute(
                    "SELECT value FROM meta WHERE key=?", (LEDGER_SEAL_KEY,)).fetchone()
                if legacy is None:
                    self.seal(conn, append=False)
                    self.refresh_legacy_seal(conn)
                elif hmac.compare_digest(legacy["value"], self.ledger_digest(conn)):
                    self.seal(conn, append=False)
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

    def _row_canon(self, row: sqlite3.Row) -> str:
        """一条流水的 canonical JSON —— 链与 legacy 摘要共用同一种写法。"""
        return json.dumps({f: row[f] for f in LEDGER_SEAL_FIELDS},
                          separators=(",", ":"), sort_keys=True)

    def _chain_step(self, head: str, canon: str) -> str:
        """链头 → HMAC(key, 链头 ‖ 本行)。没有密钥就算不出下一步。"""
        return hmac.new(self._ledger_key().encode("utf-8"),
                        f"{head}{canon}".encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def ledger_digest(self, conn: sqlite3.Connection) -> str:
        """当前全部流水(按 id 序)的 HMAC-SHA256 摘要 —— legacy 算法,全表 O(N)。

        热路径别调它,只给 legacy 兼容层与 audit 用。
        """
        rows = conn.execute(f"{LEDGER_QUERY} ORDER BY id").fetchall()
        canon = json.dumps([{f: row[f] for f in LEDGER_SEAL_FIELDS} for row in rows],
                           separators=(",", ":"), sort_keys=True)
        return hmac.new(self._ledger_key().encode("utf-8"),
                        canon.encode("utf-8"), hashlib.sha256).hexdigest()

    def _meta_upsert(self, conn: sqlite3.Connection, pairs) -> None:
        conn.executemany(
            "INSERT INTO meta(key, value) VALUES(?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            [(k, str(v)) for k, v in pairs])

    def _chain_state(self, conn: sqlite3.Connection) -> tuple[str, int, int] | None:
        """已落盘的链状态 `(head, rows, last_id)`;老库还没建链时返回 None。"""
        got = {r["key"]: r["value"] for r in conn.execute(
            "SELECT key, value FROM meta WHERE key IN (?,?,?)",
            (LEDGER_CHAIN_KEY, LEDGER_CHAIN_ROWS, LEDGER_CHAIN_LAST))}
        if LEDGER_CHAIN_KEY not in got:
            return None
        try:
            return (got[LEDGER_CHAIN_KEY], int(got[LEDGER_CHAIN_ROWS]),
                    int(got[LEDGER_CHAIN_LAST]))
        except (KeyError, ValueError):
            return None

    def _chain_walk(self, conn: sqlite3.Connection, head: str = "",
                    after_id: int = 0) -> tuple[str, int, int]:
        """把 `id > after_id` 的流水按 id 序接进链,返回 `(链头, 接了几条, 链尾 id)`。"""
        rows, last = 0, after_id
        for row in conn.execute(f"{LEDGER_QUERY} WHERE id > ? ORDER BY id",
                                (after_id,)):
            head = self._chain_step(head, self._row_canon(row))
            rows += 1
            last = row["id"]
        return head, rows, last

    def _chain_rebuild(self, conn: sqlite3.Connection,
                       clear_alarm: bool = True) -> str:
        """全量重走链并落盘。

        `clear_alarm=False` 用在「这次重算是被越权改动逼出来的」路径上 —— 告警要留着,
        好让 audit 报得出来(core 自己改/删流水走 `clear_alarm=True`,那是正当的)。
        """
        head, rows, last = self._chain_walk(conn)
        self._meta_upsert(conn, [(LEDGER_CHAIN_KEY, head),
                                 (LEDGER_CHAIN_ROWS, rows),
                                 (LEDGER_CHAIN_LAST, last)])
        if clear_alarm:
            conn.execute("DELETE FROM meta WHERE key=?", (LEDGER_CHAIN_ALARM,))
        return head

    def seal(self, conn: sqlite3.Connection, append: bool = True) -> str:
        """封条。每个动过流水的事务末尾必须调一次。

        `append=True`(默认,快路径):只把链尾之后**新追加**的流水接进链,
        O(新行数)。记账(追加一笔流水)走这条,不再全表重算 —— 老实现每笔记账都要
        重算全库,几万条流水时一次记账要几百毫秒,100 个 agent 并发会把写锁排队排爆。
        `append=False`:全量重算 —— 改/删流水后必须走这条(改一行会让整条链失配),
        顺手清掉链告警。链状态缺失(老库首次升级)也走全量。

        快路径上顺带做一次越权检查:库里最大 id 必须等于「链尾 + 新行数」,行数必须
        等于「链已覆盖的行数 + 新行数」。对不上就是有人绕过 core 动了流水(删行 /
        伪造 id 塞行)—— **不把它当追加接着算**,先写一条告警再全量重算,告警留着给
        audit 报出来。改已有行的金额不改变 id 与行数,快路径看不出来,由 audit 整条链
        重走兜底。(这两条查询走主键索引 / `OP_NumRows`,是常数级,不扫全表。)
        """
        state = self._chain_state(conn)
        if append and state is not None:
            head, rows, last = state
            new = conn.execute(f"{LEDGER_QUERY} WHERE id > ? ORDER BY id",
                               (last,)).fetchall()
            mx_row = conn.execute("SELECT id FROM ledger ORDER BY id DESC LIMIT 1").fetchone()
            mx = mx_row["id"] if mx_row else 0
            n_rows = conn.execute("SELECT COUNT(*) AS c FROM ledger").fetchone()["c"]
            if mx == last and len(new) == 0 and rows == n_rows:
                return head                       # 这条事务没动流水
            if mx != last + len(new) or rows + len(new) != n_rows:
                # 链失配有两种可能:①有人绕过 core 改流水;②另一个二进制记了账 ——
                # 老版本只维护 legacy 全表摘要、不碰链,升级期间新旧混用就会这样。
                # 用 legacy 摘要区分:它等于当前流水的摘要 = 整本账没被动过,补链即可。
                if self._legacy_matches(conn):
                    return self._chain_rebuild(conn, clear_alarm=True)
                self._meta_upsert(conn, [(LEDGER_CHAIN_ALARM,
                                          f"链尾 {last} / 已封 {rows} 行,"
                                          f"库里最大 id {mx} / 共 {n_rows} 行"
                                          f"(链尾之后 {len(new)} 条新行)"
                                          ":疑似绕过 core 删/塞流水,已全量重走链)")])
                return self._chain_rebuild(conn, clear_alarm=False)
            for row in new:
                head = self._chain_step(head, self._row_canon(row))
            self._meta_upsert(conn, [(LEDGER_CHAIN_KEY, head),
                                     (LEDGER_CHAIN_ROWS, rows + len(new)),
                                     (LEDGER_CHAIN_LAST, new[-1]["id"])])
            return head
        return self._chain_rebuild(conn)

    def refresh_legacy_seal(self, conn: sqlite3.Connection) -> bool:
        """重算并落盘 legacy 全表摘要;返回它与旧值是否一致。

        O(全库)。只有 `audit(refresh_seal=True)` 调它(CLI 对账),热路径不碰 ——
        摘要因此可能滞后,真值校验走链。给外部脚本读 `meta['ledger_seal']` 留个口径。
        """
        digest = self.ledger_digest(conn)
        old = conn.execute("SELECT value FROM meta WHERE key=?",
                           (LEDGER_SEAL_KEY,)).fetchone()
        match = old is not None and hmac.compare_digest(old["value"], digest)
        self._meta_upsert(conn, [(LEDGER_SEAL_KEY, digest)])
        return match

    def seal_alarm(self) -> str | None:
        """越权改库的告警(链尾与新行对不上);没有就返回 None。"""
        row = self.q1("SELECT value FROM meta WHERE key=?", (LEDGER_CHAIN_ALARM,))
        return row["value"] if row else None

    def chain_present(self) -> bool:
        """这张库已经用上哈希链了吗(老库还没升级就是 False)。"""
        return self.q1("SELECT 1 FROM meta WHERE key=?",
                       (LEDGER_CHAIN_KEY,)) is not None

    def _legacy_matches(self, conn: sqlite3.Connection) -> bool:
        """库里存的 legacy 摘要是否等于**当前**流水的摘要(有密钥才算得出,没密钥不算)。

        对得上 = 整本账没被绕过 core 改过。注意存着的摘要可能滞后(只有写事务会刷新它),
        这里比的是「现算 vs 存值」,滞后不会造成假阳性 —— 只有真没动过才相等。
        """
        stored = conn.execute("SELECT value FROM meta WHERE key=?",
                              (LEDGER_SEAL_KEY,)).fetchone()
        if stored is None:
            return False
        return hmac.compare_digest(stored["value"], self.ledger_digest(conn))

    def repair_chain(self, conn: sqlite3.Connection) -> bool:
        """链失配时的补救:legacy 摘要能证明账没被动过 → 重走链并清掉告警。

        给 `audit()` 用 —— 升级期间新旧二进制混跑:老版本记的账只刷新 legacy 摘要、
        不碰链,新版本的链会落后。账是真的,没必要报「封条不符」。
        legacy 摘要也对不上时什么都不做,返回 False(不洗白)。
        """
        if not self._legacy_matches(conn):
            return False
        self._chain_rebuild(conn, clear_alarm=True)
        return True

    def verify_seal(self) -> bool:
        """封条是否完好 —— 全量重走链比对。

        O(全库),不在热路径上(热路径只写链头)。老库(还没有链)退回 legacy
        摘要比对。
        """
        with self.read() as conn:
            state = self._chain_state(conn)
            if state is None:
                stored = conn.execute(
                    "SELECT value FROM meta WHERE key=?", (LEDGER_SEAL_KEY,)).fetchone()
                if stored is None:
                    return False
                return hmac.compare_digest(stored["value"], self.ledger_digest(conn))
            head, rows, last = self._chain_walk(conn)
            return (hmac.compare_digest(state[0], head)
                    and state[1] == rows and state[2] == last)
