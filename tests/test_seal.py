"""账本封条:绕过 core 直接改库必须被 audit 看出;文件权限收紧到 600。"""
import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from aimoney.core import AImoney
from aimoney.store import LEDGER_SEAL_FIELDS


class SealTest(unittest.TestCase):
    """封条覆盖所有改流水路径;任何不经 seal 的库改动都会被 audit 抓出。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "t.db"
        self.m = AImoney(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def settle(self, amount=500):
        self.m.start_work("coder", "一个活", 10000)
        return self.m.settle_task(1, amount, reviewer="boss")

    def checkpoint(self):
        """把 WAL 刷进主库文件,保证 shutil.copy 出来的副本是完整快照。"""
        conn = sqlite3.connect(self.db)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()

    def test_normal_flow_sealed_and_audit_ok(self):
        self.settle()
        self.assertTrue(self.m.store.verify_seal())
        self.assertTrue(self.m.audit()["ok"])

    def test_direct_ledger_update_detected(self):
        self.settle()
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE ledger SET amount=999999 WHERE id=1")
        conn.commit()
        conn.close()
        audit = self.m.audit()
        self.assertFalse(audit["ok"])
        self.assertTrue(any("封条" in p for p in audit["problems"]),
                        audit["problems"])

    def test_direct_ledger_insert_detected(self):
        self.settle()
        conn = sqlite3.connect(self.db)
        conn.execute(
            "INSERT INTO ledger(ts,agent,amount,kind,task_id,verdict,reviewer)"
            " VALUES('2026-11-29 00:00:00','coder',1000000000,'pay',NULL,'+','self')")
        conn.commit()
        conn.close()
        self.assertFalse(self.m.audit()["ok"])

    def test_direct_ledger_delete_detected(self):
        self.settle()
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM ledger WHERE id=1")
        conn.commit()
        conn.close()        # settlements 里的工资条还在,封条也对不上
        self.assertFalse(self.m.audit()["ok"])

    def test_db_copy_without_key_fails_seal(self):
        self.settle()
        self.checkpoint()
        # 把库放进另一个目录、不带 ledger.key:新目录生成新随机封条密钥,验不上
        other = self.dir / "elsewhere"
        other.mkdir()
        dest = other / "aiwallet.db"
        shutil.copy(self.db, dest)
        m2 = AImoney(dest)
        self.assertFalse(m2.store.verify_seal())
        self.assertFalse(m2.audit()["ok"])
        self.assertTrue(any("封条" in p for p in m2.audit()["problems"]))

    def test_env_seal_key_shared_across_copies(self):
        # 用环境变量固定封条密钥时,库与密钥目录不同步也能验证通过
        db = self.dir / "env.db"
        dest_dir = self.dir / "dest"
        dest_dir.mkdir()
        with patch.dict(os.environ, {"AIMONEY_LEDGER_KEY": "fixed-seal-key-1"}):
            m = AImoney(db)
            m.start_work("coder", "一个活", 10000)
            m.settle_task(1, 500, reviewer="boss")
            self.assertTrue(m.store.verify_seal())
            conn = sqlite3.connect(db)
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.close()
            dest = dest_dir / "copy.db"  # dest 目录里没有 ledger.key
            shutil.copy(db, dest)
            m2 = AImoney(dest)
            self.assertTrue(m2.store.verify_seal())
            self.assertTrue(m2.audit()["ok"])

    def test_db_files_mode_600(self):
        self.settle()
        self.assertEqual(os.stat(self.db).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(self.dir / "ledger.key").st_mode & 0o777, 0o600)

    def test_edit_and_delete_keep_seal_valid(self):
        r = self.settle()
        m2 = self.m
        m2.edit_entry(r["ledger_id"], 900, note="改错", reviewer="boss")
        self.assertTrue(m2.audit()["ok"])
        m2.delete_entry(r["ledger_id"])
        self.assertTrue(m2.store.verify_seal())
        self.assertTrue(m2.audit()["ok"])


LEGACY_SCHEMA = """
CREATE TABLE wallets (
    agent        TEXT PRIMARY KEY,
    balance      INTEGER NOT NULL DEFAULT 0,
    total_earned INTEGER NOT NULL DEFAULT 0,
    streak       INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL
);
CREATE TABLE tasks (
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
CREATE TABLE ledger (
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
CREATE TABLE settlements (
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
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class LegacyDbTest(unittest.TestCase):
    """老库(没有 self_grade / tags 列)必须能原地升级,且老封条依然对得上。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "old.db"
        with sqlite3.connect(self.db) as conn:
            conn.executescript(LEGACY_SCHEMA)
            conn.execute(
                "INSERT INTO wallets(agent, balance, total_earned, streak, created_at)"
                " VALUES('coder', 500, 500, 1, '2026-01-01 00:00:00')")
            conn.execute(
                "INSERT INTO tasks(id, title, category, bounty, status, assignee,"
                " created_at, claimed_at)"
                " VALUES(1, '老活', '功能', 1000, 'settled', 'coder',"
                " '2026-01-01 00:00:00', '2026-01-01 00:00:00')")
            conn.execute(
                "INSERT INTO ledger(id, ts, agent, amount, kind, task_id, verdict,"
                " reviewer, memo) VALUES(1, '2026-01-01 01:00:00', 'coder', 500,"
                " 'pay', 1, '+', 'boss', '老记录')")
            conn.execute(
                "INSERT INTO settlements(id, ts, agent, task_id, amount, verdict,"
                " verdict_note, reviewer, body, read)"
                " VALUES(1, '2026-01-01 01:00:00', 'coder', 1, 500, '+', '老记录',"
                " 'boss', '旧工资条', 0)")
        self.checkpoint()

    def tearDown(self):
        self.tmp.cleanup()

    def checkpoint(self):
        conn = sqlite3.connect(self.db)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()

    def seal_like_the_old_build(self):
        """按 LEDGER_SEAL_FIELDS(不含 tags/self_grade)手算一封封条塞进 meta。"""
        key = "legacy-fixed-seal-key"
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, ts, agent, amount, kind, task_id, verdict, reviewer, memo"
                " FROM ledger ORDER BY id").fetchall()
            canon = json.dumps([{f: row[f] for f in LEDGER_SEAL_FIELDS} for row in rows],
                               separators=(",", ":"), sort_keys=True)
            digest = hmac.new(key.encode(), canon.encode(), hashlib.sha256).hexdigest()
            conn.execute("INSERT INTO meta(key, value) VALUES('ledger_seal', ?)", (digest,))
        return key

    def test_legacy_db_upgrades_in_place_and_seal_survives(self):
        seal_key = self.seal_like_the_old_build()
        with patch.dict(os.environ, {"AIMONEY_LEDGER_KEY": seal_key}):
            m = AImoney(self.db)
            # 新列补上了,老封条仍验证通过(新列不在封条字段里)
            cols = {r[1] for r in sqlite3.connect(self.db).execute("PRAGMA table_info(tasks)")}
            lcols = {r[1] for r in sqlite3.connect(self.db).execute("PRAGMA table_info(ledger)")}
            self.assertIn("self_grade", cols)
            self.assertIn("tags", lcols)
            self.assertTrue(m.store.verify_seal())
            self.assertTrue(m.audit()["ok"])

            # 升级后能正常干活:交活留痕 + 带标签记账,封条跟着走
            t = m.start_work("coder", "升级后的新活", 10000, category="修复")
            m.finish_work(t["id"], "coder", "跑过 unittest", "core.py", "ok")
            r = m.settle_task(t["id"], 3000, "还行", "boss", tags=["未测试"])
            self.assertEqual(r["tags"], ["未测试"])
            self.assertTrue(m.store.verify_seal())
            self.assertTrue(m.audit()["ok"])
            detail = m.project_detail(t["id"])
            self.assertEqual(detail["entries"][0]["tags"], "未测试")

    def test_legacy_db_backfills_unfiled_project(self):
        """v0.4 迁移:老任务按 agent 归进「未归组」项目,老封条仍验得过。"""
        seal_key = self.seal_like_the_old_build()
        with patch.dict(os.environ, {"AIMONEY_LEDGER_KEY": seal_key}):
            m = AImoney(self.db)
            groups = m.project_groups()
            self.assertEqual(len(groups), 1)
            self.assertEqual(groups[0]["agent"], "coder")
            self.assertEqual(groups[0]["session"], "")   # 未归组哨兵
            self.assertEqual(groups[0]["task_count"], 1)
            self.assertEqual(groups[0]["net"], 500)      # 汇总按流水算,不看钱包
            self.assertEqual(m.task(1)["project_id"], groups[0]["id"])
            self.assertTrue(m.store.verify_seal())
            self.assertTrue(m.audit()["ok"])

            # 升级后新会话单独成组,老任务不会被卷进去
            t = m.start_work("coder", "升级后的活", 10000, session="ses-new")
            self.assertNotEqual(t["project_id"], groups[0]["id"])
            self.assertEqual(len(m.get_project_detail(t["project_id"])["tasks"]), 1)
            self.assertTrue(m.audit()["ok"])

            # 直接改 project_id 不破坏封条:分组是元数据,不在封条字段表里(有意如此,
            # 否则老库的封条全部作废)。钱的链始终是 ledger → task_id。
            conn = sqlite3.connect(self.db)
            conn.execute("UPDATE tasks SET project_id=999 WHERE id=1")
            conn.commit()
            conn.close()
            self.assertTrue(m.store.verify_seal())
            self.assertTrue(m.audit()["ok"])

            # 删掉老任务:余额扣回,封条重算后依然自洽。
            # project_id 被改成了 999(不存在的行),所以这里不该顺手删掉真正的未归组桶。
            r = m.delete_task(1)
            self.assertEqual(r["removed_net"], 500)
            self.assertEqual(r["balance"], 0)
            self.assertEqual(r["project_pruned"], 0)
            # 真正的未归组桶还在(它只是暂时空着,分组元数据不是钱)
            self.assertIn(groups[0]["id"], {p["id"] for p in m.project_groups()})
            self.assertTrue(m.store.verify_seal())
            self.assertTrue(m.audit()["ok"])

    def test_legacy_db_tamper_still_detected(self):
        seal_key = self.seal_like_the_old_build()
        with patch.dict(os.environ, {"AIMONEY_LEDGER_KEY": seal_key}):
            m = AImoney(self.db)
            conn = sqlite3.connect(self.db)
            conn.execute("UPDATE ledger SET amount=900 WHERE id=1")
            conn.commit()
            conn.close()
            audit = m.audit()
            self.assertFalse(audit["ok"])
            self.assertTrue(any("封条" in p for p in audit["problems"]))


class IncrementalSealTest(unittest.TestCase):
    """封条改成哈希链后:热路径只走新行,改/删流水与越权改库照样被发现。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "t.db"
        self.m = AImoney(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def task(self, agent="coder"):
        t = self.m.start_work(agent, "一个活", 10000)
        return t["id"]

    def fill(self, n: int):
        """灌 n 笔 amount=0 的流水(不动钱,audit 照样过),用来放大全表成本。"""
        t = self.m.start_work("coder", "灌库用的活", 10000)
        with self.m.store.tx() as conn:
            conn.executemany(
                "INSERT INTO ledger(ts, agent, amount, kind, task_id, verdict,"
                " reviewer, memo) VALUES(?,?,?,?,?,?,?,?)",
                [("2026-11-29 00:00:00", "coder", 0, "pay", t["id"], "+", "boss",
                  "filler") for _ in range(n)])
            self.m.store.seal(conn, append=False)
        return t["id"]

    def count_chain_steps(self, fn) -> int:
        """数一下这次调用里链走了多少步(增量应该只有新行那么多)。"""
        seen: list[str] = []
        orig = self.m.store._chain_step
        self.m.store._chain_step = lambda head, canon: (seen.append(canon), orig(head, canon))[1]
        try:
            fn()
        finally:
            self.m.store._chain_step = orig
        return len(seen)

    def state(self) -> tuple[str, int, int]:
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            got = {r["key"]: r["value"] for r in conn.execute(
                "SELECT key, value FROM meta WHERE key LIKE 'ledger_chain%'")}
        return got["ledger_chain"], int(got["ledger_chain_rows"]), int(got["ledger_chain_last"])

    def test_settle_only_extends_the_chain(self):
        self.fill(2000)
        before = self.state()
        steps = self.count_chain_steps(
            lambda: self.m.settle_task(1, 300, "一笔工资", reviewer="boss"))
        self.assertEqual(steps, 1, "记账热路径不该全表重走链")
        after = self.state()
        self.assertEqual((before[1] + 1, before[2] + 1), (after[1], after[2]))
        self.assertNotEqual(before[0], after[0])
        self.assertTrue(self.m.store.verify_seal())
        self.assertTrue(self.m.audit()["ok"])

    def test_edit_and_delete_rebuild_the_chain(self):
        self.fill(500)
        self.m.settle_task(1, 300, "工资", "boss")
        steps = self.count_chain_steps(lambda: self.m.edit_entry(2, 600, "改大了"))
        # fill(500) + 刚记的一笔 = 501 行,改一行必须整条链重走
        self.assertEqual(steps, 501, "改流水必须全量重算")
        self.assertTrue(self.m.store.verify_seal())
        steps = self.count_chain_steps(lambda: self.m.delete_entry(1))
        self.assertEqual(steps, 500)
        self.assertTrue(self.m.store.verify_seal())
        self.assertTrue(self.m.audit()["ok"])

    def inject_row(self, amount=1000000000):
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO ledger(ts, agent, amount, kind, task_id,"
                     " verdict, reviewer) VALUES('2026-11-29 00:00:00','coder',"
                     f" {amount},'pay',NULL,'+','self')")
        conn.commit()
        conn.close()

    def test_out_of_band_append_detected_right_away(self):
        """往库里塞一行假流水:改完立刻查就露馅(封条对不上 + 钱也对不上)。"""
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        self.inject_row()
        self.assertFalse(self.m.store.verify_seal())
        audit = self.m.audit()
        self.assertFalse(audit["ok"])
        self.assertTrue(any("封条" in x for x in audit["problems"]), audit["problems"])
        self.assertTrue(any("流水重算" in x for x in audit["problems"]),
                        audit["problems"])

    def test_injected_row_caught_by_money_recompute(self):
        """注入行被后来的合法记账折进链头时,封条窗口会过去 —— 这跟旧设计一样。

        但钱的对账(钱包余额 = Σ流水)是第二道闸,它不看封条,照样抓得住。
        """
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        self.inject_row()
        self.m.adjust("coder", 1, "一笔正常的调账")   # 这一笔把注入行折进链头
        self.assertIsNone(self.m.store.seal_alarm())   # id 连续,没被当成越权
        audit = self.m.audit()
        self.assertFalse(audit["ok"])
        self.assertTrue(any("流水重算" in x for x in audit["problems"]),
                        audit["problems"])

    def test_id_gap_in_the_tail_flags_the_alarm(self):
        """链尾之后 id 跳号(有人伪造 AUTOINCREMENT 塞行):报警并全量重算,不当追加。"""
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE sqlite_sequence SET seq=50 WHERE name='ledger'")
        conn.commit()
        conn.close()
        self.m.adjust("coder", 1, "调账")   # 新行 id=51,链尾 1 → 不连续
        alarm = self.m.store.seal_alarm()
        self.assertIsNotNone(alarm)
        self.assertTrue(any("封条链告警" in x for x in self.m.audit()["problems"]),
                        self.m.audit()["problems"])

    def test_out_of_band_delete_detected(self):
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM ledger WHERE id=1")
        conn.commit()
        conn.close()
        self.assertFalse(self.m.store.verify_seal())
        self.assertFalse(self.m.audit()["ok"])

    def _alarm_after_delete(self, target: int) -> str:
        """删掉某条流水后再记一笔合法账,返回热路径留下的告警文本。"""
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        self.m.settle_task(1, 200, "再一笔", "boss")
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM ledger WHERE id=?", (target,))
        conn.commit()
        conn.close()
        self.assertIsNone(self.m.store.seal_alarm())   # 改完没记账时还没触发热路径
        self.m.adjust("coder", 100, "一笔正常的调账")
        return self.m.store.seal_alarm() or ""

    def test_out_of_band_tail_delete_flags_alarm_on_next_write(self):
        """删掉链尾那行:下一次记账靠「最大 id ≠ 链尾」抓到。"""
        alarm = self._alarm_after_delete(2)
        self.assertTrue(alarm, alarm)
        self.assertIn("疑似绕过 core", alarm)
        self.assertFalse(self.m.audit()["ok"])
        self.assertTrue(any("封条链告警" in x for x in self.m.audit()["problems"]))

    def test_out_of_band_middle_delete_flags_alarm_on_next_write(self):
        """删掉中间那行:最大 id 没变,靠「行数对不上」抓到。"""
        alarm = self._alarm_after_delete(1)
        self.assertTrue(alarm, alarm)
        self.assertIn("疑似绕过 core", alarm)
        self.assertFalse(self.m.audit()["ok"])

    def test_bad_legacy_seal_does_not_get_laundered(self):
        """老库摘要对不上时不许顺手建链 —— 否则升级一次就把篡改洗白了。"""
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM meta WHERE key='ledger_chain'")
        conn.execute("UPDATE meta SET value='deadbeef' WHERE key='ledger_seal'")
        conn.commit()
        conn.close()
        m2 = AImoney(self.db)
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            keys = {r["key"] for r in conn.execute(
                "SELECT key FROM meta WHERE key LIKE 'ledger_%'")}
        self.assertNotIn("ledger_chain", keys)   # 没建链
        self.assertFalse(m2.store.chain_present())
        self.assertFalse(m2.store.verify_seal())
        self.assertFalse(m2.audit()["ok"])

    def legacy_digest_in_meta(self) -> str:
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        try:
            return conn.execute(
                "SELECT value FROM meta WHERE key='ledger_seal'").fetchone()["value"]
        finally:
            conn.close()

    def test_audit_refreshes_legacy_digest_only_when_asked(self):
        """热路径(记账台每次都调 audit)不能做 O(全库)的 legacy 重算。"""
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        stale = self.legacy_digest_in_meta()
        self.m.settle_task(1, 200, "再一笔", "boss")

        self.assertTrue(self.m.audit()["ok"])          # 默认不刷新 legacy 摘要
        self.assertEqual(self.legacy_digest_in_meta(), stale)

        self.assertTrue(self.m.audit(refresh_seal=True)["ok"])
        fresh = self.legacy_digest_in_meta()
        self.assertNotEqual(fresh, stale)
        with sqlite3.connect(self.db) as conn:
            conn.row_factory = sqlite3.Row
            self.assertEqual(fresh, self.m.store.ledger_digest(conn))

    def test_audit_does_not_launder_a_stale_legacy_digest(self):
        """封条对不上时不刷新 legacy —— 篡改证据不能被对账顺手抹掉。"""
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE ledger SET amount=9999 WHERE id=1")
        conn.commit()
        conn.close()
        before = self.legacy_digest_in_meta()
        audit = self.m.audit(refresh_seal=True)
        self.assertFalse(audit["ok"])
        self.assertEqual(self.legacy_digest_in_meta(), before)


    def legacy_write(self, sql: str, args: tuple = ()) -> None:
        """照**老版本**的写法动库:改完流水只重算 legacy 全表摘要,完全不碰链。

        升级期间新旧二进制混跑就是这个形状(记账台是老进程,CLI/MCP 已是新的)。
        """
        conn = sqlite3.connect(self.db)
        conn.row_factory = sqlite3.Row
        conn.execute(sql, args)
        digest = self.m.store.ledger_digest(conn)
        conn.execute("INSERT INTO meta(key,value) VALUES('ledger_seal',?)"
                     " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (digest,))
        conn.commit()
        conn.close()

    def test_legacy_binary_append_repairs_chain_without_alarm(self):
        """老版本追加一笔(只刷 legacy 摘要):链落后,但账是真的 —— audit 补链,不报封条不符。"""
        self.task()
        self.m.settle_task(1, 300, "工资", "boss")
        self.fill(30)
        chain_before = self.state()
        self.legacy_write("INSERT INTO ledger(ts,agent,amount,kind,task_id,verdict,"
                          " reviewer,memo) VALUES('2026-11-29 00:00:00','coder',0,'pay',"
                          " 1,'+','boss','legacy 记一笔')")
        self.assertFalse(self.m.store.verify_seal())     # 链确实落后了

        audit = self.m.audit()
        self.assertTrue(audit["ok"], audit["problems"])
        self.assertIsNone(self.m.store.seal_alarm())
        self.assertGreater(self.state()[1], chain_before[1])   # 链被补上了

        # 补完之后新代码照常记账,一切正常
        self.m.settle_task(1, 100, "新代码记一笔", "boss")
        self.assertTrue(self.m.audit()["ok"])
        self.assertTrue(self.m.store.verify_seal())

    def test_legacy_binary_delete_repairs_chain_without_alarm(self):
        """老版本 `task-del` 会删流水并刷 legacy 摘要;新代码不能把它判成越权。"""
        self.fill(40)
        self.legacy_write("DELETE FROM ledger WHERE task_id=(SELECT MIN(task_id) FROM ledger)")
        self.assertFalse(self.m.store.verify_seal())
        audit = self.m.audit()
        self.assertTrue(audit["ok"], audit["problems"])
        self.assertIsNone(self.m.store.seal_alarm())
        self.assertTrue(self.m.store.verify_seal())

    def test_tampered_legacy_digest_still_falls_to_alarm(self):
        """有人绕过 core 删行、顺手伪造一份 legacy 摘要(但密钥不在手):不洗白。"""
        self.fill(40)
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM ledger WHERE id=1")          # 绕过 core 删一行
        conn.execute("INSERT INTO meta(key,value) VALUES('ledger_seal','deadbeef')"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value")
        conn.commit()
        conn.close()
        self.m.settle_task(1, 100, "一笔", "boss")             # 链失配 → 写告警
        self.assertIsNotNone(self.m.store.seal_alarm())
        audit = self.m.audit()
        self.assertFalse(audit["ok"])
        self.assertTrue(any("封条" in x for x in audit["problems"]), audit["problems"])


if __name__ == "__main__":
    unittest.main()
