"""MCP over HTTP:把同一个 JSON-RPC 核心挂成远程 MCP 服务。

用途:把 ai-money 跑在远端主机(如局域网里的 Pi),AI 客户端用
`remote`/`http` 类型的 MCP 配置连过来 —— 账本只有一份,不用每台机器
复制库。协议走 Streamable HTTP 的单请求/单响应模式:POST 一条 JSON-RPC,
回一条 JSON;通知回 202;不做 SSE、不做会话 ID(核心本身无状态)。

- 传输:POST /mcp(也接受 POST /),Content-Type application/json。
- 认证:环境变量 AIMONEY_MCP_TOKEN(或 --token)。非回环地址绑定时必须
  配 token;配了之后要求请求头 `Authorization: Bearer <token>`
  (恒定时间比对)。回环地址没配 token 就裸跑(本机开发用)。
- 身份:默认取 AIMONEY_AGENT / AIMONEY_EMPLOYEE;每个请求可用 `X-Aimoney-Agent`、
  `X-Aimoney-Employee`(工位号)、`X-Aimoney-Session`(会话 id)覆盖 —— 工号没给就
  退回 session。同一 (项目组, 工号, 会话) 复用同一个 server 实例(缓存有上限,
  按最近使用挤出最老的)。
- 安全边界不变:只暴露 mcp_server.TOOLS(只读 + 开工登记),没有资金操作。
"""
from __future__ import annotations

import collections
import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .mcp_server import AgentServer, SERVER_INFO

MAX_BODY = 64 * 1024
TOKEN_ENV = "AIMONEY_MCP_TOKEN"
LOOPBACK = ("127.0.0.1", "::1", "localhost")


def _bearer_ok(provided: str | None, token: str) -> bool:
    """从 Authorization 头取 Bearer token,恒定时间比对。"""
    if not provided:
        return False
    scheme, _, value = provided.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(value.strip(), token)


class McpHandler(BaseHTTPRequestHandler):
    token: str | None = None   # serve() 注入;None = 不认证(仅限回环)

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, obj: dict | None):
        body = b"" if obj is None else json.dumps(
            obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        if obj is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        route = self.path.split("?")[0]
        if route == "/health":
            self._send(200, {"ok": True, "server": SERVER_INFO})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        route = self.path.split("?")[0]
        if route not in ("/mcp", "/"):
            self._send(404, {"error": "not found"})
            return
        if self.token and not _bearer_ok(self.headers.get("Authorization"),
                                        self.token):
            self._send(401, {
                "error": {"code": -32001, "message": "缺少或错误的 MCP token"}})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._send(413, {
                    "error": {"code": -32000, "message": "请求体过大"}})
                return
            msg = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(msg, dict):
                self._send(400, {
                    "error": {"code": -32600,
                              "message": "需要单条 JSON-RPC 对象"}})
                return
        except json.JSONDecodeError:
            self._send(400, {
                "error": {"code": -32700, "message": "JSON 解析失败"}})
            return

        # 每个请求可带自己的身份(项目组 / 工号 / 会话);同一身份复用同一个实例
        # (Store 每方法一把连接,缓存实例跨线程安全)
        agent = self.headers.get("X-Aimoney-Agent") or None
        employee = self.headers.get("X-Aimoney-Employee") or None
        session = self.headers.get("X-Aimoney-Session") or None
        server = (_server_for(agent, employee, session)
                  if agent or employee or session else _default_server())
        resp = server.handle(msg)
        self._send(202 if resp is None else 200, resp)


_default_srv: AgentServer | None = None

# per-身份 缓存:避免每次请求都重建 Core/Store(SQLite 连接)。键含会话 —— 工号
# 没显式声明时 session 就是工号,不拆开的话两个客户端会共用同一份信誉。
# 有上限:远程端会话 id 是一轮一轮换的,不设上限等于慢慢攒内存。
_SERVER_CACHE_MAX = 128
_agents: collections.OrderedDict[tuple[str | None, str | None, str | None],
                                 AgentServer] = collections.OrderedDict()


def _default_server() -> AgentServer:
    global _default_srv
    if _default_srv is None:
        _default_srv = AgentServer()
    return _default_srv


def _server_for(agent: str | None, employee: str | None,
                session: str | None) -> AgentServer:
    key = (agent, employee, session)
    srv = _agents.get(key)
    if srv is None:
        srv = AgentServer(agent, employee, session)
        _agents[key] = srv
        while len(_agents) > _SERVER_CACHE_MAX:
            _agents.popitem(last=False)
    else:
        _agents.move_to_end(key)
    return srv


def serve(port: int = 17790, host: str = "127.0.0.1", db: str | None = None,
          token: str | None = None):
    """启动 HTTP 形态的 MCP server。

    db 目前只是接 CLI 参数透传用:身份与库路径都走环境变量
    (AIMONEY_DB / AIMONEY_AGENT / AIMONEY_MCP_TOKEN)。
    """
    token = token or os.environ.get(TOKEN_ENV) or None
    if not token and host not in LOOPBACK:
        raise RuntimeError(
            f"绑定 {host} 是对外地址,必须设置 {TOKEN_ENV}(或 --token)——"
            "MCP token 就是远程侧的访问口令,不设等于向整个网络裸开门")
    McpHandler.token = token
    httpd = ThreadingHTTPServer((host, port), McpHandler)
    print(f"aimoney MCP over http://{'127.0.0.1' if host in LOOPBACK else host}:{port}/mcp"
          f"  (auth={'Bearer token' if token else '无,仅回环'})  Ctrl+C 退出")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main() -> int:
    from .cli import build_parser
    args = build_parser().parse_args(["mcp-serve"])
    serve(port=args.port, host=args.host, db=args.db, token=args.token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
