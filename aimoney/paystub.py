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
    """动态催工/激励语,按优先级最多取 2 条。"""
    out: list[str] = []
    if s["balance"] < 0:
        out.append("负债状态下优先开工还债,干砸会罚更多!")
    if s["n_my_claimed"] > 0:
        out.append(f"你手上有 {s['n_my_claimed']} 个活还没核算,干完记得让雇主记账!")
    if len(out) < 2 and s["n_unread_settlements"] > 0:
        out.append(f"有 {s['n_unread_settlements']} 张工资条未读,调 check_settlements 领取!")
    if len(out) < 2 and s["n_my_submitted"] > 0:
        out.append(f"有 {s['n_my_submitted']} 个活待雇主核算,核算完才有钱拿~")
    if len(out) < 2 and s["streak"] >= 2:
        out.append(f"🔥 连击 x{s['streak']},好评手感正旺,别砸了!")
    lvl = s["level"]
    if len(out) < 2 and not lvl["maxed"] and lvl["missing"] <= lvl["next"] * 15 // 100:
        out.append(f"再赚 {fmt(lvl['missing'])} 就晋升下一级了,冲!")
    if not out:
        out.append("空闲没有工资,挑个活 start_work 开工!")
    return out[:2]


def _tip_lines(s: dict) -> str:
    return "\n".join(f"[💡 提示] {t}" for t in tips(s))


def render_status(s: dict) -> str:
    """wallet_status / CLI status 用:状态行 + 提示(不带结算头)。"""
    return "\n".join([state_line(s), _tip_lines(s)])


def render_settlement(s: dict, task: dict, amount: int,
                      note: str, reviewer: str,
                      net: int | None = None, entries: int | None = None) -> str:
    """结算单全文(生成后存库,AI 领取时原样展示)。

    记账式:amount > 0 是挣到的工资,amount < 0 是扣掉的罚款;
    net/entries 是记账后该项目账户的净额与笔数(流水账,可反复记)。
    """
    title = task.get("title", f"#{task.get('id')}")
    cat = task.get("category") or "其他"
    head = f"--- 结算单 · [{cat}] 「{title}」 ---"
    lines = [head, state_line(s)]
    if amount < 0:
        settle_line = f"核算: −{fmt(-amount)}(罚款 · 干砸了) · 结算人: {reviewer}"
    else:
        settle_line = f"核算: +{fmt(amount)}(工资 · 干好了) · 结算人: {reviewer}"
    if note:
        settle_line += f" · 雇主评语: {note}"
    lines.append(settle_line)
    if net is not None:
        tail = f"[📒 项目账户] 净额: {fmt(net)}"
        if entries is not None:
            tail += f" · 已记 {entries} 笔"
        lines.append(tail)
    lines.append(_tip_lines(s))
    return "\n".join(lines)
