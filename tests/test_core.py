import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aimoney.core import (AImoney, CoreError, MAX_TAGS, fmt, level_of,
                          parse_money)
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

    def test_delete_wallet_only_empty(self):
        """僵尸钱包(default-agent 误报工)能删;带过钱/挂过项目的不能。"""
        ghost = self.m.start_work("ghost", "随手一报", 10000)
        self.m.delete_task(ghost["id"])            # 账户删掉后钱包留下,余额 0
        self.assertIsNotNone(self.m.store.q1(
            "SELECT agent FROM wallets WHERE agent='ghost'"))
        r = self.m.wallet_del("ghost")
        self.assertEqual(r["removed_balance"], 0)
        # wallet() 对不存在的 agent 合成零钱包,所以存在性要查表
        self.assertIsNone(self.m.store.q1(
            "SELECT agent FROM wallets WHERE agent='ghost'"))
        self.assertEqual(self.m.wallet("ghost")["balance"], 0)
        self.assertTrue(self.m.audit()["ok"])

        rich = self.m.start_work("rich", "活", 90000)
        self.m.settle_task(rich["id"], 50000)
        with self.assertRaises(CoreError):
            self.m.wallet_del("rich")
        # 净额归零但有过流水:仍拒绝(删了会留下查不出的孤儿流水)
        self.m.settle_task(rich["id"], -50000)
        self.assertEqual(self.m.wallet("rich")["balance"], 0)
        with self.assertRaises(CoreError):
            self.m.wallet_del("rich")
        # 名下还有项目:先 project-del
        self.m.settle_task(rich["id"], 50000)
        self.m.start_work("busy", "另一个活", 10000)
        with self.assertRaises(CoreError):
            self.m.wallet_del("busy")
        self.assertIsNotNone(self.m.store.q1(
            "SELECT agent FROM wallets WHERE agent='busy'"))
        with self.assertRaises(CoreError):
            self.m.wallet_del("nonexistent")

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


class FinishWorkTest(unittest.TestCase):
    """交活留痕:纯审计痕迹 —— 不动钱、不动 status,不能替别人交活。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_finish_records_columns_only(self):
        t = self.m.start_work("coder", "导出按钮", 60000, category="功能")
        r = self.m.finish_work(t["id"], "coder", "改了 cli.py;跑过 unittest",
                               "aimoney/cli.py:cmd_export", "好")
        self.assertEqual(r["self_grade"], "good")
        self.assertEqual(r["entries"], 0)
        self.assertFalse(r["settled"])
        got = self.m.task(t["id"])
        self.assertEqual(got["submission"], "改了 cli.py;跑过 unittest")
        self.assertEqual(got["deliverable"], "aimoney/cli.py:cmd_export")
        self.assertEqual(got["self_grade"], "good")
        self.assertIsNotNone(got["submitted_at"])
        # 状态与钱都不动
        self.assertEqual(got["status"], "claimed")
        self.assertEqual(self.m.wallet("coder")["balance"], 0)

    def test_finish_requires_summary_and_rejects_other_agent(self):
        t = self.m.start_work("coder", "导出按钮", 60000)
        with self.assertRaises(CoreError):
            self.m.finish_work(t["id"], "coder", "  ")
        with self.assertRaises(CoreError) as ctx:
            self.m.finish_work(t["id"], "someone-else", "替别人交活")
        self.assertIn("不是你的账户", str(ctx.exception))
        with self.assertRaises(CoreError):
            self.m.finish_work(999, "coder", "空气任务")

    def test_self_grade_aliases_and_rejects_junk(self):
        t = self.m.start_work("coder", "导出按钮", 60000)
        for raw, want in (("GOOD", "good"), ("一般", "ok"), ("砸了", "bad")):
            self.assertEqual(self.m.finish_work(t["id"], "coder", "自述", None, raw)["self_grade"], want)
        self.assertEqual(self.m.finish_work(t["id"], "coder", "自述")["self_grade"], None)
        with self.assertRaises(CoreError):
            self.m.finish_work(t["id"], "coder", "自述", None, "满分")


class TagsTest(unittest.TestCase):
    """结构化扣分/表扬标签:进 ledger.tags(不进封条),AI 侧只读回看。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_settle_stores_and_echoes_tags(self):
        self.m.start_work("coder", "导出按钮", 60000)
        r = self.m.settle_task(1, 20000, "干得好", "boss", tags=["文档", "风格"])
        self.assertEqual(r["tags"], ["文档", "风格"])
        row = self.m.store.q1("SELECT tags FROM ledger WHERE id=?", (r["ledger_id"],))
        self.assertEqual(row["tags"], "文档,风格")

    def test_tags_normalised_dedup_capped(self):
        self.m.start_work("coder", "导出按钮", 60000)
        # 逗号串写法 + 中文逗号 + 去重 + ASCII 小写归一
        r = self.m.settle_task(1, 10000, "x", "boss", tags="Bug, bug,超范围")
        self.assertEqual(r["tags"], ["Bug", "超范围"])
        # 超过上限只截断(不报错:雇主手滑不至于把记账整个挡掉)
        r2 = self.m.settle_task(1, 10000, "y", "boss",
                                tags=["bug", "超范围", "未测试", "风格", "文档", "太慢", "越权", "重复"])
        self.assertEqual(len(r2["tags"]), MAX_TAGS)
        # 过长的标签直接拒 —— 标签是元数据,不是备忘录
        self.m.start_work("coder2", "另一个活", 60000)
        with self.assertRaises(CoreError):
            self.m.settle_task(2, 100, "标签写太长了", "boss",
                               tags=["这条标签超过了十二个字符了"])

    def test_edit_entry_keeps_tags_when_omitted(self):
        self.m.start_work("coder", "导出按钮", 60000)
        r = self.m.settle_task(1, 20000, "干得好", "boss", tags=["文档"])
        kept = self.m.edit_entry(r["ledger_id"], 25000, "改金额")
        self.assertEqual(kept["tags"], ["文档"])
        cleared = self.m.edit_entry(r["ledger_id"], 25000, "清空标签", tags=[])
        self.assertEqual(cleared["tags"], [])
        swapped = self.m.edit_entry(r["ledger_id"], 25000, "换标签", tags=["bug"])
        self.assertEqual(swapped["tags"], ["bug"])

    def test_adjust_entry_has_no_tags(self):
        """手工调账不挂任务,不参与标签统计。"""
        self.m.adjust("coder", 1000, "补发奖金")
        row = self.m.store.q1("SELECT tags FROM ledger WHERE kind='adjust'")
        self.assertEqual(row["tags"], "")


