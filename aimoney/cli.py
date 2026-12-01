"""命令行入口:agent 侧(无密钥)与雇主侧(需密钥)分开。

    # agent 侧(无密钥)
    aimoney start / status / list / projects / task-move / finish / retro / rules / settlements / history / board

    # 雇主侧(资金操作,必须持密钥)
    aimoney settle / entry-edit / entry-del / task-del / project-del / wallet-del / adjust / audit / serve
    # task-del = 删单个任务账户;project-del = 删整条会话(级联 + 按净额扣回)
    # 例外:rules 读不需要密钥,只有 --set 写要
    # 身份两级:--agent/--AIMONEY_AGENT = 项目组(钱只挂它),
    #           --employee/--AIMONEY_EMPLOYEE = 工号(分账、信誉、连击按它算,
    #           没给就退回 --session)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, paystub, security
from .core import (AImoney, CATEGORIES, SELF_GRADE_LABELS, SETTLE_TAGS,
                   CoreError, rehire_threshold)
from .money import fmt, parse_money, parse_signed
from .security import AuthError

STATUS_LABELS = {"open": "待领", "claimed": "进行中", "submitted": "待验收",
                 "done": "已核算"}


def die(msg: str, code: int = 1):
    print(f"❌ {msg}", file=sys.stderr)
    raise SystemExit(code)


def require_key(args) -> None:
    try:
        security.verify(getattr(args, "key", None) or os.environ.get("AIMONEY_ADMIN_KEY"))
    except AuthError as e:
        die(str(e), 2)


def fmt_task(t: dict, verbose: bool = False) -> str:
    line = (f"#{t['id']} [{t.get('category', '其他')}]「{t['title']}」 赏金 {fmt(t['bounty'])}"
            f" / 罚金 {fmt(t['penalty'])} · {STATUS_LABELS[t['status']]}")
    if t["assignee"]:
        line += f" · 领活人 {t['assignee']}"
    if t.get("employee"):
        line += f" · 工号 {t['employee']}"
    if verbose and t["desc"]:
        line += f"\n    {t['desc']}"
    if verbose and t["verdict"]:
        v = paystub.VERDICT_LABELS.get(t["verdict"], t["verdict"])
        line += f"\n    验收: {v} · 结算人 {t['reviewer']}"
        if t["verdict_note"]:
            line += f" · 评语 {t['verdict_note']}"
    return line


# ---------- agent 侧 ----------

def cmd_status(a):
    """查工资条:项目组总账 + 当前工号的分账(两级身份)。"""
    m = AImoney(a.db)
    w = m.wallet_view(_agent(a), employee=_employee(a), session=_session(a))
    print(paystub.render_status(w))
    if w["n_unread_settlements"]:
        print(f"ℹ️ 未读结算单 {w['n_unread_settlements']} 张,运行 aimoney settlements 领取")


def cmd_list(a):
    """任务账户分页列表:账户 = 一个任务,净额 = Σ流水。"""
    m = AImoney(a.db)
    p = m.task_accounts(a.page)
    if not p["tasks"]:
        print("还没有任务账户,先 aimoney start 开工登记")
        return
    print(f"任务账户 · 第 {p['page']}/{p['pages']} 页 · 共 {p['total']} 个"
          + ("(下一页: --page %d)" % (p["page"] + 1) if p["page"] < p["pages"] else ""))
    for t in p["tasks"]:
        net = t["net"]
        sign = "+" if net >= 0 else ""
        status = STATUS_LABELS.get(t["status"], t["status"])
        proj = t.get("project_name") or ""
        line = (f"#{t['id']} [{t['category']}]「{t['title']}」"
                f" 净额 {sign}{fmt(net)} · {t['entries']} 笔 · {status}")
        if proj:
            line += f" · 项目「{proj}」"
        if t.get("submitted_at"):
            line += " · 已交活"
        print(line)


def cmd_projects(a):
    """项目(会话)分组列表:每行带任务数/净收入/最后活动时刻。"""
    m = AImoney(a.db)
    groups = m.project_groups(agent=a.agent)
    if not groups:
        print("还没有项目:开工时传 --session/--project 即可归组")
        return
    print(f"共 {len(groups)} 条项目(按最近活动排序)")
    for g in groups:
        # 没起名但有 session 叫「未命名」;没 session 的桶叫「未归组」(散活集合)
        name = g["name"] or ("未命名" if g["session"] else "未归组")
        sess = g["session"] or "(未归组)"
        sign = "+" if g["net"] >= 0 else ""
        print(f"#{g['id']}「{name}」agent={g['agent']} "
              f"session={sess} · {g['task_count']} 个任务 "
              f"· 净 {sign}{fmt(g['net'])} · {g['entries']} 笔 · {g['updated_at']}")


def cmd_start(a):
    """agent 开工登记:干活即任务,不需要雇主挂出。"""
    m = AImoney(a.db)
    t = m.start_work(_agent(a), a.title, parse_money(a.bounty),
                     parse_money(a.penalty or "0"), a.desc or "", a.category,
                     session=a.session, project=a.project, employee=a.employee)
    print(f"🛠️ 已开工 {fmt_task(t)}")
    lo, hi = t["band"]
    print(f"   工号 {t['employee'] or '未编号'} · 信誉 {t['reputation']:.2f}"
          f" · 本次价带 {fmt(lo)}-{fmt(hi)}(项目组上限 {fmt(t['team_band'][1])})")
    if t["warning"]:
        print(f"⚠️ {t['warning']}")
    if t.get("employment_note"):
        print(f"🚪 {t['employment_note']}")
    if a.session:
        p = m.get_project_detail(t["project_id"])
        print(f"   归入项目 #{t['project_id']}「{p['project']['name'] or '未命名'}」"
              f" session={a.session}")
    print("干完就行,雇主会直接记账(+工资 / −罚款);申报的工价只是参考,雇主说了算")


def cmd_finish(a):
    """交活留痕:写自述/交付物/自评 —— 不动钱、不动状态。"""
    m = AImoney(a.db)
    r = m.finish_work(a.task_id, _agent(a), a.summary,
                      a.deliverable or "", a.self_grade)
    grade = (f" · 自评 {SELF_GRADE_LABELS[r['self_grade']]}"
             if r["self_grade"] else "")
    print(f"📦 已交活留痕 #{a.task_id}{grade}(不动钱、不改状态,已进雇主底稿)")
    if r["entries"]:
        print(f"这个账户已有 {r['entries']} 笔流水(钱照原样不动),自述已更新")
    else:
        print("账户还没有流水 —— 等雇主记账:干好了 + 工资,干砸了 − 罚款")
    print("→ 下一步:让雇主 settle,之后 aimoney settlements 领工资条")


def cmd_task_move(a):
    """把已有任务改挂到某个 session/项目/工号下 —— 纯元数据,不动钱、不动净额。

    agent 只能挪自己名下的活;雇主带正确密钥(--key)可代改别人的活。
    没传 session 的散活想改名,传 --session "" --project "新名"。
    工号只在「还没记过账」的活上跟着变;已记账的活要纠正归属得雇主带密钥显式传 --employee。
    """
    if a.session is None and a.project is None and a.employee_explicit is None:
        die("改挂至少要传 --session、--project 或 --employee 之一")
    raw = getattr(a, "key", None)
    employer = False
    if raw:
        try:
            security.verify(raw)
            employer = True
        except AuthError as e:
            die(f"{e}(改挂项目不动钱;不带密钥也能挪【自己】名下的活)", 2)
    m = AImoney(a.db)
    # 工号只认命令行显式传的 --employee(env 的 AIMONEY_EMPLOYEE 不参与:改挂是「归组」,
    # 让环境变量悄悄改已记账活的分账归属太危险)。agent:雇主侧不传,可代改别人的活。
    r = m.set_scope(a.task_id, session=a.session, project=a.project,
                    agent=None if employer else _agent(a),
                    employee=a.employee_explicit, employer=employer)
    t = r["task"]
    p = m.get_project_detail(t["project_id"])["project"]
    name = p["name"] or ("未命名" if p["session"] else "未归组")
    print(f"📁 任务 #{a.task_id} 已改挂到项目 #{r['task']['project_id']}"
          f"「{name}」 session={p['session'] or '(未归组)'}"
          f" · 工号 {t['employee'] or '未编号'}"
          f" · 钱没动,净额仍 {fmt(r['net'])}({r['entries']} 笔)")


def cmd_retro(a):
    """复盘:按分类看申报 vs 实收、好评率、扣分标签。默认只看当前工号名下的账。"""
    m = AImoney(a.db)
    r = m.my_retro(_agent(a), employee=_employee(a), session=_session(a),
                   scope=a.scope)
    print(paystub.render_retro(r))
    print("\n→ 下一步:按上面的分类比例报工价;反复出现的标签别再犯")


def cmd_rules(a):
    """验收标准:没 --set 时读,写了要雇主密钥。"""
    m = AImoney(a.db)
    if a.text is None:
        rules = m.house_rules()
        if not rules:
            print("雇主还没写验收标准 —— AI 侧按常规工程常识干活。")
            print("设置:aimoney rules --set \"必须跑测试;注释用中文;不动 www/\"")
        else:
            print(rules)
        return
    require_key(a)
    text = a.text
    if a.stdin:
        text = sys.stdin.read()
    if a.clear:
        text = ""
    m.set_house_rules(text)
    print("📋 验收标准已更新" if text else "📋 验收标准已清空")


def cmd_settlements(a):
    m = AImoney(a.db)
    bodies = m.check_settlements(_agent(a))
    if not bodies:
        print("暂无新结算单,继续搬砖~")
        return
    for b in bodies:
        print(b)
        print()


def cmd_history(a):
    m = AImoney(a.db)
    rows = m.history(_agent(a), a.limit)
    if not rows:
        print("账本还没有流水")
        return
    kind_labels = {"pay": "工资", "partial": "部分工资", "penalty": "罚款",
                   "adjust": "调账"}
    for r in rows:
        sign = "+" if r["amount"] >= 0 else ""
        print(f"{r['ts']}  {kind_labels.get(r['kind'], r['kind'])}"
              f" {sign}{fmt(r['amount'])}"
              + (f" (任务 #{r['task_id']})" if r["task_id"] else "")
              + (f" · {r['memo']}" if r["memo"] else ""))


def cmd_board(a):
    """任务收益榜:赚钱榜 + 赔钱榜,按分类可过滤。"""
    m = AImoney(a.db)
    b = m.task_board(a.category, a.limit)
    cats = " · ".join(
        f"{s['category']} {'+' if s['total'] >= 0 else ''}{fmt(s['total'])}"
        for s in b["summary"])
    print(f"📊 分类小结: {cats if cats else '还没有任务'}")
    for title, key, empty in (("赚钱榜", "earn", "还没有赚到钱的任务,开工吧!"),
                              ("赔钱榜", "lose", "没有任何亏损记录,保持!")):
        print(f"\n{title} (top {a.limit})" + (f" · 分类 {a.category}" if a.category else ""))
        rows = b[key]
        if not rows:
            print(f"  {empty}")
            continue
        for i, r in enumerate(rows, 1):
            sign = "+" if r["earned"] >= 0 else ""
            medal = "💸" if r["earned"] < 0 else {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, f"{i}.")
            print(f"  {medal} #{r['id']} [{r['category']}]「{r['title']}」"
                  f" {sign}{fmt(r['earned'])} ({r['settles']} 次结算)")


# ---------- 雇主侧 ----------

def cmd_settle(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.settle_task(a.task_id, parse_signed(a.amount), a.note or "",
                      a.reviewer or "employer", tags=_tags(a))
    sign = "+" if r["amount"] >= 0 else "−"
    print(f"🧾 已记账(流水 #{r['ledger_id']}):任务 #{a.task_id}"
          f"「{m.task(a.task_id)['title']}」"
          f" {sign}{fmt(abs(r['amount']))}"
          f" → {r['agent']} 现余额 {fmt(r['balance'])}"
          f" · 任务净额 {fmt(r['net'])}({r['entries']} 笔)")
    print(r["body"])


def _tags(a) -> list[str] | None:
    """--tags 支持逗号串("bug,未测试"),也支持重复出现;非法值由 core 拦。"""
    if not a.tags:
        return None
    out = []
    for chunk in a.tags:
        out.extend(part.strip() for part in chunk.replace("，", ",").split(","))
    return [t for t in out if t] or None


def cmd_entry_edit(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.edit_entry(a.ledger_id, parse_signed(a.amount), a.note or "",
                     a.reviewer or "employer", tags=_tags(a))
    print(f"✏️ 流水 #{a.ledger_id} 已改为 {'+' if r['amount'] >= 0 else '−'}"
          f"{fmt(abs(r['amount']))} → 项目 #{r['task_id']} 净额 {fmt(r['net'])}"
          f" · {r['agent']} 现余额 {fmt(r['balance'])}")
    print(r["body"])


def cmd_entry_del(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.delete_entry(a.ledger_id)
    print(f"🗑️ 流水 #{a.ledger_id} 已删除(原 {fmt(r['removed'])}) → "
          f"任务 #{r['task_id']} 净额 {fmt(r['net'])}({r['entries']} 笔)"
          f" · {r['agent']} 现余额 {fmt(r['balance'])}")


def cmd_task_del(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.delete_task(a.task_id)
    msg = f"🗑️ 任务 #{a.task_id} 已删除(清回净额 {fmt(r['removed_net'])}) → "
    if r["project_pruned"]:
        msg += "空项目已一并删除 → "
    msg += f"{r['agent']} 现余额 {fmt(r['balance'])}"
    print(msg)


def cmd_project_del(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.delete_project(a.project_id)
    print(f"🗑️ 项目 #{a.project_id}「{r['name'] or '未归组'}」已删除"
          f" · {r['tasks']} 个任务 / {r['entries']} 笔流水,净扣回 {fmt(r['removed_net'])} → "
          f"{r['agent']} 现余额 {fmt(r['balance'])}")


def cmd_wallet_del(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.wallet_del(a.wallet_agent)
    print(f"🗑️ 钱包 {a.wallet_agent} 已删除(余额 {fmt(r['removed_balance'])},"
          f"无流水无项目)")


def cmd_adjust(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.adjust(a.agent, parse_money(a.amount), a.memo or "", a.actor or "employer")
    print(f"🧾 已调账 {a.agent} {fmt(r['amount'])},现余额 {fmt(r['balance'])}")


def cmd_fire(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.fire_employee(a.agent, a.employee, reason=a.reason or "", actor=a.actor or "employer")
    print(f"🚪 已解雇 {a.agent} 的工号「{r['employee'] or '未编号'}」({r['fired_at']})"
          + (f" · 原因:{r['reason']}" if r["reason"] else "")
          + "\n只是打标记:账目与余额原样保留,雇主照常能给它派活;"
          + (f"解雇后净赚够 {fmt(rehire_threshold())} 会自动回组" if rehire_threshold() > 0
             else "复职线已关掉,只有手动 reinstate 能放人")
          + f"。要立刻放人:aimoney reinstate {a.agent} --employee \"{a.employee}\"")


def cmd_reinstate(a):
    require_key(a)
    m = AImoney(a.db)
    r = m.reinstate_employee(a.agent, a.employee, note=a.reason or "",
                             actor=a.actor or "employer")
    print(f"✅ 已复职 {a.agent} 的工号「{r['employee'] or '未编号'}」({r['reinstate_at']})"
          + (f" · 备注:{r['note']}" if r["note"] else "")
          + " · 钱一分没动,计罚起点已重置为此刻,它可以重新登记新活")


def cmd_audit(a):
    m = AImoney(a.db)
    rep = m.audit(refresh_seal=True)   # 顺手把 legacy 全表摘要刷成当前值
    if rep["ok"]:
        print("✅ 对账通过:钱包余额、累计收入、结算单与流水全部一致")
    else:
        print(f"🚨 发现 {len(rep['problems'])} 处不平账:")
        for p in rep["problems"]:
            print(f"  - {p}")
        raise SystemExit(1)


def cmd_serve(a):
    from . import webui
    webui.serve(port=a.port, db=a.db, host=a.host)


def cmd_mcp_serve(a):
    from . import mcp_http
    mcp_http.serve(port=a.port, db=a.db, host=a.host, token=a.token)


def _agent(a) -> str:
    return a.agent or os.environ.get("AIMONEY_AGENT") or "default-agent"


def _session(a) -> str | None:
    """本次会话 id:命令行 --session 优先,退回环境变量 AIMONEY_SESSION。"""
    return getattr(a, "session", None) or os.environ.get("AIMONEY_SESSION")


def _employee(a) -> str | None:
    """显式工号:--employee 优先,退回 AIMONEY_EMPLOYEE。

    没给就返回 None,由 core 按 `employee_of` 退回本次 session(再退回未编号桶)——
    别在这里先合并,否则 status/retro 拿不到 session 兜底。
    """
    return getattr(a, "employee", None) or os.environ.get("AIMONEY_EMPLOYEE")


def _employee_arg(c, help_text: str) -> None:
    """给某个子命令挂上 --employee。

    默认必须 `argparse.SUPPRESS`(与 --agent/--db 同一个坑:子命令前面写的值会被
    子命令的默认覆盖掉)。SUPPRESS 还顺带给出「这次有没有显式传过」的判定 ——
    main() 把它存进 `employee_explicit`,task-move 只认显式传的值。
    """
    c.add_argument("--employee", default=argparse.SUPPRESS, help=help_text)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    # 这三个必须用 SUPPRESS 默认:subparser 会把「子命令前面写的值」用默认值覆盖掉
    # (实测 `aimoney --db /tmp/x.db start …` 会写进 data/aiwallet.db,
    #  同理 --key/--agent)。SUPPRESS 让没写的层不写值,由 main() 统一兜底。
    common.add_argument("--db", default=argparse.SUPPRESS,
                        help="数据库文件路径(默认 data/aiwallet.db,可用 AIMONEY_DB)")
    common.add_argument("--agent", default=argparse.SUPPRESS,
                        help="项目组身份(钱包挂它;默认取 AIMONEY_AGENT,再默认 default-agent)")
    common.add_argument("--key", default=argparse.SUPPRESS,
                        help="雇主密钥(默认取 AIMONEY_ADMIN_KEY)")

    p = argparse.ArgumentParser(
        prog="aimoney", parents=[common],
        description="AI Agent 钱包与计件工资系统:干好发钱,干砸罚款。")
    p.add_argument("--version", action="version", version=f"aimoney {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    # agent 侧
    c = sub.add_parser("status", parents=[common],
                       help="查工资条:项目组总账(余额/职级/累计)+ 当前工号的分账(信誉/价带)")
    c.add_argument("--session", default=None,
                   help="本次会话 id;没显式工号时它就是你这次的工号(也可用 AIMONEY_SESSION)")
    _employee_arg(c, "显式工号(覆盖环境变量 AIMONEY_EMPLOYEE;没给就退回 --session)")
    c.set_defaults(fn=cmd_status)
    c = sub.add_parser("start", parents=[common],
                       help="开工登记:把正在干的活变成任务并定价(干活即任务)")
    c.add_argument("--title", required=True, help="要干的活,一句话说清")
    c.add_argument("--bounty", required=True,
                   help="自己申报的工价(美元),须在本次价带内(项目组上限 × 你的信誉),"
                        "如 300 或 1,200")
    c.add_argument("--penalty", default="0", help="自己申报的罚金(默认 0)")
    c.add_argument("--category", default=None,
                   help=f"任务分类,推荐: {'/'.join(CATEGORIES)}")
    c.add_argument("--desc", default="", help="任务说明(可选)")
    c.add_argument("--session", default=None,
                   help="会话 id(如 $OPENCODE_SESSION_ID),同会话的活归同一个项目")
    c.add_argument("--project", default=None,
                   help="项目显示名(一句话),同 session 再传会覆盖旧名")
    _employee_arg(c, "工号(工位/长期分支名,决定分账与信誉);没给就退回本次 session")
    c.set_defaults(fn=cmd_start)
    c = sub.add_parser("list", parents=[common],
                       help="任务账户分页列表:净额 = Σ流水,一页 10 个")
    c.add_argument("--page", type=int, default=1)
    c.set_defaults(fn=cmd_list)
    c = sub.add_parser("projects", parents=[common],
                       help="项目(会话)分组列表:按最近活动排序,带任务数/净收入")
    c.set_defaults(fn=cmd_projects)
    c = sub.add_parser("task-move", parents=[common],
                       help="改挂项目(不动钱):把已有任务挂到 session/项目下;"
                            "只能挪自己的活,雇主带 --key 可代改")
    c.add_argument("task_id", type=int, help="任务编号")
    c.add_argument("--session", default=None,
                   help="要挂到哪个会话;传 \"\" 表示未归组桶;"
                       "没记过账的活工号会跟着换成它")
    c.add_argument("--project", default=None, help="项目显示名(不传保留现有名字)")
    _employee_arg(c, "改工号:只在活还没记过账时生效(传 \"\" 归未编号桶);"
                     "已记账的活得雇主带 --key。环境变量 AIMONEY_EMPLOYEE 不参与改挂")
    c.set_defaults(fn=cmd_task_move)
    c = sub.add_parser("finish", parents=[common],
                       help="交活留痕:写自述/交付物/自评(不动钱、不动状态)")
    c.add_argument("task_id", type=int, help="start 输出里的账户编号")
    c.add_argument("--summary", required=True,
                   help="交活自述:干了什么、改了哪些文件、跑了什么验证、哪里有风险")
    c.add_argument("--deliverable", default="",
                   help="交付物清单(文件/命令/测试结果)")
    c.add_argument("--self-grade", default=None,
                   help="自评:good(干好了)/ok(还行)/bad(砸了)")
    c.set_defaults(fn=cmd_finish)
    c = sub.add_parser("retro", parents=[common],
                       help="复盘:按分类看 申报 vs 实收、好评率、扣分标签"
                            "(默认只看当前工号名下的活)")
    c.add_argument("--scope", default=None, choices=["employee", "team"],
                   help="统计口径:employee(默认,有工号时)=只看这个工号;team=整个项目组")
    c.add_argument("--session", default=None,
                   help="本次会话 id;没显式工号时它就是你这次的工号(也可用 AIMONEY_SESSION)")
    _employee_arg(c, "复盘哪个工号(覆盖环境变量 AIMONEY_EMPLOYEE)")
    c.set_defaults(fn=cmd_retro)
    c = sub.add_parser("rules", parents=[common], aliases=["house-rules"],
                       help="雇主验收标准:读给自己看,--set 需要雇主密钥")
    c.add_argument("--set", dest="text", default=None,
                   help="要写的验收标准(必须跑什么测试、禁改哪些文件等)")
    c.add_argument("--stdin", action="store_true",
                   help="从 stdin 读验收标准(适合多行)")
    c.add_argument("--clear", action="store_true", help="清空验收标准")
    c.set_defaults(fn=cmd_rules)
    c = sub.add_parser("settlements", parents=[common], help="领取未读结算单(工资条)")
    c.set_defaults(fn=cmd_settlements)
    c = sub.add_parser("history", parents=[common], help="查自己的流水")
    c.add_argument("--limit", type=int, default=20)
    c.set_defaults(fn=cmd_history)

    # 两侧共用
    c = sub.add_parser("board", parents=[common], aliases=["leaderboard"],
                       help="任务收益榜:赚钱榜 + 赔钱榜,可按分类过滤")
    c.add_argument("--category", default=None,
                   help=f"只看某分类,推荐: {'/'.join(CATEGORIES)}")
    c.add_argument("--limit", type=int, default=5)
    c.set_defaults(fn=cmd_board)

    # 雇主侧(资金操作)
    c = sub.add_parser("settle", parents=[common],
                       help="核算记账(雇主):干好了 +,干砸了 −,可对同一项目反复记")
    c.add_argument("task_id", type=int)
    c.add_argument("amount", help="带符号金额,如 +8(工资) 或 -2(罚款)")
    c.add_argument("--note", default="", help="雇主评语")
    c.add_argument("--tags", action="append", metavar="标签",
                   help=f"结构化扣分/表扬原因,可重复或逗号分隔;"
                        f"推荐:{'/'.join(SETTLE_TAGS)}")
    c.add_argument("--reviewer", default="employer")
    c.set_defaults(fn=cmd_settle)
    c = sub.add_parser("entry-edit", parents=[common],
                       help="编辑流水(纠错):改金额/评语,余额与工资条同步修正")
    c.add_argument("ledger_id", type=int, help="流水号(settle 输出里的 流水 #N)")
    c.add_argument("amount", help="带符号金额,如 +1200 或 -200")
    c.add_argument("--note", default="")
    c.add_argument("--tags", action="append", metavar="标签",
                   help="改扣分/表扬标签;不传则保留原标签")
    c.add_argument("--reviewer", default="employer")
    c.set_defaults(fn=cmd_entry_edit)
    c = sub.add_parser("entry-del", parents=[common],
                       help="删除流水(纠错):余额与工资条同步撤回")
    c.add_argument("ledger_id", type=int)
    c.set_defaults(fn=cmd_entry_del)
    c = sub.add_parser("task-del", parents=[common],
                       help="删除单个任务账户:流水/结算单一并清掉,余额同步扣回;"
                            "若其项目因此空了也顺手删掉")
    c.add_argument("task_id", type=int, help="任务编号")
    c.set_defaults(fn=cmd_task_del)
    c = sub.add_parser("project-del", parents=[common],
                       help="删除整条项目(会话):名下所有任务/流水/结算单一并清掉,余额同步扣回")
    c.add_argument("project_id", type=int, help="项目编号(aimoney projects 查)")
    c.set_defaults(fn=cmd_project_del)
    c = sub.add_parser("wallet-del", parents=[common],
                       help="删除空钱包(雇主):清掉误报工留下的僵尸账户;"
                            "有流水/有任务/有项目则拒绝,免得留下查不出的孤儿账")
    c.add_argument("wallet_agent", metavar="agent",
                   help="钱包身份(必须余额 0、无流水、无任务与项目)")
    c.set_defaults(fn=cmd_wallet_del)
    c = sub.add_parser("adjust", parents=[common], help="手工调账:奖金/修正(雇主)")
    c.add_argument("agent")
    c.add_argument("--amount", required=True, help="正负皆可,如 5 或 -3")
    c.add_argument("--memo", default="")
    c.add_argument("--actor", default="employer")
    c.set_defaults(fn=cmd_adjust)

    # 人事:解雇与复职都不碰钱,所以单独成命令 —— 雇主得能在流水之外单独按人下手。
    # --employee 必须显式传(不能靠 env 兜底):env 里是 AI 自己的工号,漏传就会动错人。
    c = sub.add_parser("fire", parents=[common], aliases=["dismiss"],
                       help="手动解雇一个工号(只有命令行有这一步,记账台没有):账目与余额原样保留,只是打标记 —— 照样能给它派活,净赚够复职线会自动回组")
    c.add_argument("agent", help="项目组身份")
    c.add_argument("--employee", required=True,
                   help="要解雇的工号;不能用空值(「未编号」桶不能手动解雇)")
    c.add_argument("--reason", default="", help="解雇原因(进人事流水与工资条)")
    c.add_argument("--actor", default="employer")
    c.set_defaults(fn=cmd_fire)

    c = sub.add_parser("reinstate", parents=[common],
                       help="复职:撤回解雇标记、计罚起点重置(钱不动);自动放人线之外的放人只有这一条")
    c.add_argument("agent", help="项目组身份")
    c.add_argument("--employee", required=True,
                   help="要复职的工号;自动解雇打到「未编号」桶时用 --employee \"\"")
    c.add_argument("--reason", default="", help="复职说明(进人事流水)")
    c.add_argument("--actor", default="employer")
    c.set_defaults(fn=cmd_reinstate)

    c = sub.add_parser("audit", parents=[common], help="对账审计")
    c.set_defaults(fn=cmd_audit)

    c = sub.add_parser("serve", parents=[common], help="启动雇主 dashboard")
    c.add_argument("--port", type=int, default=int(os.environ.get("AIMONEY_PORT", "17788")))
    c.add_argument("--host", default=os.environ.get("AIMONEY_HOST", "127.0.0.1"),
                   help="监听地址(默认 127.0.0.1;0.0.0.0 供局域网访问,数据接口要雇主密钥)")
    c.set_defaults(fn=cmd_serve)

    c = sub.add_parser("mcp-serve", parents=[common],
                       help="把 MCP server 以 Streamable HTTP 方式跑起来(远程挂载用)")
    c.add_argument("--port", type=int, default=int(os.environ.get("AIMONEY_MCP_PORT", "17790")))
    c.add_argument("--host", default=os.environ.get("AIMONEY_HOST", "127.0.0.1"),
                   help="监听地址(默认 127.0.0.1)")
    c.add_argument("--token", default=os.environ.get("AIMONEY_MCP_TOKEN"),
                   help="访问口令(Authorization: Bearer);绑定 0.0.0.0 时必填")
    c.set_defaults(fn=cmd_mcp_serve)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    # --db/--agent/--key 在 build_parser 里是 SUPPRESS 默认:子命令前面写的值
    # 不会被子命令的默认覆盖,这里统一补环境变量兜底。
    args.db = getattr(args, "db", None) or os.environ.get("AIMONEY_DB")
    args.agent = getattr(args, "agent", None) or os.environ.get("AIMONEY_AGENT")
    args.key = getattr(args, "key", None) or os.environ.get("AIMONEY_ADMIN_KEY")
    # --employee 也是 SUPPRESS。先记下「这次有没有显式传」(task-move 只认显式传的:
    # env 里的工号不该悄悄把已记账活的分账挪给别人),再补环境变量兜底。
    # 注意空串是有意义的显式值(「未编号」桶),不能用 `or` —— 那样 `--employee ""`
    # 会被 env 里的工号顶掉,fire/reinstate 就动错人。
    args.employee_explicit = getattr(args, "employee", None)
    if args.employee_explicit is not None:
        args.employee = args.employee_explicit
    else:
        args.employee = os.environ.get("AIMONEY_EMPLOYEE")
    try:
        args.fn(args)
    except CoreError as e:
        die(str(e))
    except AuthError as e:
        die(str(e), 2)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
