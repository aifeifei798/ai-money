"""MCP Streamable HTTP 传输测试:initialize/tools/list/tools/call、token、身份头。"""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))

from aimoney import mcp_http
from aimoney.core import AImoney
from mcp_contract import EXPECTED_TOOLS, MONEY_OPS  # noqa: E402


def rpc(method, params=None, id_=1):
    msg = {"jsonrpc": "2.0", "method": method, "id": id_}
    if params is not None:
        msg["params"] = params
    return json.dumps(msg).encode("utf-8")


class McpHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db = os.path.join(self.tmp.name, "mcp.db")
        m = AImoney(db)
        m.start_work("coder-9", "远程活", 30000, 0, "功能")  # $300,在 L3 价带内
        mcp_http._default_srv = None
        mcp_http._agents.clear()
        # AImoney 懒加载 env,先设好再实例化缓存的 AgentServer
        self.db_env = os.environ.get("AIMONEY_DB")
        os.environ["AIMONEY_DB"] = db
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), mcp_http.McpHandler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        mcp_http._default_srv = None
        mcp_http._agents.clear()
        if self.db_env is None:
            os.environ.pop("AIMONEY_DB", None)
        else:
            os.environ["AIMONEY_DB"] = self.db_env
        self.tmp.cleanup()

    def post(self, body, headers=None, path="/mcp"):
        req = Request(self.base + path, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except Exception as e:  # urllib 把 4xx/5xx 当异常
            return getattr(e, "code", 0), getattr(e, "read", lambda: b"")()

    def initialize(self, headers=None):
        status, body = self.post(rpc("initialize",
                                     {"protocolVersion": "2025-03-26",
                                      "clientInfo": {"name": "t"}}), headers)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_initialize_and_tools_list(self):
        init = self.initialize()
        self.assertEqual(init["result"]["serverInfo"]["name"], "aimoney")
        # HTTP 版与 stdio 版共用同一个 handle():instructions 也必须下发
        self.assertTrue(init["result"].get("instructions"))
        status, body = self.post(rpc("tools/list"))
        self.assertEqual(status, 200)
        tools = json.loads(body)["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(names, EXPECTED_TOOLS)
        # 边界:没有任何资金操作工具(排除 settle/adjust/post/claim 等)
        self.assertFalse(names & MONEY_OPS)

    def test_tools_call_wallet_status(self):
        self.initialize()
        status, body = self.post(
            rpc("tools/call", {"name": "wallet_status", "arguments": {}}),
            headers={"X-Aimoney-Agent": "coder-9"})
        self.assertEqual(status, 200)
        result = json.loads(body)["result"]
        self.assertFalse(result["isError"])
        self.assertIn("coder-9", result["content"][0]["text"])

    def test_tools_call_core_error_is_iserror(self):
        self.initialize()
        status, body = self.post(rpc("tools/call",
                                     {"name": "start_work",
                                      "arguments": {"title": "远程活", "bounty": "+inf"}}))
        self.assertEqual(status, 200)  # MCP:业务错误不是 HTTP 错误
        result = json.loads(body)["result"]
        self.assertTrue(result["isError"])
        self.assertIn("❌", result["content"][0]["text"])

    def test_unknown_tool_and_method(self):
        self.initialize()
        status, body = self.post(rpc("tools/call", {"name": "settle_task",
                                                    "arguments": {}}))
        self.assertEqual(json.loads(body)["error"]["code"], -32602)
        status, body = self.post(rpc("no/such/method"))
        self.assertEqual(json.loads(body)["error"]["code"], -32601)

    def test_bad_json_and_non_object(self):
        status, body = self.post(b"{not json")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], -32700)
        status, body = self.post(b"[1,2,3]")
        self.assertEqual(json.loads(body)["error"]["code"], -32600)

    def test_notification_gets_202_empty_body(self):
        self.initialize()
        status, body = self.post(json.dumps(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}).encode())
        self.assertEqual(status, 202)
        self.assertEqual(body, b"")

    def test_agent_header_overrides_identity(self):
        self.initialize()
        status, body = self.post(
            rpc("tools/call", {"name": "wallet_status", "arguments": {}}),
            headers={"X-Aimoney-Agent": "pi-agent"})
        self.assertEqual(status, 200)
        self.assertIn("pi-agent", json.loads(body)["result"]["content"][0]["text"])

    def test_employee_header_splits_the_ledger(self):
        """同一项目组两个工号:工资条各自算分账,身份缓存按三元组分开。"""
        m = AImoney(os.environ["AIMONEY_DB"])
        alpha = m.start_work("remote-team", "甲的活", 30000, employee="alpha")
        beta = m.start_work("remote-team", "乙的活", 30000, employee="beta")
        m.settle_task(alpha["id"], 600)
        m.settle_task(beta["id"], -300)
        self.initialize()

        texts = {}
        for emp, want in (("alpha", "分账: $6.00"), ("beta", "分账: $-3.00")):
            status, body = self.post(
                rpc("tools/call", {"name": "wallet_status", "arguments": {}}),
                headers={"X-Aimoney-Agent": "remote-team",
                         "X-Aimoney-Employee": emp})
            self.assertEqual(status, 200)
            text = json.loads(body)["result"]["content"][0]["text"]
            self.assertIn(f"[👤 工号] {emp}", text)
            self.assertIn(want, text)
            texts[emp] = text
        self.assertNotEqual(texts["alpha"], texts["beta"])
        # 两个身份必须各拿一个缓存实例 —— 共用会把信誉/连击串在一起
        self.assertGreaterEqual(len(mcp_http._agents), 2)

        # 没传工号 → 按 session 编号;同一 session 复用缓存
        status, body = self.post(
            rpc("tools/call", {"name": "wallet_status", "arguments": {}}),
            headers={"X-Aimoney-Agent": "remote-team", "X-Aimoney-Session": "ses-9"})
        self.assertIn("[👤 工号] ses-9", json.loads(body)["result"]["content"][0]["text"])
        self.assertIn(("remote-team", None, "ses-9"), mcp_http._agents)

    def test_identity_cache_is_bounded(self):
        """身份按三元组缓存,必须有上限:狂开新工号不能把服务撑爆。"""
        orig = mcp_http._SERVER_CACHE_MAX
        mcp_http._SERVER_CACHE_MAX = 2
        try:
            for i in range(5):
                self.post(rpc("tools/call", {"name": "wallet_status",
                                             "arguments": {}}),
                          headers={"X-Aimoney-Agent": f"team{i}"})
            self.assertLessEqual(len(mcp_http._agents), 2)
            self.assertIn(("team4", None, None), mcp_http._agents)
            self.assertNotIn(("team0", None, None), mcp_http._agents)
        finally:
            mcp_http._SERVER_CACHE_MAX = orig

    def test_token_required_when_configured(self):
        mcp_http.McpHandler.token = "secret-token"
        try:
            status, body = self.post(rpc("initialize", {}))
            self.assertEqual(status, 401)
            self.assertEqual(json.loads(body)["error"]["code"], -32001)
            status, body = self.post(rpc("initialize", {}),
                                     headers={"Authorization": "Bearer wrong"})
            self.assertEqual(status, 401)
            status, body = self.post(rpc("initialize", {}),
                                     headers={"Authorization": "Bearer secret-token"})
            self.assertEqual(status, 200)
            # 大小写与多余空白容错:Bearer 头 scheme 大小写不敏感
            status, _ = self.post(rpc("initialize", {}),
                                  headers={"Authorization": "bearer secret-token "})
            self.assertEqual(status, 200)
            # /health 不受 token 影响(容器健康探测用)
            req = Request(self.base + "/health")
            with urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 200)
        finally:
            mcp_http.McpHandler.token = None

    def test_serve_refuses_public_bind_without_token(self):
        with self.assertRaises(RuntimeError):
            mcp_http.serve(port=17799, host="0.0.0.0", db=None, token=None)

    def test_health_open(self):
        req = Request(self.base + "/health")
        with urlopen(req, timeout=5) as r:
            self.assertEqual(json.loads(r.read())["ok"], True)


if __name__ == "__main__":
    unittest.main()
