import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aimoney.core import AImoney, CoreError, fmt, parse_money, level_of
from aimoney.money import parse_signed


class MoneyTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_money("10"), 1000)
        self.assertEqual(parse_money("10.5"), 1050)
        self.assertEqual(parse_money("$10.50"), 1050)
        self.assertEqual(parse_money("$1,200"), 120000)
        self.assertEqual(parse_money("-3"), -300)
        with self.assertRaises(CoreError):
            parse_money("10.505")
        with self.assertRaises(CoreError):
            parse_money("abc")

    def test_parse_signed(self):
        self.assertEqual(parse_signed("+6"), 600)
        self.assertEqual(parse_signed("-2"), -200)
        self.assertEqual(parse_signed("+10.50"), 1050)
        with self.assertRaises(CoreError):
            parse_signed("6")  # 必须显式带符号,记账要严谨
        with self.assertRaises(CoreError):
            parse_signed("")

    def test_parse_money_rejects_non_finite_and_overflow(self):
        # inf/nan 及超出 Decimal 精度的指数必须报 CoreError,绝不能往外抛裸异常
        for bad in ("inf", "+inf", "-inf", "nan", "NaN", "1e400", "1e-1000000"):
            with self.assertRaises(CoreError, msg=bad):
                parse_money(bad)
        # 超出 SQLite int64(分)上限的巨额也拦下:1e17 美元 = 1e19 分 > 2^63-1
        with self.assertRaises(CoreError):
            parse_money("1e17")
        # 合法有限值照旧接受
        self.assertEqual(parse_money("1e9"), 100000000000)
        self.assertEqual(parse_money("$9,223,372,036,854.77"), 922337203685477)
        with self.assertRaises(CoreError):
            parse_signed("+inf")

    def test_fmt(self):
        self.assertEqual(fmt(1050), "$10.50")
        self.assertEqual(fmt(-2000), "$-20.00")
        self.assertEqual(fmt(0), "$0.00")
        self.assertEqual(fmt(130000000), "$1,300,000.00")  # 千分位


class LevelTest(unittest.TestCase):
    """Google 式职级:门槛 = 上一级一个月的月薪下限;价带 = 月薪下限 1%-10%。"""

    def test_levels(self):
        self.assertTrue(level_of(0)["title"].startswith("L3 赛博实习生"))
        self.assertTrue(level_of(899999)["title"].startswith("L3"))
        self.assertTrue(level_of(900000)["title"].startswith("L4 正式打工人"))
        self.assertTrue(level_of(1300000)["title"].startswith("L5 资深打工人"))
        self.assertTrue(level_of(8500000)["title"].startswith("L10 Google Fellow"))
        self.assertTrue(level_of(8500000)["maxed"])
        self.assertEqual(level_of(0)["missing"], 900000)

    def test_task_band_grows_with_level(self):
        self.assertEqual(level_of(0)["task_band"], (9000, 90000))       # $90-900
        self.assertEqual(level_of(900000)["task_band"], (13000, 130000))  # $130-1300
        self.assertEqual(level_of(8500000)["task_band"], (130000, 1300000))


