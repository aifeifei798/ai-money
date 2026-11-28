import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aimoney import security
from aimoney.security import AuthError, verify


class KeyTest(unittest.TestCase):
    def test_env_key(self):
        with patch.dict(os.environ, {"AIMONEY_ADMIN_KEY": "s3cret"}):
            verify("s3cret")           # 通过
            with self.assertRaises(AuthError):
                verify("wrong")

    def test_no_key_rejected(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(AuthError):
                verify(None)
            with self.assertRaises(AuthError):
                verify("   ")

    def test_key_file_generated_with_0600(self):
        tmp = tempfile.TemporaryDirectory()
        kf = Path(tmp.name) / "admin.key"
        with patch.dict(os.environ, {}, clear=True):
            with patch.object(security, "key_file", lambda: kf):
                key1 = security.ensure_admin_key()
                self.assertEqual(oct(kf.stat().st_mode & 0o777), "0o600")
                # 第二次读取同一把钥匙
                key2 = security.ensure_admin_key()
                self.assertEqual(key1, key2)
                verify(key1)
        tmp.cleanup()


class CliAuthTest(unittest.TestCase):
    """雇主侧命令必须持密钥;AI 环境没密钥时被拒。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "t.db")
        self.tmp_key = tempfile.TemporaryDirectory()
        self.kf = Path(self.tmp_key.name) / "admin.key"

    def tearDown(self):
        self.tmp.cleanup()
        self.tmp_key.cleanup()

    def _cli(self, *argv):
        from aimoney.cli import main
        return main(list(argv))

    def test_settle_without_key_denied(self):
        with patch.dict(os.environ, {"AIMONEY_DB": self.db}, clear=True):
            with patch.object(security, "key_file", lambda: self.kf):
                with self.assertRaises(SystemExit):
                    self._cli("settle", "1", "+1")

    def test_settle_with_wrong_key_denied(self):
        with patch.dict(os.environ, {"AIMONEY_DB": self.db}, clear=True):
            with patch.object(security, "key_file", lambda: self.kf):
                key = security.ensure_admin_key()
                with self.assertRaises(SystemExit):
                    self._cli("settle", "1", "+1", "--key", "not-" + key)

    def test_settle_with_key_ok(self):
        with patch.dict(os.environ, {"AIMONEY_DB": self.db}, clear=True):
            with patch.object(security, "key_file", lambda: self.kf):
                key = security.ensure_admin_key()
                from aimoney.core import AImoney
                AImoney(self.db).start_work("a1", "活", 10000)
                self._cli("settle", "1", "+10", "--key", key)
                # AI 侧命令不需要密钥
                self._cli("list")


if __name__ == "__main__":
    unittest.main()
