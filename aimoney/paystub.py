"""工资条渲染:状态行 + 员工分账行 + 动态激励提示。

只在「结算时刻」输出 —— 结算单生成时渲染一次存库,agent 通过
check_settlements / wallet_status 领取;不做逐次注入,避免刷屏。
两级身份:`s["sub"]`(该工号的分账)有就摆员工层,没有就退成旧的纯钱包视角 ——
历史结算单存的是渲染好的正文,所以新参数一律带默认值,旧库原样发放。
"""
from __future__ import annotations

from .identity import REPUTATION_FRESH, reputation_coef
from .money import fmt

VERDICT_LABELS = {
    "+": "好评 ✅",
    "-": "差评 ❌",
    # 旧账本遗留值
    "accept": "通过 ✅",
    "partial": "部分通过 ◐",
    "reject": "打回 ❌",
}


def _mood(balance: int) -> str:
    if balance < 0:
        return "负债中⚠️"
    if balance < 10000:      # < $100
        return "手头紧"
    if balance < 100000:     # < $1,000
        return "小有积蓄"
    return "荷包满满"


def _fire(streak: int) -> str:
    if streak >= 5:
        return f" 🔥🔥x{streak}"
    if streak >= 2:
        return f" 🔥x{streak}"
    return ""


def state_line(s: dict) -> str:
    """[💰 工资条] 项目组 | 余额 | 连击 | 累计 | 升级进度(总账那一层)。

    连击是「本次视角」的:有员工层时它是该工号自己的连击,全队连击只在
    `team_streak` 上(两者不同时标一句,免得 AI 以为队友把它断了)。
    """
    lvl = s["level"]
    if lvl["maxed"]:
        progress = "已满级 👑"
    else:
        progress = f"距下一级还差 {fmt(lvl['missing'])}"
    team = s.get("team_streak")
    team_note = "" if team is None or team == s["streak"] else f"(全队 {team})"
    return (
        f"[💰 工资条] 项目组: {s['agent']} · {lvl['title']}"
        f" | 余额: {fmt(s['balance'])} ({_mood(s['balance'])})"
        f" | 连击: {s['streak']}{_fire(s['streak'])}{team_note}"
        f" | 累计收入: {fmt(s['total_earned'])}"
        f" | {progress}"
    )


def fired_block(s: dict, employee: str | None = None) -> str | None:
    """该工号已被解雇时的醒目一行(人事状态,不是钱)。

    没有员工层(sub 为 None)就返回 None —— 解雇是「工位」级别的事实,
    项目组视角不需要它(全队不会因为一个人被开掉而停摆)。

    这行必须说清两件事:解雇只是内部标记,雇主照样能派活;放人是自动的 ——
    解雇后净赚够复职线就回组,顺便报「还差多少」,让打工人知道自己离回来还有多远。
    """
    if s.get("sub") is None:
        return None
    if s.get("employee_status") != "dismissed":
        return None
    emp = employee if employee is not None else (s.get("employee") or "")
    reason = s.get("fired_reason") or "未写原因"
    th = s.get("rehire_net_fen")
    got = s.get("net_since_fire")
    line = (f"🚪 你已被解雇({emp or '未编号'} · {s.get('fired_at') or '?'} · {reason}):"
            "这是 aimoney 的内部标记,账目原样保留,雇主照样能给你派活")
    if th:
        gap = max(0, th - (got or 0))
        line += (f";解雇后净赚够 {fmt(th)} 就自动回组"
                 f"(已净赚 {fmt(got or 0)},还差 {fmt(gap)})")
    else:
        line += ";复职线已关掉,只有雇主手动 reinstate 能放人"
    return line


