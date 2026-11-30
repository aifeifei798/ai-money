"""工资条渲染:状态行 + 动态激励提示。

只在「结算时刻」输出 —— 结算单生成时渲染一次存库,agent 通过
check_settlements / wallet_status 领取;不做逐次注入,避免刷屏。
个人钱包视角:没有"全公司排名",只有自己的钱、连击和升级进度。
"""
from __future__ import annotations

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
    """[💰 工资条] 身份 | 余额 | 连击 | 累计 | 升级进度"""
    lvl = s["level"]
    if lvl["maxed"]:
        progress = "已满级 👑"
    else:
        progress = f"距下一级还差 {fmt(lvl['missing'])}"
    return (
        f"[💰 工资条] 身份: {s['agent']} · {lvl['title']}"
        f" | 余额: {fmt(s['balance'])} ({_mood(s['balance'])})"
        f" | 连击: {s['streak']}{_fire(s['streak'])}"
        f" | 累计收入: {fmt(s['total_earned'])}"
        f" | {progress}"
    )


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
    lvl = s["level"]
    if len(out) < 2 and not lvl["maxed"] and lvl["missing"] <= lvl["next"] * 15 // 100:
        out.append(f"再赚 {fmt(lvl['missing'])} 就晋升下一级了,冲!")
    if not out:
        out.append("没有未结的账 —— 接新活先调 start_work 登记,干完调 finish_work 交活!")
    return out[:2]


def _tip_lines(s: dict) -> str:
    return "\n".join(f"[💡 提示] {t}" for t in tips(s))


def render_status(s: dict) -> str:
    """wallet_status / CLI status 用:状态行 + 提示(不带结算头)。"""
    return "\n".join([state_line(s), _tip_lines(s)])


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
    """个人复盘全文(CLI `retro` / MCP `my_retro` 共用)。

    按分类摆出 申报价 vs 实收、好评率、扣分标签 —— 这是 AI 调 next 报价的依据。
    """
    if not r["categories"]:
        return ("还没有属于你的任务记录 —— 先 start_work 开工,干完 finish_work 交活。")
    o = r["overall"]
    sign = "+" if o["net"] >= 0 else ""
    lines = [f"🔎 复盘 {r['agent']}:{o['tasks']} 个账户 · {o['entries']} 笔记账",
             f"   申报 {fmt(o['quoted'])} → 实收 {sign}{fmt(o['net'])}"
             f"(实收/申报 {_pct(o['ratio'])}) · 好评率 {_pct(o['good_rate'])}"
             f" · 交活后平均等 {_hours(o['wait_h'])} 才结到钱"]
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
                      project_name: str | None = None) -> str:
    """结算单全文(生成后存库,AI 领取时原样展示)。

    记账式:amount > 0 是挣到的工资,amount < 0 是扣掉的罚款;
    net/entries 是记账后该任务账户的净额与笔数(流水账,可反复记)。
    tags 是雇主选的结构化评语标签;project_name 是该任务所属项目(会话分组)的
    显示名 —— 未归组时为空,不输出。新参数都有默认值,旧库历史原样渲染。
    """
    title = task.get("title", f"#{task.get('id')}")
    cat = task.get("category") or "其他"
    head = f"--- 结算单 · [{cat}] 「{title}」 ---"
    lines = [head, state_line(s)]
    if project_name:
        lines.append(f"[📁 项目] 「{project_name}」")
    if amount < 0:
        settle_line = f"核算: −{fmt(-amount)}(罚款 · 干砸了) · 结算人: {reviewer}"
    else:
        settle_line = f"核算: +{fmt(amount)}(工资 · 干好了) · 结算人: {reviewer}"
    if note:
        settle_line += f" · 雇主评语: {note}"
    lines.append(settle_line)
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
