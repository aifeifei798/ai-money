"""aimoney MCP server(agent 端)—— 零依赖 stdio 实现。

协议:每行一条 JSON-RPC 2.0 消息(newline-delimited),响应写 stdout
并立即 flush,日志走 stderr。实现 initialize / tools/list / tools/call
/ ping,足以接入 ZCode / Claude Code 等标准 MCP 客户端。

只暴露 agent 干活相关工具,没有任何资金操作 —— 防止 agent 自己给
自己发工资;发钱/罚款只能由持雇主密钥的一侧(CLI/Web)验收核算触发。

运行:python3 -m aimoney.mcp_server 或直接 python3 aimoney/mcp_server.py
身份:环境变量 AIMONEY_AGENT(默认 default-agent)
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

try:
    from . import paystub
    from .core import AImoney, CoreError
    from .money import fmt, parse_money
except ImportError:  # 允许直接以脚本方式运行
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from aimoney import paystub
    from aimoney.core import AImoney, CoreError
    from aimoney.money import fmt, parse_money

SERVER_INFO = {"name": "aimoney", "version": "0.1.0"}

TOOLS = [
    {
        "name": "wallet_status",
        "description": (
            "查自己的工资条:余额、等级、连击、累计收入、动态提示。"
            "干好任务发工资,干砸任务扣罚款,余额可以为负(负债)。"),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "start_work",
        "description": (
            "开工登记:把正在干的活登记成一个项目账户并给自己定价 —— 干活即任务,"
            "不需要雇主挂出。申报价必须在当前职级的单件价带内(级别越高能接的"
            "单越大,想接大活先攒战绩晋升)。账户可以反复记账:雇主干好了 +工资,"
            "发现bug干砸了 −罚款,净额 = Σ流水;记账金额雇主说了算。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "要干的活,一句话说清"},
                "bounty": {"type": "string", "description": "自己申报的工价(美元),如 \"300\" 或 \"$1,200\",须在职级价带内"},
                "category": {
                    "type": "string",
                    "description": "任务分类:功能/修复/重构/测试/文档/运维/调研/其他,不传默认其他"},
                "penalty": {"type": "string", "description": "自己申报的罚金,默认 \"0\""},
                "desc": {"type": "string", "description": "任务说明(可选)"},
            },
            "required": ["title", "bounty"],
        },
    },
    {
        "name": "list_tasks",
        "description": (
            "项目账户分页列表(一页 10 个):每个项目 = 一个账户,净额 = Σ流水;"
            "往账户上可以反复记账(+工资 / −罚款)。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "page": {"type": "integer",
                         "description": "页码,从 1 起,不传返回第 1 页"},
            },
        },
    },
    {
        "name": "check_settlements",
        "description": (
            "领结算单:领取未读的工资条(雇主核算结果 + 余额变化 + 激励提示),"
            "领完自动标记已读。"),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "task_board",
        "description": (
            "任务收益榜:赚钱榜 + 赔钱榜,按任务的结算净收益排序,可按分类过滤,"
            "附每个分类的净收益小结 —— 哪类活最来钱、哪类容易砸,一目了然。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "只看某分类:功能/修复/重构/测试/文档/运维/调研/其他"},
                "limit": {"type": "integer", "description": "每榜条数,默认 5"},
            },
        },
    },
    {
        "name": "project_detail",
        "description": (
            "查项目账户明细:申报信息、净额、全部流水(每条 ±金额/时间/评语)——"
            "AI 想查自己的账随时能查,谁给你发过钱、罚过款、说过什么一目了然。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "integer", "description": "项目编号"},
            },
            "required": ["task_id"],
        },
    },
    {
        "name": "wallet_history",
        "description": "查自己的账本流水:每笔工资/罚款/调账。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "最近 N 条,默认 20"},
            },
        },
    },
]


class AgentServer:
    def __init__(self, agent: str | None = None):
        self.agent = (agent
                      or os.environ.get("AIMONEY_AGENT")
                      or "default-agent")
        self._m: AImoney | None = None

    @property
    def m(self) -> AImoney:
        if self._m is None:
            self._m = AImoney()
        return self._m

    # ----- 工具实现(只读 + 干活,无资金操作) -----

    def t_wallet_status(self, args: dict) -> str:
        w = self.m.wallet(self.agent)
        text = paystub.render_status(w)
        if w["n_unread_settlements"]:
            text += f"\nℹ️ 有 {w['n_unread_settlements']} 张未读结算单,调用 check_settlements 领取"
        return text

    def t_start_work(self, args: dict) -> str:
        t = self.m.start_work(
            self.agent, str(args["title"]), parse_money(str(args["bounty"])),
            parse_money(str(args.get("penalty") or "0")),
            str(args.get("desc") or ""), args.get("category"))
        return (f"🛠️ 已开工 #{t['id']} [{t['category']}]「{t['title']}」"
                f"(申报工价 {fmt(t['bounty'])} / 罚金 {fmt(t['penalty'])},"
                f"雇主记账时说了算)。开干,干完就行!")

    def t_list_tasks(self, args: dict) -> str:
        p = self.m.projects(int(args.get("page") or 1))
        if not p["tasks"]:
            return ("还没有项目账户。要干活就先 start_work 开工登记,"
                    "干完雇主会直接记账!")
        lines = [f"项目账户 · 第 {p['page']}/{p['pages']} 页 · 共 {p['total']} 个"]
        for t in p["tasks"]:
            net = t["net"]
            sign = "+" if net >= 0 else ""
            line = (f"#{t['id']} [{t['category']}]「{t['title']}」"
                    f" 净额 {sign}{fmt(net)} · {t['entries']} 笔流水"
                    f" · 申报工价 {fmt(t['bounty'])}")
            if t["verdict_note"]:
                line += f" · 最近评语 {t['verdict_note']}"
            lines.append(line)
        lines.append("→ 账户可以反复记账;干完一件活雇主就往对应账户上记一笔(+工资 / −罚款)。")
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
        return "\n".join(lines)

    def t_project_detail(self, args: dict) -> str:
        d = self.m.project_detail(int(args["task_id"]))
        t = d["task"]
        lines = [f"项目账户 #{t['id']} [{t['category']}]「{t['title']}」"
                 f" · 申报工价 {fmt(t['bounty'])} / 罚金 {fmt(t['penalty'])}"]
        lines.append(f"净额: {fmt(d['net'])} · 共 {len(d['entries'])} 笔流水")
        if not d["entries"]:
            lines.append("(还没有流水,等雇主记账)")
        for e in d["entries"]:
            sign = "+" if e["amount"] >= 0 else ""
            label = "工资" if e["amount"] >= 0 else "罚款"
            lines.append(f"  #{e['id']} {e['ts']} {label} {sign}{fmt(e['amount'])}"
                         + (f" · {e['memo']}" if e["memo"] else ""))
        return "\n".join(lines)

    def t_check_settlements(self, args: dict) -> str:
        bodies = self.m.check_settlements(self.agent)
        if not bodies:
            return "暂无新结算单,继续搬砖~"
        return "\n\n".join(bodies)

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
                         + (f" (任务 #{r['task_id']})" if r["task_id"] else ""))
        return "\n".join(lines)

    HANDLERS = {
        "wallet_status": t_wallet_status,
        "start_work": t_start_work,
        "list_tasks": t_list_tasks,
        "project_detail": t_project_detail,
        "check_settlements": t_check_settlements,
        "task_board": t_task_board,
        "wallet_history": t_wallet_history,
    }

    # ----- JSON-RPC 骨架 -----

    def handle(self, msg: dict) -> dict | None:
        method = msg.get("method", "")
        req_id = msg.get("id")
        is_notification = "id" not in msg

        if method == "initialize":
            client_ver = (msg.get("params") or {}).get("protocolVersion", "2024-11-05")
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {
                    "protocolVersion": client_ver,
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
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
