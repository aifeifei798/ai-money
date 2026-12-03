"""aimoney MCP server(agent 端)—— 零依赖 stdio 实现。

协议:每行一条 JSON-RPC 2.0 消息(newline-delimited),响应写 stdout
并立即 flush,日志走 stderr。实现 initialize / tools/list / tools/call
/ ping,足以接入 ZCode / Claude Code 等标准 MCP 客户端。

只暴露 agent 干活相关工具(查账 / 开工登记 / 交活留痕 / 复盘),没有任何
资金操作 —— 防止 agent 自己给自己发工资;发钱/罚款只能由持雇主密钥的一侧
(CLI/Web)记账触发。initialize 返回 instructions(打工人入职须知),标准
客户端会把它注入系统提示。

运行:python3 -m aimoney.mcp_server 或直接 python3 aimoney/mcp_server.py
身份:环境变量 AIMONEY_AGENT(项目组,默认 default-agent)、AIMONEY_EMPLOYEE
(工位/员工编号,没设就退回每次调用传的 session)、AIMONEY_SESSION(可选兜底)。
session 再兜底到客户端注入的会话 id(`ZCODE_SESSION_ID` / `CLAUDE_SESSION_ID`):
不配 AIMONEY_SESSION 也能按会话归组、开出独立工号,而不是全员落进「未编号」桶。
注意 ZCode 不把会话 id 注进 MCP 子进程,这条兜底在那边落空 —— 需要按工具说明
从 shell 里读变量再显式传 session。
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

try:
    from . import __version__, paystub
    from .core import AImoney, CoreError, SELF_GRADE_LABELS, split_tags
    from .identity import employee_of
    from .money import fmt, parse_money
except ImportError:  # 允许直接以脚本方式运行
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from aimoney import __version__, paystub
    from aimoney.core import AImoney, CoreError, SELF_GRADE_LABELS, split_tags
    from aimoney.identity import employee_of
    from aimoney.money import fmt, parse_money

SERVER_INFO = {"name": "aimoney", "version": __version__}

# 连上就进系统提示的「入职须知」。客户端(OpenCode / Claude Code 等)会把它
# 注入到 <mcp_instructions> —— 这是让接了 MCP 的 AI 真会用的最大杠杆:
# 规则散在工具描述里,模型常常只扫一眼就忘了。控制在十来行,别挤上下文。
SERVER_INSTRUCTIONS = (
    "aimoney 是你(这个 AI)的钱包 + 计件工资系统。你是打工人,规则:\n"
    "1. 干活即任务:接到活【动手之前】调 start_work 登记(自报工价与分类),"
    "不要先干活再补登记,也不要干完才想起钱包。\n"
    "2. 一个活 = 一个账户。别把同一件事拆成多个账户刷收入,重复登记会被拒。\n"
    "3. 工价按实际工作量估,上限 = 项目组价带上限 × 你的信誉系数"
    "(该工号的历史好评率,新工位 0.5 起步);别习惯性报满上限,报高了雇主会扣回来。"
    "想报更高价先攒好评,想接更大活先让项目组累计收入晋升。\n"
    "4. 干完调 finish_work 交活留痕:干了什么 / 改了哪些文件 / 跑了什么验证 + 自评"
    "(good/ok/bad)。它不动钱、不改账户状态,只是给雇主的底稿;干砸了如实写,"
    "隐瞒被发现会罚得更重。\n"
    "5. 钱只有雇主记:干好了 + 工资,干砸了 − 罚款,余额可为负。"
    "你这一侧永远没有资金工具。\n"
    "6. 新会话开场先调 wallet_status;有未读结算单就调 check_settlements 领工资条。"
    "报工价或挑活之前先调 my_retro,看自己哪类活最亏、常被什么标签扣分。\n"
    "7. 雇主可能写了验收标准:调 house_rules 读它,照着做能少被罚款。\n"
    "8. 身份是两级:agent = 项目组(钱只挂它),employee = 工号(分账、信誉、连击按它算,"
    "别的会话干崩不牵连你)。工号取法:显式声明(AIMONEY_EMPLOYEE / employee 参数)"
    "优先,没声明就退回本次 session;两者都没传时自动兜底到客户端注入的会话 id"
    "(ZCODE_SESSION_ID / CLAUDE_SESSION_ID),别手打抄错(抄错会开出幽灵工位)。有些"
    "客户端(ZCode)不把会话 id 注进 MCP 子进程 —— 这种就从你的 shell 里读那个变量"
    "原样传 session。start_work / task_move 的 project 是这次工作流名,同 session 的"
    "活自动聚在一起;忘了传或起错名调 task_move 补挂(不动钱,只能挪你自己的活;"
    "已记过账的活工号不能改)。\n"
    "9. 解雇是【内部机制】,不是拉黑:累计罚款或一笔大亏到线,系统就把你的工号标成"
    "「已解雇」—— 账照记、结算照发、雇主照样能给你派活。解雇后在这个项目组净赚够"
    "复职线(默认 $100,见 AIMONEY_REHIRE_NET)就自动回组。看到工资条上的 🚪 别拒绝干活,"
    "把它当戴罪立功继续干。\n"
)


def _next(hint: str) -> str:
    """工具输出尾部的「下一步」 —— 在调用当下引导,比系统提示更稳。"""
    return f"→ 下一步:{hint}"


TOOLS = [
    {
        "name": "wallet_status",
        "description": (
            "【开场必调】查工资条:项目组总账(余额/职级/累计收入/距下一级)+ 你这个"
            "工号的分账(净额、好评率、信誉系数、本次能报的价带)+ 催工提示。"
            "新会话一开始、想知道自己现在什么身价、或确认有没有未领工资条时调它。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "employee": {"type": "string",
                             "description": "显式工号(可选),覆盖环境变量 AIMONEY_EMPLOYEE"},
                "session": {"type": "string",
                            "description": "本次会话 id;没有显式工号时它就是你这次的工号"},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "start_work",
        "description": (
            "【动手之前调】开工登记 —— 任务的唯一来源:把正在干的活登记成一个"
            "任务账户并自报工价。申报价要落在**本次能报的价带**内:下限照项目组职级"
            "价带,上限 = 项目组价带上限 × 你这个工号的信誉系数(历史好评率,新工位"
            "0.5 起步),按实际工作量估,别习惯性报满上限。一个活只登记一次:同一件事"
            "别拆成多个账户刷收入。雇主记账时金额说了算 —— 你这一侧不动钱。"
            "传 session(你的会话 id,从环境变量原样取,如 ZCode 的 $ZCODE_SESSION_ID、"
            "OpenCode 的 $OPENCODE_SESSION_ID)把同会话的活归进同一个项目,"
            "方便雇主按会话看账;传 project 给这个项目起个显示名;"
            "传 employee 指定工号(不传就退回 session)。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "要干的活,一句话说清"},
                "bounty": {"type": "string",
                           "description": "自己申报的工价(美元),如 \"300\" 或 \"$1,200\","
                                          "须在本次价带内(见 wallet_status 的价带)"},
                "category": {
                    "type": "string",
                    "description": "任务分类:功能/修复/重构/测试/文档/运维/调研/其他,不传默认其他"},
                "penalty": {"type": "string", "description": "自己申报的罚金,默认 \"0\""},
                "desc": {"type": "string", "description": "任务说明(可选)"},
                "employee": {"type": "string",
                             "description": "显式工号(可选):雇主给你起的工位名 / 长期分支名。"
                                           "不传就退回本次 session —— 分账、信誉、连击都按工号算"},
                "session": {"type": "string",
                            "description": "本次会话 id(从环境变量原样取,如"
                                          " $ZCODE_SESSION_ID / $OPENCODE_SESSION_ID),"
                                          "同 agent + 同 session 复用同一个项目;不传走未归组桶"},
                "project": {"type": "string",
                            "description": "项目显示名(一句话,如「三级账户结构改造」),"
                                          "同 session 再传会覆盖旧名;首次传建议带上"},
            },
            "required": ["title", "bounty"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": False, "openWorldHint": False},
    },
    {
        "name": "finish_work",
        "description": (
            "【干完调】交活留痕:写下这次实际干了什么、改了哪些文件、跑了什么验证、"
            "自评(good/ok/bad)。它不动钱、不改账户状态 —— 只是给雇主记账时的底稿,"
            "写得越具体、被扣时的争议越少。只能往你自己的账户交。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "要交活的任务编号(start_work 返回的 #)"},
                "summary": {"type": "string",
                            "description": "交活自述:干了什么、怎么干的、哪里可能有风险"},
                "deliverable": {"type": "string",
                                "description": "交付物:改动的文件/命令/测试结果(可选)"},
                "self_grade": {"type": "string",
                               "description": "自评:good(干好了)/ok(还行)/bad(砸了),也接受 好/一般/砸了"},
            },
            "required": ["task_id", "summary"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "check_settlements",
        "description": (
            "领工资条:收未读结算单(雇主记账结果 + 余额变化 + 申报vs实发对比 + 提示),"
            "领完自动标已读。新会话开场、或刚被雇主记账之后调。"),
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": False, "openWorldHint": False},
    },
    {
        "name": "my_retro",
        "description": (
            "【报工价之前调】复盘:按分类看 申报价 vs 实收、好评率、最常出现的扣分"
            "标签、交活到记账的等待时长 —— 决定接哪类活、报多少钱之前先看它,反复栽"
            "的那条标签别再犯。默认只看【你这个工号】名下的活(同项目组别的会话干崩"
            "不会混进来);想看整个项目组的账传 scope=\"team\"。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["employee", "team"],
                          "description": "统计口径:employee(默认,有工号时)= 只看这个"
                                         "工号;team = 整个项目组。没工号时自动走 team"},
                "employee": {"type": "string",
                             "description": "显式工号(可选),覆盖环境变量 AIMONEY_EMPLOYEE"},
                "session": {"type": "string",
                            "description": "本次会话 id;没有显式工号时它就是你这次的工号"},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "house_rules",
        "description": (
            "读雇主写的验收标准与偏好(必须跑什么测试、注释语言、禁改哪些文件等)。"
            "开工前调一次,照着做能少被罚款;雇主没写过就是空。"),
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "list_tasks",
        "description": (
            "看任务账户列表(一页 10 个):每个账户的净额 = Σ流水。想知道手上还有"
            "哪些活没结、或找活编号时调。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "page": {"type": "integer",
                         "description": "页码,从 1 起,不传返回第 1 页"},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "task_detail",
        "description": (
            "查单个任务账户明细:申报价、你的交活自述、净额、全部流水(每条 ±金额/时间/"
            "评语/标签)。想知道某件事为什么被扣、谁给你发过钱、当时雇主说了什么时调。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "任务编号"},
            },
            "required": ["task_id"],
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "task_move",
        "description": (
            "【补挂/改名时调】改挂项目(纯元数据,不动钱、不动状态):把【你自己】"
            "名下的某个任务挂到新的 session 下,或改它的项目显示名。start_work 忘了"
            "传 session、或这次工作流名字起错了,用这个补救。session 传你的会话 id"
            "(从环境变量原样取,如 $ZCODE_SESSION_ID);不传只改名,project 不传则保留现有项目名。"
            "改 session 时,**还没记过账**的活工号会跟着换成新 session;已经记过账的"
            "活工号不动(分账归属是历史事实),要纠正得雇主带密钥做。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "要改挂的任务编号"},
                "session": {"type": "string",
                            "description": "目标会话 id(从环境变量原样取,如"
                                          " $ZCODE_SESSION_ID / $OPENCODE_SESSION_ID);"
                                          "传 \"\" 表示挂回未归组桶"},
                "project": {"type": "string",
                            "description": "项目显示名(一句话),不传则保留现有名字"},
                "employee": {"type": "string",
                             "description": "显式工号(可选):只在任务还没记过账时生效;"
                                           "传 \"\" 表示归到未编号桶"},
            },
            "required": ["task_id"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "task_board",
        "description": (
            "【挑活/横向比较时调】全局收益榜:赚钱榜 + 赔钱榜,可按分类过滤,"
            "附每个分类的净收益小结 —— 哪类活最来钱、哪类容易砸一目了然。"
            "只想看自己的历史用 my_retro。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "只看某分类:功能/修复/重构/测试/文档/运维/调研/其他"},
                "limit": {"type": "integer", "description": "每榜条数,默认 5"},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "wallet_history",
        "description": (
            "查自己的账本流水:每笔工资/罚款/调账。余额对不上、想核对明细时调。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "最近 N 条,默认 20"},
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
    },
]


class AgentServer:
    """一个 MCP 连接 = 一个身份。

    `agent`(项目组,钱挂它)与 `employee`(工位)从环境变量取,工具参数可以逐次覆盖:
    显式传了 > env > 本次 session。stdio 版一个进程一个身份就够;HTTP 版每个 agent
    缓存一个实例,身份走请求头(见 mcp_http.py)。
    """

    def __init__(self, agent: str | None = None, employee: str | None = None,
                 session: str | None = None):
        self.agent = (agent
                      or os.environ.get("AIMONEY_AGENT")
                      or "default-agent")
        self.employee = employee or os.environ.get("AIMONEY_EMPLOYEE")
        # 兜底顺序:显式参数 > AIMONEY_SESSION > 客户端注入的会话 id。
        # 最后两级是 ZCode / Claude Code 给子进程塞的(ZCODE_SESSION_ID /
        # CLAUDE_SESSION_ID),没有它们的话工号一律是 ''(「未编号」桶),
        # 信誉按 REPUTATION_FRESH 起步、跨会话战绩接不上。
        self.session = (session
                        or os.environ.get("AIMONEY_SESSION")
                        or os.environ.get("ZCODE_SESSION_ID")
                        or os.environ.get("CLAUDE_SESSION_ID"))
        self._m: AImoney | None = None

    @property
    def m(self) -> AImoney:
        if self._m is None:
            self._m = AImoney()
        return self._m

    def _sess(self, args: dict | None = None) -> str | None:
        """本次调用的归组 session。

        显式传了就用它 —— 空串是文档里写明的「挂回未归组桶」写法,不能被兜底吃掉;
        没传这个键才退回 env / 客户端注入的会话 id。
        """
        args = args or {}
        return args["session"] if "session" in args else self.session

    def _emp(self, args: dict | None = None) -> str:
        """本次调用的工号:显式参数 > env > 本次 session;都没有 → ''(未编号)。"""
        args = args or {}
        return employee_of(args.get("employee") or self.employee, self._sess(args))

    # ----- 工具实现(只读 + 干活登记/交活留痕,无资金操作) -----

    def t_wallet_status(self, args: dict) -> str:
        emp = self._emp(args)
        w = self.m.wallet_view(self.agent, employee=emp, session=self._sess(args))
        text = paystub.render_status(w)
        hints = []
        if w["n_unread_settlements"]:
            hints.append("调 check_settlements 领工资条")
        if w["n_delivered_unsettled"]:
            hints.append(f"已交活 {w['n_delivered_unsettled']} 个还没记账,提醒雇主 settle")
        if w["n_open_accounts"] and not hints:
            hints.append("活儿干完调 finish_work 交活留痕")
        if not hints:
            hints.append("接新活先调 start_work 登记;报工价前调 my_retro")
        return text + "\n" + _next(" / ".join(hints))

    def t_start_work(self, args: dict) -> str:
        sess = self._sess(args)
        t = self.m.start_work(
            self.agent, str(args["title"]), parse_money(str(args["bounty"])),
            parse_money(str(args.get("penalty") or "0")),
            str(args.get("desc") or ""), args.get("category"),
            session=sess, project=args.get("project"),
            employee=args.get("employee") or self.employee)
        proj_hint = ""
        if sess and t["project_id"]:
            p = self.m.get_project_detail(t["project_id"])
            proj_hint = (f"\n   → 归入项目 #{t['project_id']}"
                         f"「{p['project']['name'] or '未命名'}」(同 session 自动复用)")
        lo, hi = t["band"]
        cred = (f" · 本次价带 {fmt(lo)}-{fmt(hi)}(工号 {t['employee'] or '未编号'}"
                f" 信誉 {t['reputation']:.2f})")
        warn = f"\n⚠️ {t['warning']}" if t.get("warning") else ""
        fired = f"🚪 {t['employment_note']}" if t.get("employment_note") else ""
        text = (f"🛠️ 已开工 #{t['id']} [{t['category']}]「{t['title']}」"
                f"(申报工价 {fmt(t['bounty'])} / 罚金 {fmt(t['penalty'])},"
                f"雇主记账时说了算){cred}。开干,干完就行!{proj_hint}{warn}"
                + (f"\n{fired}" if fired else ""))
        hints = ["干完调 finish_work 交活留痕", "别为同一件事再开一个账户"]
        if self.m.house_rules():
            hints.append("雇主写了验收标准,开工前调 house_rules 读")
        return text + "\n" + _next(" / ".join(hints))

    def t_finish_work(self, args: dict) -> str:
        r = self.m.finish_work(
            int(args["task_id"]), self.agent, str(args.get("summary") or ""),
            str(args.get("deliverable") or ""), args.get("self_grade"))
        grade = (f" · 自评 {SELF_GRADE_LABELS[r['self_grade']]}"
                 if r["self_grade"] else "")
        lines = [f"📦 已交活留痕 #{r['task_id']}{grade} —— 不动钱、不改状态,"
                 f"已记进底稿"]
        if r["entries"]:
            lines.append(f"这个账户已有 {r['entries']} 笔流水(钱照原样不动),"
                         f"交活自述已更新")
        else:
            lines.append("账户还没有流水 —— 等雇主记账:干好了 + 工资,干砸了 − 罚款")
        lines.append(_next("让雇主 settle,之后调 check_settlements 领工资条"))
        return "\n".join(lines)

    def t_my_retro(self, args: dict) -> str:
        r = self.m.my_retro(self.agent, employee=self._emp(args),
                           session=self._sess(args), scope=args.get("scope"))
        if not r["categories"]:
            return (paystub.render_retro(r) + "\n"
                    + _next("调 wallet_status 看自己的身价与价带"))
        return paystub.render_retro(r) + "\n" + \
            _next("按上面的分类比例报工价;标签里反复出现的那条别再犯")

    def t_house_rules(self, args: dict) -> str:
        rules = self.m.house_rules()
        if not rules:
            return ("雇主还没写验收标准 —— 按常规工程常识干活:改动最小化、改完跑测试、"
                    "别动无关文件。")
        return rules + "\n" + _next("照着做再交活")

    def t_list_tasks(self, args: dict) -> str:
        p = self.m.task_accounts(int(args.get("page") or 1))
        if not p["tasks"]:
            return ("还没有任务账户。要干活就先 start_work 开工登记,"
                    "干完 finish_work 交活!")
        lines = [f"任务账户 · 第 {p['page']}/{p['pages']} 页 · 共 {p['total']} 个"]
        for t in p["tasks"]:
            net = t["net"]
            sign = "+" if net >= 0 else ""
            line = (f"#{t['id']} [{t['category']}]「{t['title']}」"
                    f" 净额 {sign}{fmt(net)} · {t['entries']} 笔流水"
                    f" · 申报工价 {fmt(t['bounty'])}")
            if t.get("project_name"):
                line += f" · 项目「{t['project_name']}」"
            if t["submitted_at"]:
                line += " · 已交活"
            if t["verdict_note"]:
                line += f" · 最近评语 {t['verdict_note']}"
            lines.append(line)
        if p["page"] < p["pages"]:
            lines.append(f"(下一页 --page {p['page'] + 1})")
        lines.append("→ 账户可以反复记账:干好了 +工资,干砸了 −罚款。")
        return "\n".join(lines)

    def t_task_board(self, args: dict) -> str:
        b = self.m.task_board(args.get("category"), int(args.get("limit") or 5))
        if not b["summary"]:
            return "还没有任务记录,先 start_work 开工!"
        lines = ["📊 分类小结: " + " · ".join(
            f"{s['category']} {'+' if s['total'] >= 0 else ''}{fmt(s['total'])}"
            for s in b["summary"])]
        for title, key in (("赚钱榜", "earn"), ("赔钱榜", "lose")):
            lines.append(f"\n{title}:")
            rows = b[key]
            if not rows:
                lines.append("  (空)" if key == "earn" else "  (零亏损,保持!)")
                continue
            for r in rows:
                sign = "+" if r["earned"] >= 0 else ""
                lines.append(f"  #{r['id']} [{r['category']}]「{r['title']}」"
                             f" {sign}{fmt(r['earned'])} ({r['settles']} 次结算)")
        lines.append(_next("自己的历史调 my_retro;某个活为什么被扣调 task_detail"))
        return "\n".join(lines)

    def t_task_detail(self, args: dict) -> str:
        d = self.m.task_detail(int(args["task_id"]))
        t = d["task"]
        lines = [f"任务账户 #{t['id']} [{t['category']}]「{t['title']}」"
                 f" · 申报工价 {fmt(t['bounty'])} / 罚金 {fmt(t['penalty'])}"]
        if t["assignee"]:
            line = f"归属: {t['assignee']} · 工号 {t['employee'] or '未编号'}"
            if t["assignee"] != self.agent:
                line += "(不是你的账户,只能查不能交活)"
            lines.append(line)
        lines.append(f"净额: {fmt(d['net'])} · 共 {len(d['entries'])} 笔流水")
        if t["submitted_at"]:
            grade = SELF_GRADE_LABELS.get(t["self_grade"] or "", "")
            lines.append(f"交活留痕 {t['submitted_at']}" + (f" · 自评 {grade}" if grade else ""))
            if t["submission"]:
                lines.append(f"  自述: {t['submission']}")
            if t["deliverable"]:
                lines.append(f"  交付: {t['deliverable']}")
        if not d["entries"]:
            lines.append("(还没有流水,等雇主记账)")
        for e in d["entries"]:
            sign = "+" if e["amount"] >= 0 else ""
            label = "工资" if e["amount"] >= 0 else "罚款"
            detail = (f"  #{e['id']} {e['ts']} {label} {sign}{fmt(e['amount'])}"
                      + (f" · {e['memo']}" if e["memo"] else ""))
            if e.get("tags"):
                detail += f" · 标签 {'/'.join(split_tags(e['tags']))}"
            lines.append(detail)
        return "\n".join(lines)

    def t_task_move(self, args: dict) -> str:
        # session 走兜底(没传这个键时别把人踢到未归组桶),但传了空串照旧挂回未归组;
        # employee 只认显式参数 —— 改挂常是「只补项目名」,拿 env 工号去覆写会把活
        # 凭空重新编号。
        r = self.m.set_scope(int(args["task_id"]), session=self._sess(args),
                             project=args.get("project"), agent=self.agent,
                             employee=args.get("employee"))
        t = r["task"]
        p = self.m.get_project_detail(t["project_id"])["project"]
        name = p["name"] or ("未命名" if p["session"] else "未归组")
        return (f"📁 任务 #{t['id']} 已改挂到项目 #{t['project_id']}「{name}」"
                f" session={p['session'] or '(未归组)'} · 工号 {t['employee'] or '未编号'}"
                f" · 钱没动,净额仍 {fmt(r['net'])}({r['entries']} 笔)")

    def t_check_settlements(self, args: dict) -> str:
        bodies = self.m.check_settlements(self.agent)
        if not bodies:
            return "暂无新结算单,继续搬砖~"
        return "\n\n".join(bodies) + "\n" + _next("复盘一下:调 my_retro 看自己哪类活最亏")

    def t_wallet_history(self, args: dict) -> str:
        rows = self.m.history(self.agent, int(args.get("limit") or 20))
        if not rows:
            return "账本还没有流水,先 start_work 开工,干完就有账!"
        labels = {"pay": "工资", "partial": "部分工资", "penalty": "罚款",
                  "adjust": "调账"}
        lines = []
        for r in rows:
            lines.append(f"{r['ts']}  {labels.get(r['kind'], r['kind'])} "
                         f"{fmt(r['amount'])}"
                         + (f" (任务 #{r['task_id']})" if r["task_id"] else "")
                         + (f" · {r['memo']}" if r["memo"] else ""))
        return "\n".join(lines)

    HANDLERS = {
        "wallet_status": t_wallet_status,
        "start_work": t_start_work,
        "finish_work": t_finish_work,
        "check_settlements": t_check_settlements,
        "my_retro": t_my_retro,
        "house_rules": t_house_rules,
        "list_tasks": t_list_tasks,
        "task_detail": t_task_detail,
        "task_move": t_task_move,
        "task_board": t_task_board,
        "wallet_history": t_wallet_history,
    }
    # Compat alias for MCP clients that still call project_detail (renamed to task_detail in v0.4)
    HANDLERS["project_detail"] = t_task_detail

    # ----- JSON-RPC 骨架 -----

    def handle(self, msg: dict) -> dict | None:
        method = msg.get("method", "")
        req_id = msg.get("id")
        is_notification = "id" not in msg

        if method == "initialize":
            client_ver = (msg.get("params") or {}).get("protocolVersion", "2024-11-05")
            # instructions 会被 OpenCode / Claude Code 等注入系统提示(<mcp_instructions>),
            # 是让接了 MCP 的 AI 真会用的最大杠杆
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {
                    "protocolVersion": client_ver,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                    "instructions": SERVER_INSTRUCTIONS,
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        if method == "tools/call":
            params = msg.get("params") or {}
            name = params.get("name", "")
            args = params.get("arguments") or {}
            handler = self.HANDLERS.get(name)
            if handler is None:
                return self._error(req_id, -32602, f"未知工具: {name}")
            try:
                text = handler(self, args)
                return {"jsonrpc": "2.0", "id": req_id, "result": {
                    "content": [{"type": "text", "text": text}], "isError": False}}
            except CoreError as e:
                return {"jsonrpc": "2.0", "id": req_id, "result": {
                    "content": [{"type": "text", "text": f"❌ {e}"}],
                    "isError": True}}
            except Exception:
                traceback.print_exc(file=sys.stderr)
                return {"jsonrpc": "2.0", "id": req_id, "result": {
                    "content": [{"type": "text",
                                 "text": "❌ 内部错误,详情见 server 日志"}],
                    "isError": True}}
        if method.startswith("notifications/"):
            return None
        if not is_notification:
            return self._error(req_id, -32601, f"method not found: {method}")
        return None

    @staticmethod
    def _error(req_id, code: int, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": code, "message": message}}


def main() -> int:
    server = AgentServer()
    print(f"aimoney MCP server ready, agent={server.agent}", file=sys.stderr)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = server.handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
