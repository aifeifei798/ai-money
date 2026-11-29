"""webui 冒烟:静态页 + 只读 API + 密钥保护的记账操作 + 安全边界。"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from aimoney import security, webui
from aimoney.core import AImoney


class WebuiTest(unittest.TestCase):
    tmp = None
    httpd = None
    port = None
    kf = None
    key = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "w.db"
        cls.kf = Path(cls.tmp.name) / "admin.key"
        cls.env_patch = patch.dict(os.environ, {"AIMONEY_ADMIN_KEY": ""})
        cls.env_patch.start()
        with patch.object(security, "key_file", lambda: cls.kf):
            cls.key = security.ensure_admin_key()
        os.environ["AIMONEY_ADMIN_KEY"] = cls.key  # 服务端校验与客户端一致
        m = AImoney(cls.db)
        m.start_work("coder-9", "写登录模块", 10000, 30000, category="功能")
        webui.Handler.m = m
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), webui.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.env_patch.stop()
        cls.tmp.cleanup()

    def get(self, path, key="__default__"):
        """数据接口要雇主密钥;key=None 不带密钥头,显式字符串用指定值。"""
        headers = {"Accept": "application/json"}
        if key == "__default__":
            headers["X-Admin-Key"] = self.key
        elif key is not None:
            headers["X-Admin-Key"] = key
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                    headers=headers)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def get_with_headers(self, path):
        """返回 (status, body, headers),用于断言安全响应头(带密钥)。"""
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                    headers={"Accept": "application/json",
                                             "X-Admin-Key": self.key})
        with urllib.request.urlopen(req) as r:
            return r.status, r.read(), r.headers

    def raw_get(self, raw_path):
        """用 http.client 发原始请求路径(不规范化),测路径穿越用。"""
        conn = http.client.HTTPConnection("127.0.0.1", self.port)
        conn.request("GET", raw_path)
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, body

    def post(self, path, body, key="__default__"):
        """key 默认带正确密钥;key=None 不带密钥头;显式字符串用指定值。"""
        headers = {"Content-Type": "application/json"}
        if key == "__default__":
            headers["X-Admin-Key"] = self.key
        elif key is not None:
            headers["X-Admin-Key"] = key
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode(),
            headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_index_page(self):
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b'lang="en"', body)                    # 默认英文版,可切中文
        self.assertIn("AI accounts".encode(), body)          # 左栏标题:只列 AI 账户
        self.assertIn(b'id="railAll"', body)                 # 聚合行
        self.assertIn(b'id="scopeAcct"', body)               # 单账户视图(默认 hidden)

    def test_state_api_readonly(self):
        status, body = self.get("/api/state")
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(data["audit_ok"])
        self.assertTrue(any(t["title"] == "写登录模块" for t in data["tasks"]))
        self.assertIn("tasks", data)  # 各区块齐备
        self.assertIn("wallets", data)
        self.assertIn("ledger", data)
        self.assertIn("board", data)

    def test_state_requires_key(self):
        """账本数据不再公开可读:无密钥/错密钥一律 401,静态壳页照常开放。"""
        for path in ("/api/state", "/api/project/1"):
            status, body = self.get(path, key=None)
            self.assertEqual(status, 401, path)
            self.assertIn("雇主密钥", json.loads(body)["error"])
            status, _ = self.get(path, key="wrong-" + self.key)
            self.assertEqual(status, 401, path)
        status, _ = self.get("/", key=None)          # 壳页不门控(前端才能弹登录框)
        self.assertEqual(status, 200)
        status, _ = self.get("/app.js", key=None)
        self.assertEqual(status, 200)
        status, body = self.get("/health", key=None)  # 存活探测开放,给容器 healthcheck 用
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

    def test_money_ops_need_key(self):
        status, data = self.post("/api/settle", {"task_id": 1, "amount_fen": 100},
                                 key=None)
        self.assertEqual(status, 401)
        status, data = self.post("/api/settle", {"task_id": 1, "amount_fen": 100},
                                 key="wrong-" + self.key)
        self.assertEqual(status, 401)
        # 挂任务接口已删除
        status, _ = self.post("/api/post", {"title": "x", "bounty_fen": 100})
        self.assertEqual(status, 404)

    def test_settle_with_key(self):
        m = webui.Handler.m
        m.start_work("coder-9", "写结算模块", 10000, 20000, category="功能")
        status, result = self.post("/api/settle",
                                   {"task_id": 1, "amount_fen": 800,
                                    "note": "比申报的简单,给 8"})
        self.assertEqual(status, 200)
        self.assertEqual(result["amount"], 800)

        status, state = self.get("/api/state")
        state = json.loads(state)
        wallets = {w["agent"]: w for w in state["wallets"]}
        self.assertEqual(wallets["coder-9"]["balance"], 800)
        self.assertTrue(wallets["coder-9"]["level"].startswith("L3"))
        # 收益榜入榜 + 分类正确
        earn = {t["id"]: t for t in state["board"]["earn"]}
        self.assertIn(1, earn)
        self.assertEqual(earn[1]["category"], "功能")

    def test_settle_zero_amount_rejected(self):
        m = webui.Handler.m
        m.start_work("coder-9", "另一个活", 10000)
        status, data = self.post("/api/settle", {"task_id": 2, "amount_fen": 0})
        self.assertEqual(status, 400)

    def test_security_headers_present(self):
        """静态页与 API 都带安全头:CSP / 拒 iframe / 拒 MIME 嗅探。"""
        status, body, headers = self.get_with_headers("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        csp = headers.get("Content-Security-Policy")
        self.assertIsNotNone(csp)
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("connect-src 'self'", csp)
        # 静态页同样带 CSP
        status, body, headers = self.get_with_headers("/")
        self.assertIn("frame-ancestors 'none'", headers.get("Content-Security-Policy") or "")

    def test_settle_non_int_amount_rejected(self):
        """webui 不再 int() 截断:float/bool/字符串/超界金额一律 400。"""
        for bad in (1.5, 500.0, True, "500", 2**63):
            status, data = self.post("/api/settle", {"task_id": 1, "amount_fen": bad})
            self.assertEqual(status, 400, f"amount_fen={bad!r} 应被拒")

    def test_path_traversal_blocked(self):
        """原始请求路径里的 ../ 不能越过 www/ 根目录。"""
        for bad in ("/../admin.key", "/../../etc/passwd", "/www/../admin.key",
                    "/../data/aiwallet.db"):
            status, _ = self.raw_get(bad)
            self.assertEqual(status, 404, f"{bad} 必须 404")

    def test_body_size_limit(self):
        """超过 MAX_BODY 的请求体直接 413,不读进内存、不碰业务层。"""
        big = json.dumps({"task_id": 1, "note": "x" * 200_000}).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/settle", data=big,
            headers={"Content-Type": "application/json",
                     "X-Admin-Key": self.key}, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                self.fail("超大请求体不该返回 2xx")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 413)
            self.assertIn("过大", e.read().decode())


if __name__ == "__main__":
    unittest.main()