class RetroTest(unittest.TestCase):
    """my_retro:报价 vs 实收、好评率、标签频次、交活→记账的等待时长。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_retro(self):
        r = self.m.my_retro("nobody")
        self.assertEqual(r["categories"], [])
        self.assertEqual(r["tags"], [])
        self.assertIsNone(r["overall"]["ratio"])

    def test_aggregates_categories_and_tags(self):
        a = self.m.start_work("coder", "写导出", 60000, category="功能")
        b = self.m.start_work("coder", "修乱码", 40000, category="修复")
        self.m.finish_work(a["id"], "coder", "导出完成", "cli.py", "good")
        self.m.settle_task(a["id"], 50000, "不错", "boss", tags=["文档"])
        self.m.finish_work(b["id"], "coder", "修了但没测", "core.py", "ok")
        self.m.settle_task(b["id"], -20000, "又崩了", "boss", tags=["bug", "未测试"])
        self.m.settle_task(b["id"], -10000, "还是崩", "boss", tags=["bug"])

        r = self.m.my_retro("coder")
        by = {c["category"]: c for c in r["categories"]}
        self.assertEqual(by["功能"]["net"], 50000)
        self.assertEqual(by["功能"]["ratio"], 50000 / 60000)
        self.assertEqual(by["功能"]["good_rate"], 1.0)
        self.assertEqual(by["修复"]["net"], -30000)
        self.assertEqual(by["修复"]["good_rate"], 0.0)
        self.assertEqual(r["tags"][0][0], "bug")   # 频次最高的排前面
        self.assertEqual(r["tags"][0][1], 2)

    def test_wait_h_ignores_entries_before_delivery(self):
        """没交活的账户不该污染平均等待:wait_h 只在「交活后才记账」的流水上求均值。"""
        t = self.m.start_work("coder", "活", 60000, category="其他")
        self.m.settle_task(t["id"], 10000, "先记一笔(没交活)", "boss")
        r = self.m.my_retro("coder")
        self.assertIsNone(r["overall"]["wait_h"])
        self.assertEqual(r["categories"][0]["waited"], 0)

    def test_pending_lists_delivered_unsettled(self):
        t = self.m.start_work("coder", "交完没人结账", 60000)
        self.m.finish_work(t["id"], "coder", "交活了", None, "good")
        r = self.m.my_retro("coder")
        self.assertEqual([p["id"] for p in r["pending"]], [t["id"]])
        self.m.settle_task(t["id"], 10000, "结掉了", "boss")
        self.assertEqual(self.m.my_retro("coder")["pending"], [])


class HouseRulesTest(unittest.TestCase):
    """验收标准:存在 meta 表里,空串/清空都不该留下脏数据。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_read_clear(self):
        self.assertEqual(self.m.house_rules(), "")
        self.assertEqual(self.m.set_house_rules("必须跑 unittest\n不许动 www/"),
                         "必须跑 unittest\n不许动 www/")
        self.assertEqual(self.m.house_rules(), "必须跑 unittest\n不许动 www/")
        self.assertEqual(self.m.set_house_rules("  \n  "), "")
        self.assertEqual(self.m.house_rules(), "")
        self.assertIsNone(self.m.store.q1("SELECT value FROM meta WHERE key='house_rules'"))

    def test_overwrite_and_truncate(self):
        self.m.set_house_rules("旧标准")
        self.m.set_house_rules("新标准")
        self.assertEqual(self.m.house_rules(), "新标准")
        long = "x" * 5000
        self.assertEqual(len(self.m.set_house_rules(long)), 4000)


