"""解雇机制:手动解雇 + 自动解雇(累计罚款线 / 单笔净负线),以及分页口径。

设计上解雇不是资金操作:它只改 `employment.status` 与追加一条 `dismissals` 事件。
所以每个测试都同时断言「钱没动」——这是这套机制最重要的一条不变量。
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from aimoney.core import (AImoney, CoreError, PAGE_MAX, FIRE_SINGLE_LOSS_DEFAULT,
                          FIRE_TOTAL_FINES_DEFAULT, fire_thresholds)


class FakeClock:
    """每次调用推一秒,时间戳按秒递增。

    `store.now()` 是秒级精度,同一秒内造完的活与流水时刻全同 —— 分页与排序测试
    断言的是「谁最后动过」,不 fake 的话同秒 tie 会被 `employee` 字典序抢走。
    """

    def __init__(self, start=1_700_000_000):
        self.t = start

    def __call__(self) -> str:
        self.t += 1
        return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(self.t))


class FireTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "fire.db")
        # 默认阈值关掉:各测试自己决定开哪条线,免得默认值互相干扰
        self.env = patch.dict(os.environ,
                              {"AIMONEY_FIRE_TOTAL_FINES": "0",
                               "AIMONEY_FIRE_SINGLE_LOSS": "0"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _task(self, employee="w-01", title="干活", bounty=10000):
        return self.m.start_work("team-a", title, bounty, 0, employee=employee)["id"]

    # ---------- 手动解雇 ----------

    def test_fire_blocks_start_work_but_keeps_money(self):
        t1 = self._task("w-01")
        self.m.settle_task(t1, 8000, "干得好", "boss")
        before = self.m.wallet("team-a")
        self.m.fire_employee("team-a", "w-01", reason="两次交付没跑验证")

        # 钱与历史原样保留
        after = self.m.wallet("team-a")
        self.assertEqual(after["balance"], before["balance"])
        self.assertEqual(after["total_earned"], before["total_earned"])
        self.assertEqual(self.m.task_detail(t1)["net"], 8000)
        self.assertEqual(self.m.store.q1(
            "SELECT COUNT(*) AS c FROM settlements WHERE task_id=?", (t1,))["c"], 1)

        # 不能再开工,复职要雇主做
        with self.assertRaises(CoreError) as ctx:
            self.m.start_work("team-a", "复职前接活", 9000, employee="w-01")
        self.assertIn("已被 team-a 解雇", str(ctx.exception))
        # 别的工号不受牵连
        self.assertTrue(self.m.start_work("team-a", "别人的活", 9000, employee="w-02"))
        self.assertEqual(self.m.employment_status("team-a", "w-02")["status"], "active")

    def test_fire_requires_a_real_number_and_a_known_team(self):
        self._task("w-01")
        with self.assertRaises(CoreError):
            self.m.fire_employee("team-a", "")          # 「未编号」桶不能手动解雇
        with self.assertRaises(CoreError):
            self.m.fire_employee("team-a", "w-99")      # 名下没这个工号的活
        with self.assertRaises(CoreError):
            self.m.fire_employee("ghost-team", "w-01")  # 项目组不存在

    def test_fire_twice_is_rejected(self):
        self._task("w-01")
        self.m.fire_employee("team-a", "w-01")
        with self.assertRaises(CoreError) as ctx:
            self.m.fire_employee("team-a", "w-01")
        self.assertIn("已经是解雇状态", str(ctx.exception))
        self.assertEqual(len(self.m.dismissals("team-a", "w-01")), 1)

    def test_reinstate_undoes_the_log_and_lets_it_work_again(self):
        self._task("w-01")
        self.m.fire_employee("team-a", "w-01", reason="误报")
        self.m.reinstate_employee("team-a", "w-01", note="雇主复核后放人")

        st = self.m.employment_status("team-a", "w-01")
        self.assertEqual(st["status"], "active")
        self.assertIsNone(st["fired_at"])
        self.assertEqual(st["reason"], "")

        # 复职后能开工
        self.assertTrue(self.m.start_work("team-a", "复职后接活", 9000, employee="w-01"))
        # 本来就在岗的不必复职
        with self.assertRaises(CoreError):
            self.m.reinstate_employee("team-a", "w-01")

        log = self.m.dismissals("team-a", "w-01")
        self.assertEqual(len(log), 2)          # 解雇 + 复职各一条
        self.assertEqual(log[0]["mode"], "reinstate")   # 最新在前
        self.assertEqual(log[1]["mode"], "manual")
        self.assertEqual(log[1]["undone"], 1)
        self.assertTrue(log[1]["undone_ts"])

    def test_dismissals_scope_by_agent_and_employee(self):
        self._task("w-01")
        self.m.start_work("team-b", "别组的活", 9000, employee="w-02")
        self.m.fire_employee("team-a", "w-01")
        self.m.fire_employee("team-b", "w-02", reason="另一组")
        self.assertEqual(len(self.m.dismissals("team-a")), 1)
        self.assertEqual(len(self.m.dismissals("team-b")), 1)
        self.assertEqual(len(self.m.dismissals("team-a", "w-02")), 0)
        self.assertEqual(len(self.m.dismissals()), 2)
        self.assertEqual(self.m.dismissals(limit=1)[0]["employee"], "w-02")

    # ---------- 自动解雇 ----------

    def test_defaults(self):
        """没设环境变量就用内置默认($300 累计 / $150 单笔)。"""
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(fire_thresholds(),
                             (FIRE_TOTAL_FINES_DEFAULT, FIRE_SINGLE_LOSS_DEFAULT))

    def test_thresholds_from_env(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "250",
                                    "AIMONEY_FIRE_SINGLE_LOSS": "0.50"}):
            self.assertEqual(fire_thresholds(), (25000, 50))
        # 0 关掉这条;负数折成 0(同样是关掉)
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "0",
                                    "AIMONEY_FIRE_SINGLE_LOSS": "-7"}):
            self.assertEqual(fire_thresholds(), (0, 0))
        # 空串 = 用默认;垃圾值报可读错误
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "",
                                    "AIMONEY_FIRE_SINGLE_LOSS": "  "}):
            self.assertEqual(fire_thresholds(),
                             (FIRE_TOTAL_FINES_DEFAULT, FIRE_SINGLE_LOSS_DEFAULT))
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "abc"}):
            with self.assertRaises(CoreError) as ctx:
                fire_thresholds()
        self.assertIn("AIMONEY_FIRE_TOTAL_FINES", str(ctx.exception))

    def test_auto_fire_on_single_loss_and_paystub_line(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            t = self._task("w-01")
            r = self.m.settle_task(t, -15000, "整块没跑通", "boss")
            # 恰好等于线也算触达(>=)
            self.assertIn("[🚪 解雇]", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            ev = self.m.dismissals("team-a", "w-01")
            self.assertEqual(len(ev), 1)
            self.assertEqual(ev[0]["mode"], "auto")
            self.assertEqual(ev[0]["actor"], "system")
            self.assertEqual(ev[0]["loss"], 15000)
            # 账不动:余额就是这笔罚款
            self.assertEqual(self.m.wallet("team-a")["balance"], -15000)

    def test_auto_fire_not_triggered_below_the_line(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            t = self._task("w-01")
            r = self.m.settle_task(t, -14999, "小扣分", "boss")
            self.assertNotIn("解雇", r["body"])
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            self.assertEqual(self.m.dismissals("team-a"), [])

    def test_auto_fire_on_cumulative_fines(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "200"}):
            t = self._task("w-01")
            self.m.settle_task(t, -10000, "第一次没跑通", "boss")
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            r = self.m.settle_task(t, -10000, "第二次也没跑通", "boss")
            self.assertIn("[🚪 解雇]", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            ev = self.m.dismissals("team-a", "w-01")
            self.assertEqual(len(ev), 1)
            self.assertEqual(ev[0]["loss"], 20000)   # 当时累计罚款
            self.assertIn("累计罚款", ev[0]["reason"])

    def test_auto_fire_counts_fines_only_for_this_number(self):
        """累计口径按工号算,不按项目组:队友的罚款不该把别人拖走。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "200"}):
            t1, t2 = self._task("w-01"), self._task("w-02")
            self.m.settle_task(t1, -20000, "甲的大亏", "boss")   # 正好到线 → 解雇
            self.m.settle_task(t2, -500, "乙的小亏", "boss")
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            self.assertFalse(self.m.is_dismissed("team-a", "w-02"))

    def test_already_dismissed_is_not_re_logged(self):
        """已解雇的继续被记账时不再新增事件,也不会冒第二条「已解雇」提示。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "100"}):
            t = self._task("w-01")
            self.m.settle_task(t, -10000, "崩了", "boss")
            r = self.m.settle_task(t, -20000, "又崩了", "boss")
            self.assertNotIn("[🚪 解雇]", r["body"])
            self.assertEqual(len(self.m.dismissals("team-a", "w-01")), 1)

    def test_edit_entry_triggers_auto_fire(self):
        """纠错改成一笔大额罚款同样能触发 —— 判的是「这次核算亏了多少」。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            t = self._task("w-01")
            first = self.m.settle_task(t, 10000, "先发了工资", "boss")
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            r = self.m.edit_entry(first["ledger_id"], -16000, "记错了,应该是罚款", "boss")
            self.assertIn("[🚪 解雇]", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

    def test_delete_entry_does_not_release_or_re_fire(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            t = self._task("w-01")
            r = self.m.settle_task(t, -20000, "大亏", "boss")
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            self.m.delete_entry(r["ledger_id"])
            # 撤回这笔也不会自动把人放回来:复职归雇主手动
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

    def test_auto_fire_on_unnumbered_bucket_reinstates_by_empty_number(self):
        """没有工号(未编号桶)也能被自动解雇 —— 复职要显式传空工号。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            t = self.m.start_work("team-a", "没声明工号的活", 9000)["id"]
            r = self.m.settle_task(t, -20000, "崩了", "boss")
            self.assertIn("未编号", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", ""))
            self.m.reinstate_employee("team-a", "")
            self.assertFalse(self.m.is_dismissed("team-a", ""))
            # 手动解雇不允许动这个桶
            with self.assertRaises(CoreError):
                self.m.fire_employee("team-a", "")


class SplitViewTest(unittest.TestCase):
    """工号分页与项目分页:左栏吃的是聚合,这两个是标签页要的切片。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "paging.db")
        # 时间戳逐笔推一秒:同一秒内造完的活与流水时刻相同,排序断言就没有意义
        self.clock = FakeClock()
        self.now = patch("aimoney.core.now", self.clock)
        self.now.start()
        # 默认阈值关掉:分页测试不该被自动解雇干扰
        self.env = patch.dict(os.environ,
                              {"AIMONEY_FIRE_TOTAL_FINES": "0",
                               "AIMONEY_FIRE_SINGLE_LOSS": "0"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.now.stop()
        self.tmp.cleanup()

    def test_employee_accounts_order_paging_and_dismissed_count(self):
        # 15 个工号,每单各记一笔 → 最后活动时刻各不相同
        ids = []
        for i in range(15):
            tid = self.m.start_work("team-a", f"活 {i}", 9000, employee=f"w-{i:02d}")["id"]
            self.m.settle_task(tid, 1000, "", "boss")
            ids.append(tid)
        self.m.fire_employee("team-a", "w-14")          # 最新的这个被解雇

        p1 = self.m.employee_accounts("team-a", page=1, size=5)
        self.assertEqual(p1["total"], 15)
        self.assertEqual(p1["pages"], 3)
        self.assertEqual(p1["size"], 5)
        self.assertEqual(len(p1["employees"]), 5)
        # 按该工号最后一次活动降序
        self.assertEqual([e["employee"] for e in p1["employees"]],
                         ["w-14", "w-13", "w-12", "w-11", "w-10"])
        self.assertEqual(p1["dismissed"], 1)
        self.assertEqual(p1["employees"][0]["status"], "dismissed")
        self.assertTrue(p1["employees"][0]["fired_at"])
        self.assertEqual(p1["employees"][1]["status"], "active")
        # 每页的 streak 都算过(不是只有第一页)
        self.assertEqual(p1["employees"][1]["streak"], 1)

        p3 = self.m.employee_accounts("team-a", page=3, size=5)
        self.assertEqual([e["employee"] for e in p3["employees"]],
                         ["w-04", "w-03", "w-02", "w-01", "w-00"])
        # 越界页给空列表,不炸
        self.assertEqual(self.m.employee_accounts("team-a", page=99, size=5)["employees"], [])
        self.assertEqual(self.m.employee_accounts("team-a", page=0, size=5)["page"], 1)
        # size 被折到 PAGE_MAX,别拿它刷库
        self.assertEqual(self.m.employee_accounts("team-a", size=1000)["size"], PAGE_MAX)

    def test_employee_accounts_isolates_agents(self):
        self.m.start_work("team-a", "甲的活", 9000, employee="w-01")
        self.m.start_work("team-b", "乙的活", 9000, employee="w-01")
        a = self.m.employee_accounts("team-a")
        b = self.m.employee_accounts("team-b")
        self.assertEqual(a["total"], 1)
        self.assertEqual(b["total"], 1)
        self.assertEqual(a["employees"][0]["agent"], "team-a")
        # 不传 agent = 跨组,同一个工号出现两条(各自的分账口径)
        both = self.m.employee_accounts()
        self.assertEqual(both["total"], 2)
        self.assertEqual({(e["agent"], e["employee"]) for e in both["employees"]},
                         {("team-a", "w-01"), ("team-b", "w-01")})

    def test_project_accounts_newest_first_with_employee_count(self):
        a = self.m.start_work("team-a", "早开工", 9000, employee="w-01",
                              session="s-1", project="甲项目")["project_id"]
        b = self.m.start_work("team-a", "晚开工", 9000, employee="w-02",
                              session="s-2", project="乙项目")["project_id"]
        # 再往 s-2 塞一单:b 的 updated_at 被推,排到最前
        self.m.start_work("team-a", "丙", 9000, employee="w-03", session="s-2")
        self.m.start_work("team-b", "别组", 9000, employee="w-09", session="s-2")

        ps = self.m.project_accounts("team-a")
        self.assertEqual([p["id"] for p in ps["projects"]], [b, a])
        self.assertEqual([p["employees"] for p in ps["projects"]], [2, 1])
        self.assertEqual([p["task_count"] for p in ps["projects"]], [2, 1])
        self.assertEqual([p["name"] for p in ps["projects"]], ["乙项目", "甲项目"])
        # 同一个 session 名在别的组是另一行项目:它归 team-b,不会出现在 team-a 的页里
        other = self.m.project_accounts("team-b")
        self.assertEqual(other["total"], 1)
        self.assertNotEqual(other["projects"][0]["id"], b)
        self.assertEqual(other["projects"][0]["agent"], "team-b")
        # 没有 session 的活进「未归组」桶(一条真实项目行,session='')
        u = self.m.start_work("team-a", "没挂项目", 9000, employee="w-04")["project_id"]
        again = self.m.project_accounts("team-a")
        self.assertEqual([p["id"] for p in again["projects"]], [u, b, a])
        self.assertEqual(again["projects"][0]["session"], "")
        self.assertEqual(again["projects"][0]["name"], "")

    def test_employee_view_carries_employment_row(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "150",
                                    "AIMONEY_FIRE_SINGLE_LOSS": "0"}):
            t = self.m.start_work("team-a", "干活", 9000, employee="w-01")["id"]
            self.m.settle_task(t, -20000, "崩了", "boss")
        v = self.m.employee_view("team-a", "w-01")
        self.assertEqual(v["status"], "dismissed")
        self.assertTrue(v["fired_at"])
        self.assertEqual(v["fired_by"], "system")
        self.assertIn("AIMONEY_FIRE_TOTAL_FINES", v["reason"])
        self.assertEqual(v["net"], -20000)
        # 没在职记录的工号就是 active,且不带解雇字段
        plain = self.m.employee_view("team-a", "w-99")
        self.assertEqual(plain["status"], "active")
        self.assertIsNone(plain["fired_at"])


if __name__ == "__main__":
    unittest.main()
