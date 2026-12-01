"""业务核心:开工登记 → 干活 → 雇主记账核算(+/−)→ 结算单。

两级身份 + 三级结构:钱包(agent) = **项目组总账** → 项目(一次会话/一条工作流)
→ 任务(可记账的账户)。钱只挂在任务上、汇总只在项目组钱包那一行;
**员工编号**(tasks.employee,显式工号优先、否则退回 session)只用来派生「分账」
与「信誉」,它不参与钱、也不进封条 —— 所以改工号不会破封条,audit 也不受影响。

规则要点:
- 金额一律整数「分」;余额可以为负(罚款才有牙齿)。
- 任务 = 可记账账户:可反复记账,净额 = Σ流水;资金只能走 settle / adjust。
- start_work 传 session/project 就归进对应项目(同 agent + 同 session 复用一条);
  不传就进该 agent 的「未归组」桶(store.UNFILED_SESSION)。
- 每条流水生成一张结算单(工资条),agent 通过 check_settlements 领取。
- 流水只在核算时写入,雇主纠错(edit/delete entry)可改删;每次流水变动后必须调
  `store.seal(conn)` 更新封条(哈希链:追加走增量,改/删传 `append=False` 全量重走),
  audit 校验封条与「从流水重算」的一致性。
"""
from __future__ import annotations

import os

from . import paystub
from .errors import CoreError
from .identity import (MAX_EMPLOYEE_LEN, MAX_PROJECT_NAME_LEN, MAX_SESSION_LEN,
                       REPUTATION_FLOOR, REPUTATION_FRESH, band_for, employee_of,
                       reputation_coef, session_warning)
from .identity import _norm_employee, _norm_project, _norm_session  # noqa: F401
from .money import MAX_FEN, fmt, parse_money  # noqa: F401  (re-export)
from .store import Store, UNFILED_SESSION, now


def _check_amount_fen(amount_fen) -> int:
    """记账/调账金额的统一守卫:必须是范围内的 int(拒 bool/float/超 int64)。"""
    if isinstance(amount_fen, bool) or not isinstance(amount_fen, int):
        raise CoreError(f"记账金额必须是整数美分,收到 {amount_fen!r}")
    if not -MAX_FEN <= amount_fen <= MAX_FEN:
        raise CoreError(f"记账金额超出可记账上限 {fmt(MAX_FEN)}")
    return amount_fen


# 雇主验收标准与偏好,存在 meta 表里;经 MCP instructions / house_rules 工具
# 注入给 AI —— 改完不用重启 MCP server(每次工具调用现读)。
HOUSE_RULES_KEY = "house_rules"


def _norm_tags(tags) -> str:
    """把标签收敛成逗号串:去空白、ASCII 统一小写、去重、限个数与长度。

    标签是评语的元数据(不进封条字段),所以允许自由词,但太长的一律拒。
    """
    if tags is None:
        return ""
    if isinstance(tags, str):
        raw = tags.replace(",", " ").replace("，", " ").split()
    else:
        raw = list(tags)
    seen, out = set(), []
    for t in raw:
        t = str(t).strip().strip("#")
        if not t:
            continue
        if len(t) > MAX_TAG_LEN:
            raise CoreError(f"标签「{t}」太长(最多 {MAX_TAG_LEN} 字),"
                            f"推荐用:{'/'.join(SETTLE_TAGS)}")
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
        if len(out) == MAX_TAGS:
            break
    return ",".join(out)


def split_tags(tag_str: str) -> list[str]:
    """ledger.tags 的逗号串 → list(paystub / UI 用)。"""
    return [t for t in tag_str.split(",") if t]


# 身份标识(session / project / employee)的收敛规则与信誉系数在 identity.py。
def _project_key(session) -> tuple[str, bool]:
    """(项目键, 是不是显式归过组)。显式传了 session 才算归组,没传走未归组桶。"""
    s = _norm_session(session)
    return (s or UNFILED_SESSION, bool(s))


def _norm_grade(grade) -> str | None:
    """AI 交活自评 → 'good'/'ok'/'bad';认中英写法,认不出为 None。"""
    if grade is None or not str(grade).strip():
        return None
    g = str(grade).strip().lower()
    alias = {"good": "good", "好": "good", "干好了": "good", "done": "good",
             "ok": "ok", "一般": "ok", "meh": "ok",
             "bad": "bad", "砸了": "bad", "差": "bad", "fail": "bad"}
    if g not in alias:
        raise CoreError(f"自评只能是 good/ok/bad(或 好/一般/砸了),收到 {grade!r}")
    return alias[g]

# 等级表:Google 式职级,月薪带为公开薪酬数据的约数(基数月薪,美元)。
# - threshold:进入该级的累计收入门槛 = 上一级一个月的月薪下限
#   ("你赚到上一级一个月的钱,证明你在干上一级的活,转正")
# - task band:单件申报价带 = 本级月薪下限的 1% ~ 10%
#   ("能干的等级":级别越高,能接的单越大;雇主记账时不受此限)
LEVELS = [
    # (threshold_分, 称号, 月薪下限_分, 月薪上限_分)
    (0,       "L3 赛博实习生 · SWE III · 月薪 $9k-12k",
     900000, 1200000),
    (900000,  "L4 正式打工人 · SWE · 月薪 $13k-17k",
     1300000, 1700000),
    (1300000, "L5 资深打工人 · Senior SWE · 月薪 $19k-25k",
     1900000, 2500000),
    (1900000, "L6 Staff 打工人 · Staff SWE · 月薪 $27k-35k",
     2700000, 3500000),
    (2700000, "L7 资深 Staff 打工人 · Senior Staff · 月薪 $38k-50k",
     3800000, 5000000),
    (3800000, "L8 首席打工人 · Principal · 月薪 $55k-75k",
     5500000, 7500000),
    (5500000, "L9 杰出打工人 · Distinguished · 月薪 $85k-125k",
     8500000, 12500000),
    (8500000, "L10 Google Fellow · 月薪 $130k-250k 👑",
     13000000, 25000000),
]

# 兼容旧账本 verdict 的遗留值
GRADES = ("accept", "partial", "reject")

# 任务分类:自由文本也认,这里只是推荐口径
CATEGORIES = ("功能", "修复", "重构", "测试", "文档", "运维", "调研", "其他")

# 雇主记账时的可选标签(结构化扣分/表扬原因):AI 通过 my_retro 能看见
# 「你被扣最多的是哪类」,这是让 AI 下次干得更好的核心反馈。
SETTLE_TAGS = ("bug", "超范围", "未测试", "风格", "文档", "太慢", "越权",
               "重复", "其他")
MAX_TAGS = 6
MAX_TAG_LEN = 12

# AI 交活时的自评(纯留痕,不动钱、不动状态)
SELF_GRADE_LABELS = {"good": "干好了", "ok": "还行", "bad": "砸了"}

# ---------- 解雇与复职阈值(内部机制,跟雇主无关) ----------
# 解雇不是资金操作,也不是「拉黑」:到线只是把工号标成 dismissed(见 employment 表),
# 钱、流水、结算单、余额一律原样保留,雇主照样能给它派活。
# 两条口径任一命中即标解雇(累计口径只数**上次复职之后**的罚款,见 _auto_fire_reason):
#   · FIRE_TOTAL_FINES —— 该工号名下的累计罚款(长期烂活)
#   · FIRE_SINGLE_LOSS —— 一笔流水的负数金额(一次重大事故)
# 复职也是自动的:解雇后在这个项目组名下「净赚」够 REHIRE_NET(实收 − 罚款)就自己回组。
# 雇主不找它干活,它就一直挂着解雇 —— 没有任何东西替它复职。
# 阈值按美元写在环境变量里(与 CLI/MCP 的金额口径一致),设 0 = 关掉这条口径。
FIRE_TOTAL_FINES_ENV = "AIMONEY_FIRE_TOTAL_FINES"
FIRE_SINGLE_LOSS_ENV = "AIMONEY_FIRE_SINGLE_LOSS"
REHIRE_NET_ENV = "AIMONEY_REHIRE_NET"
FIRE_TOTAL_FINES_DEFAULT = 30000   # $300
FIRE_SINGLE_LOSS_DEFAULT = 15000   # $150
REHIRE_NET_DEFAULT = 10000         # $100

EMPLOYEE_STATUS_LABELS = {"active": "在职", "dismissed": "已解雇"}

# 分页读接口的单页上限:前端传什么 size 都折到这里,免得拿 size 刷库
PAGE_MAX = 50


def _env_fen(env: str, default: int) -> int:
    """读一个金额类环境变量(美元 → 分)。没设/空串用默认,垃圾值报错带上变量名。"""
    raw = os.environ.get(env)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(0, parse_money(raw))   # 0(含负数)表示关掉这条口径
    except CoreError:
        raise CoreError(f"{env} 得是个金额(美元),收到 {raw!r}") from None


def fire_thresholds() -> tuple[int, int]:
    """自动解雇的 (累计罚款线, 单笔净负线),单位:分。环境变量按美元写。"""
    return (_env_fen(FIRE_TOTAL_FINES_ENV, FIRE_TOTAL_FINES_DEFAULT),
            _env_fen(FIRE_SINGLE_LOSS_ENV, FIRE_SINGLE_LOSS_DEFAULT))


def rehire_threshold() -> int:
    """解雇后「净赚够多少」自动复职,单位:分。环境变量按美元写,0 = 只许雇主手动放人。"""
    return _env_fen(REHIRE_NET_ENV, REHIRE_NET_DEFAULT)


def rehire_gap_text(fired_at: str | None, net: int) -> str:
    """一行短提示:这个工号已被解雇,还要净赚多少才自动回组。开工与状态都用它。"""
    th = rehire_threshold()
    head = f"该工号已被解雇({fired_at or '?'}),账照记、雇主照样能派活"
    if th <= 0:
        return head + ";复职线已关掉,要放人得雇主手动 reinstate"
    gap = th - (net or 0)
    if gap <= 0:
        return (head + f";解雇后已净赚 {fmt(net)},超过复职线 {fmt(th)}"
                f" —— 下一笔记账自动回组")
    return (head + f";解雇后已净赚 {fmt(net)},再赚 {fmt(gap)} 自动回组"
            f"(调 {REHIRE_NET_ENV} 改复职线)")


