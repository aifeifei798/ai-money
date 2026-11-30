"""两级身份:项目组(agent)= 钱包,工号(employee)= 分账。

钱仍只挂在 wallets.agent 上;工号是派生口径(分账 / 信誉 / 连击)。
这里盯的是本次改造的三条硬约定:
  1. 工号来源:显式声明 > session > ''(未编号桶);
  2. 信誉只折自己的价带 —— 队友干崩不该拖住你;
  3. 已记过账的活不许自己改工号(改它等于账面上挪钱)。
"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aimoney.core import AImoney, CoreError, fmt
from aimoney.identity import (REPUTATION_FLOOR, REPUTATION_FRESH, band_for,
                              employee_of, reputation_coef, session_warning)


class IdentityHelperTest(unittest.TestCase):
    """纯函数:截断、解析、系数、价带 —— 不该抛异常,脏值也要能兜住。"""

    def test_employee_of_priority(self):
        self.assertEqual(employee_of("alpha", "ses-1"), "alpha")   # 显式声明优先
        self.assertEqual(employee_of(None, "ses-1"), "ses-1")      # 退回 session
        self.assertEqual(employee_of("", "ses-1"), "ses-1")        # 空串不算声明
        self.assertEqual(employee_of("  ", "ses-1"), "ses-1")      # 只有空白也不算
        self.assertEqual(employee_of(None, None), "")              # 未编号桶
        self.assertEqual(employee_of(" alpha ", None), "alpha")    # 去空白

    def test_truncation_never_raises(self):
        long = "x" * 300
        self.assertEqual(len(employee_of(long, None)), 64)
        self.assertEqual(len(employee_of(None, long)), 64)
        self.assertEqual(employee_of(123, None), "123")   # 不是字符串也不炸
        self.assertEqual(employee_of(None, 45), "45")

    def test_reputation_coef(self):
        # 有战绩:好评率就是系数,夹在 0.2~1.0
        self.assertEqual(reputation_coef(4, 4, 0), 1.0)
        self.assertEqual(reputation_coef(4, 2, 2), 0.5)
        self.assertEqual(reputation_coef(4, 0, 4), REPUTATION_FLOOR)
        self.assertEqual(reputation_coef(20, 1, 19), REPUTATION_FLOOR)   # 夹住下限
        self.assertEqual(reputation_coef(3, 3, 0), 1.0)
        # 没有判定(全是 0 金额的流水不算战绩):按「有流水但没人评过」= 1.0
        self.assertEqual(reputation_coef(2, 0, 0), 1.0)
        # 新工号:半档起步
        self.assertEqual(reputation_coef(0, 0, 0), REPUTATION_FRESH)
        # 项目组刚开张:没有队友可拖 → 满档,第一单不被砍半
        self.assertEqual(reputation_coef(0, 0, 0, team_fresh=True), 1.0)

    def test_band_for(self):
        self.assertEqual(band_for(9000, 120000, 1.0), (9000, 120000))
        self.assertEqual(band_for(9000, 120000, 0.5), (9000, 60000))
        # 系数再低也不造出空价带:0.2 × 上限 ≥ 下限(月薪下限的 1%~10%)
        self.assertGreaterEqual(band_for(9000, 120000, 0.2)[1], 9000)

    def test_session_warning(self):
        self.assertIsNone(session_warning("ses_" + "a" * 26))   # 标准 id 不打扰
        self.assertIsNone(session_warning("ses-1"))             # 别的格式也不管
        self.assertIn("不像标准", session_warning("ses_" + "a" * 27))
        self.assertIsNone(session_warning(""))


class EmployeeFlowTest(unittest.TestCase):
    """工号层的行为:分账、信誉、连击、改挂 —— 钱始终只在项目组钱包上。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_money_still_lives_on_the_team(self):
        a = self.m.start_work("teamA", "活一", 10000, employee="alpha")
        b = self.m.start_work("teamA", "活二", 10000, employee="beta")
        self.m.settle_task(a["id"], 8000)
        self.m.settle_task(b["id"], 2000)
        w = self.m.wallet_view("teamA", employee="alpha")
        self.assertEqual(w["balance"], 10000)          # 钱 = 项目组总额,不是分账
        self.assertEqual(w["sub"]["net"], 8000)        # 分账只是口径
        self.assertEqual(self.m.wallet("teamA")["balance"], 10000)

    def test_band_folded_by_own_reputation_only(self):
        """同项目组:alpha 干崩了,只折 alpha 自己的上限,beta 不受牵连。"""
        # 两次「报得合理但干崩了」:alpha 的信誉归零(罚款不涨累计收入)
        for _ in range(2):
            t = self.m.start_work("teamA", "活", 15000, employee="alpha")
            self.m.settle_task(t["id"], -10000)
        # alpha 好评率 0 → 系数 0.2:L3 上限 90000 折到 18000($180)
        with self.assertRaises(CoreError) as ctx:
            self.m.start_work("teamA", "报高了", 30000, employee="alpha")
        self.assertIn("信誉", str(ctx.exception))
        self.assertIn(fmt(18000), str(ctx.exception))
        # beta 没战绩,但项目组已记过账 → 按 0.5 起步:上限 45000
        with self.assertRaises(CoreError):
            self.m.start_work("teamA", "也报高了", 50000, employee="beta")
        ok = self.m.start_work("teamA", "在带内", 45000, employee="beta")
        self.assertEqual(ok["band"], (9000, 45000))
        self.assertEqual(ok["team_band"], (9000, 90000))   # 天花板原样给回来
        self.assertEqual(ok["reputation"], 0.5)

    def test_fresh_team_does_not_halve_the_first_ticket(self):
        """新项目组的第一单:没有队友可拖,满档价带起步。"""
        t = self.m.start_work("brand-new", "第一单", 90000)
        self.assertEqual(t["reputation"], 1.0)
        self.assertEqual(t["band"], (9000, 90000))

    def test_streak_is_per_employee(self):
        """本次改造的原始 bug:队友干崩别清掉我的 🔥。"""
        a = self.m.start_work("teamA", "alpha 的活", 10000, employee="alpha")
        self.m.settle_task(a["id"], 5000)
        b = self.m.start_work("teamA", "beta 的活", 10000, employee="beta")
        self.m.settle_task(b["id"], -3000)          # beta 干崩
        self.assertEqual(self.m.wallet("teamA")["streak"], 0)   # 全队连击确实被清
        w = self.m.wallet_view("teamA", employee="alpha")
        self.assertEqual(w["streak"], 1)                        # alpha 的连击还在
        self.assertEqual(w["team_streak"], 0)                   # 全队连击降级为参考
        self.assertEqual(self.m.employee_view("teamA", "beta")["streak"], 0)

    def test_manual_adjust_not_counted_in_splits(self):
        """手工调账(ledger.task_id IS NULL)不算进任何员工的分账与战绩。"""
        t = self.m.start_work("teamA", "活", 10000, employee="alpha")
        self.m.settle_task(t["id"], 10000)
        self.m.adjust("teamA", -5000, "扣一笔整体的")
        w = self.m.wallet_view("teamA", employee="alpha")
        self.assertEqual(w["balance"], 5000)
        self.assertEqual(w["sub"]["net"], 10000)
        self.assertEqual(w["sub"]["fines"], 0)
        self.assertEqual(self.m.employee_groups("teamA")[0]["entries"], 1)

    def test_employee_groups_shape_and_order(self):
        a = self.m.start_work("teamA", "alpha 活", 10000, employee="alpha")
        b = self.m.start_work("teamA", "beta 活", 10000, employee="beta")
        c = self.m.start_work("teamA", "没工号", 10000)   # 未编号桶
        self.m.settle_task(a["id"], 10000)
        self.m.settle_task(b["id"], 3000)
        self.m.settle_task(c["id"], -1000)
        self.m.start_work("teamB", "别组一条", 10000)     # 没流水,也在名单里

        groups = self.m.employee_groups()
        by = {(g["agent"], g["employee"]): g for g in groups}
        self.assertEqual(len(groups), 4)
        self.assertEqual(by[("teamA", "alpha")]["net"], 10000)
        self.assertEqual(by[("teamA", "beta")]["net"], 3000)
        self.assertEqual(by[("teamA", "")]["fines"], 1000)
        self.assertEqual(by[("teamA", "")]["employee"], "")
        self.assertIsNone(by[("teamB", "")]["good_rate"])   # 没判定 ≠ 0%
        self.assertEqual(by[("teamB", "")]["reputation"], 1.0)   # 新组满档
        # 按分账净额降序(跨项目组一起排):alpha > beta > teamB(0) > 未编号(-1000)
        self.assertEqual([(g["agent"], g["employee"]) for g in groups],
                         [("teamA", "alpha"), ("teamA", "beta"),
                          ("teamB", ""), ("teamA", "")])
        # 只查一个项目组
        only = self.m.employee_groups("teamB")
        self.assertEqual(len(only), 1)
        self.assertEqual(only[0]["agent"], "teamB")

    def test_set_scope_refiles_employee_for_unsettled_task(self):
        """没记过账的活跟着新 session 重新编号(工号是这次会话的工位)。"""
        t = self.m.start_work("teamA", "散活", 10000, session="ses-old")
        self.assertEqual(t["employee"], "ses-old")
        r = self.m.set_scope(t["id"], session="ses-new", project="改挂")
        self.assertEqual(r["task"]["employee"], "ses-new")
        self.assertEqual(self.m.task(t["id"])["employee"], "ses-new")
        # 钱与封条都没动
        self.assertEqual(self.m.wallet("teamA")["balance"], 0)
        self.assertTrue(self.m.audit()["ok"])

    def test_set_scope_keeps_employee_when_no_session(self):
        t = self.m.start_work("teamA", "活", 10000, employee="alpha")
        r = self.m.set_scope(t["id"], project="只改名")
        self.assertEqual(r["task"]["employee"], "alpha")

    def test_settled_task_cannot_self_rename_employee(self):
        """已记账的活:改工号 = 账面上挪钱,AI 侧必须被拒。"""
        t = self.m.start_work("teamA", "已结的活", 10000, employee="alpha")
        self.m.settle_task(t["id"], 5000)
        with self.assertRaises(CoreError) as ctx:
            self.m.set_scope(t["id"], employee="beta")
        self.assertIn("已记过账", str(ctx.exception))
        self.assertEqual(self.m.task(t["id"])["employee"], "alpha")
        # 改挂到新 session 也不动已记账的工号
        r = self.m.set_scope(t["id"], session="ses-x")
        self.assertEqual(r["task"]["employee"], "alpha")

    def test_settled_task_employee_correction_needs_employer(self):
        t = self.m.start_work("teamA", "工号报错了", 10000, employee="alpha")
        self.m.settle_task(t["id"], 5000)
        r = self.m.set_scope(t["id"], employee="beta", employer=True)
        self.assertEqual(r["task"]["employee"], "beta")
        self.assertEqual(self.m.employee_view("teamA", "beta")["net"], 5000)
        self.assertEqual(self.m.employee_view("teamA", "alpha")["net"], 0)
        # 只改工号不动归组:项目还在原来那条上
        self.assertEqual(r["task"]["project_id"], t["project_id"])
        self.assertTrue(self.m.audit()["ok"])

    def test_my_retro_scoped_to_employee(self):
        a = self.m.start_work("teamA", "alpha 功能活", 10000, employee="alpha",
                              category="功能")
        b = self.m.start_work("teamA", "beta 修复活", 10000, employee="beta",
                              category="修复")
        self.m.finish_work(a["id"], "teamA", "交了", "cli.py", "good")
        self.m.settle_task(a["id"], 9000, reviewer="boss")
        self.m.finish_work(b["id"], "teamA", "崩了", "core.py", "bad")
        self.m.settle_task(b["id"], -2000, reviewer="boss", tags=["bug"])

        mine = self.m.my_retro("teamA", employee="alpha")
        self.assertEqual(mine["scope"], "employee")
        self.assertEqual([c["category"] for c in mine["categories"]], ["功能"])
        self.assertEqual(mine["overall"]["good_rate"], 1.0)

        theirs = self.m.my_retro("teamA", employee="beta")
        self.assertEqual([c["category"] for c in theirs["categories"]], ["修复"])
        self.assertEqual(theirs["overall"]["good_rate"], 0.0)
        self.assertEqual(theirs["tags"][0][0], "bug")

        team = self.m.my_retro("teamA", scope="team")
        self.assertEqual(team["scope"], "team")
        self.assertEqual(len(team["categories"]), 2)

        # 没工号可依据 → 默认走全队,而不是查那个空桶
        noemp = self.m.my_retro("teamA")
        self.assertEqual(noemp["scope"], "team")
        with self.assertRaises(CoreError):
            self.m.my_retro("teamA", scope="wrong")

    def test_legacy_db_backfills_employee_from_session(self):
        """旧库没有 employee 列:按所属项目的 session 回填,封条不破。"""
        a = self.m.start_work("old-bot", "会话里的活", 10000, session="ses-9")
        b = self.m.start_work("old-bot", "散活", 10000)
        self.m.settle_task(a["id"], 20000)
        self.m.settle_task(b["id"], -5000)

        db = Path(self.tmp.name) / "t.db"
        conn = sqlite3.connect(db)
        conn.execute("DROP INDEX IF EXISTS idx_tasks_employee")
        conn.execute("ALTER TABLE tasks DROP COLUMN employee")
        conn.commit()
        conn.close()

        m2 = AImoney(db)   # 重新打开触发迁移
        self.assertTrue(m2.audit()["ok"])
        self.assertEqual(m2.task(a["id"])["employee"], "ses-9")
        self.assertEqual(m2.task(b["id"])["employee"], "")   # 未归组 → 未编号桶
        groups = {(g["agent"], g["employee"]): g for g in m2.employee_groups()}
        self.assertEqual(groups[("old-bot", "ses-9")]["net"], 20000)
        self.assertEqual(groups[("old-bot", "")]["fines"], 5000)
        # 迁移后新活照常按工号归
        c = m2.start_work("old-bot", "新活", 10000, employee="gamma")
        self.assertEqual(c["employee"], "gamma")
        self.assertTrue(m2.audit()["ok"])


if __name__ == "__main__":
    unittest.main()