def employee_line(s: dict, employee: str | None = None,
                  sub: dict | None = None) -> str | None:
    """[👤 工号] 该员工在项目组里的分账:净额 / 好评率 / 信誉 / 本次价带。

    没有员工层(快照里没有 `sub`,也没传 `sub`)就返回 None —— 旧快照与旧工资条
    的渲染结果不变。`employee` / `sub` 是给没走 `wallet_view` / `_snapshot` 的
    调用方显式注入用的。
    """
    sub = sub or s.get("sub")
    if not sub:
        return None
    emp = employee if employee is not None else (s.get("employee") or "")
    coef = s.get("reputation") or sub.get("reputation")
    if coef is None:
        coef = reputation_coef(sub["entries"], sub["goods"], sub["bads"],
                               bool(sub.get("team_fresh")))
    dismissed = s.get("employee_status") == "dismissed"
    parts = [
        f"[👤 工号] {emp or '未编号'}{' 🚪已解雇' if dismissed else ''}",
        f"分账: {fmt(sub['net'])}(实收 {fmt(sub['earned'])} · 罚款 {fmt(sub['fines'])})",
        f"{sub['tasks']} 个账户",
    ]
    parts.append(f"好评率 {_pct(sub['good_rate'])}({sub['goods']}+/{sub['bads']}−)"
                 if sub["entries"] else "还没战绩")
    parts.append(f"信誉 {coef:.2f}")
    band = s.get("band")
    if band:
        parts.append(f"本次价带 {fmt(band[0])}-{fmt(band[1])}")
    return " · ".join(parts)


def tips(s: dict) -> list[str]:
    """动态催工/激励语,按优先级最多取 2 条。

    口径全部走「账户上有没有流水」:已交活未记账 → 催雇主;未交活 → 催 finish_work。
    status 不参与(任务状态不再流转,账户才是事实)。
    """
    out: list[str] = []
    if s["balance"] < 0:
        out.append("负债状态下优先开工还债,干砸会罚更多!")
    pending = s.get("n_delivered_unsettled", 0)
    if pending:
        out.append(f"已交活 {pending} 个账户还没记账 —— 提醒雇主 settle,没记就没钱!")
    working = max(s.get("n_open_accounts", 0) - pending, 0)
    if len(out) < 2 and working:
        out.append(f"手上还有 {working} 个活没交 —— 干完调 finish_work 写下自述!")
    if len(out) < 2 and s["n_unread_settlements"]:
        out.append(f"有 {s['n_unread_settlements']} 张工资条未读,调 check_settlements 领取!")
    if len(out) < 2 and s["streak"] >= 2:
        out.append(f"🔥 连击 x{s['streak']},好评手感正旺,别砸了!")
    coef = s.get("reputation")
    if len(out) < 2 and coef is not None and coef < REPUTATION_FRESH:
        out.append(f"信誉 {coef:.2f}(好评率偏低)—— 报价往价带下沿靠、别报满上限,"
                   "先把手上的活干干净!")
    lvl = s["level"]
    if len(out) < 2 and not lvl["maxed"] and lvl["missing"] <= lvl["next"] * 15 // 100:
        out.append(f"再赚 {fmt(lvl['missing'])} 就晋升下一级了,冲!")
    if not out:
        out.append("没有未结的账 —— 接新活先调 start_work 登记,干完调 finish_work 交活!")
    return out[:2]


def _tip_lines(s: dict) -> str:
    return "\n".join(f"[💡 提示] {t}" for t in tips(s))


def render_status(s: dict) -> str:
    """wallet_status / CLI status 用:状态行 + 员工分账行 + 提示(不带结算头)。"""
    lines = [state_line(s)]
    fired = fired_block(s)
    if fired:
        lines.append(fired)
    emp = employee_line(s)
    if emp:
        lines.append(emp)
    lines.append(_tip_lines(s))
    return "\n".join(lines)


def _quote_cmp(bounty: int, amount: int) -> str:
    """报价 vs 实发的校准信号 —— 让 AI 学会下次报多少合适。"""
    if bounty <= 0:
        return ""
    pct = round((amount - bounty) / bounty * 100)
    if pct == 0:
        return "与申报持平,报价准"
    if pct > 0:
        return f"比申报多给 {pct}% —— 活儿干得值,下次敢报更高"
    return f"比申报少 {abs(pct)}% —— 活儿估高了,下次报低点或干细点"


def _pct(v) -> str:
    return "—" if v is None else f"{v * 100:.0f}%"


def _hours(v) -> str:
    """0 也是真实观测值(交活后立刻记账),只有没测到才显示 —。"""
    return "—" if v is None else f"{v:.1f}h"


