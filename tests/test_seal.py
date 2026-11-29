"""账本封条:绕过 core 直接改库必须被 audit 看出;文件权限收紧到 600。"""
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


if __name__ == "__main__":
    unittest.main()
