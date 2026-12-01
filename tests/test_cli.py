"""CLI:选项在子命令前/后都有效,环境变量兜底,雇主侧命令必须带密钥。

护栏:AIMONEY_DB 在 setUp 里指到临时库,并在 tearDown 里比对真实库
data/aiwallet.db 的行数 —— 曾经有个测试漏传 --db,把「谁赢」写进了真实钱包。
"""
import contextlib
import io
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
        # 工号/会话也一并接管:测试环境里残留的 AIMONEY_* 会把身份搅乱
        for k in ("AIMONEY_DB", "AIMONEY_AGENT", "AIMONEY_ADMIN_KEY",
                  "AIMONEY_EMPLOYEE", "AIMONEY_SESSION"):
            self._saved[k] = os.environ.get(k)
        os.environ["AIMONEY_DB"] = str(self.db)   # 漏传 --db 也只写临时库
        os.environ["AIMONEY_AGENT"] = ""
        os.environ["AIMONEY_ADMIN_KEY"] = KEY
        os.environ["AIMONEY_EMPLOYEE"] = ""
        os.environ["AIMONEY_SESSION"] = ""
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

    # ---------- 项目(会话分组)与删除 ----------

    def test_start_with_session_groups_into_one_project(self):
        run(["--db", str(self.db), "start", "--agent", "bot", "--title", "第一件",
             "--bounty", "100", "--session", "ses-7", "--project", "三级账户结构"])
        out, _ = run(["--db", str(self.db), "start", "--agent", "bot", "--title", "第二件",
                     "--bounty", "100", "--session", "ses-7"])
        self.assertIn("归入项目 #1", out)          # 同 agent + 同 session 复用同一条
        out, _ = run(["--db", str(self.db), "start", "--agent", "bot", "--title", "别的会话",
                     "--bounty", "100", "--session", "ses-8"])
        self.assertIn("归入项目 #2", out)

        out, _ = run(["--db", str(self.db), "projects"])
        self.assertIn("三级账户结构", out)
        self.assertIn("2 个任务", out)             # 会话一的计数
        self.assertIn("共 2 条项目", out)

    def test_start_without_session_falls_into_unfiled(self):
        """没传 session 不报错:同 agent 的散活都落进同一个「未归组」桶。"""
        a = run(["--db", str(self.db), "start", "--agent", "solo",
                 "--title", "没传 session", "--bounty", "100"])[0]
        self.assertNotIn("归入项目", a)   # 没显式归组就不多打一行提示
        run(["--db", str(self.db), "start", "--agent", "solo",
             "--title", "也没传", "--bounty", "100"])
        m = AImoney(self.db)
        tasks = m.task_accounts(page=None)["tasks"]
        self.assertEqual(len(tasks), 2)
        self.assertEqual({t["project_id"] for t in tasks}, {1})
        self.assertEqual(m.get_project_detail(1)["project"]["session"], "")

        out, _ = run(["--db", str(self.db), "projects"])
        self.assertIn("未归组", out)
        self.assertIn("2 个任务", out)

    def test_projects_requires_no_key_but_lists_grouping(self):
        """读接口不门控:没密钥也能看项目列表(它不动钱)。"""
        saved = os.environ.pop("AIMONEY_ADMIN_KEY", None)
        try:
            run(["--db", str(self.db), "start", "--agent", "bot",
                 "--title", "看看", "--bounty", "100", "--session", "s1"])
            out, code = run(["--db", str(self.db), "projects"])
            self.assertEqual(code, 0, out)
            self.assertIn("共 1 条项目", out)
        finally:
            if saved is not None:
                os.environ["AIMONEY_ADMIN_KEY"] = saved

    def test_task_del_deletes_task_and_prunes_empty_project(self):
        run(["--db", str(self.db), "start", "--agent", "bot", "--title", "要删的活",
             "--bounty", "100", "--session", "s1", "--project", "单件组"])
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+50"])

        out, _ = run(["--key", KEY, "--db", str(self.db), "task-del", "1"])
        self.assertIn("已删除", out)
        self.assertIn("空项目已一并删除", out)
        m = AImoney(self.db)
        self.assertEqual(m.wallet("bot")["balance"], 0)
        self.assertEqual(m.project_groups(), [])
        self.assertTrue(m.audit()["ok"])

    def test_project_del_cascades_all_tasks_and_rolls_back(self):
        run(["--db", str(self.db), "start", "--agent", "bot", "--title", "甲",
             "--bounty", "100", "--session", "s1", "--project", "整组删"])
        run(["--db", str(self.db), "start", "--agent", "bot", "--title", "乙",
             "--bounty", "100", "--session", "s1"])
        run(["--db", str(self.db), "start", "--agent", "bot", "--title", "丙",
             "--bounty", "100", "--session", "s2"])
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+40"])
        run(["--key", KEY, "--db", str(self.db), "settle", "2", "+20"])
        run(["--key", KEY, "--db", str(self.db), "settle", "3", "+10"])

        out, _ = run(["--key", KEY, "--db", str(self.db), "project-del", "1"])
        self.assertIn("2 个任务", out)
        self.assertIn("$60.00", out)          # 净扣回
        m = AImoney(self.db)
        self.assertEqual(m.wallet("bot")["balance"], 1000)   # 只剩会话二那笔 +$10.00
        self.assertEqual([t["id"] for t in m.task_accounts(page=None)["tasks"]], [3])
        self.assertTrue(m.audit()["ok"])

    def test_task_move_refiles_own_task_without_touching_money(self):
        """改挂是元数据操作:不带密钥也能挪自己的活,钱与封条不受影响。"""
        t = run(["--db", str(self.db), "start", "--agent", "bot",
                 "--title", "忘了归组", "--bounty", "100"])[0]
        self.assertIn("已开工", t)
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+60"])
        saved = os.environ["AIMONEY_ADMIN_KEY"]
        os.environ["AIMONEY_ADMIN_KEY"] = ""
        try:
            out, code = run(["--db", str(self.db), "--agent", "bot",
                             "task-move", "1", "--session", "ses-m", "--project", "归回来"])
            self.assertEqual(code, 0, out)
            self.assertIn("已改挂到项目", out)
            self.assertIn("归回来", out)
            self.assertIn("钱没动", out)
        finally:
            os.environ["AIMONEY_ADMIN_KEY"] = saved

        m = AImoney(self.db)
        self.assertEqual(m.wallet("bot")["balance"], 6000)
        self.assertEqual(m.task(1)["project_id"], 2)      # #2 是新建的 ses-m 项目
        groups = m.project_groups()
        # 未归组桶 #1 被掏空后顺手删掉了,只剩新项目
        self.assertEqual([(g["id"], g["session"], g["name"]) for g in groups],
                         [(2, "ses-m", "归回来")])
        self.assertTrue(m.audit()["ok"])

    def test_task_move_needs_one_target_and_rejects_foreign_tasks(self):
        run(["--db", str(self.db), "start", "--agent", "bot", "--title", "甲",
             "--bounty", "100", "--session", "s-a"])
        run(["--db", str(self.db), "start", "--agent", "other", "--title", "乙",
             "--bounty", "100", "--session", "s-b"])

        saved = os.environ["AIMONEY_ADMIN_KEY"]
        os.environ["AIMONEY_ADMIN_KEY"] = ""
        try:
            out, code = run(["--db", str(self.db), "--agent", "bot", "task-move", "1"])
            self.assertEqual(code, 1, out)
            self.assertIn("--session", out)
            self.assertEqual(AImoney(self.db).task(1)["project_id"], 1)   # 没改

            out, code = run(["--db", str(self.db), "--agent", "bot",
                             "task-move", "2", "--session", "s-a"])
            self.assertEqual(code, 1, out)
            self.assertIn("只能挪自己的活", out)
            self.assertIn("--key", out)
            self.assertEqual(AImoney(self.db).task(2)["project_id"], 2)   # 别人的活没被动

            # 密钥给了但不对:直接报错,不当匿名 agent 放过
            out, code = run(["--key", "wrong-key", "--db", str(self.db),
                             "--agent", "bot", "task-move", "1", "--session", "s-a"])
            self.assertEqual(code, 2, out)
            self.assertIn("不匹配", out)
        finally:
            os.environ["AIMONEY_ADMIN_KEY"] = saved

        # 雇主带正确密钥可代改别人的活 —— 但项目键是 (agent, session),
        # 所以 other 的活挂进 s-a 会开一条它自己的新项目,不会并进 bot 的 #1
        out, code = run(["--key", KEY, "--db", str(self.db),
                        "task-move", "2", "--session", "s-a"])
        self.assertEqual(code, 0, out)
        self.assertIn("已改挂到项目 #3", out)
        self.assertIn("session=s-a", out)
        self.assertEqual(AImoney(self.db).task(2)["project_id"], 3)
        groups = AImoney(self.db).project_groups()
        self.assertEqual({(g["agent"], g["session"]) for g in groups},
                         {("bot", "s-a"), ("other", "s-a")})

        out, _ = run(["--key", KEY, "--db", str(self.db), "task-move", "999",
                      "--session", "s-a"])
        self.assertIn("不存在", out)

    def test_del_commands_need_key_and_reject_unknown_ids(self):
        run(["--db", str(self.db), "start", "--agent", "bot", "--title", "留着",
             "--bounty", "100", "--session", "s1"])
        for argv in (["task-del", "1"], ["project-del", "1"]):
            os.environ["AIMONEY_ADMIN_KEY"] = ""
            out, code = run(["--db", str(self.db)] + argv)
            self.assertEqual(code, 2, out)
            self.assertIn("缺少雇主密钥", out)
            os.environ["AIMONEY_ADMIN_KEY"] = KEY

        out, _ = run(["--key", KEY, "--db", str(self.db), "task-del", "4242"])
        self.assertIn("不存在", out)
        out, _ = run(["--key", KEY, "--db", str(self.db), "project-del", "4242"])
        self.assertIn("不存在", out)
        self.assertIn("task-del", out)        # 提示:整组删用 project-del,单个用 task-del
        m = AImoney(self.db)
        self.assertEqual(len(m.task_accounts(page=None)["tasks"]), 1)

    # ---------- 工号(两级身份) ----------

    def test_employee_flag_and_env(self):
        """工号:--employee 与 AIMONEY_EMPLOYEE 都生效,且落进任务行。"""
        out, _ = run(["--db", str(self.db), "--agent", "bot", "start",
                     "--title", "显式工号", "--bounty", "100", "--employee", "w-01"])
        self.assertIn("工号 w-01", out)
        self.assertEqual(AImoney(self.db).task(1)["employee"], "w-01")

        os.environ["AIMONEY_EMPLOYEE"] = "env-emp"
        try:
            out, _ = run(["--db", str(self.db), "--agent", "bot", "start",
                          "--title", "环境变量工号", "--bounty", "100"])
            self.assertIn("工号 env-emp", out)
            self.assertEqual(AImoney(self.db).task(2)["employee"], "env-emp")
            # 显式传的盖过环境变量
            out, _ = run(["--db", str(self.db), "--agent", "bot", "start",
                          "--title", "压过 env", "--bounty", "100", "--employee", "w-02"])
            self.assertIn("工号 w-02", out)
        finally:
            os.environ["AIMONEY_EMPLOYEE"] = ""

        # 都没有 → 工号就是本次 session;再没有 → 未编号
        out, _ = run(["--db", str(self.db), "--agent", "bot", "start",
                     "--title", "靠 session", "--bounty", "100", "--session", "ses-7"])
        self.assertIn("工号 ses-7", out)
        out, _ = run(["--db", str(self.db), "--agent", "bot", "start",
                     "--title", "裸开工", "--bounty", "100"])
        self.assertIn("工号 未编号", out)

    def test_status_shows_employee_split_not_team_total(self):
        """status 是「项目组总账 + 我的分账」:队友的钱摆在上层,分账行只算自己。"""
        a = run(["--db", str(self.db), "--agent", "team", "start",
                 "--title", "甲", "--bounty", "100", "--employee", "alpha"])[0]
        b = run(["--db", str(self.db), "--agent", "team", "start",
                 "--title", "乙", "--bounty", "100", "--employee", "beta"])[0]
        self.assertIn("已开工", a + b)
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+50"])
        run(["--key", KEY, "--db", str(self.db), "settle", "2", "-20"])

        out, _ = run(["--db", str(self.db), "--agent", "team", "status",
                     "--employee", "alpha"])
        self.assertIn("项目组: team", out)          # 总账行写的是项目组
        self.assertIn("[👤 工号] alpha", out)
        self.assertIn("分账: $50.00", out)          # 只有自己的账
        self.assertIn("好评率 100%", out)
        # 同一个 agent 换工号:余额(总账)不变,分账换人
        out2, _ = run(["--db", str(self.db), "--agent", "team", "status",
                      "--employee", "beta"])
        self.assertIn("[👤 工号] beta", out2)
        self.assertIn("分账: $-20.00", out2)
        self.assertIn("好评率 0%", out2)
        self.assertIn("信誉 0.20", out2)
        # 总账行(项目组余额/累计)一致,只有连击按工号各说各话
        bal = re.search(r"余额: \$[\d,]+\.\d{2}", out).group()
        self.assertIn(bal, out2)
        self.assertIn("连击: 1(全队 0)", out)    # alpha 好评连击 1,全队连击被 beta 清零
        self.assertIn("连击: 0", out2)

    def test_retro_scope_defaults_and_explicit(self):
        """复盘默认只看自己工号;--scope team 才看整个项目组。"""
        run(["--db", str(self.db), "--agent", "team", "start", "--title", "功能活",
             "--bounty", "100", "--employee", "alpha", "--category", "功能"])
        run(["--db", str(self.db), "--agent", "team", "start", "--title", "修复活",
             "--bounty", "100", "--employee", "beta", "--category", "修复"])
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+80"])
        run(["--key", KEY, "--db", str(self.db), "settle", "2", "-20",
             "--tags", "bug"])

        mine, _ = run(["--db", str(self.db), "--agent", "team", "retro",
                      "--employee", "alpha"])
        self.assertIn("工号 alpha", mine)
        self.assertIn("[功能]", mine)
        self.assertNotIn("[修复]", mine)      # 队友的活不混进我的战绩

        team, _ = run(["--db", str(self.db), "--agent", "team", "retro",
                      "--employee", "alpha", "--scope", "team"])
        self.assertIn("项目组全队", team)
        self.assertIn("[功能]", team)
        self.assertIn("[修复]", team)

        # 没工号可依据 → 默认走全队,而不是查未编号桶
        blank, _ = run(["--db", str(self.db), "--agent", "team", "retro"])
        self.assertIn("项目组全队", blank)

    def test_task_move_employee_follows_and_needs_key_for_settled(self):
        """没记账的活改挂会跟着换工号;已记账的活要雇主带密钥才能改归属。"""
        run(["--db", str(self.db), "--agent", "bot", "start", "--title", "散活",
             "--bounty", "100"])          # 工号空(未编号)
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+30"])

        saved = os.environ["AIMONEY_ADMIN_KEY"]
        os.environ["AIMONEY_ADMIN_KEY"] = ""
        try:
            # 环境变量不该悄悄改已记账的活
            os.environ["AIMONEY_EMPLOYEE"] = "ghost"
            out, code = run(["--db", str(self.db), "--agent", "bot",
                             "task-move", "1", "--session", "s-m"])
            self.assertEqual(code, 0, out)
            self.assertIn("工号 未编号", out)
            os.environ["AIMONEY_EMPLOYEE"] = ""

            # AI 侧显式改已记账的工号 → 被拒,归属不动
            out, code = run(["--db", str(self.db), "--agent", "bot",
                             "task-move", "1", "--session", "s-m", "--employee", "w-1"])
            self.assertEqual(code, 1, out)
            self.assertIn("已记过账", out)
            self.assertEqual(AImoney(self.db).task(1)["employee"], "")
        finally:
            os.environ["AIMONEY_ADMIN_KEY"] = saved

        # 雇主带密钥纠正:钱不动,分账换人,账本封条仍校验
        out, _ = run(["--key", KEY, "--db", str(self.db),
                     "task-move", "1", "--employee", "w-1"])
        self.assertIn("工号 w-1", out)
        self.assertIn("钱没动", out)
        m = AImoney(self.db)
        self.assertEqual(m.task(1)["employee"], "w-1")
        self.assertEqual(m.wallet("bot")["balance"], 3000)
        self.assertEqual(m.employee_view("bot", "w-1")["net"], 3000)
        self.assertTrue(m.audit()["ok"])

    # ---------- wallet-del ----------

    def test_wallet_del_removes_zombie_wallet(self):
        out, _ = run(["--db", str(self.db), "start",
                      "--title", "僵尸账户", "--bounty", "100"])
        self.assertIn("已开工", out)
        out, _ = run(["--key", KEY, "--db", str(self.db), "task-del", "1"])
        self.assertIn("已删除", out)                       # 任务与空项目没了,钱包还在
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

    # ---------- 人事:fire / reinstate ----------

    def test_fire_needs_key_and_keeps_the_ledger(self):
        run(["--db", str(self.db), "start", "--title", "要被解雇的活",
             "--bounty", "100", "--agent", "bot", "--employee", "w-01"])
        run(["--key", KEY, "--db", str(self.db), "settle", "1", "+50"])
        m = AImoney(self.db)
        before = m.wallet("bot")["balance"]

        with patch.dict(os.environ, {"AIMONEY_ADMIN_KEY": ""}):
            out, code = run(["fire", "bot", "--employee", "w-01"])
        self.assertEqual(code, 2, out)
        self.assertIn("缺少雇主密钥", out)
        self.assertEqual(m.employment_status("bot", "w-01")["status"], "active")

        out, code = run(["--key", KEY, "--db", str(self.db),
                         "dismiss", "bot", "--employee", "w-01",
                         "--reason", "连续两次没交验证"])
        self.assertEqual(code, 0, out)          # dismiss 是 fire 的别名
        self.assertIn("已解雇", out)
        self.assertIn("连续两次没交验证", out)
        self.assertEqual(m.wallet("bot")["balance"], before)   # 钱原样
        self.assertEqual(m.employment_status("bot", "w-01")["status"], "dismissed")

        out, code = run(["--db", str(self.db), "--agent", "bot",
                      "start", "--title", "解雇后接活", "--bounty", "100",
                      "--employee", "w-01"])
        self.assertEqual(code, 0, out)           # 解雇不是拉黑:雇主照样能给它派活
        self.assertIn("已被解雇", out)            # 只是回执里提醒它挂着标记 + 离复职线多远
        self.assertIn("自动回组", out)

    def test_reinstate_back_to_work(self):
        run(["--db", str(self.db), "start", "--title", "干活",
             "--bounty", "100", "--agent", "bot", "--employee", "w-01"])
        run(["--key", KEY, "--db", str(self.db), "fire", "bot", "--employee", "w-01"])
        out, code = run(["--key", KEY, "--db", str(self.db), "reinstate", "bot",
                         "--employee", "w-01", "--reason", "雇主复核后放人"])
        self.assertEqual(code, 0, out)
        self.assertIn("已复职", out)
        self.assertIn("雇主复核后放人", out)
        self.assertEqual(AImoney(self.db).employment_status("bot", "w-01")["status"], "active")

        out, _ = run(["--db", str(self.db), "--agent", "bot",
                      "start", "--title", "复职后接活", "--bounty", "100",
                      "--employee", "w-01"])
        self.assertIn("已开工", out)

    def test_fire_rejects_empty_number_but_reinstate_can_use_it(self):
        """空工号 = 「未编号」桶:手动解雇不许动它,复职可以(自动解雇会打到它)。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            run(["--db", str(self.db), "start", "--title", "没编号的活",
                 "--bounty", "100", "--agent", "bot"])
            out, code = run(["--key", KEY, "--db", str(self.db),
                             "fire", "bot", "--employee", ""])
            self.assertEqual(code, 1, out)
            self.assertIn("未编号", out)          # 这个桶只能被自动解雇打中
            run(["--key", KEY, "--db", str(self.db), "settle", "1", "-160"])
        self.assertTrue(AImoney(self.db).is_dismissed("bot", ""))

        # 复职要显式传空工号:env 里残留的工号不该顶掉它
        with patch.dict(os.environ, {"AIMONEY_EMPLOYEE": "w-env"}):
            out, code = run(["--key", KEY, "--db", str(self.db),
                             "reinstate", "bot", "--employee", ""])
        self.assertEqual(code, 0, out)
        self.assertIn("未编号", out)
        m = AImoney(self.db)
        self.assertFalse(m.is_dismissed("bot", ""))
        self.assertEqual(m.employment_status("bot", "w-env")["status"], "active")


if __name__ == "__main__":
    unittest.main()
