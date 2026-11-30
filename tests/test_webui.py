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
        self.assertIn("AI teams".encode(), body)          # 左栏标题:只列项目组(钱包)
        self.assertIn(b'id="railAll"', body)                 # 聚合行
        self.assertIn(b'id="scopeAcct"', body)               # 单项目组视图(默认 hidden)
        self.assertIn(b'id="acctEmpSec"', body)              # 项目组视图下的工号分账(默认 hidden)
        self.assertIn(b'id="empTaskSec"', body)              # 工号视图的任务列表(默认 hidden)
        self.assertIn(b'id="scopeProject"', body)            # 项目(会话分组)视图(默认 hidden)
        self.assertIn(b'id="delTask"', body)                 # 任务视图里的危险操作
        self.assertIn(b'id="delProjectGroup"', body)         # 项目视图里的整组删除
        self.assertNotIn(b'id="delProject"', body)           # v0.3 旧名已消失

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

    def test_state_includes_employee_groups(self):
        """两级身份:`/api/state` 要带项目组名下的工号分账,前端左栏才画得出第二层。"""
        m = webui.Handler.m
        alpha = m.start_work("team-9", "甲的活", 10000, employee="alpha")
        beta = m.start_work("team-9", "乙的活", 10000, employee="beta")
        m.start_work("team-9", "没编号的活", 10000)   # 工号空 → 未编号桶
        m.settle_task(alpha["id"], 500)
        m.settle_task(beta["id"], -200)
        status, body = self.get("/api/state")
        self.assertEqual(status, 200)
        emps = json.loads(body)["employees"]
        team = [e for e in emps if e["agent"] == "team-9"]
        self.assertTrue(team)
        by = {e["employee"]: e for e in team}
        self.assertEqual(by["alpha"]["net"], 500)
        self.assertEqual(by["beta"]["net"], -200)
        self.assertEqual(by[""]["net"], 0)   # 未编号桶也在列表里
        # 工号行需要的字段齐备,前端不用二次请求
        for e in team:
            for k in ("tasks", "goods", "bads", "entries", "good_rate",
                      "streak", "team_fresh", "reputation"):
                self.assertIn(k, e)

    def test_tasks_carry_employee(self):
        """任务列表行带工号,前端才能把某条流水/账户高亮到对应工号。"""
        status, body = self.get("/api/state")
        tasks = json.loads(body)["tasks"]
        self.assertTrue(all("employee" in t for t in tasks))
        self.assertIn("alpha", {t["employee"] for t in tasks})

    def test_state_requires_key(self):
        """账本数据不再公开可读:无密钥/错密钥一律 401,静态壳页照常开放。"""
        for path in ("/api/state", "/api/task/1", "/api/project/1"):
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

    def test_task_delete_endpoint_rolls_back_balance(self):
        """删任务:余额扣回、流水与结算单一起清掉,空项目顺带删。"""
        m = webui.Handler.m
        t = m.start_work("del-bot", "要删的活", 10000, session="s-del", project="删掉组")
        pid = t["project_id"]
        self.post("/api/settle", {"task_id": t["id"], "amount_fen": 700})
        self.assertEqual(m.wallet("del-bot")["balance"], 700)

        status, r = self.post("/api/task/delete", {"task_id": t["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(r["removed_net"], 700)
        self.assertEqual(r["project_pruned"], 1)
        self.assertEqual(m.wallet("del-bot")["balance"], 0)
        self.assertIsNone(m.task(t["id"]))
        self.assertIsNone(m.store.q1("SELECT id FROM projects WHERE id=?", (pid,)))
        self.assertTrue(m.audit()["ok"])

    def test_project_delete_endpoint_cascades(self):
        """删整条会话:名下任务全清、余额按 Σ流水回滚,别的会话不受影响。"""
        m = webui.Handler.m
        a = m.start_work("grp-del", "甲", 10000, session="s-c", project="整组删")
        b = m.start_work("grp-del", "乙", 10000, session="s-c")
        c = m.start_work("grp-del", "丙", 10000, session="s-d")
        for task in (a, b, c):
            self.post("/api/settle", {"task_id": task["id"], "amount_fen": 500})
        self.assertEqual(m.wallet("grp-del")["balance"], 1500)

        status, r = self.post("/api/project/delete", {"project_id": a["project_id"]})
        self.assertEqual(status, 200)
        self.assertEqual(r["tasks"], 2)
        self.assertEqual(r["entries"], 2)
        self.assertEqual(r["removed_net"], 1000)
        self.assertEqual(r["balance"], 500)
        self.assertIsNone(m.task(a["id"]))
        self.assertIsNone(m.task(b["id"]))
        self.assertEqual(m.task_detail(c["id"])["net"], 500)

        state = json.loads(self.get("/api/state")[1])
        self.assertNotIn(a["project_id"], {p["id"] for p in state["projects"]})
        self.assertIn(c["project_id"], {p["id"] for p in state["projects"]})
        self.assertTrue(m.audit()["ok"])

    def test_delete_endpoints_need_key_and_valid_fields(self):
        """删除接口跟记账一样要密钥;缺字段或编号不存在都 400,绝不写库。"""
        m = webui.Handler.m
        t = m.start_work("gate-del", "门禁活", 10000, session="s-gate")
        pid = t["project_id"]
        for path, body in (("/api/task/delete", {"task_id": t["id"]}),
                           ("/api/project/delete", {"project_id": pid})):
            status, _ = self.post(path, body, key=None)
            self.assertEqual(status, 401, path)
            self.assertIsNotNone(m.task(t["id"]), path)
            self.assertIsNotNone(m.store.q1("SELECT id FROM projects WHERE id=?",
                                           (pid,)), path)

        status, _ = self.post("/api/task/delete", {})
        self.assertEqual(status, 400)
        status, data = self.post("/api/task/delete", {"task_id": 99999})
        self.assertEqual(status, 400)
        self.assertIn("不存在", data["error"])
        status, data = self.post("/api/project/delete", {"project_id": 99999})
        self.assertEqual(status, 400)
        self.assertIn("不存在", data["error"])
        self.assertIsNotNone(m.task(t["id"]))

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

    def test_settle_and_edit_pass_tags_through(self):
        """webui 的 tags 字段进流水;编辑时不传 = 保留原值,传空数组 = 清空。"""
        m = webui.Handler.m
        t = m.start_work("tag-bot", "带标签的活", 10000, category="功能")
        status, r = self.post("/api/settle",
                              {"task_id": t["id"], "amount_fen": 1200,
                               "note": "不错", "tags": ["文档", "风格"]})
        self.assertEqual(status, 200)
        self.assertEqual(r["tags"], ["文档", "风格"])
        detail = json.loads(self.get(f"/api/task/{t['id']}")[1])
        self.assertEqual(detail["entries"][0]["tags"], "文档,风格")

        # 不传 tags:保留
        status, e1 = self.post("/api/entry/edit",
                               {"ledger_id": r["ledger_id"], "amount_fen": 1500,
                                "note": "改金额"})
        self.assertEqual(status, 200)
        self.assertEqual(e1["tags"], ["文档", "风格"])

        # 传空列表:清空
        status, e2 = self.post("/api/entry/edit",
                               {"ledger_id": r["ledger_id"], "amount_fen": 1500,
                                "note": "清空", "tags": []})
        self.assertEqual(status, 200)
        self.assertEqual(e2["tags"], [])

        # 非法标签(过长)400,不写库
        status, e3 = self.post("/api/settle",
                               {"task_id": t["id"], "amount_fen": 100,
                                "tags": ["这个标签超过十二个字了啦哈"]})
        self.assertEqual(status, 400)
        self.assertIn("标签", e3["error"])

    def test_rules_roundtrip_and_key_gate(self):
        """验收标准读写都要密钥;空串即清空。"""
        status, data = self.get("/api/state")
        state = json.loads(data)
        self.assertEqual(state["house_rules"], "")
        self.assertEqual(len(state["settle_tags"]), 9)
        self.assertIn("bug", state["settle_tags"])

        status, data = self.post("/api/rules", {"text": "必须跑 unittest"}, key=None)
        self.assertEqual(status, 401)

        status, data = self.post("/api/rules", {"text": "必须跑 unittest\n不许动 www/"})
        self.assertEqual(status, 200)
        self.assertEqual(data["house_rules"], "必须跑 unittest\n不许动 www/")
        self.assertFalse(data["cleared"])

        state = json.loads(self.get("/api/state")[1])
        self.assertEqual(state["house_rules"], "必须跑 unittest\n不许动 www/")

        status, data = self.post("/api/rules", {"text": "   "})
        self.assertEqual(status, 200)
        self.assertEqual(data["house_rules"], "")
        self.assertTrue(data["cleared"])

    def test_state_shows_delivery(self):
        """交活自述(submission/self_grade/submitted_at)进 state 与任务详情。"""
        m = webui.Handler.m
        t = m.start_work("report-bot", "交活看得到", 10000, category="功能",
                         session="ses-webui", project="记账台改造")
        detail_before = json.loads(self.get(f"/api/task/{t['id']}")[1])
        self.assertIsNone(detail_before["task"]["submitted_at"])
        self.assertEqual(detail_before["task"]["submission"], "")

        m.finish_work(t["id"], "report-bot", "改了 webui.py,跑过 unittest",
                      "webui.py:120", "good")
        state = json.loads(self.get("/api/state")[1])
        row = next(x for x in state["tasks"] if x["id"] == t["id"])
        self.assertEqual(row["self_grade"], "good")
        self.assertIsNotNone(row["submitted_at"])
        detail = json.loads(self.get(f"/api/task/{t['id']}")[1])
        self.assertIn("webui.py", detail["task"]["deliverable"])
        self.assertTrue(m.audit()["ok"])

    def test_state_and_project_routes_expose_hierarchy(self):
        """state 带 projects 分组 + 任务的归属字段;项目详情按 project_id 查。"""
        m = webui.Handler.m
        t1 = m.start_work("grp-bot", "会话里第一件", 10000, session="ses-g",
                          project="三级账户")
        t2 = m.start_work("grp-bot", "会话里第二件", 10000, session="ses-g")
        m.settle_task(t1["id"], 3000, note="第一笔")
        m.settle_task(t2["id"], -1000, note="扣一点")

        state = json.loads(self.get("/api/state")[1])
        self.assertIn("projects", state)
        row1 = next(x for x in state["tasks"] if x["id"] == t1["id"])
        self.assertEqual(row1["project_session"], "ses-g")
        self.assertEqual(row1["project_name"], "三级账户")
        self.assertEqual(row1["project_id"], t1["project_id"])
        self.assertEqual(row1["project_id"], t2["project_id"])

        proj = next(p for p in state["projects"] if p["id"] == t1["project_id"])
        self.assertEqual(proj["agent"], "grp-bot")
        self.assertEqual(proj["task_count"], 2)
        self.assertEqual(proj["net"], 2000)
        self.assertEqual(proj["entries"], 2)

        status, raw = self.get(f"/api/project/{t1['project_id']}")
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual(sorted(t["id"] for t in data["tasks"]),
                         sorted([t1["id"], t2["id"]]))
        self.assertEqual(data["total_net"], 2000)
        self.assertEqual(data["total_entries"], 2)

    def test_task_and_project_routes_require_key(self):
        """新增的 GET 路由不豁免密钥;未知编号 404、格式错 400。"""
        m = webui.Handler.m
        t = m.start_work("gate-bot", "门禁", 10000, session="ses-k")
        pid = t["project_id"]

        for path in ("/api/state", "/api/task/1", "/api/project/1"):
            status, _ = self.get(path, key=None)
            self.assertEqual(status, 401, path)

        status, raw = self.get("/api/task/abc")
        self.assertEqual(status, 400)
        self.assertIn("编号", json.loads(raw)["error"])
        status, raw = self.get("/api/project/abc")
        self.assertEqual(status, 400)
        self.assertIn("编号", json.loads(raw)["error"])

        status, raw = self.get("/api/task/9999")
        self.assertEqual(status, 404)
        self.assertIn("9999", json.loads(raw)["error"])
        status, raw = self.get("/api/project/9999")
        self.assertEqual(status, 404)
        self.assertIn("9999", json.loads(raw)["error"])


if __name__ == "__main__":
    unittest.main()
