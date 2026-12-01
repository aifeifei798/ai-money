#!/usr/bin/env python3
"""ai-money 的 SQLite 并发压力测试。

模拟 N 个 agent 同时打这套账:开工登记 → 记账 → 交活 → 领结算单 → 查分账,
量吞吐 / p50 / p95 / p99 / database is locked / WAL 行为。三种模式:

  direct  N 个进程各自持一把连接直调 core —— 纯测 SQLite 与事务
  http    起 mcp-serve(HTTP),N 个并发客户端各带自己的身份头
  stdio   起 N 个 stdio MCP 子进程 —— 测「N 个 agent 上线」的连接建立成本

用法(在仓库里跑,默认库落在临时目录,绝不会碰线上的 data/aiwallet.db):
  python3 tools/stress.py --mode direct --agents 100 --ops 20 --writers 8
  python3 tools/stress.py --mode http   --agents 100 --ops 20 --fill 100000 --json
  python3 tools/stress.py --mode stdio  --agents 60
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(os.environ.get("AIMONEY_BENCH_REPO")
            or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(REPO))

from aimoney.core import AImoney          # noqa: E402

TASK_ID_RE = re.compile(r"#(\d+)")


def guard(db: Path, force: bool) -> None:
    """压测会**删掉并重建**目标库 —— 指错到生产账本就是直接写坏它。

    只靠「是不是 REPO/data/aiwallet.db」不够:脚本可能在另一个 checkout / worktree
    里跑,`REPO` 就指错了(真出过事故)。三道防线,`--force` 才放行:

    1. 落在任何 git 工作区里(含别的 checkout、worktree 的 data/)
    2. 目标已存在且是有内容的账本(流水或结算单非空)
    3. 有进程正握着这个库(线上记账台 / stdio MCP server 在跑)
    """
    if force:
        return
    real = db.resolve()
    for parent in (real, *real.parents):
        if (parent / ".git").exists():
            die(db, f"落在 git 工作区 {parent} 里")
    if real.exists() and real.stat().st_size > 4096:
        try:
            c = sqlite3.connect(f"file:{real}?mode=ro", uri=True)
            try:
                got = c.execute("SELECT COUNT(*) AS c FROM ledger").fetchone()[0]
                settled = c.execute("SELECT COUNT(*) AS c FROM settlements").fetchone()[0]
            finally:
                c.close()
        except sqlite3.Error as e:
            die(db, f"已存在但不是能读的 sqlite 库({e})")
        if got or settled:
            die(db, f"是已有账本({got} 笔流水 / {settled} 张结算单)")
        # 空的 benchmark 库:允许就地重建(同一份库反复跑)。
    if holders(real):
        die(db, "有进程正开着这个库(线上服务在跑)")


def die(db: Path, why: str) -> None:
    print(f"[stress] {db} {why} —— 压测会删掉并重建它。换 --db 到临时目录,或加 --force",
          file=sys.stderr)
    raise SystemExit(2)


def holders(path: Path) -> list[str]:
    """哪些进程开着这个库(Linux /proc;其它平台返回空,当作查不到)。

    排除自己:CLI 跑起来之后本进程的连接也算「开着的」。
    """
    out = []
    me = os.getpid()
    try:
        for d in os.listdir("/proc"):
            if not d.isdigit() or int(d) == me:
                continue
            fd_dir = f"/proc/{d}/fd"
            try:
                for fd in os.listdir(fd_dir):
                    try:
                        if Path(os.readlink(f"{fd_dir}/{fd}")).resolve() == path:
                            cmd = Path(f"/proc/{d}/cmdline").read_bytes().split(b"\0")[0]
                            out.append(f"{d}:{cmd.decode(errors='replace')}")
                    except OSError:
                        continue
            except OSError:
                continue
    except OSError:
        return []
    return out


# ---------- 造库 ----------

def make_db(db: Path, agents: int, tasks_per_agent: int, fill: int,
            force: bool = False) -> dict:
    """建库:agents 个项目组 × tasks_per_agent 个任务,再灌 fill 笔 amount=0 的流水。

    灌的流水金额 0、挂真任务 —— 钱包余额(Σ金额)不变,audit 照样过,
    但 ledger 表变长,把 seal() 的 O(N) 重算开销放大出来。
    """
    guard(db, force)                    # 兜底:直接调这个函数也别写坏真账本
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db) + suffix)
        if p.exists():
            p.unlink()
    m = AImoney(db)
    t0 = time.perf_counter()
    for i in range(agents):
        for k in range(tasks_per_agent):
            m.start_work(f"a{i}", f"活 {k}", 10000,
                         session=f"ses{i}-{k}", employee=f"w{i}-{k}")
    build_ms = (time.perf_counter() - t0) * 1000
    if fill:
        ids = [r["id"] for r in m.store.q("SELECT id FROM tasks ORDER BY id")]
        a = [r["assignee"] for r in m.store.q(
            "SELECT assignee, id FROM tasks ORDER BY id")]
        with m.store.tx() as conn:
            conn.executemany(
                "INSERT INTO ledger(ts, agent, task_id, amount, kind, verdict,"
                " reviewer, memo) VALUES(?,?,?,?,?,?,?,?)",
                [(f"2024-01-{(j % 28) + 1:02d} 00:00:00", a[j % len(a)],
                  ids[j % len(ids)], 0, "pay", "+", "employer", "filler")
                 for j in range(fill)])
            m.store.seal(conn)
    info = {
        "build_ms": round(build_ms, 1),
        "tasks": m.store.q1("SELECT COUNT(*) AS c FROM tasks")["c"],
        "ledger_rows": m.store.q1("SELECT COUNT(*) AS c FROM ledger")["c"],
        "seal_ok": m.store.verify_seal(),
        "db_bytes": db.stat().st_size if db.exists() else 0,
        "wal_bytes": Path(str(db) + "-wal").stat().st_size
        if Path(str(db) + "-wal").exists() else 0,
    }
    return info


# ---------- 计时 ----------

def record(hist: dict, name: str, ms: float) -> None:
    b = hist.setdefault(name, {"n": 0, "sum": 0.0, "max": 0.0, "samples": []})
    b["n"] += 1
    b["sum"] += ms
    b["max"] = max(b["max"], ms)
    b["samples"].append(ms)


def err_key(e: Exception) -> str:
    if isinstance(e, sqlite3.OperationalError):
        return f"sqlite:{str(e)[:48]}"
    return f"{type(e).__name__}:{str(e)[:48]}"


class HttpClient:
    """极简 JSON-RPC over HTTP(标准库 urllib,够压测用)。"""

    def __init__(self, url: str, token: str | None, agent: str,
                 employee: str, session: str):
        self.url = url
        self.headers = {"Content-Type": "application/json"}
        if token:
            self.headers["Authorization"] = f"Bearer {token}"
        self._opener = urllib.request.build_opener()
        self._id = 0

    def call(self, method: str, params: dict, ident: tuple[str, str, str]) -> dict:
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id,
                           "method": method, "params": params}).encode()
        headers = dict(self.headers)
        agent, employee, session = ident
        headers["X-Aimoney-Agent"] = agent
        headers["X-Aimoney-Employee"] = employee
        headers["X-Aimoney-Session"] = session
        req = urllib.request.Request(self.url, data=body, headers=headers,
                                     method="POST")
        resp = self._opener.open(req, timeout=30)
        raw = resp.read()
        if resp.status == 202:
            return {}
        return json.loads(raw)

    def tool(self, name: str, args: dict, ident: tuple[str, str, str]) -> str:
        out = self.call("tools/call", {"name": name, "arguments": args}, ident)
        if "error" in out:
            raise RuntimeError(out["error"].get("message", "mcp error"))
        result = out.get("result") or {}
        chunks = result.get("content") or []
        text = "\n".join(c.get("text", "") for c in chunks if c.get("type") == "text")
        if result.get("isError"):
            raise RuntimeError(text[:80])
        return text

    def close(self) -> None:
        self._opener.close()


def worker(arg: tuple) -> dict:
    db, agent_id, ops, mode, port, token, hot_task = arg
    hist: dict = {}
    errors: dict = {}
    ident = (f"a{agent_id}", f"w{agent_id}", f"ses{agent_id}")

    t_init = time.perf_counter()
    if mode == "http":
        client = HttpClient(f"http://127.0.0.1:{port}/mcp", token, *ident)
        m = None
    else:
        m = AImoney(db)
        client = None
    init_ms = round((time.perf_counter() - t_init) * 1000, 1)

    def call(name: str, fn):
        t = time.perf_counter()
        try:
            res = fn()
        except Exception as e:
            errors[err_key(e)] = errors.get(err_key(e), 0) + 1
            record(hist, name, (time.perf_counter() - t) * 1000)
            return None
        record(hist, name, (time.perf_counter() - t) * 1000)
        return res

    def task_of(text: str) -> int | None:
        mt = TASK_ID_RE.search(text or "")
        return int(mt.group(1)) if mt else None

    my_task: int | None = None
    for i in range(ops):
        if mode == "http":
            call("tools/list", lambda: client.call("tools/list", {}, ident))
            t = call("start_work", lambda: client.tool(
                "start_work", {"title": f"压测活 {i}", "bounty": "100",
                               "category": "测试", "session": f"ses{agent_id}-{i}"},
                ident))
            if t:
                my_task = task_of(t) or my_task
            call("wallet_status", lambda: client.tool("wallet_status", {}, ident))
            call("task_detail",
                 lambda: client.tool("task_detail", {"task_id": hot_task}, ident))
            call("task_board", lambda: client.tool("task_board", {}, ident))
            if my_task:
                call("finish_work", lambda: client.tool(
                    "finish_work", {"task_id": my_task, "summary": "干了",
                                    "self_grade": "good"}, ident))
            call("check_settlements", lambda: client.tool(
                "check_settlements", {}, ident))
            call("my_retro", lambda: client.tool("my_retro", {}, ident))
            call("list_tasks", lambda: client.tool("list_tasks", {"page": 1}, ident))
        else:
            r = call("start_work", lambda: m.start_work(
                ident[0], f"压测活 {i}", 10000, category="测试",
                session=f"ses{agent_id}-{i}", employee=ident[1]))
            if r and r.get("id"):
                my_task = r["id"]
            call("wallet_view", lambda: m.wallet_view(ident[0], employee=ident[1]))
            call("task_detail", lambda: m.task_detail(hot_task))
            call("settle_hot", lambda: m.settle_task(hot_task, 1, f"hot {i}",
                                                     reviewer=f"boss{agent_id}"))
            call("settle_own", lambda: m.settle_task(my_task, 300, "own",
                                                     reviewer=f"boss{agent_id}"))
            call("finish_work", lambda: m.finish_work(
                my_task, ident[0], "干了", self_grade="good"))
            call("check_settlements", lambda: m.check_settlements(ident[0]))
            call("my_retro", lambda: m.my_retro(ident[0], employee=ident[1]))
            call("task_accounts", lambda: m.task_accounts(page=1))
            call("employee_accounts", lambda: m.employee_accounts(page=1, size=12))
            call("team_summary", lambda: m.team_summary())
    if client:
        client.close()
    return {"hist": hist, "errors": errors, "ops": ops, "init_ms": init_ms}


# ---------- 汇总 ----------

def pct(samples: list[float], p: float) -> float:
    if not samples:
        return 0.0
    s = sorted(samples)
    return s[min(len(s) - 1, int(len(s) * p))]


def summarize(results: list[dict], wall: float, agents: int) -> dict:
    hist: dict = {}
    errors: dict = {}
    for r in results:
        for name, b in r["hist"].items():
            g = hist.setdefault(name, {"n": 0, "sum": 0.0, "max": 0.0, "samples": []})
            g["n"] += b["n"]
            g["sum"] += b["sum"]
            g["max"] = max(g["max"], b["max"])
            g["samples"].extend(b["samples"])
        for k, v in r["errors"].items():
            errors[k] = errors.get(k, 0) + v
    total = sum(r["ops"] for r in results)          # 轮数(agent 的 loop 次数)
    calls = sum(b["n"] for b in hist.values())      # 真正发出去的工具调用次数
    table = []
    for name, b in sorted(hist.items(), key=lambda x: -pct(x[1]["samples"], 0.99)):
        table.append({
            "op": name, "n": b["n"], "mean_ms": round(b["sum"] / b["n"], 1),
            "p50": round(pct(b["samples"], 0.50), 1),
            "p95": round(pct(b["samples"], 0.95), 1),
            "p99": round(pct(b["samples"], 0.99), 1),
            "max": round(b["max"], 1),
        })
    init = [r["init_ms"] for r in results]
    sqlite_errs = {k: v for k, v in errors.items() if k.startswith("sqlite:")}
    return {
        "agents": agents, "wall_s": round(wall, 2), "total_ops": total,
        "ops_per_s": round(total / wall, 1) if wall else 0,
        # `ops_per_s` 数的是轮数;真实吞吐看 calls/calls_per_s(一次轮里发多少次调用)。
        "total_calls": calls, "calls_per_s": round(calls / wall, 1) if wall else 0,
        "writes_per_s": round(sum(b["n"] for n, b in hist.items()
                                  if n.startswith("settle")) / wall, 1) if wall else 0,
        "connect_ms": {"min": round(min(init), 1),
                       "median": round(statistics.median(init), 1),
                       "max": round(max(init), 1)},
        "errors": errors, "sqlite_errors": sqlite_errs,
        "sqlite_error_count": sum(sqlite_errs.values()),
        "table": table,
    }


def run_writers(db: str, hot: int, ops: int, stop: float) -> dict:
    """扮演雇主/编排器:持续往热点任务记账(direct 与 http 模式都需要,不然测不到写竞争)。"""
    m = AImoney(db)
    hist: dict = {}
    errors: dict = {}
    t0 = time.perf_counter()
    i = 0
    while time.perf_counter() < stop and i < ops:
        i += 1
        t = time.perf_counter()
        try:
            m.settle_task(hot, 100, f"hot {i}", reviewer=f"boss{i}")
            record(hist, "settle_hot", (time.perf_counter() - t) * 1000)
        except Exception as e:
            errors[err_key(e)] = errors.get(err_key(e), 0) + 1
            record(hist, "settle_hot", (time.perf_counter() - t) * 1000)
    return {"hist": hist, "errors": errors, "ops": i, "init_ms": 0.0}


def run_load(db: Path, mode: str, agents: int, ops: int, port: int,
             token: str, hot: int, writers: int, writer_ops: int) -> tuple[list[dict], float]:
    """起服务(http 模式)→ 起雇主侧写进程 → 起 N 个 agent,同时跑。

    http 模式用**线程**跑客户端(等价真实形状:N 个 agent 打同一个 server 进程,
    server 内部是 ThreadingHTTPServer,每个请求各自开 sqlite 连接);
    direct 模式用**进程**(每 agent 一把连接,测跨进程锁)。
    """
    ctx = mp.get_context("spawn")
    srv = None
    if mode == "http":
        env = {**os.environ, "AIMONEY_DB": str(db), "AIMONEY_MCP_TOKEN": token}
        # server 的日志必须落盘,不能 PIPE:没人读的话管道缓冲(64KB)写满后
        # server 会卡在 write 上 —— 那会让端到端数字测的是「谁先把日志写完」。
        # 而且 `❌ 内部错误` 的 traceback 只在 server 侧,不落盘就归不了因。
        slog = open(db.with_suffix(".server.log"), "w", encoding="utf-8")
        srv = subprocess.Popen(
            [sys.executable, "-m", "aimoney", "mcp-serve", "--db", str(db),
             "--port", str(port), "--token", token, "--agent", "bench"],
            cwd=str(REPO), env=env, stdout=slog, stderr=slog)
        ready = False
        probe = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 0,
                             "method": "tools/list", "params": {}}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {token}"},
            method="POST")
        for _ in range(40):
            try:
                urllib.request.urlopen(probe, timeout=2).read()
                ready = True
                break
            except Exception:
                time.sleep(0.25)
        if not ready:
            srv.terminate()
            slog.close()
            tail = ""
            try:
                tail = db.with_suffix(".server.log").read_text(encoding="utf-8")[-300:]
            except OSError:
                pass
            print(f"[http] 服务没起来(server 日志尾部):{tail}", file=sys.stderr)
            raise SystemExit(2)

    stop = time.perf_counter() + (ops * 0.12 + 10)
    wpool = ctx.Pool(writers) if writers else None
    wres = [wpool.apply_async(run_writers, (str(db), hot, writer_ops, stop))
            for _ in range(writers)] if wpool else []

    args = [(str(db), i, ops, mode, port, token, hot) for i in range(agents)]
    t0 = time.perf_counter()
    if mode == "http":
        with ThreadPoolExecutor(max_workers=agents) as ex:
            results = list(ex.map(worker, args))
    else:
        with ctx.Pool(agents) as pool:
            results = pool.map(worker, args)
    wall = time.perf_counter() - t0

    if wpool:
        wpool.close()
        wpool.join()
        results.extend(r.get() for r in wres)
    if srv:
        srv.terminate()
        try:
            srv.wait(timeout=10)
        except subprocess.TimeoutExpired:
            srv.kill()
        slog.close()
    return results, wall


def _stdio_one(arg: tuple) -> dict:
    """起一个 stdio MCP 子进程,走完 initialize → tools/list → start_work。

    必须是**模块级函数**:`spawn` 上下文要把任务对象 pickle 给子进程,
    写成 `run_stdio` 里的闭包会在 `pool.map` 时炸(`Can't pickle local object`)。
    """
    db, i, rounds = arg
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        [sys.executable, "-c",
         f"import sys; sys.path.insert(0, {str(REPO)!r});"
         f" from aimoney.mcp_server import main; main()"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, cwd=str(REPO), text=True,
        env={**os.environ, "AIMONEY_DB": str(db), "AIMONEY_AGENT": f"a{i}"})
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "bench", "version": "0"}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "start_work",
                    "arguments": {"title": f"上线活 {i}", "bounty": "100"}}},
    ]
    for msg in msgs[:rounds]:
        proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    proc.stdin.close()
    outs: list[dict] = []
    err = ""
    try:
        outs = [json.loads(line) for line in proc.stdout if line.strip()]
        err = proc.stderr.read()
        proc.wait(timeout=30)
    except Exception as e:
        return {"hist": {}, "errors": {err_key(e): 1}, "ops": 1,
                "init_ms": round((time.perf_counter() - t0) * 1000, 1)}
    ms = (time.perf_counter() - t0) * 1000
    ok = all(o.get("result") is not None for o in outs)
    return {"hist": {"stdio_round_trip": {"n": 1, "sum": ms, "max": ms,
                                         "samples": [ms]}},
            "errors": {} if ok else {"stdio_bad": 1},
            "ops": 1, "init_ms": round(ms, 1),
            "_bad": [] if ok else outs[:2], "_err": err[:200]}


def run_stdio(db: Path, agents: int, rounds: int) -> tuple[list[dict], float]:
    """起 N 个 stdio MCP 进程 —— 量「N 个 agent 上线」的成本(建库检查 + 封条基线)。

    并发上限 32:再高就变成测机器而不是测代码(60 个进程一起 fork)。
    """
    ctx = mp.get_context("spawn")
    t0 = time.perf_counter()
    with ctx.Pool(min(agents, 32)) as pool:
        results = pool.map(_stdio_one, [(str(db), i, rounds) for i in range(agents)])
    return results, time.perf_counter() - t0


def post_check(db: Path) -> dict:
    """压完的体检:封条是否完好、钱包是否与流水对得上、库有没有坏。"""
    m = AImoney(db)
    audit = m.audit()
    conn = sqlite3.connect(db, timeout=15)
    wal = Path(str(db) + "-wal")
    out = {
        "audit_ok": audit["ok"],
        "problems": audit["problems"][:5],
        "seal_ok": m.store.verify_seal(),
        "ledger_rows": conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0],
        "settlement_rows": conn.execute("SELECT COUNT(*) FROM settlements").fetchone()[0],
        "wal_bytes": wal.stat().st_size if wal.exists() else 0,
        "integrity": conn.execute("PRAGMA integrity_check").fetchone()[0],
        "journal_mode": conn.execute("PRAGMA journal_mode").fetchone()[0],
    }
    conn.close()
    return out


def print_report(report: dict, args) -> None:
    s = report["summary"]
    print(f"\n== {args.mode}: {args.agents} agents × {args.ops} ops "
          f"(ledger {report['seed']['ledger_rows'] if report['seed'] else '?'} 行) ==")
    print(f"墙钟 {s['wall_s']}s · 轮数 {s['total_ops']} · {s['ops_per_s']} 轮/s · "
          f"调用 {s['total_calls']} · {s['calls_per_s']} calls/s · "
          f"写 {s['writes_per_s']} 笔/s")
    c = s["connect_ms"]
    print(f"每个 worker 建客户端/Store: min {c['min']}ms / median {c['median']}ms / max {c['max']}ms")
    print(f"{'op':<20}{'n':>7}{'mean':>9}{'p50':>9}{'p95':>9}{'p99':>9}{'max':>10}")
    for row in s["table"]:
        print(f"{row['op']:<20}{row['n']:>7}{row['mean_ms']:>9}"
              f"{row['p50']:>9}{row['p95']:>9}{row['p99']:>9}{row['max']:>10}")
    if s["errors"]:
        print("错误:")
        for k, v in sorted(s["errors"].items(), key=lambda x: -x[1]):
            print(f"  {v:>5} × {k}")
    else:
        print("错误:0")
    p = report["post"]
    print(f"\n压后体检: audit_ok={p['audit_ok']} seal_ok={p['seal_ok']} "
          f"integrity={p['integrity']} journal={p['journal_mode']} "
          f"ledger={p['ledger_rows']} 行 wal={p['wal_bytes']} bytes")
    if p["problems"]:
        print("  audit 问题:", p["problems"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["direct", "http", "stdio"], default="direct")
    ap.add_argument("--db", default=os.environ.get("AIMONEY_STRESS_DB")
                                   or Path(tempfile.gettempdir()) / "ai-money-stress.db")
    ap.add_argument("--agents", type=int, default=100)
    ap.add_argument("--ops", type=int, default=50,
                    help="每 agent 循环次数(stdio 模式 = 消息条数)")
    ap.add_argument("--tasks-per-agent", type=int, default=3)
    ap.add_argument("--fill", type=int, default=0,
                    help="额外灌多少笔 amount=0 流水(放大 seal 的 O(N))")
    ap.add_argument("--hot-task", type=int, default=1,
                    help="热点任务 id(雇主侧写进程都往它记账)")
    ap.add_argument("--writers", type=int, default=8,
                    help="扮演雇主/编排器的写进程数(0 = 只有 AI 侧的登记写)")
    ap.add_argument("--writer-ops", type=int, default=2000)
    ap.add_argument("--port", type=int, default=17799)
    ap.add_argument("--token", default="bench-token")
    ap.add_argument("--no-seed", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="明知是已有账本/在 git 工作区里也要压(默认拦下)")
    args = ap.parse_args()

    db = Path(args.db)
    guard(db, args.force)
    seed = None if args.no_seed else make_db(db, args.agents,
                                             args.tasks_per_agent, args.fill,
                                             args.force)
    if seed:
        print("seed:", json.dumps(seed, ensure_ascii=False), file=sys.stderr)

    if args.mode == "stdio":
        results, wall = run_stdio(db, args.agents, min(args.ops, 3))
    else:
        results, wall = run_load(db, args.mode, args.agents, args.ops, args.port,
                                 args.token, args.hot_task, args.writers,
                                 args.writer_ops)

    report = {"mode": args.mode, "seed": seed,
              "summary": summarize(results, wall, args.agents), "post": post_check(db)}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report, args)
    return 0 if report["post"]["audit_ok"] and not report["summary"]["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
