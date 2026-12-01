"""解雇与复职:内部标记 + 自动回组(累计罚款线 / 单笔净负线 / 复职净赚线),以及分页口径。

设计上解雇不是资金操作,也不是拉黑:它只改 `employment.status` 与追加一条 `dismissals`
事件,账目、余额、工资条一律原样 —— 所以每个测试都同时断言「钱没动」。
放人一般是自动的:解雇后在这个项目组净赚够复职线就回组;复职把计罚起点推到此刻。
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
                          FIRE_TOTAL_FINES_DEFAULT, REHIRE_NET_DEFAULT,
                          fire_thresholds, rehire_threshold)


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


def _freeze(clock: FakeClock) -> list:
    """同时冻住 `core.now` 与 `store.now`:时刻有两个来源,只冻一个排序就不稳定。"""
    patches = [patch("aimoney.core.now", clock), patch("aimoney.store.now", clock)]
    for p in patches:
        p.start()
    return patches


def _unfreeze(patches: list) -> None:
    for p in reversed(patches):
        p.stop()


class FireTest(unittest.TestCase):
    """三条线默认全关:各测试自己决定开哪条,免得默认值互相干扰。

    时刻也一起冻住(每次调用推一秒):`employment.fired_at` 与流水的 `ts` 都是秒级精度,
    不 fake 的话「解雇后的第一笔钱」会跟触发解雇的那笔同秒 —— 复职窗口按 `ts > fired_at`
    判,同秒就被当成「解雇之前」了。所以 clock 与 store 两处都要冻(见 `_freeze`)。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "fire.db")
        self.now = _freeze(FakeClock())
        self.env = patch.dict(os.environ,
                              {"AIMONEY_FIRE_TOTAL_FINES": "0",
                               "AIMONEY_FIRE_SINGLE_LOSS": "0",
                               "AIMONEY_REHIRE_NET": "0"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        _unfreeze(self.now)
        self.tmp.cleanup()

    def _task(self, employee="w-01", title="干活", bounty=10000):
        return self.m.start_work("team-a", title, bounty, 0, employee=employee)["id"]

    # ---------- 手动解雇 ----------

    def test_fire_does_not_block_work_but_marks_the_number(self):
        """解雇只是打标记:钱、历史、工资条原样,而且这个工号照样能开工登记。"""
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

        # 雇主照样能给它派活 —— 只是开工回执里提醒「你已被解雇」
        t2 = self.m.start_work("team-a", "解雇后接的活", 9000, employee="w-01")
        self.assertEqual(t2["employee"], "w-01")
        self.assertEqual(t2["employment"], "dismissed")
        self.assertIn("已被解雇", t2["employment_note"])
        self.assertIn("复职线已关掉", t2["employment_note"])

        # 复职之前继续干活:账记在它头上,余额跟着涨
        self.m.settle_task(t2["id"], 5000, "这次不错", "boss")
        self.assertEqual(self.m.wallet("team-a")["balance"], before["balance"] + 5000)
        self.assertEqual(self.m.employee_view("team-a", "w-01")["status"], "dismissed")
        self.assertEqual(self.m.employee_view("team-a", "w-01")["net_since_fire"], 5000)

        # 别的工号不受牵连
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

    def test_reinstate_undoes_the_log_and_restarts_the_fine_window(self):
        self._task("w-01")
        self.m.fire_employee("team-a", "w-01", reason="误报")
        self.m.reinstate_employee("team-a", "w-01", note="雇主复核后放人")

        st = self.m.employment_status("team-a", "w-01")
        self.assertEqual(st["status"], "active")
        self.assertIsNone(st["fired_at"])
        self.assertEqual(st["reason"], "")
        self.assertTrue(st["rehired_at"])   # 复职时刻 = 本轮计罚起点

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

    # ---------- 阈值本身 ----------

    def test_defaults(self):
        """没设环境变量就用内置默认($300 累计 / $150 单笔 / $100 复职)。"""
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(fire_thresholds(),
                             (FIRE_TOTAL_FINES_DEFAULT, FIRE_SINGLE_LOSS_DEFAULT))
            self.assertEqual(rehire_threshold(), REHIRE_NET_DEFAULT)

    def test_thresholds_from_env(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "250",
                                    "AIMONEY_FIRE_SINGLE_LOSS": "0.50",
                                    "AIMONEY_REHIRE_NET": "60"}):
            self.assertEqual(fire_thresholds(), (25000, 50))
            self.assertEqual(rehire_threshold(), 6000)
        # 0 关掉这条;负数折成 0(同样是关掉)
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "0",
                                    "AIMONEY_FIRE_SINGLE_LOSS": "-7",
                                    "AIMONEY_REHIRE_NET": "-1"}):
            self.assertEqual(fire_thresholds(), (0, 0))
            self.assertEqual(rehire_threshold(), 0)
        # 空串 = 用默认;垃圾值报可读错误(且带上出错的那个变量名)
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "",
                                    "AIMONEY_FIRE_SINGLE_LOSS": "  ",
                                    "AIMONEY_REHIRE_NET": ""}):
            self.assertEqual(fire_thresholds(),
                             (FIRE_TOTAL_FINES_DEFAULT, FIRE_SINGLE_LOSS_DEFAULT))
            self.assertEqual(rehire_threshold(), REHIRE_NET_DEFAULT)
        with patch.dict(os.environ, {"AIMONEY_REHIRE_NET": "abc"}):
            with self.assertRaises(CoreError) as ctx:
                rehire_threshold()
        self.assertIn("AIMONEY_REHIRE_NET", str(ctx.exception))

    # ---------- 自动解雇 ----------

    def test_auto_fire_on_single_loss_and_paystub_line(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            t = self._task("w-01")
            r = self.m.settle_task(t, -15000, "整块没跑通", "boss")
            # 恰好等于线也算触达(>=)
            self.assertIn("[🚪 解雇]", r["body"])
            self.assertIn("雇主照样能给它派活", r["body"])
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
        """已解雇的继续被记账时不再新增解雇事件,也不会冒第二条「已解雇」提示。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "100"}):
            t = self._task("w-01")
            self.m.settle_task(t, -10000, "崩了", "boss")
            r = self.m.settle_task(t, -20000, "又崩了", "boss")
            self.assertNotIn("[🚪 解雇]", r["body"])
            self.assertEqual(len(self.m.dismissals("team-a", "w-01")), 1)

    def test_settle_and_edit_results_carry_the_hr_note(self):
        """核算与纠错的结果都带 `employment_note`:触发人事判定的那一行,没触发就是 None。
        记账台靠它弹提示,不用去翻工资条。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150"}):
            t = self._task("w-01")
            quiet = self.m.settle_task(t, 10000, "先发了工资", "boss")
            self.assertIsNone(quiet["employment_note"])
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            # 把一笔工资改成大额罚款 → 同样触线,note 里带上那行
            fired = self.m.edit_entry(quiet["ledger_id"], -16000, "记错了,是罚款", "boss")
            self.assertTrue(fired["employment_note"].startswith("[🚪 解雇]"))
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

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
            # 撤回这笔也不会自动把人放回来:复职只认「净赚够线」,不做反向回收
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

    # ---------- 自动复职 ----------

    def test_rehire_line_off_means_manual_release_only(self):
        """复职线关掉(REHIRE_NET=0):赚再多也不自动回组,只有雇主放人。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150",
                                    "AIMONEY_REHIRE_NET": "0"}):
            t = self._task("w-01")
            self.m.settle_task(t, -20000, "大亏", "boss")
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            t2 = self._task("w-01", title="戴罪立功")
            r = self.m.settle_task(t2, 200000, "干得漂亮", "boss")
            self.assertNotIn("[🔓 自动复职]", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            # 但账照记 —— 它不是死号
            self.assertEqual(self.m.wallet("team-a")["balance"], 180000)
            self.m.reinstate_employee("team-a", "w-01")
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))

    def test_auto_rehire_once_net_crosses_the_line(self):
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150",
                                    "AIMONEY_REHIRE_NET": "100"}):
            t = self._task("w-01")
            self.m.settle_task(t, -16000, "大亏", "boss")
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

            # 解雇后干活照样记在它头上,只是还没够线
            t2 = self._task("w-01", title="补回来的活")
            r = self.m.settle_task(t2, 9999, "还差一点", "boss")
            self.assertNotIn("[🔓 自动复职]", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

            r = self.m.settle_task(t2, 1, "凑满", "boss")
            self.assertIn("[🔓 自动复职]", r["body"])
            self.assertIn("触达复职线", r["body"])
            self.assertTrue(r["employment_note"].startswith("[🔓 自动复职]"))
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))

            ev = self.m.dismissals("team-a", "w-01")
            self.assertEqual(len(ev), 2)             # 解雇 + 自动复职
            self.assertEqual(ev[0]["mode"], "rehired")
            self.assertEqual(ev[0]["actor"], "system")
            self.assertEqual(ev[1]["mode"], "auto")
            self.assertEqual(ev[1]["undone"], 1)     # 自动复职也算撤销了那次解雇
            self.assertTrue(ev[1]["undone_ts"])
            v = self.m.employee_view("team-a", "w-01")
            self.assertEqual(v["fire_count"], 1)
            self.assertTrue(v["rehired_at"])
            self.assertIsNone(v["net_since_fire"])   # 在岗就不算复职进度

    def test_auto_rehire_counts_net_after_the_firing(self):
        """复职看的是解雇后的「净赚」:实收减罚款,罚款会把进度吃回去。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150",
                                    "AIMONEY_REHIRE_NET": "100"}):
            t = self._task("w-01")
            self.m.settle_task(t, -16000, "崩了", "boss")
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

            t2 = self._task("w-01", title="戴罪立功")
            self.m.settle_task(t2, 8000, "先赚一笔", "boss")
            self.assertEqual(self.m.employee_view("team-a", "w-01")["net_since_fire"], 8000)
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

            self.m.settle_task(t2, -2000, "这单又扣了", "boss")
            self.assertEqual(self.m.employee_view("team-a", "w-01")["net_since_fire"], 6000)
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))

            r = self.m.settle_task(t2, 5000, "再赚一笔", "boss")   # 净 +11000 → 够线
            self.assertIn("[🔓 自动复职]", r["body"])
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            # 复职那行要把「实收 − 罚款」拆开写清楚,不然打工人以为赚 13000 才回来
            rehire_ev = self.m.dismissals("team-a", "w-01")[0]
            self.assertEqual(rehire_ev["mode"], "rehired")
            self.assertIn("实收", rehire_ev["reason"])
            self.assertIn("罚款", rehire_ev["reason"])

    def test_auto_rehire_is_per_number(self):
        """别人的钱不放人:复职看的是这个工号自己名下的净额。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150",
                                    "AIMONEY_REHIRE_NET": "100"}):
            t = self._task("w-01")
            self.m.settle_task(t, -16000, "甲的大亏", "boss")
            t2 = self._task("w-02", title="别人的活")
            self.m.settle_task(t2, 30000, "别人赚翻了", "boss")
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            self.assertFalse(self.m.is_dismissed("team-a", "w-02"))

    def test_rehire_restarts_the_fine_window(self):
        """复职后罚款重新累计:老欠账不能把刚放回来的人在第一笔小罚款上再开掉一次。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "100",
                                    "AIMONEY_REHIRE_NET": "100"}):
            t = self._task("w-01")
            self.m.settle_task(t, -10000, "崩到解雇线", "boss")
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            t2 = self._task("w-01", title="复职前的活")
            self.m.settle_task(t2, 10000, "够线了", "boss")
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))

            # 复职后累计罚款从 0 重新起算 → 小罚款不再触线
            t3 = self._task("w-01", title="复职后的活")
            r = self.m.settle_task(t3, -5000, "小扣分", "boss")
            self.assertNotIn("[🚪 解雇]", r["body"])
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            r = self.m.settle_task(t3, -6000, "又扣分", "boss")
            self.assertIn("[🚪 解雇]", r["body"])
            self.assertIn("复职后累计罚款", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            self.assertEqual(self.m.employee_view("team-a", "w-01")["fire_count"], 2)

    def test_manual_fire_then_reinstate_clears_history(self):
        """手动解雇一个背着历史欠账的工号:复职后第一笔小罚款不该立刻再开掉它。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_TOTAL_FINES": "100"}):
            t = self._task("w-01")
            self.m.settle_task(t, -6000, "小亏,没到线", "boss")
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            self.m.fire_employee("team-a", "w-01", reason="雇主自己决定开掉")
            self.m.reinstate_employee("team-a", "w-01")

            # 历史 -6000 不算进新一轮:起点是复职那一刻
            t2 = self._task("w-01", title="回来后的活")
            r = self.m.settle_task(t2, -5000, "小扣分", "boss")
            self.assertNotIn("[🚪 解雇]", r["body"])
            self.assertFalse(self.m.is_dismissed("team-a", "w-01"))
            r = self.m.settle_task(t2, -6000, "又扣分", "boss")   # 累计 11000 → 再开掉
            self.assertIn("[🚪 解雇]", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", "w-01"))
            self.assertEqual(self.m.employee_view("team-a", "w-01")["fire_count"], 2)

    def test_unnumbered_bucket_auto_rehires_by_empty_number(self):
        """没有工号(未编号桶)也能被自动解雇 —— 复职要显式传空工号。"""
        with patch.dict(os.environ, {"AIMONEY_FIRE_SINGLE_LOSS": "150",
                                    "AIMONEY_REHIRE_NET": "100"}):
            t = self.m.start_work("team-a", "没声明工号的活", 9000)["id"]
            r = self.m.settle_task(t, -20000, "崩了", "boss")
            self.assertIn("未编号", r["body"])
            self.assertTrue(self.m.is_dismissed("team-a", ""))
            t2 = self.m.start_work("team-a", "散活再来一单", 9000)["id"]
            r = self.m.settle_task(t2, 10000, "这单不错", "boss")
            self.assertIn("[🔓 自动复职]", r["body"])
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
        self.now = _freeze(FakeClock())
        # 默认阈值关掉:分页测试不该被解雇/复职干扰
        self.env = patch.dict(os.environ,
                              {"AIMONEY_FIRE_TOTAL_FINES": "0",
                               "AIMONEY_FIRE_SINGLE_LOSS": "0",
                               "AIMONEY_REHIRE_NET": "0"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        _unfreeze(self.now)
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
        self.assertEqual(p1["employees"][0]["net_since_fire"], 0)   # 解雇后还没干活
        self.assertEqual(p1["employees"][1]["status"], "active")
        self.assertIsNone(p1["employees"][1]["net_since_fire"])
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
                                    "AIMONEY_REHIRE_NET": "100"}):
            t = self.m.start_work("team-a", "干活", 9000, employee="w-01")["id"]
            self.m.settle_task(t, -20000, "崩了", "boss")
            # 复职进度只在「被解雇」的档案里算,线本身跟着服务端环境变量走
            v = self.m.employee_view("team-a", "w-01")
            self.assertEqual(v["status"], "dismissed")
            self.assertTrue(v["fired_at"])
            self.assertEqual(v["fired_by"], "system")
            self.assertIn("AIMONEY_FIRE_TOTAL_FINES", v["reason"])
            self.assertEqual(v["net"], -20000)
            self.assertEqual(v["fire_count"], 1)
            self.assertEqual(v["rehire_net_fen"], 10000)
            self.assertEqual(v["net_since_fire"], 0)

            # 没在职记录的工号就是 active,且不带解雇字段
            plain = self.m.employee_view("team-a", "w-99")
            self.assertEqual(plain["status"], "active")
            self.assertIsNone(plain["fired_at"])
            self.assertIsNone(plain["net_since_fire"])
            self.assertEqual(plain["fire_count"], 0)


if __name__ == "__main__":
    unittest.main()