def level_of(total_earned: int) -> dict:
    """累计收入 → 职级信息 {index, title, next, missing, maxed, task_band}。"""
    index, title = 0, LEVELS[0][1]
    for i, (th, t, _, _) in enumerate(LEVELS):
        if total_earned >= th:
            index, title = i, t
    maxed = index == len(LEVELS) - 1
    nxt = LEVELS[index + 1][0] if not maxed else None
    monthly_min, monthly_max = LEVELS[index][2], LEVELS[index][3]
    return {
        "index": index,
        "title": title,
        "next": nxt,
        "missing": (nxt - total_earned) if not maxed else 0,
        "maxed": maxed,
        # 单件申报价带 = 本级月薪下限的 1% ~ 10%
        "task_band": (monthly_min // 100, monthly_min // 10),
        "monthly": (monthly_min, monthly_max),
    }


class AImoney:
    def __init__(self, path=None):
        self.store = Store(path)

    # ---------- 雇主侧(资金操作,CLI 层负责验 key) ----------

    @staticmethod
    def _norm_category(category: str | None) -> str:
        c = (category or "").strip()
        return c or "其他"

    def start_work(self, agent: str, title: str, bounty_fen: int,
                   penalty_fen: int = 0, desc: str = "",
                   category: str | None = None,
                   session: str | None = None, project: str | None = None,
                   employee: str | None = None) -> dict:
        """开工登记:AI 把正在干的活登记成任务(干活即任务,没有挂任务这一说)。

        这是任务的唯一来源。定价是 AI 自己申报的,但要落在**本次能报的价带**内:
        天花板由**项目组**(agent 钱包)的累计收入定 —— 级别越高能接的单越大;
        **个人信誉系数**(该工号的历史好评率,新工号 0.5)把天花板往下折 ——
        干崩过的员工被自己的信誉拖住,不拖队友。雇主记账时不受此限,金额说了算
        —— 雇主的职能只是防止 AI 给自己发离谱工资;开工登记不动钱。

        session / project / employee 三个参数都可选,钱**不**挂在项目上:
        - session 传本次会话的 id(OpenCode 的 $OPENCODE_SESSION_ID / ZCode 的同类
          变量),同一 agent + 同一 session 复用同一个项目,一次会话里的活聚在一起;
        - employee 是显式工号(AIMONEY_EMPLOYEE / --employee 传进来的);没传就退回
          session —— 工号决定「分账」记在哪个员工头上、信誉系数是多少;
        - project 是项目显示名(一句话,如「三级账户结构改造」),同一 session 再传
          会覆盖旧名 —— 让 AI 中途把名字改准;
        - 都不传 → 进该 agent 的「未归组」桶 + 「未编号」员工(不报错,只是雇主那边
          看起来散,而且信誉按未编号桶算)。
        """
        if not title or not title.strip():
            raise CoreError("开工必须写清要干的活(title)")
        if bounty_fen <= 0:
            raise CoreError("赏金必须大于 0 —— 给自己定的工价,雇主记账时说了算")
        if penalty_fen < 0:
            raise CoreError("罚金不能为负数")
        emp = employee_of(employee, session)
        warn = session_warning(session)
        with self.store.tx() as conn:
            self._ensure_wallet(conn, agent)
            # 解雇是内部标记(见 _dismiss / _maybe_auto_rehire),不是拉黑:雇主照样能给它派活。
            # 这里不拦 —— 只把状态与「离复职线还差多少」原样报回给调用方(工资条同款口径)。
            emp_state = self._employment_row(conn, agent, emp)
            fired_note = ""
            if emp_state["status"] == "dismissed":
                fired_note = rehire_gap_text(
                    emp_state["fired_at"],
                    self._money_since(conn, agent, emp,
                                      emp_state["fired_at"])["net"])
            w = conn.execute("SELECT * FROM wallets WHERE agent=?",
                             (agent,)).fetchone()
            lvl = level_of(w["total_earned"])
            band_min, band_max = lvl["task_band"]
            sub = self._employee_stats(conn, agent, emp)
            coef = sub["reputation"]
            # 项目组定天花板,个人信誉打折;下限不折(系数最低 0.2 折完 = 价带下限)
            band_min, band_cap = band_for(band_min, band_max, coef)
            if not (band_min <= bounty_fen <= band_cap):
                folded = ("" if coef >= 1.0 else
                          f";工号 {emp or '未编号'} 信誉 {coef:.2f},"
                          f"上限已折到 {fmt(band_cap)}")
                raise CoreError(
                    f"申报工价 {fmt(bounty_fen)} 超出本次价带 "
                    f"{fmt(band_min)}-{fmt(band_cap)}"
                    f"(项目组 {agent} 是 {lvl['title']},单件上限 {fmt(band_max)}"
                    f"{folded})。"
                    f"想报更高的价:攒好评把信誉拉回 1.0,或让项目组累计收入晋升;"
                    f"雇主记账时可以多给。")
            pid = self._upsert_project(conn, agent, session, project)
            cur = conn.execute(
                "INSERT INTO tasks(title, desc, category, bounty, penalty, status,"
                " assignee, claimed_at, created_at, project_id, employee)"
                " VALUES(?,?,?,?,?, 'claimed', ?, ?, ?, ?, ?)",
                (title.strip(), desc.strip(), self._norm_category(category),
                 bounty_fen, penalty_fen, agent, now(), now(), pid, emp),
            )
            task_id = cur.lastrowid
        result = self.task(task_id)
        # 本次报价的口径一并回给调用方(CLI/MCP 直接打印,让 AI 知道上限怎么算的)
        result["employee"] = emp
        result["employment"] = emp_state["status"]
        if fired_note:
            result["employment_note"] = fired_note
        result["reputation"] = coef
        result["band"] = (band_min, band_cap)
        result["team_band"] = lvl["task_band"]   # 项目组天花板(未打折),给调用方对照
        result["warning"] = warn
        return result

    def set_scope(self, task_id: int, session=None, project=None,
                  agent: str | None = None, employee=None,
                  employer: bool = False) -> dict:
        """把某个已有任务改挂到 session/项目下 —— 纯元数据,不动钱、不动 status。

        老库回填、AI 忘了传 session、或雇主想重新归组都走这里:按
        agent + session upsert 项目,再改 tasks.project_id。
        session 不传就原样不动(传 "" 表示挂回未归组桶);project 不传则保留已有项目名。
        项目键是 (agent, session),所以别人的活换会话会开它自己的新项目;
        被掏空的老项目顺手删掉(空分组只是噪音)。
        agent 是「谁在改」:AI 侧(MCP/不带密钥的 CLI)传自己的身份,只能挪
        名下的活;雇主侧不传(agent=None),可以代改任何人的活。

        工号(employee)跟着一起改,但有一条硬规矩:**记过钱的活不改工号**。
        分账归属是历史事实,改工号等于把已经发出去的钱在账面上挪给另一个人 ——
        所以只有还没流水的活才会跟着新 session 重新编号。确实要纠正已经记过账的
        活(工号报错了),得雇主带密钥显式传 employee(employer=True)。
        """
        task = self.task(task_id)
        if task is None:
            raise CoreError(f"任务 #{task_id} 不存在")
        owner = task["assignee"]
        if not owner:
            raise CoreError(f"任务 #{task_id} 还没有指派 agent,不能归项目")
        if agent is not None and owner != agent:
            raise CoreError(
                f"任务 #{task_id} 归 {owner},只能挪自己的活 —— 改别人的活要在雇主侧做"
                "(CLI 带 --key,或在记账台上改)")
        with self.store.tx() as conn:
            old_pid = pid = task["project_id"]
            if session is None and project is None and employee is None:
                raise CoreError("改挂至少要传 session、project 或 employee 之一")
            if session is not None:
                pid = self._upsert_project(conn, owner, session, project)
            elif project is not None:
                cur = conn.execute("SELECT id FROM projects WHERE id=?", (pid,)).fetchone()
                if cur is not None:
                    conn.execute("UPDATE projects SET name=?, updated_at=? WHERE id=?",
                                 (_norm_project(project), now(), pid))
                else:
                    pid = self._upsert_project(conn, owner, None, project)
            elif pid is None:
                # 只改工号:项目原样不动(老库没归组时兜进未归组桶,别让调用方查 None)
                pid = self._upsert_project(conn, owner, None, None)
            # 工号:已记过钱的活一律不动(分账是历史事实,改它=账面上挪钱);
            # 没记过钱的活跟着新 session 重新编号,显式传了 employee 就按它改。
            settled = conn.execute("SELECT 1 FROM ledger WHERE task_id=?",
                                   (task_id,)).fetchone() is not None
            if employee is not None:
                if settled and not employer:
                    raise CoreError(
                        f"任务 #{task_id} 已记过账,工号不能自己改 —— 分账归属是历史事实,"
                        f"要纠正得雇主带密钥做(aimoney task-move --key --employee ...)")
                new_emp = _norm_employee(employee)
            elif session is not None and not settled:
                new_emp = _norm_session(session)
            else:
                new_emp = task["employee"]
            conn.execute("UPDATE tasks SET project_id=?, employee=? WHERE id=?",
                         (pid, new_emp, task_id))
            # 老项目被掏空了顺手删掉:空分组只是噪音,它不持钱,封条也不含它
            if pid != old_pid and conn.execute(
                    "SELECT 1 FROM projects WHERE id=?", (old_pid,)).fetchone():
                if not conn.execute("SELECT 1 FROM tasks WHERE project_id=?",
                                    (old_pid,)).fetchone():
                    conn.execute("DELETE FROM projects WHERE id=?", (old_pid,))
        return self.task_detail(task_id)

    def settle_task(self, task_id: int, amount_fen: int, note: str = "",
                    reviewer: str = "employer", tags=None) -> dict:
        """核算记账:往任务账户上记一条流水 —— 干好了 +,干砸了 −。

        任务是可记账账户,可以反复记:先 +1200(干得好,加奖金),
        过几天发现 bug 崩了再补 −200,账户净额 = Σ流水。项目只是分组,
        钱不挂在项目上 —— audit 链始终是「每笔流水指向一个具体任务」。
        - 金额由雇主定(AI 申报的工价只是参考);
        - amount > 0:挣到工资,连击 +1;amount < 0:扣罚款,连击清零;
        - tags 是结构化评语标签(如 bug/未测试/超范围),进 ledger.tags
          (不进封条字段),AI 用 my_retro 能看见自己最常栽在哪类原因上;
        - 每条流水都生成一张结算单(工资条),账本只追加、永不改写。
        """
        _check_amount_fen(amount_fen)
        if amount_fen == 0:
            raise CoreError("记账金额不能为 0:干好了 +,干砸了 −")
        tag_str = _norm_tags(tags)
        with self.store.tx() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise CoreError(f"任务 #{task_id} 不存在")
            agent = task["assignee"]
            if not agent:
                raise CoreError("任务还没有指派 agent,无从记账")

            kind = "pay" if amount_fen > 0 else "penalty"
            verdict = "+" if amount_fen > 0 else "-"
            memo = note.strip()[:500]

            ts = now()
            self._ensure_wallet(conn, agent)
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
            new_balance = w["balance"] + amount_fen
            new_earned = w["total_earned"] + max(amount_fen, 0)
            new_streak = w["streak"] + 1 if amount_fen > 0 else 0
            conn.execute(
                "UPDATE wallets SET balance=?, total_earned=?, streak=? WHERE agent=?",
                (new_balance, new_earned, new_streak, agent))
            conn.execute(
                "INSERT INTO ledger(ts, agent, amount, kind, task_id, verdict,"
                " reviewer, memo, tags) VALUES(?,?,?,?,?,?,?,?,?)",
                (ts, agent, amount_fen, kind, task_id, verdict, reviewer, memo, tag_str))
            ledger_id = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]

            net = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS n FROM ledger WHERE task_id=?",
                (task_id,)).fetchone()["n"]
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (task_id,)).fetchone()["c"]

            # 人事判定放在快照之前:工资条要带上「这次把你开掉/放回来了」,不是事后补的
            emp_note = self._employment_transition(conn, agent, task["employee"], amount_fen)
            snapshot = self._snapshot(conn, agent, employee=task["employee"])
            body = paystub.render_settlement(
                snapshot, dict(task), amount_fen, memo, reviewer,
                net=net, entries=entries, tags=split_tags(tag_str),
                project_name=self._project_name(conn, task["project_id"]),
                employment_note=emp_note)
            conn.execute(
                "INSERT INTO settlements(ts, agent, task_id, amount, verdict,"
                " verdict_note, reviewer, body, ledger_id) VALUES(?,?,?,?,?,?,?,?,?)",
                (ts, agent, task_id, amount_fen, verdict, memo, reviewer, body, ledger_id))
            self.store.seal(conn)  # 只追加了一条流水 → 增量封条(O(新行)),别全表重算
        return {"task_id": task_id, "agent": agent, "amount": amount_fen,
                "ledger_id": ledger_id, "net": net, "entries": entries,
                "balance": new_balance, "tags": split_tags(tag_str), "body": body,
                "employment_note": emp_note}

    def edit_entry(self, ledger_id: int, amount_fen: int, note: str = "",
                   reviewer: str = "employer", tags=None) -> dict:
        """编辑流水(纠错):改金额/评语/标签,钱包余额与工资条同步修正。

        编辑后净额 = Σ流水依然成立;符号翻转时连击清零重新计数。
        tags 不传则保留原标签。
        """
        _check_amount_fen(amount_fen)
        if amount_fen == 0:
            raise CoreError("记账金额不能为 0")
        with self.store.tx() as conn:
            row = conn.execute("SELECT * FROM ledger WHERE id=?", (ledger_id,)).fetchone()
            if row is None:
                raise CoreError(f"流水 #{ledger_id} 不存在")
            task = conn.execute("SELECT * FROM tasks WHERE id=?",
                                (row["task_id"],)).fetchone()
            agent = row["agent"]
            delta = amount_fen - row["amount"]
            old_sign = "+" if row["amount"] > 0 else "-"
            new_sign = "+" if amount_fen > 0 else "-"
            tag_str = _norm_tags(tags) if tags is not None else row["tags"]

            self._ensure_wallet(conn, agent)
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
            new_balance = w["balance"] + delta
            new_earned = w["total_earned"] + (max(amount_fen, 0) - max(row["amount"], 0))
            new_streak = 0 if old_sign != new_sign else w["streak"]
            conn.execute(
                "UPDATE wallets SET balance=?, total_earned=?, streak=? WHERE agent=?",
                (new_balance, new_earned, new_streak, agent))

            kind = "pay" if amount_fen > 0 else "penalty"
            memo = note.strip()[:500]
            conn.execute(
                "UPDATE ledger SET amount=?, kind=?, verdict=?, memo=?, tags=? WHERE id=?",
                (amount_fen, kind, new_sign, memo, tag_str, ledger_id))

            net = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS n FROM ledger WHERE task_id=?",
                (task["id"],)).fetchone()["n"]
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (task["id"],)).fetchone()["c"]

            # 改流水也走一遍人事判定:把小罚款改成大罚款不该绕过解雇线,把罚款改成工资
            # 也不该硬要求雇主手动放人。删流水不在这条路径上 —— 删除只会让净额变小,
            # 自动复职是单向闸门(只放人,不会把人再收回去)。
            emp_note = self._employment_transition(conn, agent, task["employee"], amount_fen)
            snapshot = self._snapshot(conn, agent, employee=task["employee"])
            body = paystub.render_settlement(
                snapshot, dict(task), amount_fen, memo, reviewer,
                net=net, entries=entries, tags=split_tags(tag_str),
                project_name=self._project_name(conn, task["project_id"]),
                employment_note=emp_note)
            conn.execute("DELETE FROM settlements WHERE ledger_id=?", (ledger_id,))
            conn.execute(
                "INSERT INTO settlements(ts, agent, task_id, amount, verdict,"
                " verdict_note, reviewer, body, ledger_id) VALUES(?,?,?,?,?,?,?,?,?)",
                (now(), agent, task["id"], amount_fen, new_sign, memo, reviewer,
                 body, ledger_id))
            self.store.seal(conn, append=False)  # 改了已有流水 → 整条链失配,全量重算
        return {"ledger_id": ledger_id, "task_id": task["id"], "agent": agent,
                "amount": amount_fen, "net": net, "entries": entries,
                "balance": new_balance, "tags": split_tags(tag_str), "body": body,
                "employment_note": emp_note}

    def delete_entry(self, ledger_id: int) -> dict:
        """删除流水(纠错):钱包余额与工资条同步撤回。"""
        with self.store.tx() as conn:
            row = conn.execute("SELECT * FROM ledger WHERE id=?", (ledger_id,)).fetchone()
            if row is None:
                raise CoreError(f"流水 #{ledger_id} 不存在")
            agent = row["agent"]
            self._ensure_wallet(conn, agent)
            conn.execute(
                "UPDATE wallets SET balance=balance-?,"
                " total_earned=total_earned-MAX(?,0) WHERE agent=?",
                (row["amount"], row["amount"], agent))
            conn.execute("DELETE FROM ledger WHERE id=?", (ledger_id,))
            conn.execute("DELETE FROM settlements WHERE ledger_id=?", (ledger_id,))
            self.store.seal(conn, append=False)  # 删流水 → 链尾之后的全部重算
            net = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS n FROM ledger WHERE task_id=?",
                (row["task_id"],)).fetchone()["n"]
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (row["task_id"],)).fetchone()["c"]
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
        return {"ledger_id": ledger_id, "task_id": row["task_id"], "agent": agent,
                "removed": row["amount"], "net": net, "entries": entries,
                "balance": w["balance"]}

    def _purge_tasks(self, conn, task_ids: list[int]) -> dict:
        """删任务(连带流水与结算单),按 agent 汇总扣回钱包 —— 调用方必须 seal。

        扣回口径与 delete_entry 一致:balance 扣 Σ金额,累计入账只扣正流水。
        一次处理一批,免得 delete_project 逐任务扣时把连击/累计算乱。
        """
        if not task_ids:
            return {"removed_net": 0, "entries": 0, "agents": {}}
        marks = ",".join("?" * len(task_ids))
        entries = conn.execute(
            f"SELECT COUNT(*) AS c FROM ledger WHERE task_id IN ({marks})",
            tuple(task_ids)).fetchone()["c"]
        rows = conn.execute(
            f"SELECT agent, COALESCE(SUM(amount),0) AS total,"
            f" COALESCE(SUM(MAX(amount,0)),0) AS earned"
            f" FROM ledger WHERE task_id IN ({marks}) GROUP BY agent",
            tuple(task_ids)).fetchall()
        agents = {}
        for r in rows:
            agents[r["agent"]] = {"total": r["total"], "earned": r["earned"]}
            conn.execute(
                "UPDATE wallets SET balance=balance-?, total_earned=total_earned-?"
                " WHERE agent=?", (r["total"], r["earned"], r["agent"]))
        conn.execute(f"DELETE FROM ledger WHERE task_id IN ({marks})", tuple(task_ids))
        conn.execute(f"DELETE FROM settlements WHERE task_id IN ({marks})", tuple(task_ids))
        conn.execute(f"DELETE FROM tasks WHERE id IN ({marks})", tuple(task_ids))
        return {"removed_net": sum(a["total"] for a in agents.values()),
                "entries": entries, "agents": agents}

    def _balance_of(self, conn, agent: str | None) -> int:
        """事务内读某个钱包的余额(agent 为空/不存在都算 0)。"""
        if not agent:
            return 0
        w = conn.execute("SELECT balance FROM wallets WHERE agent=?", (agent,)).fetchone()
        return w["balance"] if w else 0

    def delete_task(self, task_id: int) -> dict:
        """删除单个任务账户:它的流水与结算单一并清掉,钱包余额同步扣回。

        项目只是分组容器:删掉最后一个任务后,空项目也顺手删掉(没任务就没得说)。
        要连整条会话带所有任务一起清,用 delete_project。
        """
        with self.store.tx() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise CoreError(f"任务 #{task_id} 不存在")
            agent = task["assignee"]
            pid = task["project_id"]
            res = self._purge_tasks(conn, [task_id])
            pruned = 0
            if pid and conn.execute("SELECT 1 FROM projects WHERE id=?",
                                    (pid,)).fetchone():
                if not conn.execute("SELECT 1 FROM tasks WHERE project_id=?",
                                    (pid,)).fetchone():
                    conn.execute("DELETE FROM projects WHERE id=?", (pid,))
                    pruned = 1
            self.store.seal(conn, append=False)  # 连带删了一批流水 → 全量重算
            balance = self._balance_of(conn, agent)
        return {"task_id": task_id, "agent": agent, "project_id": pid,
                "removed_net": res["removed_net"], "entries": res["entries"],
                "project_pruned": pruned, "balance": balance}

    def delete_project(self, project_id: int) -> dict:
        """删整条项目(会话):名下所有任务连同流水、结算单一并清掉,余额同步扣回。

        项目本身不持钱,扣回是按「这批任务的 Σ流水」做的 —— 跨 agent 也扣得平。
        """
        with self.store.tx() as conn:
            proj = conn.execute("SELECT * FROM projects WHERE id=?",
                                (project_id,)).fetchone()
            if proj is None:
                raise CoreError(f"项目 #{project_id} 不存在"
                                "(项目编号用 aimoney projects 查;要删单个任务账户用 task-del)")
            ids = [r["id"] for r in conn.execute(
                "SELECT id FROM tasks WHERE project_id=?", (project_id,)).fetchall()]
            res = self._purge_tasks(conn, ids)
            conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
            self.store.seal(conn, append=False)  # 连带删了一批流水 → 全量重算
            balance = self._balance_of(conn, proj["agent"])
        return {"project_id": project_id, "agent": proj["agent"], "name": proj["name"],
                "session": proj["session"], "tasks": len(ids), "entries": res["entries"],
                "removed_net": res["removed_net"], "balance": balance}

    def wallet_del(self, agent: str) -> dict:
        """删除空钱包(雇主):清掉误报工留下的僵尸账户。

        只允许删「余额为 0、没有流水、也没有任务/项目」的钱包 —— 带过钱的钱包
        删掉会留下孤儿流水(audit 是按钱包遍历的,查不出),等于抹掉发薪历史。
        要清有内容的账户先 task-del(删任务账户)或 project-del(删整条会话)。
        """
        with self.store.tx() as conn:
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
            if w is None:
                raise CoreError(f"钱包 {agent} 不存在")
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE agent=?", (agent,)).fetchone()["c"]
            if entries:
                raise CoreError(
                    f"钱包 {agent} 有 {entries} 笔流水(余额 {fmt(w['balance'])}),"
                    f"不能删 —— 先 entry-del 逐笔撤回,或改用 adjust")
            tasks = conn.execute(
                "SELECT COUNT(*) AS c FROM tasks WHERE assignee=?", (agent,)).fetchone()["c"]
            projects = conn.execute(
                "SELECT COUNT(*) AS c FROM projects WHERE agent=?", (agent,)).fetchone()["c"]
            if tasks or projects:
                raise CoreError(
                    f"钱包 {agent} 名下还有 {tasks} 个任务账户(挂在 {projects} 条项目下),"
                    f"先 task-del / project-del 再删钱包")
            conn.execute("DELETE FROM wallets WHERE agent=?", (agent,))
            self.store.seal(conn, append=False)  # 少见路径,直接全量重算,图个稳
        return {"agent": agent, "removed_balance": w["balance"]}

    # ---------- 人事:解雇 / 复职 ----------
    #
    # 解雇是 aimoney 自己的内部标记,跟雇主的派活决定无关:到损失线只改
    # employment.status —— 钱、流水、结算单、封条一律原样,雇主照样能给它派活。
    # 复职也是自动的:解雇后在这个项目组名下净赚够 REHIRE_NET 就自己回组
    # (见 _maybe_auto_rehire);雇主不找它干活,它就一直挂着解雇。
    # employment 表存当前状态,dismissals 表记每次事件(只追加)。分账与信誉
    # 全程按工号算,解雇期间干出来的账照样记在它头上。

    @staticmethod
    def _employment_row(conn, agent: str, employee: str) -> dict:
        """当前在职状态。没有行就是在职(默认态,不占存储)。"""
        row = conn.execute(
            "SELECT status, fired_at, fired_by, reason, rehired_at, fire_count"
            " FROM employment WHERE agent=? AND employee=?",
            (agent, employee)).fetchone()
        if row is None:
            return {"status": "active", "fired_at": None, "fired_by": None,
                    "reason": "", "rehired_at": None, "fire_count": 0}
        return dict(row)

    def employment_status(self, agent: str, employee: str) -> dict:
        """某工号在某项目组的在职状态。没记录 = 在职。"""
        emp = _norm_employee(employee)
        with self.store.read() as conn:
            return {"agent": agent, "employee": emp, **self._employment_row(conn, agent, emp)}

    def is_dismissed(self, agent: str, employee: str, conn=None) -> bool:
        """该工号是不是已被解雇。传 conn 就在调用方的事务里查(开工/核算热路径用)。"""
        emp = _norm_employee(employee)
        if conn is not None:
            row = self._employment_row(conn, agent, emp)
        else:
            with self.store.read() as c:
                row = self._employment_row(c, agent, emp)
        return row["status"] == "dismissed"

    def _dismiss(self, conn, agent: str, employee: str, reason: str,
                 actor: str, mode: str, loss: int) -> dict:
        """写解雇状态 + 事件流水(调用方必须在事务内)。已解雇的不重复记。

        `rehired_at` 不动:它是「本轮计罚起点」,只有复职才推到新时刻。
        """
        emp = _norm_employee(employee)
        cur = self._employment_row(conn, agent, emp)
        if cur["status"] == "dismissed":
            return {"status": "dismissed", "already": True, "fired_at": cur["fired_at"]}
        ts = now()
        conn.execute(
            "INSERT INTO employment(agent, employee, status, fired_at, fired_by,"
            " reason, fire_count) VALUES(?,?, 'dismissed', ?, ?, ?, 1)"
            " ON CONFLICT(agent, employee) DO UPDATE SET"
            " status='dismissed', fired_at=excluded.fired_at,"
            " fired_by=excluded.fired_by, reason=excluded.reason,"
            " fire_count=employment.fire_count + 1",
            (agent, emp, ts, actor, reason[:300]))
        conn.execute(
            "INSERT INTO dismissals(ts, agent, employee, actor, mode, reason, loss)"
            " VALUES(?,?,?,?,?,?,?)",
            (ts, agent, emp, actor, mode, reason[:300], loss))
        return {"status": "dismissed", "already": False, "fired_at": ts,
                "reason": reason, "mode": mode, "actor": actor, "loss": loss,
                "fire_count": cur["fire_count"] + 1}

    def fire_employee(self, agent: str, employee: str, reason: str = "",
                      actor: str = "employer") -> dict:
        """手动解雇一个工号(雇主的兜底手段,日常是自动的)。不动钱 —— 历史原样留着。

        它只是打标记:这个工号还能接活(雇主说了算),只是记账台上挂着「已解雇」。
        放人一般是自动的(解雇后净赚够复职线),手动放人用 reinstate_employee。
        """
        emp = _norm_employee(employee)
        if not emp:
            raise CoreError("要解雇谁?employee 不能是空 —— 「未编号」桶是一堆没声明工号的散活,"
                            "手动解雇它等于封掉这个项目组名下的所有散活。"
                            f"若是自动解雇打到了它,放人用:aimoney reinstate {agent}"
                            f" --employee \"\"")
        with self.store.tx() as conn:
            if conn.execute("SELECT 1 FROM wallets WHERE agent=?", (agent,)).fetchone() is None:
                raise CoreError(f"项目组 {agent} 不存在 —— 没有它可解雇的人")
            tasks = conn.execute(
                "SELECT COUNT(*) AS c FROM tasks WHERE assignee=? AND employee=?",
                (agent, emp)).fetchone()["c"]
            if tasks == 0:
                raise CoreError(f"{agent} 名下没有工号「{emp}」的任务 —— 先确认工号拼写")
            res = self._dismiss(conn, agent, emp, reason.strip()[:300],
                                actor, "manual", 0)
            if res["already"]:
                raise CoreError(f"工号「{emp}」已经是解雇状态"
                                f"(解雇于 {res['fired_at']}) —— 要恢复用 reinstate")
        return {"agent": agent, "employee": emp, **res}

    def reinstate_employee(self, agent: str, employee: str, note: str = "",
                           actor: str = "employer") -> dict:
        """手动复职:状态回到 active,解雇事件标「已撤销」。账目不动。

        `rehired_at` 推到此刻 —— 它同时是「本轮计罚起点」:复职后的罚款重新计数,
        不会拿历史欠账把刚放回来的人再开掉。自动复职走 _maybe_auto_rehire。
        """
        emp = _norm_employee(employee)
        with self.store.tx() as conn:
            cur = self._employment_row(conn, agent, emp)
            if cur["status"] != "dismissed":
                raise CoreError(f"工号「{emp or '未编号'}」本来就在岗,不用复职")
            ts = now()
            conn.execute(
                "UPDATE employment SET status='active', fired_at=NULL, fired_by=NULL,"
                " reason='', rehired_at=? WHERE agent=? AND employee=?",
                (ts, agent, emp))
            conn.execute(
                "UPDATE dismissals SET undone=1, undone_ts=? WHERE agent=? AND employee=?"
                " AND undone=0", (ts, agent, emp))
            conn.execute(
                "INSERT INTO dismissals(ts, agent, employee, actor, mode, reason, loss)"
                " VALUES(?,?,?,?, 'reinstate', ?, 0)",
                (ts, agent, emp, actor, note.strip()[:300]))
        return {"agent": agent, "employee": emp, "status": "active",
                "reinstate_at": ts, "note": note.strip()[:300]}

    def dismissals(self, agent: str | None = None, employee: str | None = None,
                   limit: int = 20) -> list[dict]:
        """解雇/复职事件流水(最新在前)。人事记录,不是钱。"""
        rows = self.store.q(
            "SELECT * FROM dismissals WHERE (? IS NULL OR agent=?)"
            " AND (? IS NULL OR employee=?) ORDER BY id DESC LIMIT ?",
            (agent, agent, employee, employee, max(1, min(200, limit))))
        return [dict(r) for r in rows]

    def _money_since(self, conn, agent: str, employee: str,
                     since: str | None) -> dict:
        """该工号(挂在其任务上的流水)在 `since` 之后的净额 / 实收 / 罚款。

        `since` 为 None = 全历史。时刻是定宽字符串("YYYY-MM-DD HH:MM:SS"),按字面比大小即可。
        只算挂在任务上的流水 —— `adjust` 是雇主手笔,不归属任何工号(与 _employee_stats 同口径)。
        """
        row = conn.execute(
            "SELECT COALESCE(SUM(l.amount),0) AS net,"
            " COALESCE(SUM(CASE WHEN l.amount > 0 THEN l.amount ELSE 0 END),0) AS earned,"
            " COALESCE(SUM(CASE WHEN l.amount < 0 THEN -l.amount ELSE 0 END),0) AS fines"
            " FROM ledger l JOIN tasks t ON t.id = l.task_id"
            " WHERE l.agent=? AND t.employee=? AND (? IS NULL OR l.ts > ?)",
            (agent, employee, since, since)).fetchone()
        return {"net": row["net"], "earned": row["earned"], "fines": row["fines"]}

    def _auto_fire_reason(self, conn, agent: str, employee: str,
                          amount_fen: int) -> tuple[int, str] | None:
        """本次记账之后该工号是不是触达了自动解雇线。返回 (窗口内累计罚款, 原因)。

        累计口径只数「上次复职之后」的罚款:刚放回来的人不该被历史欠账在第一笔小罚款上
        再开掉一次 —— 那等于复职白给。没复职过(rehired_at 为 NULL)按全历史,老行为不变。
        """
        th_total, th_single = fire_thresholds()
        if th_total <= 0 and th_single <= 0:
            return None
        emp = _norm_employee(employee)
        since = self._employment_row(conn, agent, emp)["rehired_at"]
        fines = self._money_since(conn, agent, emp, since)["fines"]
        window = "复职后累计罚款" if since else "累计罚款"
        if th_total > 0 and fines >= th_total:
            return fines, (f"{window} {fmt(fines)} 触达自动解雇线 {fmt(th_total)}"
                           f"(调 {FIRE_TOTAL_FINES_ENV} 改阈值)")
        if th_single > 0 and amount_fen <= -th_single:
            return fines, (f"单笔记账 −{fmt(-amount_fen)} 触达自动解雇线"
                           f" {fmt(th_single)}(调 {FIRE_SINGLE_LOSS_ENV} 改阈值)")
        return None

    def _maybe_auto_fire(self, conn, agent: str, employee: str,
                         amount_fen: int) -> str | None:
        """流水落库后检查自动解雇;命中就标状态,返回给工资条看的那行(自带前缀)。

        只在「当前在职」时触发 —— 已经解雇的不重复记事件。解雇是内部标记,不是拉黑:
        账目原样保留,雇主照样能给它派活,放人一般是自动的(见 _maybe_auto_rehire)。
        """
        hit = self._auto_fire_reason(conn, agent, employee, amount_fen)
        if hit is None:
            return None
        fines, reason = hit
        res = self._dismiss(conn, agent, employee, reason, "system", "auto", fines)
        if res["already"]:
            return None
        emp = _norm_employee(employee)
        th = rehire_threshold()
        back = (f"解雇后净赚够 {fmt(th)} 自动回组(调 {REHIRE_NET_ENV} 改)"
                if th > 0 else "复职线已关掉,要放人只能雇主手动 reinstate")
        return (f"[🚪 解雇] 工号 {emp or '未编号'} —— {reason}。账目与余额原样保留,"
                f"雇主照样能给它派活;{back}")

    def _maybe_auto_rehire(self, conn, agent: str, employee: str) -> str | None:
        """解雇后的自动复职:自解雇以来净赚够复职线就把人放回来,返回工资条那行说明。

        「赚够」看的是净额(实收 − 罚款):只入账又亏回去不算赚够。复职把 rehired_at 推到
        此刻 —— 罚款窗口跟着重新起算,下一次解雇按新账判定。复职线关掉(=0)时只有雇主
        手动 reinstate 能放人。
        """
        th = rehire_threshold()
        if th <= 0:
            return None
        emp = _norm_employee(employee)
        cur = self._employment_row(conn, agent, emp)
        if cur["status"] != "dismissed":
            return None
        m = self._money_since(conn, agent, emp, cur["fired_at"])
        if m["net"] < th:
            return None
        ts = now()
        conn.execute(
            "UPDATE employment SET status='active', fired_at=NULL, fired_by=NULL,"
            " reason='', rehired_at=? WHERE agent=? AND employee=?",
            (ts, agent, emp))
        conn.execute(
            "UPDATE dismissals SET undone=1, undone_ts=? WHERE agent=? AND employee=?"
            " AND undone=0", (ts, agent, emp))
        reason = (f"解雇后净赚 {fmt(m['net'])}(实收 {fmt(m['earned'])}"
                  f" − 罚款 {fmt(m['fines'])})触达复职线 {fmt(th)}")
        conn.execute(
            "INSERT INTO dismissals(ts, agent, employee, actor, mode, reason, loss)"
            " VALUES(?,?,?, 'system', 'rehired', ?, 0)",
            (ts, agent, emp, reason[:300]))
        return (f"[🔓 自动复职] 工号 {emp or '未编号'} —— {reason},计罚起点重置为 {ts}")

    def _employment_transition(self, conn, agent: str, employee: str,
                               amount_fen: int) -> str | None:
        """一条流水落库后的在职状态变化,返回给工资条的整行(没有变化就 None)。

        被解雇的只看能不能自动复职,在岗的只看是不是触达解雇线 —— 两条不可能同时命中:
        正数碰不到解雇线,负数碰不到复职线。调用方必须在事务内,且在取快照之前调
        (工资条要带上「这次把你开掉/放回来了」,不是事后补的)。
        """
        if self.is_dismissed(agent, employee, conn):
            return self._maybe_auto_rehire(conn, agent, employee)
        return self._maybe_auto_fire(conn, agent, employee, amount_fen)

    def finish_work(self, task_id: int, agent: str, summary: str,
                    deliverable: str = "", self_grade=None) -> dict:
        """交活留痕:写下「这次实际干了什么 / 改了什么 / 跑了什么验证 / 自评」。

        纯留痕,不是验收闸门 —— 不动钱、不动 status,雇主记账不依赖它。
        价值有两处:① 雇主记账时有个可对照的底稿;② AI 把「哪里可能砸了」写清楚,
        下次同一账户被罚款时有据可查,报价也更有底气。
        只能往自己的账户上写(别的 agent 的账户一律拒绝)。
        """
        if not summary or not summary.strip():
            raise CoreError("交活必须写自述(summary):干了什么、改了哪里、跑了什么验证")
        grade = _norm_grade(self_grade)
        deliverable = (deliverable or "").strip()
        with self.store.tx() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise CoreError(f"任务 #{task_id} 不存在")
            if task["assignee"] != agent:
                raise CoreError(f"任务 #{task_id} 不是你的账户"
                                f"(领活人 {task['assignee'] or '无'}),不能替别人交活")
            conn.execute(
                "UPDATE tasks SET submission=?, deliverable=?, self_grade=?,"
                " submitted_at=? WHERE id=?",
                (summary.strip()[:1000], deliverable.strip()[:1000], grade, now(),
                 task_id))
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (task_id,)).fetchone()["c"]
        return {"task_id": task_id, "agent": agent, "self_grade": grade,
                "entries": entries, "settled": entries > 0}

    def task_detail(self, task_id: int) -> dict:
        """任务账户详情:申报信息 + 净额 + 全部流水(给 AI/雇主查账)。"""
        task = self.task(task_id)
        if task is None:
            raise CoreError(f"任务 #{task_id} 不存在")
        entries = [dict(r) for r in self.store.q(
            "SELECT id, ts, amount, kind, verdict, reviewer, memo, tags FROM ledger"
            " WHERE task_id=? ORDER BY id DESC", (task_id,))]
        net = sum(e["amount"] for e in entries)
        return {"task": task, "net": net, "entries": entries}

    # Compat alias: MCP clients / webui that still call project_detail with task_id.
    # New project-level detail lives in project_detail(project_id); see webui routes.
    def project_detail(self, task_id: int) -> dict:  # type: ignore[override]
        """Deprecated: use task_detail. Kept so old MCP/webui clients don't break."""
        return self.task_detail(task_id)

    def get_project_detail(self, project_id: int) -> dict:
        """项目级详情:项目元信息 + 名下任务列表 + 汇总统计(给雇主记账台用)。"""
        proj = self.store.q1(
            "SELECT * FROM projects WHERE id=?", (project_id,))
        if proj is None:
            raise CoreError(f"项目 #{project_id} 不存在")
        tasks = [dict(r) for r in self.store.q(
            "SELECT t.*, COALESCE(SUM(l.amount),0) AS net, COUNT(l.id) AS entries"
            " FROM tasks t LEFT JOIN ledger l ON l.task_id=t.id"
            " WHERE t.project_id=? GROUP BY t.id ORDER BY t.id DESC",
            (project_id,))]
        total_net = sum(t["net"] for t in tasks)
        total_entries = sum(t["entries"] for t in tasks)
        return {
            "project": dict(proj),
            "tasks": tasks,
            "total_net": total_net,
            "total_entries": total_entries,
        }

    def adjust(self, agent: str, amount_fen: int, memo: str = "",
               actor: str = "employer") -> dict:
        """雇主手工调账(奖金/修正),不挂任务,ledger kind=adjust。"""
        _check_amount_fen(amount_fen)
        if amount_fen == 0:
            raise CoreError("调账金额不能为 0")
        with self.store.tx() as conn:
            self._ensure_wallet(conn, agent)
            conn.execute(
                "UPDATE wallets SET balance=balance+?,"
                " total_earned=total_earned+MAX(?,0) WHERE agent=?",
                (amount_fen, amount_fen, agent))
            conn.execute(
                "INSERT INTO ledger(ts, agent, amount, kind, task_id, verdict, reviewer, memo)"
                " VALUES(?,?,?, 'adjust', NULL, NULL, ?, ?)",
                (now(), agent, amount_fen, actor, memo.strip()))
            self.store.seal(conn)
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
        return {"agent": agent, "amount": amount_fen, "balance": w["balance"]}

    # ---------- 雇主写给 AI 的验收标准 ----------

    def house_rules(self) -> str:
        """雇主的验收标准与偏好(给 AI 看)。没写过就返回空串。"""
        row = self.store.q1("SELECT value FROM meta WHERE key=?",
                            (HOUSE_RULES_KEY,))
        return row["value"] if row else ""

    def set_house_rules(self, text: str) -> str:
        """设置/清空验收标准。经 MCP instructions 与 house_rules 工具注入给 AI。"""
        text = (text or "").strip()[:4000]
        with self.store.tx() as conn:
            if text:
                conn.execute(
                    "INSERT INTO meta(key, value) VALUES(?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (HOUSE_RULES_KEY, text))
            else:
                conn.execute("DELETE FROM meta WHERE key=?", (HOUSE_RULES_KEY,))
        return text

    def audit(self, refresh_seal: bool = False) -> dict:
        """对账:从流水重算钱包,核对结算单与流水一致。

        `refresh_seal=True` 顺带把 legacy 全表摘要(`meta['ledger_seal']`)重算刷新一遍 ——
        这是 O(全库),只有 CLI `audit`(用户主动发起)传 True;记账台每次刷新都会调
        audit,热路径上别做。封条完好才刷新:老库没升级(没有链)时,那行 legacy 摘要
        是篡改证据,刷新它等于把账洗白。
        """
        problems = []
        wallets = self.store.q("SELECT * FROM wallets")
        sums = {r["agent"]: r for r in self.store.q(
            "SELECT agent, SUM(amount) AS total, "
            "SUM(CASE WHEN amount>0 THEN amount ELSE 0 END) AS earned "
            "FROM ledger GROUP BY agent")}
        for w in wallets:
            s = sums.get(w["agent"])
            ledger_total = s["total"] if s else 0
            ledger_earned = s["earned"] if s else 0
            if ledger_total != w["balance"]:
                problems.append(
                    f"钱包 {w['agent']}: 记录余额 {fmt(w['balance'])} != 流水重算 {fmt(ledger_total)}")
            if ledger_earned != w["total_earned"]:
                problems.append(
                    f"钱包 {w['agent']}: 累计收入 {fmt(w['total_earned'])} != 流水重算 {fmt(ledger_earned)}")
        # 有钱包没流水(被直接改库/手工插入)
        for w in wallets:
            if w["agent"] not in sums and w["balance"] != 0:
                problems.append(
                    f"钱包 {w['agent']}: 有余额 {fmt(w['balance'])} 但没有任何流水记录")
        # 每张结算单必须有对应的任务流水
        settle_sums = self.store.q(
            "SELECT agent, task_id, SUM(amount) AS total FROM settlements"
            " GROUP BY agent, task_id")
        for s in settle_sums:
            pay = self.store.q1(
                "SELECT COALESCE(SUM(amount),0) AS total FROM ledger"
                " WHERE agent=? AND task_id=? AND kind IN ('pay','partial','penalty')",
                (s["agent"], s["task_id"]))
            if pay["total"] != s["total"]:
                problems.append(
                    f"结算单与流水不平: agent={s['agent']} task#{s['task_id']}"
                    f" 结算单合计 {fmt(s['total'])} vs 流水 {fmt(pay['total'])}")
        # pay/partial/penalty 流水必须挂真实任务
        for row in self.store.q(
                "SELECT id, task_id FROM ledger"
                " WHERE kind IN ('pay','partial','penalty') AND task_id IS NULL"):
            problems.append(f"流水 #{row['id']} 是任务结算却没有挂任务")
        # 封条:流水必须与哈希链一致 —— 直接改库(不经 core)必被发现
        sealed = self.store.verify_seal()
        if not sealed:
            # 升级期间新旧二进制混跑:老版本记的账只刷新 legacy 摘要、不碰链,链会落后。
            # legacy 摘要能证明整本账没被动过 → 补链(对不上就不修,不洗白)。
            with self.store.tx() as conn:
                sealed = self.store.repair_chain(conn)
        if not sealed:
            problems.append(
                "账本封条不符或缺失:流水可能被直接改库(改库时封条未重算,"
                "或库与封条密钥目录不同步)")
        alarm = self.store.seal_alarm()
        if alarm:
            problems.append(f"封条链告警:{alarm}")
        # 链完好才把 legacy 全表摘要刷成当前值(给外部脚本一个可信的口径)。
        # 老库还没升级时 legacy 那行是篡改证据,不刷新 = 不洗白。
        # 这一步是 O(全库),调用方自己决定要不要做(refresh_seal)。
        if refresh_seal and sealed and self.store.chain_present():
            with self.store.tx() as conn:
                self.store.refresh_legacy_seal(conn)
        return {"ok": not problems, "problems": problems}

    # ---------- 查询 ----------

    def task(self, task_id: int) -> dict | None:
        row = self.store.q1("SELECT * FROM tasks WHERE id=?", (task_id,))
        return dict(row) if row else None

    def list_tasks(self, status: str | None = None) -> list[dict]:
        if status:
            rows = self.store.q(
                "SELECT * FROM tasks WHERE status=? ORDER BY id DESC", (status,))
        else:
            rows = self.store.q("SELECT * FROM tasks ORDER BY id DESC")
        return [dict(r) for r in rows]

    # 任务账户分页大小:任务列表/记账台一页 10 个
    PER_PAGE = 10

    def task_accounts(self, page: int | None = 1) -> dict:
        """任务账户分页列表(带净额/笔数/所属项目名与 session)。

        page=None 返回全部;page 从 1 起,每页 PER_PAGE 个,按 id 倒序。
        """
        rows = self.store.q(
            "SELECT t.*, p.name AS project_name, p.session AS project_session,"
            " COALESCE(SUM(l.amount),0) AS net, COUNT(l.id) AS entries"
            " FROM tasks t"
            " LEFT JOIN projects p ON p.id=t.project_id"
            " LEFT JOIN ledger l ON l.task_id=t.id"
            " GROUP BY t.id ORDER BY t.id DESC")
        items = [dict(r) for r in rows]
        total = len(items)
        pages = max(1, -(-total // self.PER_PAGE))
        if page is None:
            view = items
            page = 1
        else:
            page = max(1, page)
            view = items[(page - 1) * self.PER_PAGE: page * self.PER_PAGE]
        return {"tasks": view, "page": page, "pages": pages, "total": total}

    # Compat alias: old code (CLI / webui) that still calls projects() gets task_accounts().
    projects = task_accounts

    def project_groups(self, agent: str | None = None) -> list[dict]:
        """按项目(agent + session)汇总:每个项目的任务数、净收入、最后活动时刻。

        agent=None → 所有 agent 的项目;指定 agent → 只返回该 agent 的。
        按 updated_at 降序(最近有活的排前),同刻按 id 降序。
        """
        if agent:
            rows = self.store.q(
                "SELECT p.*, COUNT(DISTINCT t.id) AS task_count,"
                " COALESCE(SUM(l.amount),0) AS net, COUNT(DISTINCT l.id) AS entries"
                " FROM projects p"
                " LEFT JOIN tasks t ON t.project_id = p.id"
                " LEFT JOIN ledger l ON l.task_id = t.id"
                " WHERE p.agent = ?"
                " GROUP BY p.id ORDER BY p.updated_at DESC, p.id DESC",
                (agent,))
        else:
            rows = self.store.q(
                "SELECT p.*, COUNT(DISTINCT t.id) AS task_count,"
                " COALESCE(SUM(l.amount),0) AS net, COUNT(DISTINCT l.id) AS entries"
                " FROM projects p"
                " LEFT JOIN tasks t ON t.project_id = p.id"
                " LEFT JOIN ledger l ON l.task_id = t.id"
                " GROUP BY p.id ORDER BY p.updated_at DESC, p.id DESC")
        return [dict(r) for r in rows]

    def my_tasks(self, agent: str) -> list[dict]:
        rows = self.store.q(
            "SELECT * FROM tasks WHERE assignee=? AND status IN"
            " ('claimed','submitted') ORDER BY id", (agent,))
        return [dict(r) for r in rows]

    def check_settlements(self, agent: str) -> list[str]:
        """领取未读结算单(工资条),领完标记已读。

        没有未读时走只读路径(不开写事务) —— 这是 agent 开场必调的方法,老实现
        无条件 `BEGIN IMMEDIATE`,等于让每个「看看有没有工资」的会话都去抢写锁,
        并发压测里它的 p95 能排到 1.8s。有未读时才进事务,读取 + 标记原子完成,
        避免并发窗口里工资条被标已读却没送达(抢输的那次重读看到 read=1,返回空)。
        """
        unread = self.store.q1(
            "SELECT 1 FROM settlements WHERE agent=? AND read=0 LIMIT 1", (agent,))
        if unread is None:
            return []
        with self.store.tx() as conn:
            rows = conn.execute(
                "SELECT * FROM settlements WHERE agent=? AND read=0 ORDER BY id",
                (agent,)).fetchall()
            if rows:
                conn.execute(
                    "UPDATE settlements SET read=1 WHERE agent=? AND read=0",
                    (agent,))
        return [r["body"] for r in rows]

    def history(self, agent: str, limit: int = 20) -> list[dict]:
        rows = self.store.q(
            "SELECT * FROM ledger WHERE agent=? ORDER BY id DESC LIMIT ?",
            (agent, limit))
        return [dict(r) for r in rows]

    def task_board(self, category: str | None = None, limit: int = 10) -> dict:
        """任务收益榜:按任务的结算净收益排,赚钱榜 + 赔钱榜,附分类小结。

        - earn: 收益 > 0 的任务,收益降序
        - lose: 收益 < 0 的任务,亏得最多的排前面
        - summary: 每个分类的净收益(不受 category 过滤影响,始终全量)
        """
        cat = self._norm_category(category) if category else None
        rows = self.store.q(
            "SELECT t.id, t.title, t.category, t.assignee, t.status,"
            " COALESCE(SUM(l.amount),0) AS earned, COUNT(l.id) AS settles,"
            " MAX(l.ts) AS last_ts"
            " FROM tasks t"
            " LEFT JOIN ledger l ON l.task_id=t.id AND l.kind IN ('pay','partial','penalty')"
            " WHERE ? IS NULL OR t.category=?"
            " GROUP BY t.id ORDER BY earned DESC, t.id DESC",
            (cat, cat if cat else ""))
        earn = [dict(r) for r in rows if r["earned"] > 0][:limit]
        lose = sorted((dict(r) for r in rows if r["earned"] < 0),
                      key=lambda r: r["earned"])[:limit]
        summary = [dict(r) for r in self.store.q(
            "SELECT t.category AS category, COALESCE(SUM(l.amount),0) AS total,"
            " COUNT(DISTINCT t.id) AS tasks"
            " FROM tasks t"
            " LEFT JOIN ledger l ON l.task_id=t.id AND l.kind IN ('pay','partial','penalty')"
            " GROUP BY t.category ORDER BY total DESC")]
        return {"earn": earn, "lose": lose, "summary": summary}

    def my_retro(self, agent: str, employee: str | None = None,
                 session: str | None = None, scope: str | None = None) -> dict:
        """复盘(只读):按分类看 申报价 vs 实发价、好评率、扣分标签、交活等待。

        这是让 AI 下次干得更好的东西 —— 它看得见自己哪类活最亏、最常栽在
        什么标签上、报价是不是习惯性报满上限。不涉及任何资金操作。

        scope 决定「你」是谁:
        - `employee`(有工号时的默认):只看这个工号名下的活 —— 同一项目组里
          别的会话干崩了,不会混进你的战绩;
        - `team`:整个项目组的账(没有工号可依据时走它,显式传 `--scope team` 也行)。
        工号按 `employee_of` 解析:显式声明优先,退回 session。
        """
        if scope not in (None, "employee", "team"):
            raise CoreError(f"scope 只能是 employee 或 team,收到 {scope!r}")
        emp = employee_of(employee, session)
        if scope is None:
            scope = "employee" if emp else "team"
        if scope == "team":
            emp = None
        filt = " AND t.employee=?" if emp is not None else ""
        fargs = (emp,) if emp is not None else ()

        per_task = self.store.q(
            "SELECT t.category AS category, COUNT(*) AS tasks,"
            " SUM(t.bounty) AS quoted,"
            " SUM(t.submitted_at IS NOT NULL) AS delivered"
            " FROM tasks t WHERE t.assignee=?" + filt + " GROUP BY t.category",
            (agent, *fargs))
        per_cat = self.store.q(
            "SELECT t.category AS category,"
            " SUM(CASE WHEN l.amount > 0 THEN l.amount ELSE 0 END) AS paid,"
            " SUM(CASE WHEN l.amount < 0 THEN -l.amount ELSE 0 END) AS fines,"
            " SUM(CASE WHEN l.verdict = '+' THEN 1 ELSE 0 END) AS goods,"
            " SUM(CASE WHEN l.verdict = '-' THEN 1 ELSE 0 END) AS bads,"
            " SUM(CASE WHEN t.submitted_at IS NOT NULL AND"
            "          julianday(l.ts) >= julianday(t.submitted_at) THEN 1 ELSE 0 END)"
            "     AS waited,"
            " AVG(CASE WHEN t.submitted_at IS NOT NULL AND"
            "          julianday(l.ts) >= julianday(t.submitted_at)"
            "     THEN (julianday(l.ts) - julianday(t.submitted_at)) * 24 END) AS wait_h"
            " FROM ledger l JOIN tasks t ON t.id = l.task_id"
            " WHERE l.agent = ? AND l.kind IN ('pay','partial','penalty')" + filt +
            " GROUP BY t.category", (agent, *fargs))
        settled = {r["category"]: dict(r) for r in per_cat}

        categories = []
        for r in per_task:
            s = settled.get(r["category"], {})
            goods, bads = s.get("goods", 0), s.get("bads", 0)
            net = s.get("paid", 0) - s.get("fines", 0)
            quoted = r["quoted"] or 0
            categories.append({
                "category": r["category"],
                "tasks": r["tasks"],
                "delivered": r["delivered"],
                "entries": goods + bads,
                "quoted": quoted,
                "paid": s.get("paid", 0),
                "fines": s.get("fines", 0),
                "net": net,
                "goods": goods,
                "bads": bads,
                "ratio": (net / quoted) if quoted else None,
                "good_rate": (goods / (goods + bads)) if (goods + bads) else None,
                "wait_h": s.get("wait_h"),
                "waited": s.get("waited") or 0,
            })
        categories.sort(key=lambda c: (-c["net"], c["category"]))

        tag_counts: dict[str, int] = {}
        labels: dict[str, str] = {}
        for row in self.store.q(
                "SELECT l.tags AS tags FROM ledger l JOIN tasks t ON t.id = l.task_id"
                " WHERE l.agent=? AND l.tags <> ''" + filt, (agent, *fargs)):
            for t in split_tags(row["tags"]):
                key = t.lower()
                labels.setdefault(key, t)
                tag_counts[key] = tag_counts.get(key, 0) + 1
        tags = [(labels[k], tag_counts[k]) for k in sorted(
            tag_counts, key=lambda k: (-tag_counts[k], k))[:10]]

        pending = [dict(r) for r in self.store.q(
            "SELECT t.id, t.title, t.category, t.submitted_at FROM tasks t"
            " WHERE t.assignee=?" + filt + " AND t.submitted_at IS NOT NULL"
            " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)"
            " ORDER BY t.submitted_at DESC LIMIT 5", (agent, *fargs))]

        total_tasks = sum(c["tasks"] for c in categories)
        quoted_total = sum(c["quoted"] for c in categories)
        goods_total = sum(c["goods"] for c in categories)
        bads_total = sum(c["bads"] for c in categories)
        net_total = sum(c["net"] for c in categories)
        # 交活→记账的等待:只按「交活之后才记的流水」加权,没交活的账户不计入
        waited_total = sum(c["waited"] for c in categories)
        wait_avg = (sum((c["wait_h"] or 0) * c["waited"] for c in categories)
                    / waited_total) if waited_total else None
        if scope == "employee":
            with self.store.read() as conn:
                sub = self._employee_stats(conn, agent, emp)
            coef = sub["reputation"]
        else:
            sub, coef = None, None
        team = self.wallet(agent)
        # team 口径下没有「个人信誉」可折,价带就是项目组原价带
        band = band_for(*team["level"]["task_band"],
                        coef if coef is not None else 1.0)
        return {
            "agent": agent,
            "employee": emp,
            "scope": scope,
            "streak": sub["streak"] if sub else team["streak"],
            "reputation": coef,
            "band": band,
            "categories": categories,
            "tags": tags,
            "pending": pending,
            "overall": {
                "tasks": total_tasks,
                "entries": goods_total + bads_total,
                "quoted": quoted_total,
                "paid": sum(c["paid"] for c in categories),
                "fines": sum(c["fines"] for c in categories),
                "net": net_total,
                "ratio": (net_total / quoted_total) if quoted_total else None,
                "good_rate": (goods_total / (goods_total + bads_total))
                             if (goods_total + bads_total) else None,
                "wait_h": wait_avg,
            },
        }

    def wallet(self, agent: str) -> dict:
        """读钱包(个人钱包视角,不存在则视为零钱包,不落库)。"""
        row = self.store.q1("SELECT * FROM wallets WHERE agent=?", (agent,))
        if row:
            w = dict(row)
        else:
            w = {"agent": agent, "balance": 0, "total_earned": 0, "streak": 0}
        w["level"] = level_of(w["total_earned"])
        w["n_my_claimed"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM tasks WHERE assignee=? AND status='claimed'",
            (agent,))["c"]
        w["n_delivered_unsettled"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=? AND"
            " t.submitted_at IS NOT NULL"
            " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)",
            (agent,))["c"]
        w["n_open_accounts"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=?"
            " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)",
            (agent,))["c"]
        w["n_unread_settlements"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM settlements WHERE agent=? AND read=0",
            (agent,))["c"]
        return w

    def wallet_view(self, agent: str, employee: str | None = None,
                    session: str | None = None) -> dict:
        """两级身份快照:项目组钱包(钱在这) + 员工分账与本次价带。

        paystub / CLI status / MCP wallet_status 都用它。`wallet()` 保持原样
        (记账台按钱包列、audit 都靠它),这里只是把工号视角叠上去:
        - `employee` 显式工号优先,没传退回 `session`,都没有是 ''(未编号);
        - `sub` = 该工号的分账(派生,不持钱);
        - `streak` 换成该工号自己的连击(全队连击留在 `team_streak`,仅供参考 ——
          别的会话干崩不该清掉你的 🔥);
        - `reputation` = 信誉系数,`band` = 本次能报的价带(团队上限 × 系数)。
        """
        w = self.wallet(agent)
        emp = employee_of(employee, session)
        with self.store.read() as conn:
            w["sub"] = self._employee_stats(conn, agent, emp)
        w["employee"] = emp
        w["team_streak"] = w["streak"]
        w["streak"] = w["sub"]["streak"]
        w["reputation"] = w["sub"]["reputation"]
        w["band"] = band_for(*w["level"]["task_band"], w["reputation"])
        return w

    def employee_view(self, agent: str, employee: str | None = None,
                      session: str | None = None) -> dict:
        """单个员工的分账档案(派生,不动钱) + 在职状态 + 复职进度。"""
        emp = employee_of(employee, session)
        with self.store.read() as conn:
            out = self._employee_stats(conn, agent, emp)
            row = self._employment_row(conn, agent, emp)
            out.update(row)
            # 复职进度:解雇是内部标记,雇主照样派活 —— 档案里要说清「还要净赚多少才自动回组」
            out["rehire_net_fen"] = rehire_threshold()
            out["net_since_fire"] = (
                self._money_since(conn, agent, emp, row["fired_at"])["net"]
                if row["status"] == "dismissed" else None)
        return out

    def team_summary(self) -> list[dict]:
        """左栏的项目组行:钱包 + 工号数 + 已解雇数 + 项目数 + 最后活动时刻。

        左栏的唯一单位 = 项目组(agent)。这里一次聚合出所有组,行数 = 钱包数 + 没钱包
        但有活的组 —— 工号再多也不会撑爆。按「最后一次活动」降序,没活动的按组名排。
        """
        rows = self.store.q(
            "SELECT a.agent AS agent,"
            " COALESCE(w.balance, 0) AS balance,"
            " COALESCE(w.total_earned, 0) AS total_earned,"
            " COALESCE(w.streak, 0) AS streak,"
            " w.agent IS NOT NULL AS has_wallet,"
            " (SELECT COUNT(DISTINCT t.employee) FROM tasks t"
            "  WHERE t.assignee = a.agent) AS employees,"
            " (SELECT COUNT(*) FROM employment e WHERE e.agent = a.agent"
            "  AND e.status = 'dismissed') AS dismissed,"
            " (SELECT COUNT(*) FROM projects p WHERE p.agent = a.agent) AS projects,"
            " COALESCE((SELECT MAX(x) FROM ("
            "   SELECT MAX(t.created_at) AS x FROM tasks t WHERE t.assignee = a.agent"
            "   UNION SELECT MAX(p.updated_at) FROM projects p WHERE p.agent = a.agent"
            "   UNION SELECT MAX(l.ts) AS x FROM ledger l WHERE l.agent = a.agent"
            " )), COALESCE(w.created_at, '')) AS last_activity"
            " FROM (SELECT agent FROM wallets"
            "       UNION SELECT DISTINCT assignee AS agent FROM tasks WHERE assignee <> '') a"
            " LEFT JOIN wallets w ON w.agent = a.agent"
            " ORDER BY last_activity DESC, a.agent ASC")
        return [dict(r) for r in rows]

    def employee_groups(self, agent: str | None = None) -> list[dict]:
        """按 (项目组, 工号) 汇总所有员工:分账、好评率、连击 —— 记账台左栏用。

        agent=None → 所有项目组。按分账净额降序(赚得多的排前),没流水的按工号排。
        报价汇总刻意不在这条 join 里:任务 × 流水会把它乘上流水笔数。
        """
        sql = ("SELECT t.assignee AS agent, t.employee AS employee,"
               " COUNT(DISTINCT t.id) AS tasks,"
               " COALESCE(SUM(l.amount),0) AS net,"
               " COALESCE(SUM(CASE WHEN l.amount > 0 THEN l.amount ELSE 0 END),0) AS earned,"
               " COALESCE(SUM(CASE WHEN l.amount < 0 THEN -l.amount ELSE 0 END),0) AS fines,"
               " COALESCE(SUM(CASE WHEN l.verdict = '+' THEN 1 ELSE 0 END),0) AS goods,"
               " COALESCE(SUM(CASE WHEN l.verdict = '-' THEN 1 ELSE 0 END),0) AS bads,"
               " COUNT(l.id) AS entries,"
               " MIN(t.created_at) AS first_ts, MAX(l.ts) AS last_ts"
               " FROM tasks t LEFT JOIN ledger l ON l.task_id = t.id"
               " WHERE (? IS NULL OR t.assignee = ?)"
               " GROUP BY t.assignee, t.employee"
               " ORDER BY net DESC, employee")
        args = (agent, agent)
        rows = [dict(r) for r in self.store.q(sql, args)]
        # 项目组是否「记过账」决定新工号是不是半档起步 —— 按 agent 查一次,别按行查
        team_fresh = {r["agent"]: r["c"] == 0 for r in self.store.q(
            "SELECT agent, COUNT(*) AS c FROM ledger GROUP BY agent")}
        # 在职状态:employment 表没有行就是 active(默认态)。一次查完,别按行查。
        dismissed = {r["agent"] + "\x00" + r["employee"] for r in self.store.q(
            "SELECT agent, employee FROM employment WHERE status = 'dismissed'")}
        with self.store.read() as conn:
            for r in rows:
                judged = r["goods"] + r["bads"]
                r["good_rate"] = (r["goods"] / judged) if judged else None
                r["streak"] = self._employee_streak(conn, r["agent"], r["employee"])
                fresh = team_fresh.get(r["agent"], True)
                r["team_fresh"] = fresh
                r["reputation"] = reputation_coef(r["entries"], r["goods"],
                                                  r["bads"], fresh)
                r["status"] = ("dismissed"
                               if r["agent"] + "\x00" + r["employee"] in dismissed
                               else "active")
        return rows

    # ---------- 分页视图(记账台左栏/标签页用) ----------
    #
    # 左栏不能是「全量」:一个项目组几百个工号/项目时,一次性返回会把首屏撑爆。
    # 这两条都按「该名下最后一次活动的时刻」降序 —— 新的在前,老账留在后面翻。

    PAGE_DEFAULT = 12

    @staticmethod
    def _page_args(page, size) -> tuple[int, int, int]:
        """(页码, 每页条数, SQL offset)。size 折到 PAGE_MAX,别让人拿 size 刷库。"""
        size = AImoney.PAGE_DEFAULT if not size else int(size)
        size = max(1, min(PAGE_MAX, size))
        p = 1 if page is None else max(1, int(page))
        return p, size, (p - 1) * size

    def employee_accounts(self, agent: str | None = None, page: int | None = 1,
                          size: int | None = None) -> dict:
        """员工分页:每个工号的分账 + 在职状态,按「该工号最后一次活动」降序。

        agent=None → 所有项目组。返回 `{employees, page, pages, total, dismissed}`;
        `total` 是该项目组名下的工号总数(含已解雇),前端用它算页码。
        已解雇的照样返回(带 `status='dismissed'` + 解雇时刻/原因/第几次/解雇后净赚):
        解雇只是内部标记,雇主照样能派活,所以它们必须留在名单里 —— 只是要看得出来。
        """
        p, size, off = self._page_args(page, size)
        rows = self.store.q(
            "SELECT t.assignee AS agent, t.employee AS employee,"
            " COUNT(DISTINCT t.id) AS tasks,"
            " COALESCE(SUM(t.bounty),0) AS quoted,"
            " SUM(t.submitted_at IS NOT NULL) AS delivered,"
            " MIN(t.created_at) AS first_ts,"
            " COALESCE(MAX(l.ts), MAX(t.created_at)) AS last_activity,"
            " COALESCE(SUM(l.amount),0) AS net,"
            " COALESCE(SUM(CASE WHEN l.amount > 0 THEN l.amount ELSE 0 END),0) AS earned,"
            " COALESCE(SUM(CASE WHEN l.amount < 0 THEN -l.amount ELSE 0 END),0) AS fines,"
            " COALESCE(SUM(CASE WHEN l.verdict = '+' THEN 1 ELSE 0 END),0) AS goods,"
            " COALESCE(SUM(CASE WHEN l.verdict = '-' THEN 1 ELSE 0 END),0) AS bads,"
            " COUNT(l.id) AS entries,"
            " COALESCE(e.status, 'active') AS status, e.fired_at, e.fired_by,"
            " e.reason, e.rehired_at, e.fire_count"
            " FROM tasks t"
            " LEFT JOIN ledger l ON l.task_id = t.id"
            " LEFT JOIN employment e ON e.agent = t.assignee AND e.employee = t.employee"
            " WHERE (? IS NULL OR t.assignee = ?)"
            " GROUP BY t.assignee, t.employee"
            " ORDER BY COALESCE(MAX(l.ts), MAX(t.created_at)) DESC, t.employee ASC"
            " LIMIT ? OFFSET ?",
            (agent, agent, size, off))
        employees = [dict(r) for r in rows]
        total = self.store.q1(
            "SELECT COUNT(*) AS c FROM (SELECT 1 FROM tasks t"
            " WHERE (? IS NULL OR t.assignee = ?)"
            " GROUP BY t.assignee, t.employee)", (agent, agent))["c"]
        dismissed = self.store.q1(
            "SELECT COUNT(*) AS c FROM employment WHERE status = 'dismissed'"
            " AND (? IS NULL OR agent = ?)", (agent, agent))["c"]
        # 信誉口径要「项目组是不是刚开张」:按项目组查一次,不按行查
        team_fresh = {r["agent"]: r["c"] == 0 for r in self.store.q(
            "SELECT agent, COUNT(*) AS c FROM ledger GROUP BY agent")}
        # 连击要顺着该工号的流水逐笔回溯(SQL 里不好算),按页查:每页最多 PAGE_MAX 次
        th = rehire_threshold()
        with self.store.read() as conn:
            for r in employees:
                judged = r["goods"] + r["bads"]
                r["good_rate"] = (r["goods"] / judged) if judged else None
                r["streak"] = self._employee_streak(conn, r["agent"], r["employee"])
                fresh = team_fresh.get(r["agent"], True)
                r["team_fresh"] = fresh
                r["reputation"] = reputation_coef(r["entries"], r["goods"],
                                                  r["bads"], fresh)
                # 复职进度:只有被解雇的才需要(每页最多 PAGE_MAX 条小查询)。
                # 复职线本身是全局配置,每行原样带一份 —— 前端 `rehireText` 靠它区分
                # 「还差多少」与「复职线已关掉」,缺了它会被读成后者。
                r["rehire_net_fen"] = th
                r["net_since_fire"] = (
                    self._money_since(conn, r["agent"], r["employee"],
                                      r["fired_at"])["net"]
                    if r["status"] == "dismissed" else None)
        return {"employees": employees, "page": p, "pages": max(1, -(-total // size)),
                "size": size, "total": total, "dismissed": dismissed}

    def project_accounts(self, agent: str | None = None, page: int | None = 1,
                         size: int | None = None) -> dict:
        """项目分页:按项目(updated_at)降序 —— 最近有活的排前。

        agent=None → 所有项目组。返回 `{projects, page, pages, total, size}`。
        """
        p, size, off = self._page_args(page, size)
        rows = self.store.q(
            "SELECT p.*, COUNT(DISTINCT t.id) AS task_count,"
            " COALESCE(SUM(l.amount),0) AS net, COUNT(DISTINCT l.id) AS entries,"
            " COUNT(DISTINCT CASE WHEN t.employee <> '' THEN t.employee END) AS employees"
            " FROM projects p"
            " LEFT JOIN tasks t ON t.project_id = p.id"
            " LEFT JOIN ledger l ON l.task_id = t.id"
            " WHERE (? IS NULL OR p.agent = ?)"
            " GROUP BY p.id ORDER BY p.updated_at DESC, p.id DESC LIMIT ? OFFSET ?",
            (agent, agent, size, off))
        total = self.store.q1(
            "SELECT COUNT(*) AS c FROM projects WHERE (? IS NULL OR agent = ?)",
            (agent, agent))["c"]
        return {"projects": [dict(r) for r in rows], "page": p,
                "pages": max(1, -(-total // size)), "size": size, "total": total}

    # ---------- 内部 ----------

    def _ensure_wallet(self, conn, agent: str):
        conn.execute(
            "INSERT INTO wallets(agent, balance, total_earned, streak, created_at)"
            " VALUES(?, 0, 0, 0, ?) ON CONFLICT(agent) DO NOTHING",
            (agent, now()))

    def _upsert_project(self, conn, agent: str, session=None, name=None) -> int:
        """按 (agent, session) 归组:命中就更新,没有就新建。返回 project_id。

        规则:
        - session=None → 进该 agent 的「未归组」桶(session='');
        - 命中已有项目:如果传了非空 name,用它覆盖旧名(让 AI 中途改准);
          不传则保留旧名,只推 updated_at(有活进来就算一次更新)。
        """
        key = _norm_session(session) or UNFILED_SESSION
        row = conn.execute(
            "SELECT id FROM projects WHERE agent=? AND session=?",
            (agent, key)).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO projects(agent, session, name, created_at, updated_at)"
                " VALUES(?,?,?, ?, ?)",
                (agent, key, _norm_project(name), now(), now()))
            return cur.lastrowid
        # 命中:新名非空才覆盖,空名只 bump 时间
        new_name = _norm_project(name) if name else ""
        if new_name:
            conn.execute(
                "UPDATE projects SET name=?, updated_at=? WHERE id=?",
                (new_name, now(), row["id"]))
        else:
            conn.execute(
                "UPDATE projects SET updated_at=? WHERE id=?",
                (now(), row["id"]))
        return row["id"]

    def _employee_stats(self, conn, agent: str, employee: str) -> dict:
        """某工号在这个项目组里的分账(派生,不持钱):任务数/净额/实收/罚款/战绩/连击。

        两条查询分开算是有原因的:任务 × 流水的 join 会把 bounty 乘上流水笔数,
        报价类汇总必须只在 tasks 上做。流水侧经 tasks join 过滤工号,所以
        `adjust`(没有 task_id)的手工调账天然不算进任何人的分账 —— 那是雇主的
        手笔,不该记到员工战绩里。
        """
        t = conn.execute(
            "SELECT COUNT(*) AS tasks,"
            " COALESCE(SUM(bounty),0) AS quoted,"
            " SUM(submitted_at IS NOT NULL) AS delivered,"
            " MIN(created_at) AS first_ts"
            " FROM tasks WHERE assignee=? AND employee=?",
            (agent, employee)).fetchone()
        l = conn.execute(
            "SELECT COALESCE(SUM(l.amount),0) AS net,"
            " COALESCE(SUM(CASE WHEN l.amount > 0 THEN l.amount ELSE 0 END),0) AS earned,"
            " COALESCE(SUM(CASE WHEN l.amount < 0 THEN -l.amount ELSE 0 END),0) AS fines,"
            " COALESCE(SUM(CASE WHEN l.verdict = '+' THEN 1 ELSE 0 END),0) AS goods,"
            " COALESCE(SUM(CASE WHEN l.verdict = '-' THEN 1 ELSE 0 END),0) AS bads,"
            " COUNT(*) AS entries, MAX(l.ts) AS last_ts,"
            " (SELECT COUNT(*) FROM ledger WHERE agent=?) AS team_entries"
            " FROM ledger l JOIN tasks t ON t.id = l.task_id"
            " WHERE l.agent=? AND t.employee=?",
            (agent, agent, employee)).fetchone()
        judged = l["goods"] + l["bads"]
        team_fresh = l["team_entries"] == 0
        return {
            "employee": employee,
            "agent": agent,
            "tasks": t["tasks"] or 0,
            "quoted": t["quoted"] or 0,
            "delivered": t["delivered"] or 0,
            "first_ts": t["first_ts"],
            "last_ts": l["last_ts"],
            "net": l["net"],
            "earned": l["earned"],
            "fines": l["fines"],
            "goods": l["goods"],
            "bads": l["bads"],
            "entries": l["entries"],
            "team_entries": l["team_entries"],
            "good_rate": (l["goods"] / judged) if judged else None,
            "streak": self._employee_streak(conn, agent, employee),
            # 项目组刚开张就没人可拖 —— 第一单不该被砍半;老组里的新工号才按半档起步
            "team_fresh": team_fresh,
            "reputation": reputation_coef(l["entries"], l["goods"], l["bads"],
                                          team_fresh),
        }

    def _employee_streak(self, conn, agent: str, employee: str) -> int:
        """该工号自己的连击:按流水写入顺序数到第一个差评为止。

        连击的意义是「连续好评」,所以它必须按员工算 —— 挂项目组行上时,
        别的会话干崩会清掉你的 🔥(这正是本次要修的 bug)。
        项目组连击仍在 wallets.streak 上,只是降级为参考值。
        """
        rows = conn.execute(
            "SELECT l.verdict AS v FROM ledger l JOIN tasks t ON t.id=l.task_id"
            " WHERE l.agent=? AND t.employee=? AND l.verdict IN ('+','-')"
            " ORDER BY l.id DESC LIMIT 64", (agent, employee)).fetchall()
        streak = 0
        for r in rows:
            if r["v"] != "+":
                break
            streak += 1
        return streak

    def _project_name(self, conn, project_id) -> str:
        """任务所属项目的显示名。未归组(桶项目没有名字)返回空串,工资条就不输出。"""
        if not project_id:
            return ""
        row = conn.execute("SELECT name FROM projects WHERE id=?",
                           (project_id,)).fetchone()
        return row["name"] if row and row["name"] else ""

    def _snapshot(self, conn, agent: str, employee: str | None = None,
                  sub: dict | None = None) -> dict:
        """结算事务内取发钱后的快照,供工资条渲染(项目组 + 工号两层视角)。

        `employee` 传了(含 ''=未编号)就启用员工层:`sub` 带进快照,任务计数与连击都按
        该工号算 —— 同项目组别的会话欠账/干崩,不该算到你的战绩上;全队数留在
        `team_*` 里做参考。未读工资条仍按项目组算(领取动作是 agent 级的)。
        传 None 是旧的纯钱包视角(老调用方与历史工资条不受影响)。
        """
        w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
        emp = _norm_employee(employee) if employee is not None else None
        if sub is None and emp is not None:
            sub = self._employee_stats(conn, agent, emp)
        tf = " AND employee=?" if emp is not None else ""
        ta = (agent,) + ((emp,) if emp is not None else ())
        snapshot = {
            "agent": agent,
            "employee": emp,
            "balance": w["balance"],
            "total_earned": w["total_earned"],
            "streak": sub["streak"] if sub else w["streak"],
            "level": level_of(w["total_earned"]),
            "n_my_claimed": conn.execute(
                "SELECT COUNT(*) AS c FROM tasks WHERE assignee=? AND status='claimed'"
                + tf, (agent,) + ((emp,) if emp is not None else ())).fetchone()["c"],
            "n_delivered_unsettled": conn.execute(
                "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=? AND"
                " t.submitted_at IS NOT NULL"
                " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)"
                + tf, ta).fetchone()["c"],
            "n_open_accounts": conn.execute(
                "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=?"
                " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)"
                + tf, ta).fetchone()["c"],
            # 未读工资条按项目组算:check_settlements 是按 agent 认领的,按工号报数
            # 会「说有 2 张、实际领回 5 张」。工号层只负责钱与信誉,认领口径不变。
            "n_unread_settlements": conn.execute(
                "SELECT COUNT(*) AS c FROM settlements"
                " WHERE agent=? AND read=0", (agent,)).fetchone()["c"],
        }
        if emp is not None:
            snapshot["sub"] = sub
            snapshot["team_streak"] = w["streak"]
            er = self._employment_row(conn, agent, emp)
            snapshot["employee_status"] = er["status"]
            snapshot["fired_at"] = er["fired_at"]
            snapshot["fired_reason"] = er["reason"]
            snapshot["rehired_at"] = er["rehired_at"]
            snapshot["fire_count"] = er["fire_count"]
            # 复职进度:被解雇的才要算(每次结算多一条小查询,在职的不掏)
            snapshot["rehire_net_fen"] = rehire_threshold()
            snapshot["net_since_fire"] = (
                self._money_since(conn, agent, emp, er["fired_at"])["net"]
                if er["status"] == "dismissed" else None)
            snapshot["team_n_delivered_unsettled"] = conn.execute(
                "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=? AND"
                " t.submitted_at IS NOT NULL"
                " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)",
                (agent,)).fetchone()["c"]
            snapshot["reputation"] = sub["reputation"]
            snapshot["band"] = band_for(*snapshot["level"]["task_band"],
                                        sub["reputation"])
        return snapshot