def render_retro(r: dict) -> str:
    """复盘全文(CLI `retro` / MCP `my_retro` 共用)。

    按分类摆出 申报价 vs 实收、好评率、扣分标签 —— 这是 AI 调 next 报价的依据。
    `scope` 说明统计口径是「这个工号」还是「整个项目组」。
    """
    if not r["categories"]:
        emp = r.get("employee") or "未编号"
        return (f"还没有属于你的任务记录 —— 工号 {emp}。先 start_work 开工,"
                "干完 finish_work 交活。")
    o = r["overall"]
    sign = "+" if o["net"] >= 0 else ""
    who = (f"{r['agent']} / 工号 {r.get('employee') or '未编号'}"
           if r.get("scope") == "employee" else f"{r['agent']}(项目组全队)")
    lines = [f"🔎 复盘 {who}:{o['tasks']} 个账户 · {o['entries']} 笔记账",
             f"   申报 {fmt(o['quoted'])} → 实收 {sign}{fmt(o['net'])}"
             f"(实收/申报 {_pct(o['ratio'])}) · 好评率 {_pct(o['good_rate'])}"
             f" · 交活后平均等 {_hours(o['wait_h'])} 才结到钱"]
    band = r.get("band")
    if band:
        lo, hi = band
        cred = (f"信誉 {r['reputation']:.2f} · "
                if r.get("reputation") is not None else "")
        lines.append(f"   {cred}连击 {r.get('streak', 0)}"
                     f" · 下次可报价 {fmt(lo)}-{fmt(hi)}")
    lines.append("\n按分类:")
    for c in r["categories"]:
        cs = "+" if c["net"] >= 0 else ""
        extra = f" · {c['goods']}+/{c['bads']}−" if c["entries"] else ""
        lines.append(f"  [{c['category']}] {c['tasks']} 个活(已交 {c['delivered']})"
                     f" · 报 {fmt(c['quoted'])} → 实收 {cs}{fmt(c['net'])}"
                     f"({_pct(c['ratio'])}){extra}")
    if r["tags"]:
        lines.append("\n最常出现的评语标签: " + " · ".join(
            f"{label}×{n}" for label, n in r["tags"]))
    if r["pending"]:
        lines.append("\n已交活但还没记账(催雇主): " + " · ".join(
            f"#{p['id']}「{p['title']}」" for p in r["pending"]))
    return "\n".join(lines)


def render_settlement(s: dict, task: dict, amount: int,
                      note: str, reviewer: str,
                      net: int | None = None, entries: int | None = None,
                      tags: list[str] | None = None,
                      project_name: str | None = None,
                      employee: str | None = None,
                      sub: dict | None = None,
                      employment_note: str | None = None) -> str:
    """结算单全文(生成后存库,AI 领取时原样展示)。

    记账式:amount > 0 是挣到的工资,amount < 0 是扣掉的罚款;
    net/entries 是记账后该任务账户的净额与笔数(流水账,可反复记)。
    tags 是雇主选的结构化评语标签;project_name 是该任务所属项目(会话分组)的
    显示名 —— 未归组时为空,不输出。employee/sub 是员工分账层(该工号名下的账与
    信誉),缺省读快照里的同名键,没有就不输出。employment_note 是本次记账带来的
    人事状态变化整行(解雇 / 自动复职,core._employment_transition 给的,自带
    [🚪]/[🔓] 前缀),非空就紧跟核算行输出 —— 新参数都带默认值,旧库历史原样渲染。
    """
    title = task.get("title", f"#{task.get('id')}")
    cat = task.get("category") or "其他"
    head = f"--- 结算单 · [{cat}] 「{title}」 ---"
    lines = [head, state_line(s)]
    if project_name:
        lines.append(f"[📁 项目] 「{project_name}」")
    emp = employee_line(s, employee=employee, sub=sub)
    if emp:
        lines.append(emp)
    if amount < 0:
        settle_line = f"核算: −{fmt(-amount)}(罚款 · 干砸了) · 结算人: {reviewer}"
    else:
        settle_line = f"核算: +{fmt(amount)}(工资 · 干好了) · 结算人: {reviewer}"
    if note:
        settle_line += f" · 雇主评语: {note}"
    lines.append(settle_line)
    if employment_note:
        lines.append(employment_note)
    if tags:
        lines.append("[🏷 标签] " + " · ".join(tags))
    if amount > 0 and task.get("bounty"):
        cmp = _quote_cmp(task["bounty"], amount)
        if cmp:
            lines.append(f"[⚖️ 报价] 申报 {fmt(task['bounty'])} · 实发 {fmt(amount)}"
                         f" · {cmp}")
    if net is not None:
        tail = f"[📒 任务账户] 净额: {fmt(net)}"
        if entries is not None:
            tail += f" · 已记 {entries} 笔"
        lines.append(tail)
    lines.append(_tip_lines(s))
    return "\n".join(lines)
