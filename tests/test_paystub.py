import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aimoney.core import AImoney
from aimoney.paystub import render_settlement, render_status, tips, state_line


def make_w(**kw):
    """构造与 core._snapshot 同形的快照(个人钱包视角)。"""
    s = {
        "agent": "coder-1",
        "balance": 50000,
        "total_earned": 50000,
        "streak": 0,
        "level": {"index": 0, "title": "L3 赛博实习生 · SWE III · 月薪 $9k-12k", "next": 900000,
                  "missing": 850000, "maxed": False},
        "n_open": 0,
        "n_my_claimed": 0,
        "n_my_submitted": 0,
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
        s = make_w(balance=-1, n_open=3, n_my_claimed=1)
        ts = tips(s)
        self.assertIn("负债", ts[0])
        self.assertIn("还没核算", ts[1])
        self.assertEqual(len(ts), 2)  # 最多两条

    def test_tip_unread_settlements(self):
        s = make_w(n_unread_settlements=2)
        self.assertTrue(any("check_settlements" in t for t in tips(s)))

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

    def test_render_settlement_shows_project_account(self):
        task = {"id": 1, "title": "大功能", "category": "功能", "bounty": 90000}
        body = render_settlement(make_w(balance=100000), task, 120000,
                                 "干得好,加300奖金", "boss", net=100000, entries=2)
        self.assertIn("[📒 项目账户] 净额: $1,000.00 · 已记 2 笔", body)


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
