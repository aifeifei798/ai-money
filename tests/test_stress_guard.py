"""压测护栏:tools/stress.py 会删掉并重建目标库,指错到真账本就是灾难。

真出过一次事故(护栏只看 `REPO/data/aiwallet.db`,脚本在 worktree 里跑时 REPO 指错,
把线上账本重建成了压测库),所以护栏的判断必须与「脚本在哪个 checkout 里跑」无关。
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STRESS = REPO / "tools" / "stress.py"


def load_stress():
    spec = importlib.util.spec_from_file_location("stress_guard_helper", STRESS)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)          # 只 exec 模块,main() 不会跑
    return m


def fake_ledger(db: Path) -> None:
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
        CREATE TABLE ledger (id INTEGER PRIMARY KEY, task_id INTEGER, amount INTEGER);
        CREATE TABLE settlements (id INTEGER PRIMARY KEY, agent TEXT);
        INSERT INTO ledger(task_id, amount) VALUES(1, 12345);
        INSERT INTO settlements(agent) VALUES('someone');
    """)
    con.commit()
    con.close()


class StressGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="stress-guard-"))
        self.stress = load_stress()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, db: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
        env = {**os.environ, "AIMONEY_BENCH_REPO": str(REPO)}
        return subprocess.run(
            [sys.executable, str(STRESS), "--mode", "direct", "--agents", "1",
             "--ops", "1", "--writers", "0", "--db", str(db), *(extra or [])],
            capture_output=True, text=True, env=env, timeout=120)

    def test_fresh_temp_db_is_allowed(self):
        p = self.run_cli(self.tmp / "bench.db")
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_refuses_a_path_inside_a_git_checkout(self):
        """事故现场:目标落在生产 checkout 的 data/ 下,而 REPO 指向别的目录。"""
        checkout = self.tmp / "checkout"
        (checkout / "data").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        db = checkout / "data" / "aiwallet.db"     # 空文件:唯一能拦住它的只有「在 git 里」
        db.write_bytes(b"")
        p = self.run_cli(db)
        self.assertEqual(p.returncode, 2)
        self.assertIn("git 工作区", p.stderr)

    def test_refuses_an_existing_ledger(self):
        db = self.tmp / "live.db"
        fake_ledger(db)
        p = self.run_cli(db)
        self.assertEqual(p.returncode, 2)
        self.assertIn("已有账本", p.stderr)
        # 被拦住了,目标文件必须原封不动
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM ledger").fetchone()[0], 1)
        finally:
            c.close()

    def test_refuses_a_non_sqlite_file_at_the_path(self):
        db = self.tmp / "not-db.db"
        db.write_bytes(b"\x00" * 8192)
        p = self.run_cli(db)
        self.assertEqual(p.returncode, 2)
        self.assertIn("不是能读的 sqlite 库", p.stderr)

    def test_force_overrides_the_guard(self):
        db = self.tmp / "live.db"
        fake_ledger(db)
        p = self.run_cli(db, ["--force"])
        self.assertEqual(p.returncode, 0, p.stderr)   # 重建掉它
        self.assertEqual(self.stress.holders(db), [])   # 本进程自己的连接不算

    def test_holders_ignores_self(self):
        db = self.tmp / "mine.db"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE t(x)")
        con.commit()
        self.assertEqual(self.stress.holders(db), [])
        con.close()


if __name__ == "__main__":
    unittest.main()
