"""雇主 dashboard:静态页 + JSON API。

- 静态页在 aimoney/www/,只用 Python 标准库托管,零依赖。
- 默认绑 127.0.0.1,可用 --host/AIMONEY_HOST 改绑(如 0.0.0.0 供局域网访问)。
- 账本数据接口 GET /api/state、GET /api/project/<id> 同样必须带 X-Admin-Key:
  记账台不再公开可读 —— 没有密钥就登不了。静态壳页与 GET /health 开放。
- 资金操作(settle / entry edit / delete)必须带 X-Admin-Key 并校验。
- 未知路由先 404 再谈密钥(不给密钥探测留 oracle);请求体有大小上限。
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from . import __version__, security
from .core import (AImoney, CoreError, SETTLE_TAGS, fire_thresholds, rehire_threshold)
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


def _page_int(params: dict, name: str, default: int) -> int:
    """分页参数:非数字转成可读的 400,别让 ValueError 冒成 500。"""
    raw = params.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        raise CoreError(f"{name} 得是个整数,收到 {raw!r}") from None


def state_payload(m: AImoney, params: dict | None = None) -> dict:
    """只读状态:项目组行 / 任务 / 收益榜 / 流水 / 对账结果 + 标签页的分页。

    工号与项目不再全量返回 —— 一个项目组有几千个工号时,首屏会把它们全带回去。
    左栏只吃 `teams`(有界,行数 = 项目组数),工号与项目按 query 分页:
    `?agent=<>&emp_page=<>&proj_page=<>&size=<>`。不传 agent 就是跨组的第一页。
    """
    params = params or {}
    agent = params.get("agent") or None
    size = _page_int(params, "size", AImoney.PAGE_DEFAULT)
    emp = m.employee_accounts(agent=agent,
                              page=_page_int(params, "emp_page", 1), size=size)
    proj = m.project_accounts(agent=agent,
                              page=_page_int(params, "proj_page", 1), size=size)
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
    th_total, th_single = fire_thresholds()
    return {
        "tasks": m.task_accounts(page=None)["tasks"],  # 带净额/笔数/交活留痕/项目名,前端分页
        "teams": m.team_summary(),                     # 左栏:项目组行(有界,不随工号数膨胀)
        "wallets": wallets,
        "board": m.task_board(None, 5),
        "ledger": [dict(r) for r in rows],
        "settlements": [dict(r) for r in recent],
        "audit_ok": audit["ok"],
        "audit_problems": audit["problems"],
        "employees": emp["employees"],                 # 当前标签页的工号分账(带在职状态)
        "employee_total": emp["total"],
        "employee_pages": emp["pages"],
        "employee_page": emp["page"],
        "employee_dismissed": emp["dismissed"],
        "projects": proj["projects"],                  # 当前标签页的项目(按 updated_at 倒序)
        "project_total": proj["total"],
        "project_pages": proj["pages"],
        "project_page": proj["page"],
        # 解雇/复职阈值(只读展示):解雇线 0 = 这条口径关掉;复职线 0 = 只许雇主手动放人
        "fire_policy": {"total_fines_fen": th_total, "single_loss_fen": th_single,
                        "rehire_net_fen": rehire_threshold()},
        # 雇主写给 AI 的验收标准 + 可选扣分标签词表(前端据此渲染 chips)
        "house_rules": m.house_rules(),
        "settle_tags": list(SETTLE_TAGS),
    }


def employee_payload(m: AImoney, params: dict) -> dict:
    """员工分账分页:`GET /api/employees?agent=&page=&size=`。"""
    return m.employee_accounts(agent=params.get("agent") or None,
                               page=_page_int(params, "page", 1),
                               size=_page_int(params, "size", AImoney.PAGE_DEFAULT))


def project_payload(m: AImoney, params: dict) -> dict:
    """项目分页:`GET /api/projects?agent=&page=&size=`,按项目时刻(updated_at)倒序。"""
    return m.project_accounts(agent=params.get("agent") or None,
                              page=_page_int(params, "page", 1),
                              size=_page_int(params, "size", AImoney.PAGE_DEFAULT))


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
        # html / json / css / js 一律 no-store:记账台是本机单人工具,缓存省下的那点流量
        # 不值得换来「改了样式怎么没生效」——UA 在没有缓存头时会启发式缓存 css/js,
        # 只有硬刷新才干净;带版本号又得改 index.html,不如直接不缓存。
        if ctype.startswith(("text/html", "text/css", "text/javascript",
                             "application/javascript", "application/json")):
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

    def _require_key(self) -> bool:
        """数据接口登录门:无正确 X-Admin-Key 一律 401(不泄露有无密钥的差别)。"""
        try:
            security.verify(self.headers.get("X-Admin-Key"))
            return True
        except AuthError:
            self._json(401, {"error": "需要雇主密钥才能打开记账台"})
            return False

    def _params(self) -> dict:
        """查询串 → 单值 dict(同名 key 取第一个)。路由本身不带参数,分页都走 query。"""
        raw = self.path.split("?", 1)[1] if "?" in self.path else ""
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def do_GET(self):
        route = self.path.split("?")[0]
        params = self._params()
        if route == "/health":   # 存活探测:不碰库、不验密钥
            self._json(200, {"ok": True, "name": "aimoney", "version": __version__})
        elif route == "/api/state":
            if not self._require_key():
                return
            try:
                self._json(200, state_payload(self.m, params))
            except CoreError as e:   # 分页参数不合法之类:给 400,前端 toast 可读
                self._json(400, {"error": str(e)})
            except Exception as e:  # 数据层异常也要给前端可读信息
                self._json(500, {"error": str(e)})
        elif route == "/api/employees":
            if not self._require_key():
                return
            try:
                self._json(200, employee_payload(self.m, params))
            except CoreError as e:
                self._json(400, {"error": str(e)})
            except Exception as e:
                self._json(500, {"error": str(e)})
        elif route == "/api/projects":
            if not self._require_key():
                return
            try:
                self._json(200, project_payload(self.m, params))
            except CoreError as e:
                self._json(400, {"error": str(e)})
            except Exception as e:
                self._json(500, {"error": str(e)})
        elif route == "/api/employee":
            if not self._require_key():
                return
            agent = params.get("agent") or ""
            if not agent:
                self._json(400, {"error": "查工号分账得带上项目组(agent)"})
                return
            try:
                emp = params.get("employee") or ""
                out = self.m.employee_view(agent, employee=emp)
                out["dismissals"] = self.m.dismissals(agent, emp, limit=8)
                self._json(200, out)
            except CoreError as e:
                self._json(404, {"error": str(e)})
            except Exception as e:
                self._json(500, {"error": str(e)})
        elif route == "/api/dismissals":
            if not self._require_key():
                return
            try:
                self._json(200, {"dismissals": self.m.dismissals(
                    params.get("agent") or None, params.get("employee") or None,
                    limit=int(params.get("limit") or 20))})
            except ValueError:
                self._json(400, {"error": "limit 得是个整数"})
            except Exception as e:
                self._json(500, {"error": str(e)})
        elif route.startswith("/api/task/"):
            if not self._require_key():
                return
            try:
                task_id = int(route.rsplit("/", 1)[1])
                self._json(200, self.m.task_detail(task_id))
            except ValueError:
                self._json(400, {"error": "任务编号格式不对"})
            except CoreError as e:
                self._json(404, {"error": str(e)})
            except Exception as e:
                self._json(500, {"error": str(e)})
        elif route.startswith("/api/project/"):
            if not self._require_key():
                return
            try:
                project_id = int(route.rsplit("/", 1)[1])
                self._json(200, self.m.get_project_detail(project_id))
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
                   "/api/task/delete", "/api/project/delete", "/api/rules",
                   "/api/fire", "/api/reinstate")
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
                    str(body.get("note") or ""), "web-boss", tags=body.get("tags"))
            elif route == "/api/entry/edit":
                # tags 不传 = 保留原标签;传了(含空列表) = 覆盖
                result = self.m.edit_entry(
                    int(body["ledger_id"]), body["amount_fen"],
                    str(body.get("note") or ""), "web-boss", tags=body.get("tags"))
            elif route == "/api/entry/delete":
                result = self.m.delete_entry(int(body["ledger_id"]))
            elif route == "/api/task/delete":
                result = self.m.delete_task(int(body["task_id"]))
            elif route == "/api/project/delete":
                result = self.m.delete_project(int(body["project_id"]))
            elif route == "/api/rules":
                text = self.m.set_house_rules(str(body.get("text") or ""))
                result = {"house_rules": text, "cleared": not text}
            elif route == "/api/fire":
                # 雇主手动解雇:不动钱,只改在职状态 + 记一条解雇事件
                result = self.m.fire_employee(
                    str(body.get("agent") or ""), str(body.get("employee") or ""),
                    reason=str(body.get("reason") or ""), actor="web-boss")
            elif route == "/api/reinstate":
                # reason/note 两个都认:前端统一发 reason,CLI 那边叫 --reason→note
                result = self.m.reinstate_employee(
                    str(body.get("agent") or ""), str(body.get("employee") or ""),
                    note=str(body.get("note") or body.get("reason") or ""),
                    actor="web-boss")
            self._json(200, result)
        except (KeyError, ValueError, TypeError):
            self._json(400, {"error": "请求字段缺失或格式不对:记账要 task_id/amount_fen,"
                                      "解雇与复职要 agent/employee。"})
        except CoreError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:
            self._json(500, {"error": str(e)})


def serve(port: int = 17788, db: str | None = None, host: str = "127.0.0.1"):
    Handler.m = AImoney(db)
    httpd = ThreadingHTTPServer((host, port), Handler)
    shown = "127.0.0.1" if host in ("127.0.0.1", "localhost", "::1") else host
    print(f"aimoney 结算台:http://{shown}:{port}  (Ctrl+C 退出)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
