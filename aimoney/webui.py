"""雇主 dashboard:静态页 + JSON API。

- 静态页在 aimoney/www/,只用 Python 标准库托管,零依赖。
- 绑定 127.0.0.1;GET /api/state 只读无需密钥,所有资金操作
  (settle / entry edit / delete)必须带 X-Admin-Key 并校验 —— 浏览器页面
  要先用「记住密钥」保存 data/admin.key 的值。
- 未知路由先 404 再谈密钥(不给密钥探测留 oracle);请求体有大小上限。
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import security
from .core import AImoney, CoreError
from .security import AuthError

WWW = Path(__file__).resolve().parent / "www"
CONTENT_TYPES = {".html": "text/html; charset=utf-8",
                 ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8",
                 ".svg": "image/svg+xml"}
MAX_BODY = 64 * 1024  # 请求体上限:记账请求实际 <2KB,64KB 足够宽裕

# 前端无第三方资源、无内联脚本/样式,CSP 可以收紧到只允许同源。
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; "
       "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def state_payload(m: AImoney) -> dict:
    """只读状态:任务 / 钱包 / 收益榜 / 流水 / 对账结果。"""
    wallets = []
    for row in m.store.q("SELECT agent FROM wallets ORDER BY total_earned DESC"):
        w = m.wallet(row["agent"])
        wallets.append({
            "agent": w["agent"], "balance": w["balance"],
            "total_earned": w["total_earned"], "streak": w["streak"],
            "level": w["level"]["title"], "level_index": w["level"]["index"],
        })
    # 流水区取全部 agent 最近 30 笔
    rows = m.store.q("SELECT * FROM ledger ORDER BY id DESC LIMIT 30")
    recent = m.store.q(
        "SELECT id, ts, agent, task_id, amount, verdict FROM settlements"
        " ORDER BY id DESC LIMIT 10")
    audit = m.audit()
    return {
        "tasks": m.projects(page=None)["tasks"],  # 带净额/笔数,前端分页
        "wallets": wallets,
        "board": m.task_board(None, 5),
        "ledger": [dict(r) for r in rows],
        "settlements": [dict(r) for r in recent],
        "audit_ok": audit["ok"],
        "audit_problems": audit["problems"],
    }


class Handler(BaseHTTPRequestHandler):
    m: AImoney  # 由 serve() 注入

    # ---- 基础 ----

    def log_message(self, fmt, *args):  # 安静一点
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", CSP)
        if ctype.startswith("text/html") or ctype.startswith("application/json"):
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _static(self, name: str):
        # resolve 后再做相对性判断:兄弟目录(wwwx)与符号链接都过不去
        root = WWW.resolve()
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            self._json(404, {"error": "not found"})
            return
        ctype = CONTENT_TYPES.get(path.suffix, "application/octet-stream")
        self._send(200, path.read_bytes(), ctype)

    # ---- GET ----

    def do_GET(self):
        route = self.path.split("?")[0]
        if route == "/api/state":
            try:
                self._json(200, state_payload(self.m))
            except Exception as e:  # 数据层异常也要给前端可读信息
                self._json(500, {"error": str(e)})
        elif route.startswith("/api/project/"):
            try:
                task_id = int(route.rsplit("/", 1)[1])
                self._json(200, self.m.project_detail(task_id))
            except ValueError:
                self._json(400, {"error": "项目编号格式不对"})
            except CoreError as e:
                self._json(404, {"error": str(e)})
            except Exception as e:
                self._json(500, {"error": str(e)})
        elif route in ("/", "/index.html"):
            self._static("index.html")
        else:
            self._static(route.lstrip("/"))

    # ---- POST(资金操作,必须持密钥) ----

    def do_POST(self):
        route = self.path.split("?")[0]
        allowed = ("/api/settle", "/api/entry/edit", "/api/entry/delete",
                   "/api/project/delete")
        if route not in allowed:
            self._json(404, {"error": "not found"})
            return
        try:
            security.verify(self.headers.get("X-Admin-Key"))
        except AuthError as e:
            self._json(401, {"error": str(e)})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._json(413, {"error": "请求体过大"})
                return
            body = json.loads(self.rfile.read(length) or b"{}")
            if route == "/api/settle":
                result = self.m.settle_task(
                    int(body["task_id"]), body["amount_fen"],
                    str(body.get("note") or ""), "web-boss")
            elif route == "/api/entry/edit":
                result = self.m.edit_entry(
                    int(body["ledger_id"]), body["amount_fen"],
                    str(body.get("note") or ""), "web-boss")
            elif route == "/api/entry/delete":
                result = self.m.delete_entry(int(body["ledger_id"]))
            else:  # /api/project/delete
                result = self.m.delete_task(int(body["task_id"]))
            self._json(200, result)
        except (KeyError, ValueError, TypeError):
            self._json(400, {"error": "请求字段缺失或格式不对:检查 task_id/amount_fen/ledger_id。"})
        except CoreError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:
            self._json(500, {"error": str(e)})


def serve(port: int = 17788, db: str | None = None):
    Handler.m = AImoney(db)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"aimoney 结算台:http://127.0.0.1:{port}  (Ctrl+C 退出)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
