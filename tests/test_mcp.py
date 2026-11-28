"""MCP server 冒烟测试:直接以脚本方式拉起进程(顺带验证 bootstrap),
走一遍 initialize → tools/list → start_work → 雇主记账 → 领工资条。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

EXPECTED_TOOLS = {"wallet_status", "start_work", "list_tasks", "project_detail",
                  "check_settlements", "task_board", "wallet_history"}
MONEY_OPS = {"settle", "post", "adjust", "claim"}  # agent 端绝不暴露资金操作


class McpSmokeTest(unittest.TestCase):
    proc = None
    tmp = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "mcp.db"
        env = os.environ.copy()
        env["AIMONEY_DB"] = str(cls.db)
        env["AIMONEY_AGENT"] = "coder-1"
        env.pop("AIMONEY_ADMIN_KEY", None)
        # cwd 设为 / 验证任意目录下脚本 bootstrap 均可用
        cls.proc = subprocess.Popen(
            [sys.executable, str(REPO / "aimoney" / "mcp_server.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, env=env, cwd="/")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.stdin.close()
        except OSError:
            pass
        cls.proc.wait(timeout=5)
        cls.tmp.cleanup()

    def send(self, obj):
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def recv(self):
        line = self.proc.stdout.readline()
        if not line.strip():
            # 只在进程已退出时才读 stderr,避免阻塞死锁
            if self.proc.poll() is not None:
                self.fail("server 退出:" + self.proc.stderr.read())
            self.fail("server 无响应(进程仍在运行)")
        return json.loads(line)

    def call_tool(self, name, args=None):
        self.send({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": name, "arguments": args or {}}})
        resp = self.recv()
        self.assertIn("result", resp)
        return resp["result"]["content"][0]["text"], resp["result"]["isError"]

    def test_initialize_and_tools(self):
        self.send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-06-18",
                              "capabilities": {}, "clientInfo": {"name": "t"}}})
        resp = self.recv()
        self.assertEqual(resp["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(resp["result"]["serverInfo"]["name"], "aimoney")

        # notification 不应产生响应 → 用 ping 探测队列干净
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.send({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        resp = self.recv()
        self.assertEqual(resp["id"], 2)

        self.send({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        resp = self.recv()
        names = {t["name"] for t in resp["result"]["tools"]}
        self.assertEqual(names, EXPECTED_TOOLS)
        self.assertNotIn("submit_work", names)   # 对话即核算,没有交活步骤
        self.assertFalse(names & MONEY_OPS,
                         "agent 端绝不能暴露资金操作工具!")

        # 未知 method 报 -32601
        self.send({"jsonrpc": "2.0", "id": 4, "method": "resources/list"})
        resp = self.recv()
        self.assertEqual(resp["error"]["code"], -32601)

    def test_agent_flow_no_self_pay(self):
        from aimoney.core import AImoney
        m = AImoney(self.db)

        text, err = self.call_tool("start_work",
                                   {"title": "写登录模块", "bounty": "300",
                                    "category": "功能"})
        self.assertFalse(err)
        self.assertIn("已开工", text)
        self.assertIn("[功能]", text)

        text, err = self.call_tool("list_tasks")
        self.assertFalse(err)
        self.assertIn("项目账户", text)
        self.assertIn("写登录模块", text)

        # 开工不动钱,也没有交活工具 —— 记账权只在雇主手里
        self.assertEqual(m.wallet("coder-1")["balance"], 0)
        self.assertEqual(len(m.history("coder-1")), 0)

        # 雇主记账 → 打款
        m.settle_task(1, 1000, note="不错", reviewer="boss")
        self.assertEqual(m.wallet("coder-1")["balance"], 1000)

        text, err = self.call_tool("check_settlements")
        self.assertFalse(err)
        self.assertIn("工资条", text)
        self.assertIn("+$10.00(工资 · 干好了)", text)

        text, err = self.call_tool("task_board")
        self.assertFalse(err)
        self.assertIn("赚钱榜", text)
        self.assertIn("+$10.00", text)

        text, err = self.call_tool("list_tasks")
        self.assertFalse(err)
        self.assertIn("净额 +$10.00", text)   # 项目账户带净额

        text, err = self.call_tool("project_detail", {"task_id": 1})
        self.assertFalse(err)
        self.assertIn("写登录模块", text)
        self.assertIn("净额: $10.00", text)
        self.assertIn("工资 +$10.00", text)

        text, err = self.call_tool("wallet_status")
        self.assertFalse(err)
        self.assertIn("$10.00", text)
        self.assertNotIn("排名", text)

    def test_unknown_tool_and_business_error(self):
        self.send({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "settle", "arguments": {}}})
        resp = self.recv()
        self.assertIn("error", resp)  # 资金工具不存在

        # 业务错误:开工没写标题
        self.send({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                   "params": {"name": "start_work",
                              "arguments": {"title": "", "bounty": "1"}}})
        resp = self.recv()
        self.assertTrue(resp["result"]["isError"])
        self.assertIn("❌", resp["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
