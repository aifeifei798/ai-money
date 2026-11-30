import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aimoney.core import AImoney
from aimoney.paystub import (render_retro, render_settlement, render_status,
                             state_line, tips)


def make_w(**kw):
    """构造与 core._snapshot 同形的快照(个人钱包视角)。"""
    s = {
        "agent": "coder-1",
        "balance": 50000,
        "total_earned": 50000,
        "streak": 0,
        "level": {"index": 0, "title": "L3 赛博实习生 · SWE III · 月薪 $9k-12k", "next": 900000,
                  "missing": 850000, "maxed": False},
        "n_my_claimed": 0,
        "n_delivered_unsettled": 0,
        "n_open_accounts": 0,
        "n_unread_settlements": 0,
    }
    s.update(kw)
    return s


class PaystubTest(unittest.TestCase):
    def test_state_line_fields(self):
        line = state_line(make_w())
        self.assertIn("coder-1", line)
        self.assertIn("L3 赛博实习生", line)
        self.assertIn("$500.00", line)
        self.assertIn("小有积蓄", line)
        self.assertNotIn("排名", line)  # 个人钱包,没有排行榜叙事

    def test_mood_debt(self):
        self.assertIn("负债中", state_line(make_w(balance=-2000)))
        self.assertIn("负债中", state_line(make_w(balance=-1)))

    def test_streak_fire(self):
        self.assertIn("🔥x3", state_line(make_w(streak=3)))
        self.assertIn("🔥🔥x5", state_line(make_w(streak=5)))
        self.assertNotIn("🔥", state_line(make_w(streak=1)))

    def test_tip_debt_first(self):
        s = make_w(balance=-1, n_open_accounts=3, n_delivered_unsettled=1)
        ts = tips(s)
        self.assertIn("负债", ts[0])
        self.assertIn("还没记账", ts[1])
        self.assertEqual(len(ts), 2)  # 最多两条

    def test_tip_unread_settlements(self):
        s = make_w(n_unread_settlements=2)
        self.assertTrue(any("check_settlements" in t for t in tips(s)))

    def test_tip_finish_work_when_working(self):
        # 未交活口径走 submitted_at,不走 status
        s = make_w(n_open_accounts=2, n_delivered_unsettled=1)
        ts = tips(s)
        self.assertTrue(any("finish_work" in t for t in ts))
        self.assertTrue(any("已交活 1 个" in t for t in ts))
        # 全交完就不催交活,只催雇主记账
        self.assertFalse(any("finish_work" in t for t in
                             tips(make_w(n_open_accounts=1, n_delivered_unsettled=1))))

    def test_tip_idle_start_work(self):
        # 满级且无事可做时,兜底提示引导开工(没有派活/接单的概念了)
        s2 = make_w(level={"index": 4, "title": "Lv5 金牌总监",
                           "next": None, "missing": 0, "maxed": True})
        self.assertTrue(any("start_work" in t for t in tips(s2)))

    def test_tip_streak_and_levelup(self):
        s = make_w(streak=3, level={"index": 0, "title": "L3 赛博实习生",
                                    "next": 900000, "missing": 80000, "maxed": False})
        self.assertTrue(any("连击 x3" in t for t in tips(s)))
        self.assertTrue(any("$800.00" in t for t in tips(s)))  # 快升级

    def test_tip_fallback(self):
        self.assertTrue(tips(make_w()))

    def test_render_settlement_positive(self):
        task = {"id": 1, "title": "登录模块", "category": "功能", "bounty": 1000}
        body = render_settlement(make_w(), task, 1000, "很好", "boss")
        self.assertIn("[功能]", body)
        self.assertIn("核算: +$10.00(工资 · 干好了)", body)
        self.assertIn("雇主评语: 很好", body)

    def test_render_settlement_negative(self):
        task = {"id": 1, "title": "补文档", "category": "文档", "bounty": 1000}
        body = render_settlement(make_w(balance=-300), task, -300,
                                 "示例都没跑", "boss")
        self.assertIn("核算: −$3.00(罚款 · 干砸了)", body)

    def test_render_settlement_shows_task_account(self):
        task = {"id": 1, "title": "大功能", "category": "功能", "bounty": 90000}
        body = render_settlement(make_w(balance=100000), task, 120000,
                                 "干得好,加300奖金", "boss", net=100000, entries=2)
        self.assertIn("[📒 任务账户] 净额: $1,000.00 · 已记 2 笔", body)
        self.assertNotIn("[📁 项目]", body)   # 没传项目就不输出

    def test_render_settlement_shows_project(self):
        task = {"id": 1, "title": "登录模块", "category": "功能", "bounty": 20000}
        body = render_settlement(make_w(), task, 20000, "ok", "boss",
                                 net=20000, entries=1, project_name="三级账户结构")
        self.assertIn("[📁 项目] 「三级账户结构」", body)
        # 项目行在工资条身份行之后、核算行之前
        lines = body.split("\n")
        self.assertEqual(lines[2], "[📁 项目] 「三级账户结构」")

    def test_render_settlement_shows_tags(self):
        task = {"id": 1, "title": "改导出", "category": "修复", "bounty": 5000}
        body = render_settlement(make_w(), task, -1000, "没跑测试", "boss",
                                 tags=["bug", "未测试"])
        self.assertIn("[🏷 标签] bug · 未测试", body)

    def test_render_settlement_quote_compare(self):
        """申报 vs 实发的校准信号 —— 让 AI 学会下次报多少合适。"""
        task = {"id": 1, "title": "登录模块", "category": "功能", "bounty": 10000}
        low = render_settlement(make_w(), task, 8000, "缩水", "boss")
        self.assertIn("申报 $100.00 · 实发 $80.00", low)
        self.assertIn("比申报少 20%", low)
        high = render_settlement(make_w(), task, 12500, "超预期", "boss")
        self.assertIn("比申报多给 25%", high)
        even = render_settlement(make_w(), task, 10000, "刚好", "boss")
        self.assertIn("与申报持平", even)

    def test_render_settlement_old_shape_stays_backwards_compatible(self):
        """不传新参数时不该多出任何新行(历史工资条原样发放)。"""
        task = {"id": 1, "title": "活", "category": "其他", "bounty": 0}
        body = render_settlement(make_w(), task, 500, "", "employer")
        self.assertNotIn("[🏷 标签]", body)
        self.assertNotIn("[⚖️ 报价]", body)

    def test_render_retro_covers_quotes_tags_and_pending(self):
        tmp = tempfile.TemporaryDirectory()
        m = AImoney(Path(tmp.name) / "t.db")
        a = m.start_work("coder", "写导出", 60000, category="功能")
        b = m.start_work("coder", "修乱码", 40000, category="修复")
        m.finish_work(a["id"], "coder", "导出完成", "cli.py", "good")
        m.settle_task(a["id"], 50000, "不错", "boss", tags=["文档"])
        m.finish_work(b["id"], "coder", "修了但没测", "core.py", "ok")  # 还没结账
        text = render_retro(m.my_retro("coder"))
        self.assertIn("复盘 coder", text)
        self.assertIn("[功能] 1 个活(已交 1)", text)
        self.assertIn("[修复] 1 个活(已交 1)", text)
        self.assertIn("文档×1", text)
        self.assertIn("#2「修乱码」", text)   # 已交活未结的账要出现在催单里
        self.assertNotIn("NaN", text)
        tmp.cleanup()

    def test_render_retro_empty(self):
        text = render_retro({"categories": [], "tags": [], "pending": [],
                             "overall": {}, "agent": "ghost"})
        self.assertIn("还没有属于你的任务记录", text)

    def test_render_retro_zero_wait_is_real(self):
        """交活后立刻记账(wait_h=0)不该显示成「没测到」。"""
        cat = {"category": "功能", "tasks": 1, "delivered": 1, "entries": 1,
               "quoted": 1000, "paid": 1000, "fines": 0, "net": 1000,
               "goods": 1, "bads": 0, "ratio": 1.0, "good_rate": 1.0,
               "wait_h": 0.0, "waited": 1}
        r = {"agent": "c", "categories": [cat], "tags": [], "pending": [],
             "overall": {"tasks": 1, "entries": 1, "quoted": 1000, "net": 1000,
                         "paid": 1000, "fines": 0, "ratio": 1.0, "good_rate": 1.0,
                         "wait_h": 0.0}}
        self.assertIn("等 0.0h", render_retro(r))
        r["overall"]["wait_h"] = None
        self.assertIn("等 —", render_retro(r))


class EndToEndPaystubTest(unittest.TestCase):
    def test_real_flow_settlement_body(self):
        tmp = tempfile.TemporaryDirectory()
        m = AImoney(Path(tmp.name) / "t.db")
        m.start_work("a1", "写登录模块", 10000, 30000, category="功能")
        r = m.settle_task(1, -300, note="跑不起来")
        self.assertIn("核算: −$3.00(罚款 · 干砸了)", r["body"])
        self.assertIn("[功能]", r["body"])
        r2_bodies = m.check_settlements("a1")
        self.assertEqual(len(r2_bodies), 1)
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