class ProjectTest(unittest.TestCase):
    """三级结构:钱包 → 项目(agent+session 分组)→ 任务(唯一持钱的账户)。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = AImoney(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_same_session_one_project(self):
        a = self.m.start_work("coder", "改 store", 10000, session="ses-1",
                             project="三级账户结构")
        b = self.m.start_work("coder", "改 webui", 10000, session="ses-1")
        self.assertEqual(a["project_id"], b["project_id"])
        p = self.m.get_project_detail(a["project_id"])
        self.assertEqual(p["project"]["agent"], "coder")
        self.assertEqual(p["project"]["session"], "ses-1")
        self.assertEqual(p["project"]["name"], "三级账户结构")
        self.assertEqual(sorted(t["id"] for t in p["tasks"]),
                         sorted([a["id"], b["id"]]))

        # 显式名可覆盖旧名;空名不动旧名
        c = self.m.start_work("coder", "改 mcp", 10000, session="ses-1",
                             project="改准一点的名字")
        self.assertEqual(c["project_id"], a["project_id"])
        self.assertEqual(self.m.get_project_detail(a["project_id"])["project"]["name"],
                         "改准一点的名字")
        d = self.m.start_work("coder", "再一件", 10000, session="ses-1")
        self.assertEqual(self.m.get_project_detail(a["project_id"])["project"]["name"],
                         "改准一点的名字")
        # 新账户只是被归进同一个项目,钱没动过
        self.assertEqual(self.m.task_detail(d["id"])["entries"], [])
        self.assertEqual(self.m.wallet("coder")["balance"], 0)

    def test_session_and_agent_isolate_projects(self):
        a = self.m.start_work("coder", "活A", 10000, session="ses-1")
        b = self.m.start_work("coder", "活B", 10000, session="ses-2")
        c = self.m.start_work("tester", "活C", 10000, session="ses-1")
        self.assertNotEqual(a["project_id"], b["project_id"])
        self.assertNotEqual(a["project_id"], c["project_id"])  # 同 session 不同 agent 也不串

    def test_unfiled_bucket_per_agent(self):
        a = self.m.start_work("coder", "没传 session", 10000)
        b = self.m.start_work("coder", "也没传", 10000)
        c = self.m.start_work("tester", "另一个 agent", 10000)
        self.assertEqual(a["project_id"], b["project_id"])
        self.assertNotEqual(a["project_id"], c["project_id"])
        p = self.m.get_project_detail(a["project_id"])
        self.assertEqual(p["project"]["session"], "")  # 未归组哨兵
        self.assertEqual(p["project"]["name"], "")
        self.assertEqual(len(p["tasks"]), 2)

    def test_project_groups_aggregates(self):
        self.m.start_work("coder", "甲", 10000, session="s1", project="重构")
        self.m.start_work("coder", "乙", 10000, session="s1")
        self.m.start_work("coder", "丙", 10000, session="s2")
        self.m.settle_task(1, 60000)
        self.m.settle_task(2, -20000)
        self.m.settle_task(3, 30000)

        allp = self.m.project_groups()
        by_id = {p["id"]: p for p in allp}
        self.assertEqual(len(allp), 2)
        self.assertEqual(by_id[1]["task_count"], 2)
        self.assertEqual(by_id[1]["net"], 40000)
        self.assertEqual(by_id[1]["entries"], 2)
        self.assertEqual(by_id[2]["task_count"], 1)

        # 按 agent 过滤,另一 agent 的桶不该出现
        self.m.start_work("tester", "丁", 10000)
        only = self.m.project_groups("coder")
        self.assertEqual({p["id"] for p in only}, {1, 2})

    def test_task_accounts_carry_project_fields(self):
        t = self.m.start_work("coder", "带项目的活", 10000, session="s1",
                             project="会话一")
        self.m.settle_task(t["id"], 25000)
        acc = self.m.task_accounts(page=None)["tasks"]
        row = next(x for x in acc if x["id"] == t["id"])
        self.assertEqual(row["project_name"], "会话一")
        self.assertEqual(row["project_session"], "s1")
        self.assertEqual(row["net"], 25000)
        self.assertEqual(row["entries"], 1)

    def test_get_project_detail_missing(self):
        with self.assertRaises(CoreError):
            self.m.get_project_detail(999)

    def test_delete_task_prunes_empty_project(self):
        a = self.m.start_work("coder", "唯一一件", 10000, session="s1", project="单件项目")
        self.m.settle_task(a["id"], 40000)
        self.assertEqual(self.m.wallet("coder")["balance"], 40000)

        r = self.m.delete_task(a["id"])
        self.assertEqual(r["removed_net"], 40000)
        self.assertEqual(r["project_pruned"], 1)
        self.assertEqual(self.m.wallet("coder")["balance"], 0)
        self.assertIsNone(self.m.store.q1("SELECT id FROM projects WHERE id=?",
                                         (a["project_id"],)))
        self.assertEqual(self.m.project_groups(), [])
        self.assertTrue(self.m.audit()["ok"])

    def test_delete_task_keeps_project_with_other_tasks(self):
        a = self.m.start_work("coder", "一件", 10000, session="s1", project="两件项目")
        b = self.m.start_work("coder", "二件", 10000, session="s1")
        self.m.settle_task(a["id"], 40000)
        self.m.settle_task(b["id"], 10000)
        r = self.m.delete_task(a["id"])
        self.assertEqual(r["project_pruned"], 0)
        self.assertEqual(self.m.wallet("coder")["balance"], 10000)
        self.assertIsNotNone(self.m.store.q1("SELECT id FROM projects WHERE id=?",
                                            (a["project_id"],)))
        self.assertEqual(self.m.task_accounts(page=None)["total"], 1)
        self.assertTrue(self.m.audit()["ok"])

    def test_delete_project_cascades_and_rolls_back(self):
        a = self.m.start_work("coder", "一件", 10000, session="s1", project="整组")
        b = self.m.start_work("coder", "二件", 10000, session="s1")
        c = self.m.start_work("coder", "另一会话", 10000, session="s2")
        self.m.settle_task(a["id"], 50000)
        self.m.settle_task(a["id"], -10000)   # 同一账户反复记 → 净 40000
        self.m.settle_task(b["id"], 20000)
        self.m.settle_task(c["id"], 30000)
        self.assertEqual(self.m.wallet("coder")["balance"], 90000)
        self.assertEqual(len(self.m.history("coder")), 4)
        self.assertEqual(len(self.m.store.q("SELECT id FROM settlements")), 4)

        r = self.m.delete_project(a["project_id"])
        self.assertEqual(r["tasks"], 2)
        self.assertEqual(r["entries"], 3)
        self.assertEqual(r["removed_net"], 60000)
        self.assertEqual(r["balance"], 30000)
        # 另一会话与它的流水必须毫发无损
        self.assertEqual(self.m.task_detail(c["id"])["net"], 30000)
        self.assertEqual(len(self.m.store.q("SELECT id FROM settlements")), 1)
        self.assertIsNone(self.m.store.q1("SELECT id FROM projects WHERE id=?",
                                         (a["project_id"],)))
        self.assertIsNone(self.m.task(a["id"]))
        self.assertIsNone(self.m.task(b["id"]))
        self.assertTrue(self.m.audit()["ok"])

    def test_delete_project_unknown(self):
        with self.assertRaises(CoreError) as cm:
            self.m.delete_project(42)
        self.assertIn("task-del", str(cm.exception))

    def test_set_scope_refiles_without_touching_money(self):
        """改挂:只动元数据。钱、净额、封条都不变;session 为空即挂回未归组。"""
        stray = self.m.start_work("coder", "忘了传 session", 10000)
        self.m.settle_task(stray["id"], 8000)
        before = self.m.task_detail(stray["id"])

        r = self.m.set_scope(stray["id"], session="ses-fix", project="补挂回来")
        self.assertNotEqual(r["task"]["project_id"], stray["project_id"])
        self.assertEqual(r["net"], before["net"])          # 钱纹丝不动
        self.assertEqual(r["entries"], before["entries"])
        p = self.m.get_project_detail(r["task"]["project_id"])["project"]
        self.assertEqual(p["agent"], "coder")
        self.assertEqual(p["session"], "ses-fix")
        self.assertEqual(p["name"], "补挂回来")
        self.assertTrue(self.m.store.verify_seal())
        self.assertTrue(self.m.audit()["ok"])

        # 只改名不换会话:项目 id 不变
        r2 = self.m.set_scope(stray["id"], project="名字再改一次")
        self.assertEqual(r2["task"]["project_id"], r["task"]["project_id"])
        self.assertEqual(self.m.get_project_detail(r["task"]["project_id"])["project"]["name"],
                         "名字再改一次")

        # 挂回未归组桶(session=""):被掏空的老项目顺手删掉,不该留下空壳
        r3 = self.m.set_scope(stray["id"], session="")
        self.assertEqual(self.m.get_project_detail(r3["task"]["project_id"])["project"]["session"], "")
        self.assertIsNone(self.m.store.q1("SELECT id FROM projects WHERE id=?",
                                          (r["task"]["project_id"],)))

        with self.assertRaises(CoreError):
            self.m.set_scope(stray["id"])                  # 两个都没传
        with self.assertRaises(CoreError):
            self.m.set_scope(4242, session="ses-x")        # 任务不存在

    def test_set_scope_agent_param_locks_other_agents_tasks(self):
        """归属校验落在 core:AI 侧传自己的身份,只能挪名下;雇主侧不传即可代改。"""
        mine = self.m.start_work("coder", "自己的活", 10000)
        theirs = self.m.start_work("other", "别人的活", 10000)

        with self.assertRaises(CoreError) as cm:
            self.m.set_scope(theirs["id"], session="ses-x", agent="coder")
        self.assertIn("只能挪自己的活", str(cm.exception))
        self.assertEqual(self.m.task(theirs["id"])["project_id"], theirs["project_id"])

        # 雇主侧(agent=None)能代改别人的活,且挂的是别人的 agent+session
        r = self.m.set_scope(theirs["id"], session="ses-x")
        self.assertEqual(r["task"]["assignee"], "other")
        p = self.m.get_project_detail(r["task"]["project_id"])["project"]
        self.assertEqual(p["agent"], "other")
        self.assertEqual(p["session"], "ses-x")
        self.assertEqual(self.m.task(mine["id"])["project_id"], mine["project_id"])

    def test_projects_alias_still_works(self):
        """老调用方还在用 projects();它是 task_accounts 的类级别别名。"""
        self.m.start_work("coder", "别名检查", 10000)
        self.assertIs(self.m.projects.__func__, self.m.task_accounts.__func__)
        self.assertEqual(self.m.projects(1)["total"], 1)

    def test_legacy_db_gets_unfiled_projects_without_breaking_seal(self):
        """老库(无 projects 表 / 无 project_id 列)升级后归进未归组桶,封条仍校验得过。"""
        a = self.m.start_work("old-bot", "老任务一", 10000)
        b = self.m.start_work("old-bot", "老任务二", 10000)
        self.m.settle_task(a["id"], 30000)
        self.m.settle_task(b["id"], -5000)
        db = Path(self.tmp.name) / "t.db"
        import sqlite3
        conn = sqlite3.connect(db)
        conn.execute("DROP INDEX IF EXISTS idx_tasks_project")
        conn.execute("ALTER TABLE tasks DROP COLUMN project_id")
        conn.execute("DROP TABLE projects")
        conn.commit()
        conn.close()

        m2 = AImoney(db)  # 重新打开触发迁移
        self.assertTrue(m2.audit()["ok"])   # 封条字段没动过,老封条依然对得上
        t = m2.task(a["id"])
        self.assertEqual(t["project_id"], b["project_id"])
        p = m2.get_project_detail(t["project_id"])
        self.assertEqual(p["project"]["agent"], "old-bot")
        self.assertEqual(p["project"]["session"], "")
        self.assertEqual(p["project"]["name"], "")
        self.assertEqual(len(p["tasks"]), 2)
        self.assertEqual(p["total_net"], 25000)
        # 迁移后新活照常归组,不会把老任务卷进来
        c = m2.start_work("old-bot", "新活", 10000, session="ses-new")
        self.assertNotEqual(c["project_id"], t["project_id"])
        self.assertEqual(len(m2.get_project_detail(c["project_id"])["tasks"]), 1)
        self.assertTrue(m2.audit()["ok"])


if __name__ == "__main__":
    unittest.main()
