"""CLI:选项在子命令前/后都有效,环境变量兜底,雇主侧命令必须带密钥。

护栏:AIMONEY_DB 在 setUp 里指到临时库,并在 tearDown 里比对真实库
data/aiwallet.db 的行数 —— 曾经有个测试漏传 --db,把「谁赢」写进了真实钱包。
"""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aimoney.cli import main
from aimoney.core import AImoney
from aimoney.store import DEFAULT_DB

KEY = "test-admin-key"


def run(argv):
    """跑 main,返回 (输出, 退出码);die() 走 stderr,两个流一起收。"""
    buf = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    return buf.getvalue(), code


def _counts(db: Path) -> tuple[int, int, int]:
    """真实库行数(只读 URI,绝不建表/落盘)。"""
    if not db.exists():
        return (0, 0, 0)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return tuple(
            conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("tasks", "ledger", "wallets"))
    except sqlite3.OperationalError:
        return (-1, -1, -1)  # 没有这些表 = 还没被碰过,也算未改动
    finally:
        conn.close()


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "cli.db"
        self._saved = {}
        for k in ("AIMONEY_DB", "AIMONEY_AGENT", "AIMONEY_ADMIN_KEY"):
            self._saved[k] = os.environ.get(k)
        os.environ["AIMONEY_DB"] = str(self.db)   # 漏传 --db 也只写临时库
        os.environ["AIMONEY_AGENT"] = ""
        os.environ["AIMONEY_ADMIN_KEY"] = KEY
        self._real = _counts(DEFAULT_DB)

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.assertEqual(_counts(DEFAULT_DB), self._real,
                         "测试写进了真实库 data/aiwallet.db")
        self.tmp.cleanup()

    # ---------- 选项位置 ----------

    def test_options_before_subcommand_take_effect(self):
        """曾被子命令默认值覆盖:--db 失效会直接写进 data/aiwallet.db。"""
        out, _ = run(["--db", str(self.db), "--agent", "bot",
                      "start", "--title", "早写选项", "--bounty", "100"])
        self.assertIn("已开工", out)
        self.assertEqual(AImoney(self.db).projects(1)["tasks"][0]["assignee"], "bot")

    def test_options_after_subcommand_take_effect(self):
        out, _ = run(["start", "--title", "晚写选项", "--bounty", "100",
                      "--db", str(self.db), "--agent", "bot"])
        self.assertIn("已开工", out)
        self.assertEqual(AImoney(self.db).projects(1)["tasks"][0]["assignee"], "bot")

    def test_later_option_wins(self):
        run(["--agent", "first", "start", "--title", "谁赢",
             "--bounty", "100", "--agent", "second"])
        self.assertEqual(AImoney(self.db).projects(1)["tasks"][0]["assignee"], "second")

    def test_env_fallback_when_no_flag(self):
        os.environ["AIMONEY_AGENT"] = "envbot"
        out, _ = run(["start", "--title", "靠环境变量", "--bounty", "100"])
        self.assertIn("已开工", out)
        self.assertEqual(AImoney(self.db).projects(1)["tasks"][0]["assignee"], "envbot")

    # ---------- 密钥边界 ----------

    def test_money_op_rejects_missing_and_wrong_key(self):
        run(["start", "--title", "要结的活", "--bounty", "100", "--agent", "bot"])
        os.environ["AIMONEY_ADMIN_KEY"] = ""
        out, code = run(["settle", "1", "+50"])
        self.assertEqual(code, 2, out)
        self.assertIn("缺少雇主密钥", out)

        out, code = run(["--key", "wrong", "settle", "1", "+50"])
        self.assertEqual(code, 2, out)
        self.assertIn("不匹配", out)
        self.assertEqual(AImoney(self.db).wallet("bot")["balance"], 0)

    def test_money_op_accepts_key_from_flag_or_env(self):
        run(["start", "--title", "要结的活", "--bounty", "100", "--agent", "bot"])
        out, code = run(["--key", KEY, "settle", "1", "+50"])   # 密钥写在子命令前
        self.assertEqual(code, 0, out)
        self.assertIn("$50.00", out)
        self.assertEqual(AImoney(self.db).wallet("bot")["balance"], 5000)

        out, code = run(["settle", "1", "+50"])                 # 没传 --key → 环境变量兜底
        self.assertEqual(code, 0, out)
        self.assertEqual(AImoney(self.db).wallet("bot")["balance"], 10000)

    # ---------- wallet-del ----------

    def test_wallet_del_removes_zombie_wallet(self):
        out, _ = run(["--db", str(self.db), "start",
                      "--title", "僵尸账户", "--bounty", "100"])
        self.assertIn("已开工", out)
        out, _ = run(["--key", KEY, "--db", str(self.db), "project-del", "1"])
        self.assertIn("已删除", out)                       # 项目没了,钱包还在
        self.assertIsNotNone(AImoney(self.db).wallet("default-agent"))

        out, _ = run(["--key", KEY, "--db", str(self.db), "wallet-del", "default-agent"])
        self.assertIn("已删除", out)
        self.assertIsNone(
            AImoney(self.db).store.q1("SELECT agent FROM wallets WHERE agent='default-agent'"))

    def test_wallet_del_refuses_non_empty_without_touching_money(self):
        run(["--db", str(self.db), "start", "--title", "有钱的活",
             "--bounty", "100", "--agent", "bot"])
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+50"])
        out, _ = run(["--key", KEY, "--db", str(self.db), "wallet-del", "bot"])
        self.assertIn("不能删", out)
        m = AImoney(self.db)
        self.assertEqual(m.wallet("bot")["balance"], 5000)
        self.assertTrue(m.audit()["ok"])


if __name__ == "__main__":
    unittest.main()
