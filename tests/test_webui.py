"""webui 冒烟:静态页 + 只读 API + 密钥保护的记账操作 + 安全边界。"""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from aimoney import security, webui
from aimoney.core import (AImoney, CoreError, FIRE_SINGLE_LOSS_DEFAULT,
                          FIRE_TOTAL_FINES_DEFAULT, REHIRE_NET_DEFAULT)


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
        cls.env_patch = patch.dict(os.environ, {"AIMONEY_ADMIN_KEY": "",
                                                # 显式留空 → 用内置默认线,别让外部环境把断言吹飘
                                                "AIMONEY_FIRE_TOTAL_FINES": "",
                                                "AIMONEY_FIRE_SINGLE_LOSS": ""})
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

    def _clock(self, start=1_700_000_000):
        """逐次推一秒的时间源。分页断言的是「谁最后动过」;同刻打平会被字典序抢走。"""
        t = start

        def tick() -> str:
            nonlocal t
            t += 1
            return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))
        return tick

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

    def test_assets_are_not_heuristically_cached(self):
        """css/js 必须带 `Cache-Control: no-store`。

        UA 在没有缓存头时会启发式缓存 css/js,「改完刷新还是旧样式」就是这次标签页
        bug 的现场(两个 tabpanel 都 display:flex,hidden 被盖住)。记账台是本机单人
        工具,缓存省下的那点字节不值得换来这种现场。顺带断言 `[hidden]` 兜底还在:
        任何自带 display 的容器被 hidden 切换,都要自己补一条 `[hidden]{display:none}`。
        """
        for path in ("/app.css", "/app.js", "/api/state"):
            status, body, headers = self.get_with_headers(path)
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("Cache-Control"), "no-store", f"{path} 没带 no-store")

        _, css, _ = self.get_with_headers("/app.css")
        css = css.decode()
        for sel in ("tabpanel", "pager"):   # 这两条是标签页互斥的前提
            self.assertIn(f".{sel}[hidden]", css, f"app.css 缺 .{sel}[hidden] 兜底")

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

    # ---------- 左栏聚合 / 标签页分页 / 人事 ----------

    def test_state_carries_teams_and_fire_policy(self):
        """左栏的新单位 = teams(行数 = 项目组数,不随工号数膨胀);自动解雇线随 state 给出。"""
        state = json.loads(self.get("/api/state")[1])
        teams = {t["agent"]: t for t in state["teams"]}
        self.assertIn("coder-9", teams)
        for k in ("balance", "employees", "dismissed", "projects",
                  "last_activity", "has_wallet"):
            self.assertIn(k, teams["coder-9"])
        self.assertTrue(teams["coder-9"]["has_wallet"])
        self.assertEqual(state["fire_policy"],
                         {"total_fines_fen": FIRE_TOTAL_FINES_DEFAULT,
                          "single_loss_fen": FIRE_SINGLE_LOSS_DEFAULT,
                          "rehire_net_fen": REHIRE_NET_DEFAULT})

    def test_state_slices_by_agent_and_page(self):
        """state 里的 employees/projects 只是当前页的切片;两个页码各走各的。"""
        m = webui.Handler.m
        for i in range(14):
            m.start_work("page-bot", f"活 {i}", 9000, employee=f"p-{i:02d}")

        state = json.loads(self.get("/api/state?agent=page-bot&size=5")[1])
        self.assertEqual(state["employee_total"], 14)
        self.assertEqual(state["employee_pages"], 3)
        self.assertEqual(state["employee_page"], 1)
        self.assertEqual(len(state["employees"]), 5)
        self.assertTrue(all(e["agent"] == "page-bot" for e in state["employees"]))
        # 别组的工号不该混进来
        self.assertTrue(all(e["agent"] != "team-9" for e in state["employees"]))

        # 翻到第 3 页只剩 4 个,项目页不受影响
        state = json.loads(self.get("/api/state?agent=page-bot&size=5&emp_page=3")[1])
        self.assertEqual(state["employee_page"], 3)
        self.assertEqual(len(state["employees"]), 4)
        self.assertEqual(state["project_page"], 1)

    def test_employees_endpoint_paginates(self):
        m = webui.Handler.m
        for i in range(14):
            m.start_work("slice-bot", f"活 {i}", 9000, employee=f"s-{i:02d}")

        status, raw = self.get("/api/employees?agent=slice-bot&page=2&size=6")
        self.assertEqual(status, 200)
        d = json.loads(raw)
        self.assertEqual(d["total"], 14)
        self.assertEqual(d["pages"], 3)
        self.assertEqual(d["page"], 2)
        self.assertEqual(len(d["employees"]), 6)
        # 切片按「该工号最后一次活动」降序 —— 同刻打平由 employee 字典序兜底
        stamps = [e["last_activity"] for e in d["employees"]]
        self.assertEqual(stamps, sorted(stamps, reverse=True))
        self.assertEqual(d["dismissed"], 0)

    def test_projects_endpoint_newest_first(self):
        m = webui.Handler.m
        for i in range(14):
            t = m.start_work("proj-bot", f"活 {i}", 9000, employee=f"q-{i:02d}",
                             session=f"ses-{i}", project=f"项目 {i}")
            m.settle_task(t["id"], 500)
        status, raw = self.get("/api/projects?agent=proj-bot&page=1&size=6")
        self.assertEqual(status, 200)
        d = json.loads(raw)
        self.assertEqual(d["total"], 14)
        self.assertEqual(d["pages"], 3)
        ids = [p["id"] for p in d["projects"]]
        self.assertEqual(ids, sorted(ids, reverse=True))   # updated_at 倒序(同刻靠 id)
        self.assertTrue(all(p["task_count"] == 1 for p in d["projects"]))
        self.assertTrue(all(p["employees"] == 1 for p in d["projects"]))
        self.assertEqual(d["projects"][0]["name"], "项目 13")

    def test_paging_params_are_validated(self):
        """非数字的页码给 400(可读提示),不该冒成 500。"""
        for path in ("/api/employees?page=abc", "/api/projects?size=xyz",
                    "/api/state?emp_page=two"):
            status, raw = self.get(path)
            self.assertEqual(status, 400, path)
            self.assertIn("整数", json.loads(raw)["error"])

    def test_employee_endpoint_covers_numbers_off_the_current_page(self):
        """书签/流水里的跳转多半落在别的页上:按 agent+工号单独查一次。"""
        m = webui.Handler.m
        ids = []
        for i in range(14):
            ids.append(m.start_work("look-bot", f"活 {i}", 9000, employee=f"l-{i:02d}")["id"])
        # 每笔各记一次,时刻逐秒递增 → 排序口径变成「谁最后被记过」
        with patch("aimoney.core.now", self._clock()):
            for i, tid in enumerate(ids):
                m.settle_task(tid, 100 + i, "", "boss")
        state = json.loads(self.get("/api/state?agent=look-bot&size=5")[1])
        self.assertEqual([e["employee"] for e in state["employees"]],
                         ["l-13", "l-12", "l-11", "l-10", "l-09"])
        self.assertNotIn("l-00", {e["employee"] for e in state["employees"]})

        status, raw = self.get("/api/employee?agent=look-bot&employee=l-00")
        self.assertEqual(status, 200)
        d = json.loads(raw)
        self.assertEqual(d["employee"], "l-00")
        self.assertEqual(d["net"], 100)
        self.assertEqual(d["status"], "active")
        self.assertEqual(d["dismissals"], [])

        status, raw = self.get("/api/employee?agent=look-bot")   # 不带工号 = 未编号桶
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["employee"], "")
        status, raw = self.get("/api/employee?employee=l-00")
        self.assertEqual(status, 400)

    def test_fire_and_reinstate_endpoints(self):
        """手动解雇与复职:要密钥、不动钱,状态与人事流水都能从 state 看到。"""
        m = webui.Handler.m
        t = m.start_work("hr-bot", "要被解雇的活", 10000, session="s-hr", employee="hr-01")
        self.post("/api/settle", {"task_id": t["id"], "amount_fen": 600})
        before = m.wallet("hr-bot")["balance"]

        status, data = self.post("/api/fire",
                                 {"agent": "hr-bot", "employee": "hr-01"}, key=None)
        self.assertEqual(status, 401)

        # 空工号(「未编号」桶)不能手动解雇
        status, data = self.post("/api/fire", {"agent": "hr-bot", "employee": ""})
        self.assertEqual(status, 400)
        self.assertIn("未编号", data["error"])

        status, data = self.post("/api/fire",
                                 {"agent": "hr-bot", "employee": "ghost-number"})
        self.assertEqual(status, 400)

        status, data = self.post("/api/fire", {"agent": "hr-bot", "employee": "hr-01",
                                               "reason": "连续两次没交验证"})
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "dismissed")
        self.assertEqual(data["mode"], "manual")
        self.assertEqual(data["actor"], "web-boss")
        self.assertTrue(data["fired_at"])
        # 钱一分没动
        self.assertEqual(m.wallet("hr-bot")["balance"], before)
        self.assertEqual(m.task_detail(t["id"])["net"], 600)

        state = json.loads(self.get("/api/state?agent=hr-bot")[1])
        row = next(e for e in state["employees"] if e["employee"] == "hr-01")
        self.assertEqual(row["status"], "dismissed")
        self.assertEqual(state["employee_dismissed"], 1)
        self.assertEqual({x["agent"]: x["dismissed"] for x in state["teams"]}["hr-bot"], 1)
        # 解雇不是拉黑:这个工号照样能开工登记,只是回执里带「离复职线还差多少」
        again = m.start_work("hr-bot", "解雇后接活", 9000, employee="hr-01")
        self.assertEqual(again["employment"], "dismissed")
        self.assertIn("已被解雇", again["employment_note"])
        self.assertEqual(row["net_since_fire"], 0)

        status, data = self.post("/api/reinstate",
                                 {"agent": "hr-bot", "employee": "hr-01",
                                  "reason": "雇主复核后放人"})
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "active")
        state = json.loads(self.get("/api/state?agent=hr-bot")[1])
        self.assertEqual(state["employee_dismissed"], 0)
        self.assertEqual(m.employment_status("hr-bot", "hr-01")["status"], "active")
        self.assertTrue(m.audit()["ok"])

    def test_dismissals_endpoint_lists_both_kind(self):
        """人事流水按 agent/工号过滤,最新在前;复职会把解雇那条标成「已撤销」。"""
        m = webui.Handler.m
        m.start_work("log-bot", "记一笔人事", 10000, employee="log-01")
        self.post("/api/fire", {"agent": "log-bot", "employee": "log-01", "reason": "甲"})
        self.post("/api/reinstate", {"agent": "log-bot", "employee": "log-01", "reason": "乙"})

        mine = json.loads(self.get("/api/dismissals?agent=log-bot")[1])["dismissals"]
        self.assertEqual(len(mine), 2)
        self.assertEqual(mine[0]["mode"], "reinstate")   # 最新在前
        self.assertEqual(mine[0]["reason"], "乙")
        self.assertEqual(mine[1]["mode"], "manual")
        self.assertEqual(mine[1]["undone"], 1)

        status, raw = self.get("/api/dismissals?agent=log-bot&employee=log-01&limit=1")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(raw)["dismissals"]), 1)

        # 不带过滤的总表里能找到这条(别的组的事件不会挤掉它)
        total = json.loads(self.get("/api/dismissals?limit=50")[1])["dismissals"]
        self.assertTrue(any(d["agent"] == "log-bot" for d in total))

        # 没有密钥也照样挡在外面
        status, _ = self.get("/api/dismissals", key=None)
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