class FlowTest(unittest.TestCase):
    """干活即任务 · 对话即核算:开工 → 记账(±),没有交活/验收/打回。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_start_work_creates_task(self):
        t = self.m.start_work("coder", "修复乱码 bug", 60000, 20000,
                              desc="复现→修复→回归", category="修复")
        self.assertEqual(t["status"], "claimed")
        self.assertEqual(t["assignee"], "coder")
        self.assertEqual(t["category"], "修复")
        # 钱没动
        self.assertEqual(self.m.wallet("coder")["balance"], 0)
        # 不写分类默认其他
        t2 = self.m.start_work("coder", "随便干点", 50000)
        self.assertEqual(t2["category"], "其他")
        # 校验
        with self.assertRaises(CoreError):
            self.m.start_work("coder", "", 60000)
        with self.assertRaises(CoreError):
            self.m.start_work("coder", "白干活", 0)
        with self.assertRaises(CoreError):
            self.m.start_work("coder", "倒贴", 60000, penalty_fen=-1)

    def test_band_gates_declared_bounty(self):
        """能干的等级:L3 价带 $90-900,超带拒单;晋升后价带变宽。"""
        # 申报 $1,000 超出 L3 价带
        with self.assertRaises(CoreError):
            self.m.start_work("coder", "想一口吃成胖子", 100000)
        # 带内(下限/上限)与低于带都允许
        t_low = self.m.start_work("coder", "小活", 9000)      # $90 下限
        t_hi = self.m.start_work("coder", "顶格大单", 90000)  # $900 上限
        self.assertEqual(t_low["bounty"], 9000)
        self.assertEqual(t_hi["bounty"], 90000)
        # 雇主直接发 $9,000 → 累计达标晋升 L4,价带变宽
        self.m.settle_task(t_hi["id"], 900000, reviewer="boss")
        self.assertTrue(self.m.wallet("coder")["level"]["title"].startswith("L4"))
        t_big = self.m.start_work("coder", "L4 的活", 100000)  # $1,000 现在带内
        self.assertEqual(t_big["bounty"], 100000)
        # 错误信息里带价带与晋升指引
        with self.assertRaises(CoreError) as ctx:
            self.m.start_work("coder", "还想超带", 2000000)
        self.assertIn("价带", str(ctx.exception))

    def test_settle_positive_pays(self):
        self.m.start_work("coder", "写登录模块", 10000, 30000)
        r = self.m.settle_task(1, 1000, note="很稳", reviewer="boss")
        self.assertEqual(r["amount"], 1000)
        w = self.m.wallet("coder")
        self.assertEqual(w["balance"], 1000)
        self.assertEqual(w["total_earned"], 1000)
        self.assertEqual(w["streak"], 1)
        t = self.m.task(1)
        self.assertEqual(t["status"], "claimed")   # 项目账户持续开着
        self.assertEqual(len(self.m.check_settlements("coder")), 1)

    def test_settle_amount_is_employers_call(self):
        """申报 $10,雇主只肯给 $8 —— 改价权天然内嵌在记账里。"""
        self.m.start_work("coder", "写登录模块", 10000, 30000)
        r = self.m.settle_task(1, 800, note="活不错,但比申报的简单")
        self.assertEqual(r["amount"], 800)
        self.assertIn("$8.00", r["body"])

    def test_settle_negative_fines_and_finishes(self):
        self.m.start_work("coder", "写文档", 40000, 20000, category="文档")
        self.m.start_work("coder", "好活", 60000)
        self.m.settle_task(2, 60000)          # 先干好一单建立连击
        self.assertEqual(self.m.wallet("coder")["streak"], 1)
        r = self.m.settle_task(1, -20000, note="示例都没跑")
        self.assertEqual(r["amount"], -20000)
        w = self.m.wallet("coder")
        self.assertEqual(w["balance"], 60000 - 20000)
        self.assertEqual(w["streak"], 0)     # 差评清零连击
        t = self.m.task(1)
        self.assertEqual(t["status"], "claimed")  # 账户持续开着,后续还能补记

    def test_settle_zero_rejected(self):
        self.m.start_work("coder", "活", 10000)
        with self.assertRaises(CoreError):
            self.m.settle_task(1, 0)

    def test_amount_fen_guard_rejects_float_bool_overflow(self):
        """记账金额必须是 int:float / bool / 字符串 / 超 int64 全部拦下,绝不静默截断或绑爆 SQLite。"""
        self.m.start_work("coder", "活", 10000)
        bad = (1.5, 500.0, True, False, "500", None, 2**63, -(2**63), 10**20)
        for v in bad:
            with self.assertRaises(CoreError, msg=f"settle {v!r}"):
                self.m.settle_task(1, v)
        # 合法值仍然走得通
        self.m.settle_task(1, 500)
        # 编辑流水同样受守卫保护
        for v in (1.5, True, 2**63):
            with self.assertRaises(CoreError, msg=f"edit {v!r}"):
                self.m.edit_entry(1, v)
        # 调账同样
        for v in (1.5, True, 2**63):
            with self.assertRaises(CoreError, msg=f"adjust {v!r}"):
                self.m.adjust("coder", v)

    def test_amount_fen_guard_rejects_bool_not_int_subclass(self):
        """bool 是 int 子类,但 True 不能当金额 —— bool 必须先于数值检查拒掉。"""
        self.m.start_work("coder", "活", 10000)
        with self.assertRaises(CoreError):
            self.m.settle_task(1, True)
        self.assertEqual(self.m.wallet("coder")["balance"], 0)  # 没被记进去


        """项目账户反复记账:报 $900 → +$1,200(干得好加奖金) → −$200(发现bug) → 净 $1,000。"""
        self.m.start_work("coder", "写个大功能", 90000)
        r1 = self.m.settle_task(1, 120000, note="干得好,加300奖金")
        self.assertEqual(r1["net"], 120000)
        r2 = self.m.settle_task(1, -20000, note="后面发现bug崩溃了,罚款")
        self.assertEqual(r2["net"], 100000)          # 1200 - 200 = 1000
        self.assertEqual(self.m.wallet("coder")["balance"], 100000)
        self.assertEqual(r2["entries"], 2)           # 账户上两条流水
        self.assertEqual(len(self.m.check_settlements("coder")), 2)  # 每条流水一张工资条
        # 收益榜按净额排
        b = self.m.task_board()
        self.assertEqual(b["earn"][0]["net"] if "net" in b["earn"][0] else b["earn"][0]["earned"], 100000)

    def test_settle_can_sink_into_debt(self):
        self.m.start_work("coder", "砸了的活", 10000, 50000)
        self.m.settle_task(1, -50000)
        self.assertEqual(self.m.wallet("coder")["balance"], -50000)  # 负债

    def test_no_post_no_claim(self):
        """雇主不挂任务、AI 不接单 —— 任务只能开工登记。"""
        self.assertFalse(hasattr(self.m, "post"))
        self.assertFalse(hasattr(self.m, "claim"))

    def test_adjust(self):
        self.m.adjust("coder", 500, memo="年终奖")
        self.m.adjust("coder", -100, memo="修正")
        self.assertEqual(self.m.wallet("coder")["balance"], 400)
        self.assertEqual(self.m.wallet("coder")["total_earned"], 500)  # 负调账不算收入
        with self.assertRaises(CoreError):
            self.m.adjust("coder", 0)

    def test_edit_entry_corrects_everything(self):
        """编辑流水:净额/余额/工资条同步修正,audit 依然平账。"""
        self.m.start_work("coder", "大功能", 90000)
        r = self.m.settle_task(1, 120000, note="干得好,加奖金")
        led_id = r["ledger_id"]
        r2 = self.m.edit_entry(led_id, 100000, note="其实没干完,改 1 千")
        self.assertEqual(r2["net"], 100000)
        self.assertEqual(self.m.wallet("coder")["balance"], 100000)
        # 工资条重新生成
        bodies = self.m.check_settlements("coder")
        self.assertEqual(len(bodies), 1)
        self.assertIn("$1,000.00", bodies[0])
        self.assertIn("其实没干完", bodies[0])
        self.assertTrue(self.m.audit()["ok"])

    def test_edit_entry_sign_flip_resets_streak(self):
        self.m.start_work("coder", "活", 90000)
        self.m.settle_task(1, 50000)
        self.assertEqual(self.m.wallet("coder")["streak"], 1)
        self.m.edit_entry(1, -30000)  # 改成罚款 → 连击清零
        self.assertEqual(self.m.wallet("coder")["streak"], 0)
        self.assertEqual(self.m.wallet("coder")["balance"], -30000)

    def test_delete_entry_reverts_balance(self):
        self.m.start_work("coder", "活", 90000)
        r = self.m.settle_task(1, 60000)
        r2 = self.m.delete_entry(r["ledger_id"])
        self.assertEqual(r2["net"], 0)
        self.assertEqual(r2["entries"], 0)
        w = self.m.wallet("coder")
        self.assertEqual(w["balance"], 0)
        self.assertEqual(w["total_earned"], 0)
        self.assertEqual(len(self.m.check_settlements("coder")), 0)  # 工资条撤回
        self.assertTrue(self.m.audit()["ok"])

    def test_delete_task_cleans_all(self):
        self.m.start_work("coder", "多笔流水项目", 90000)
        self.m.settle_task(1, 120000)
        self.m.settle_task(1, -20000)
        r = self.m.delete_task(1)
        self.assertEqual(r["removed_net"], 100000)
        self.assertEqual(self.m.wallet("coder")["balance"], 0)
        self.assertIsNone(self.m.task(1))
        self.assertEqual(self.m.projects(1)["total"], 0)
        self.assertTrue(self.m.audit()["ok"])

    def test_legacy_settlement_backfill(self):
        """老库的结算单没有 ledger_id,打开时按写入顺序回填。"""
        self.m.start_work("coder", "活", 10000)
        self.m.settle_task(1, 10000)
        import sqlite3
        db = Path(self.tmp.name) / "t.db"
        conn = sqlite3.connect(db)
        conn.execute("UPDATE settlements SET ledger_id=NULL")
        conn.commit()
        conn.close()
        m2 = AImoney(db)  # 重新打开触发回填
        row = m2.store.q1("SELECT ledger_id FROM settlements")
        self.assertIsNotNone(row["ledger_id"])
        self.assertEqual(row["ledger_id"], 1)

    def test_project_detail(self):
        self.m.start_work("coder", "查账项目", 90000, category="功能")
        self.m.settle_task(1, 50000, note="第一笔")
        d = self.m.project_detail(1)
        self.assertEqual(d["net"], 50000)
        self.assertEqual(len(d["entries"]), 1)
        self.assertEqual(d["entries"][0]["memo"], "第一笔")
        self.assertEqual(d["task"]["category"], "功能")

    def test_projects_pagination(self):
        for i in range(12):
            self.m.start_work("coder", f"项目{i}", 10000)
        p1 = self.m.projects(1)
        p2 = self.m.projects(2)
        self.assertEqual(p1["total"], 12)
        self.assertEqual(len(p1["tasks"]), 10)   # 一页 10 个
        self.assertEqual(len(p2["tasks"]), 2)
        self.assertEqual(p1["page"], 1)
        self.assertEqual([t["id"] for t in p1["tasks"]][0], 12)  # 按 id 倒序

    def test_task_board(self):
        self.m.start_work("coder", "修复乱码", 60000, category="修复")
        self.m.settle_task(1, 60000)
        self.m.start_work("coder", "登录模块", 90000, category="功能")  # 顶格 $900
        self.m.settle_task(2, 80000)  # 雇主不受价带限制
        self.m.start_work("coder", "补文档", 40000, category="文档")
        self.m.settle_task(3, -20000)
        b = self.m.task_board()
        self.assertEqual([t["id"] for t in b["earn"]], [2, 1])
        self.assertEqual([t["id"] for t in b["lose"]], [3])
        cats = {s["category"]: s["total"] for s in b["summary"]}
        self.assertEqual(cats["功能"], 80000)
        self.assertEqual(cats["文档"], -20000)
        # 按分类过滤
        b2 = self.m.task_board("修复")
        self.assertEqual([t["id"] for t in b2["earn"]], [1])
        self.assertEqual(len(b2["summary"]), 3)  # 小结始终全量


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")
        self.m.start_work("a1", "活", 10000, 30000)
        self.m.settle_task(1, 10000)

    def tearDown(self):
        self.tmp.cleanup()

    def test_audit_clean(self):
        self.assertTrue(self.m.audit()["ok"])

    def test_audit_detects_balance_tamper(self):
        import sqlite3
        db = Path(self.tmp.name) / "t.db"
        conn = sqlite3.connect(db)
        conn.execute("UPDATE wallets SET balance=balance+9999 WHERE agent='a1'")
        conn.commit()
        conn.close()
        rep = self.m.audit()
        self.assertFalse(rep["ok"])
        self.assertTrue(any("流水重算" in p for p in rep["problems"]))

    def test_audit_detects_earned_tamper(self):
        import sqlite3
        db = Path(self.tmp.name) / "t.db"
        conn = sqlite3.connect(db)
        conn.execute("UPDATE wallets SET total_earned=0 WHERE agent='a1'")
        conn.commit()
        conn.close()
        self.assertFalse(self.m.audit()["ok"])

    def test_audit_detects_missing_ledger_rows(self):
        """账本被删行也能查出来。"""
        import sqlite3
        db = Path(self.tmp.name) / "t.db"
        conn = sqlite3.connect(db)
        conn.execute("DELETE FROM ledger WHERE agent='a1'")
        conn.commit()
        conn.close()
        self.assertFalse(self.m.audit()["ok"])


if __name__ == "__main__":
    unittest.main()
