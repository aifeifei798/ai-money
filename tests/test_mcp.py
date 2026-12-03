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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp_contract import EXPECTED_TOOLS, MONEY_OPS  # noqa: E402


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
        # 工号/会话必须清空:残留的 AIMONEY_* 会让「没传工号」这条断言失去意义。
        # 客户端注入的会话 id 同理 —— 测试跑在 ZCode / Claude Code 里时会随环境
        # 继承下来,不清掉的话 session 兜底就不再是「没有兜底」了。
        env.pop("AIMONEY_EMPLOYEE", None)
        env.pop("AIMONEY_SESSION", None)
        env.pop("ZCODE_SESSION_ID", None)
        env.pop("CLAUDE_SESSION_ID", None)
        env.pop("CLAUDE_CODE_SESSION_ID", None)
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

    def call_as(self, agent, name, args=None, env_extra=None):
        """另开一个以别的 agent 身份启动的 server —— 验证归属校验。

        `env_extra` 用于模拟客户端注入的身份变量(如 ZCODE_SESSION_ID),
        这些变量在 setUp 里已被清空,只有这里显式塞进来才测得到兜底路径。
        """
        env = os.environ.copy()
        env["AIMONEY_DB"] = str(self.db)
        env["AIMONEY_AGENT"] = agent
        env.pop("AIMONEY_ADMIN_KEY", None)
        env.pop("AIMONEY_EMPLOYEE", None)
        env.pop("AIMONEY_SESSION", None)
        # 注入的会话 id 同样先清:不然测试跑在 ZCode 里时,真实 ZCODE_SESSION_ID
        # 抢在 env_extra 之前命中兜底链,测的就不是那条兜底了。
        for k in ("ZCODE_SESSION_ID", "CLAUDE_SESSION_ID", "CLAUDE_CODE_SESSION_ID"):
            env.pop(k, None)
        for k, v in (env_extra or {}).items():
            env[k] = v
        proc = subprocess.Popen(
            [sys.executable, str(REPO / "aimoney" / "mcp_server.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, env=env, cwd="/")
        try:
            proc.stdin.write(json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2024-11-05",
                            "capabilities": {}, "clientInfo": {"name": "t"}}}) + "\n")
            proc.stdin.flush()
            proc.stdout.readline()
            proc.stdin.write(json.dumps(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": name, "arguments": args or {}}}) + "\n")
            proc.stdin.flush()
            resp = json.loads(proc.stdout.readline())
            return resp["result"]["content"][0]["text"], resp["result"]["isError"]
        finally:
            for f in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    f.close()
                except OSError:
                    pass
            proc.wait(timeout=5)

    def tools(self):
        """当前工具清单里的名字(HANDLERS 里的兼容别名不会出现在这里)。"""
        self.send({"jsonrpc": "2.0", "id": 77, "method": "tools/list"})
        resp = self.recv()
        return {t["name"] for t in resp["result"]["tools"]}

    def test_initialize_and_tools(self):
        self.send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-06-18",
                              "capabilities": {}, "clientInfo": {"name": "t"}}})
        resp = self.recv()
        self.assertEqual(resp["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(resp["result"]["serverInfo"]["name"], "aimoney")
        # 入职须知必须随 initialize 下发(客户端会注入系统提示)
        ins = resp["result"].get("instructions", "")
        self.assertTrue(ins)
        for kw in ("start_work", "finish_work", "check_settlements",
                   "my_retro", "house_rules"):
            self.assertIn(kw, ins)

        # notification 不应产生响应 → 用 ping 探测队列干净
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.send({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        resp = self.recv()
        self.assertEqual(resp["id"], 2)

        self.send({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        resp = self.recv()
        tools = resp["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(names, EXPECTED_TOOLS)
        self.assertNotIn("submit_work", names)   # 没有验收/打回这一套
        self.assertFalse(names & MONEY_OPS,
                         "agent 端绝不能暴露资金操作工具!")
        # 每个工具都得带 annotations(客户端权限门据此判断只读/破坏性)
        for t in tools:
            ann = t.get("annotations")
            self.assertIsInstance(ann, dict)
            self.assertIsInstance(ann.get("readOnlyHint"), bool)
            self.assertIsInstance(ann.get("destructiveHint"), bool)
        # 描述要写「什么时候调」,而不是只写功能
        for t in tools:
            self.assertTrue(t["description"].startswith("【")
                            or "调" in t["description"],
                            f"{t['name']} 的描述没写调用时机")

        # 未知 method 报 -32601
        self.send({"jsonrpc": "2.0", "id": 4, "method": "resources/list"})
        resp = self.recv()
        self.assertEqual(resp["error"]["code"], -32601)

    def test_finish_work_is_audit_trail_only(self):
        """交活留痕:写自述不动钱、不改状态,也不能往别人的账户上写。"""
        from aimoney.core import AImoney
        m = AImoney(self.db)
        bal0 = m.wallet("coder-1")["balance"]
        n0 = len(m.history("coder-1"))

        text, err = self.call_tool("start_work",
                                   {"title": "修导出乱码", "bounty": "120",
                                    "category": "修复"})
        self.assertFalse(err)
        tid = int(text.split("#")[1].split()[0])

        text, err = self.call_tool("finish_work",
                                   {"task_id": tid, "summary": "改了 money.py,跑了测试",
                                    "deliverable": "money.py;unittest OK",
                                    "self_grade": "good"})
        self.assertFalse(err)
        self.assertIn("已交活留痕", text)
        self.assertIn("不动钱", text)
        self.assertIn("下一步", text)
        # 留痕不动资金
        self.assertEqual(m.wallet("coder-1")["balance"], bal0)
        self.assertEqual(len(m.history("coder-1")), n0)
        t = m.task(tid)
        self.assertEqual(t["submission"], "改了 money.py,跑了测试")
        self.assertEqual(t["self_grade"], "good")
        self.assertEqual(t["status"], "claimed")   # 状态没有流转
        self.assertIsNotNone(t["submitted_at"])

        text, _ = self.call_tool("task_detail", {"task_id": tid})
        self.assertIn("交活留痕", text)
        self.assertIn("跑了测试", text)

        # 别人的账户交不了活
        text, err = self.call_as("other-bot", "start_work",
                                 {"title": "别人的活", "bounty": "300"})
        self.assertFalse(err)
        other_id = int(text.split("#")[1].split()[0])
        text, err = self.call_tool("finish_work",
                                   {"task_id": other_id, "summary": "替别人交活"})
        self.assertTrue(err)
        self.assertIn("不是你的账户", text)
        # 别人交他自己的活没问题
        text, err = self.call_as("other-bot", "finish_work",
                                 {"task_id": other_id, "summary": "我的活",
                                  "self_grade": "砸了"})
        self.assertFalse(err)
        self.assertIn("自评 砸了", text)

        # 空自述被拒
        text, err = self.call_tool("finish_work", {"task_id": tid, "summary": "  "})
        self.assertTrue(err)
        self.assertIn("交活必须写自述", text)

    def test_my_retro_and_house_rules(self):
        """复盘 + 验收标准:agent 侧只读,不碰钱。"""
        from aimoney.core import AImoney
        m = AImoney(self.db)
        text, err = self.call_tool("start_work",
                                   {"title": "加导出按钮", "bounty": "200",
                                    "category": "功能"})
        tid = int(text.split("#")[1].split()[0])
        self.call_tool("finish_work", {"task_id": tid, "summary": "加了按钮"})
        m.settle_task(tid, 600, note="好", tags="文档")
        m.settle_task(tid, -200, note="没测", tags="bug,未测试")

        text, err = self.call_tool("my_retro")
        self.assertFalse(err, f"my_retro 报错:{text}")
        self.assertIn("复盘", text)
        self.assertIn("[功能]", text)
        self.assertIn("bug×1", text)
        self.assertIn("下一步", text)

        # 雇主写验收标准 → agent 侧立刻读到(不用重启 server)
        m.set_house_rules("必须跑 unittest;禁止改 www/")
        text, err = self.call_tool("house_rules")
        self.assertFalse(err)
        self.assertIn("禁止改 www/", text)
        m.set_house_rules("")
        text, _ = self.call_tool("house_rules")
        self.assertIn("还没写", text)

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
        self.assertIn("任务账户", text)
        self.assertIn("写登录模块", text)

        # 开工不动钱 —— 记账权只在雇主手里(交活留痕同样不动钱,见下个用例)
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

        text, err = self.call_tool("task_detail", {"task_id": 1})
        self.assertFalse(err)
        self.assertIn("写登录模块", text)
        self.assertIn("净额: $10.00", text)
        self.assertIn("工资 +$10.00", text)

        text, err = self.call_tool("wallet_status")
        self.assertFalse(err)
        self.assertIn("$10.00", text)
        self.assertNotIn("排名", text)

    def test_employee_layer(self):
        """工号层:显式参数 > env > session;工资条/开工回执/复盘都按工号分账。"""
        from aimoney.core import AImoney
        m = AImoney(self.db)

        text, err = self.call_tool("start_work",
                                   {"title": "工号活", "bounty": "300",
                                    "category": "功能", "employee": "w-1",
                                    "session": "ses-e"})
        self.assertFalse(err)
        self.assertIn("工号 w-1", text)
        self.assertIn("信誉", text)          # 报价前得知道自己这次能报多高
        tid = int(text.split("#")[1].split()[0])
        self.assertEqual(m.task(tid)["employee"], "w-1")

        # 工资条:总账是项目组,分账行只算这个工号
        text, err = self.call_tool("wallet_status", {"employee": "w-1"})
        self.assertFalse(err)
        self.assertIn("[👤 工号] w-1", text)
        self.assertIn("分账: $0.00", text)
        # 没传工号 → 退回本次 session;再没有 → 未编号桶
        text, _ = self.call_tool("wallet_status", {"session": "ses-2"})
        self.assertIn("[👤 工号] ses-2", text)
        text, _ = self.call_tool("wallet_status")
        self.assertIn("[👤 工号] 未编号", text)

        # 队友的账不混进我的复盘
        mate = m.start_work("coder-1", "队友的活", 30000, employee="w-2")
        m.settle_task(tid, 200)
        m.settle_task(mate["id"], -100)

        text, err = self.call_tool("my_retro", {"employee": "w-1"})
        self.assertFalse(err)
        self.assertIn("工号 w-1", text)
        self.assertIn("好评率 100%", text)

        text, _ = self.call_tool("my_retro", {"employee": "w-1", "scope": "team"})
        self.assertIn("项目组全队", text)
        # 全队口径把那条 −$1.00 也算进来了,所以好评率不再是 100%
        self.assertNotIn("好评率 100%", text)

    def test_session_grouping_and_compat_alias(self):
        """同 session 的活聚进同一个项目;不同 session/agent 不串;旧名仍可调用。"""
        from aimoney.core import AImoney
        m = AImoney(self.db)

        text, err = self.call_tool("start_work",
                                   {"title": "三级账户结构改造", "bounty": "300",
                                    "session": "ses-42", "project": "三级账户结构改造"})
        self.assertFalse(err, text)
        self.assertIn("归入项目", text)
        self.assertIn("三级账户结构改造", text)
        id_a = int(text.split("#")[1].split()[0])

        text, _ = self.call_tool("start_work",
                                 {"title": "同会话的第二件活", "bounty": "200",
                                  "session": "ses-42"})
        id_b = int(text.split("#")[1].split()[0])
        self.assertIn("归入项目", text)

        pid = m.task(id_a)["project_id"]
        self.assertEqual(m.task(id_b)["project_id"], pid)
        p = m.get_project_detail(pid)
        self.assertEqual(p["project"]["agent"], "coder-1")
        self.assertEqual(p["project"]["session"], "ses-42")
        self.assertEqual(sorted(t["id"] for t in p["tasks"]), sorted([id_a, id_b]))

        # 换了 session 就是另一个项目,不会混进上面那条
        text, _ = self.call_tool("start_work", {"title": "另一个会话",
                                                "bounty": "150", "session": "ses-99"})
        id_c = int(text.split("#")[1].split()[0])
        self.assertNotEqual(m.task(id_c)["project_id"], pid)

        text, err = self.call_tool("list_tasks")
        self.assertFalse(err)
        self.assertIn("三级账户结构改造", text)

        # 兼容入口:旧客户端还在调 project_detail,能答但不进工具清单
        self.assertNotIn("project_detail", self.tools())
        text, err = self.call_tool("project_detail", {"task_id": id_a})
        self.assertFalse(err, text)
        self.assertIn("三级账户结构改造", text)

    def test_client_session_env_fallback(self):
        """没传 session/工号时,兜底到客户端注入的会话 id。

        ZCode 侧的 MCP env 不配 AIMONEY_SESSION,工号与项目归组全靠 ZCODE_SESSION_ID
        这一级兜底;没有它的话所有活都压进「未编号」桶 —— 信誉按 REPUTATION_FRESH
        起步、跨会话战绩接不上。显式参数仍然优先,兜底只补空缺。
        """
        from aimoney.core import AImoney
        m = AImoney(self.db)

        text, err = self.call_as("zcode-a", "wallet_status",
                                 env_extra={"ZCODE_SESSION_ID": "sess-1a2b"})
        self.assertFalse(err, text)
        self.assertIn("[👤 工号] sess-1a2b", text)

        text, err = self.call_as("zcode-a", "start_work",
                                 {"title": "兜底会话的活", "bounty": "200"},
                                 env_extra={"ZCODE_SESSION_ID": "sess-1a2b"})
        self.assertFalse(err, text)
        tid = int(text.split("#")[1].split()[0])
        self.assertEqual(m.task(tid)["employee"], "sess-1a2b")
        self.assertEqual(m.get_project_detail(m.task(tid)["project_id"])["project"]["session"],
                         "sess-1a2b")
        # 兜底的 session 要一路走到账上:分账里得看得见这条活,不然信誉永远算不到它
        text, err = self.call_as("zcode-a", "wallet_status",
                                 env_extra={"ZCODE_SESSION_ID": "sess-1a2b"})
        self.assertFalse(err, text)
        self.assertIn("[👤 工号] sess-1a2b", text)
        self.assertIn("1 个账户", text)

        # Claude Code 注入的是 CLAUDE_SESSION_ID,同样兜得住
        text, err = self.call_as("zcode-a", "wallet_status",
                                 env_extra={"CLAUDE_SESSION_ID": "sess-cl9"})
        self.assertFalse(err, text)
        self.assertIn("[👤 工号] sess-cl9", text)

        # 显式传了 session 就用显式的,env 兜底不抢
        text, err = self.call_as("zcode-a", "wallet_status",
                                 {"session": "ses-explicit"},
                                 env_extra={"ZCODE_SESSION_ID": "sess-zz"})
        self.assertFalse(err, text)
        self.assertIn("[👤 工号] ses-explicit", text)

    def test_explicit_empty_session_still_ungroups(self):
        """session="" 是「挂回未归组桶」的显式写法,env 兜底不能把它吃掉。"""
        from aimoney.core import AImoney
        m = AImoney(self.db)

        text, err = self.call_as("zcode-b", "start_work",
                                 {"title": "先挂好", "bounty": "150", "session": "ses-b"},
                                 env_extra={"ZCODE_SESSION_ID": "sess-env"})
        self.assertFalse(err, text)
        tid = int(text.split("#")[1].split()[0])
        pid = m.task(tid)["project_id"]

        text, err = self.call_as("zcode-b", "task_move",
                                 {"task_id": tid, "session": ""},
                                 env_extra={"ZCODE_SESSION_ID": "sess-env"})
        self.assertFalse(err, text)
        self.assertNotEqual(m.task(tid)["project_id"], pid)
        self.assertEqual(m.get_project_detail(m.task(tid)["project_id"])["project"]["session"], "")

    def test_task_move_refiles_own_task_without_money(self):
        """改挂只动元数据:AI 能补挂自己的活、动不了别人的,钱与封条纹丝不动。"""
        from aimoney.core import AImoney
        m = AImoney(self.db)

        text, err = self.call_tool("start_work",
                                   {"title": "忘了传 session 的活", "bounty": "200",
                                    "category": "功能"})
        self.assertFalse(err, text)
        tid = int(text.split("#")[1].split()[0])
        m.settle_task(tid, 500, note="先结一半")
        bal0 = m.wallet("coder-1")["balance"]
        entries0 = len(m.history("coder-1"))
        unfiled = m.task(tid)["project_id"]

        text, err = self.call_tool("task_move",
                                   {"task_id": tid, "session": "ses-m",
                                    "project": "补挂回来"})
        self.assertFalse(err, text)
        self.assertIn("已改挂到项目", text)
        self.assertIn("补挂回来", text)
        self.assertIn("钱没动", text)

        t = m.task(tid)
        self.assertNotEqual(t["project_id"], unfiled)
        p = m.get_project_detail(t["project_id"])["project"]
        self.assertEqual(p["agent"], "coder-1")
        self.assertEqual(p["session"], "ses-m")
        self.assertEqual(p["name"], "补挂回来")
        # 钱与封条没被动过
        self.assertEqual(m.wallet("coder-1")["balance"], bal0)
        self.assertEqual(len(m.history("coder-1")), entries0)
        self.assertTrue(m.audit()["ok"])

        # 没给目标 → 拒
        text, err = self.call_tool("task_move", {"task_id": tid})
        self.assertTrue(err)
        self.assertIn("至少要传", text)

        # 别人的活挪不动:身份取 server 启动时的 agent,不接受参数伪造
        text, _ = self.call_as("other-bot", "start_work",
                               {"title": "别人的活", "bounty": "300", "session": "ses-o"})
        other_id = int(text.split("#")[1].split()[0])
        other_pid = m.task(other_id)["project_id"]
        text, err = self.call_tool("task_move", {"task_id": other_id, "session": "ses-m"})
        self.assertTrue(err)
        self.assertIn("只能挪自己的活", text)
        self.assertEqual(m.task(other_id)["project_id"], other_pid)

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
