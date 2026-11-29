"""webui 冒烟:静态页 + 只读 API + 密钥保护的记账操作。"""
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

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as r:
            return r.status, r.read()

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


if __name__ == "__main__":
    unittest.main()
