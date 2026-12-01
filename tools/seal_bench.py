#!/usr/bin/env python3
"""封条热路径微基准:同一张库里灌 N 条流水,量「记一笔」的封条成本。

对比口径:
  settle = settle_task(追加一条流水)  → 增量封条走这条,应当是常数级
  edit   = edit_entry(改一条已有流水) → 整条链失配,必须全量重走
  verify = store.verify_seal() —— audit / 记账台每次刷新都走它,是全量重走链,
           所以它量的是「账变大之后对账有多贵」(老版本是全表摘要,一次 HMAC)

老版本(封条 = 全表 HMAC 摘要)settle/edit 都等于全表重算,数字会一样大,所以这个
脚本在两个版本上都能跑:它按 `seal()` 的签名判断是否支持增量。默认库落在临时目录,
绝不碰线上的 data/aiwallet.db。

用法(在仓库里跑):
  python3 tools/seal_bench.py --sizes 1000,10000,100000
  AIMONEY_BENCH_REPO=/path/to/old-checkout python3 tools/seal_bench.py
"""
import argparse
import inspect
import os
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(os.environ.get("AIMONEY_BENCH_REPO")
            or Path(__file__).resolve().parents[1])

p = argparse.ArgumentParser()
p.add_argument("--repo", default=str(REPO))
p.add_argument("--sizes", default="1000,10000,100000")
p.add_argument("--ops", type=int, default=20)
p.add_argument("--db", default=str(Path(tempfile.gettempdir()) / "ai-money-seal-bench.db"))
args = p.parse_args()

sys.path.insert(0, args.repo)
os.environ["AIMONEY_DB"] = args.db
os.environ.setdefault("AIMONEY_LEDGER_KEY", "bench-key")

from aimoney.core import AImoney          # noqa: E402

for suffix in ("", "-wal", "-shm"):
    f = Path(args.db + suffix)
    if f.exists():
        f.unlink()

m = AImoney(Path(args.db))
supports_append = "append" in inspect.signature(m.store.seal).parameters
print(f"repo={args.repo}  增量封条={'支持' if supports_append else '不支持(每笔全表重算)'}")


def fill(n: int) -> int:
    """灌 n 笔 amount=0 的流水(不动钱,audit 照样过)来放大封条的全表成本。"""
    t = m.start_work("coder", "灌库用的活", 10000)
    with m.store.tx() as conn:
        conn.executemany(
            "INSERT INTO ledger(ts,agent,amount,kind,task_id,verdict,reviewer,memo)"
            " VALUES('2026-11-29 00:00:00','coder',0,'pay',?,'+','boss','filler')",
            [(t["id"],) for _ in range(n)])
        m.store.seal(conn, append=False) if supports_append else m.store.seal(conn)
    return t["id"]


for size in [int(x) for x in args.sizes.split(",")]:
    tid = fill(size)
    rows = m.store.q1("SELECT COUNT(*) AS c FROM ledger")["c"]

    t0 = time.perf_counter()
    for _ in range(args.ops):
        m.settle_task(tid, 1, "基准:记一笔工资", reviewer="boss")
    settle_ms = (time.perf_counter() - t0) * 1000 / args.ops

    lid = m.store.q1("SELECT id FROM ledger ORDER BY id DESC LIMIT 1")["id"]
    t0 = time.perf_counter()
    for _ in range(args.ops):
        m.edit_entry(lid, 1, "基准:改一笔已有流水")
    edit_ms = (time.perf_counter() - t0) * 1000 / args.ops

    t0 = time.perf_counter()
    ok = m.store.verify_seal()
    verify_ms = (time.perf_counter() - t0) * 1000

    print(f"ledger={rows:>7}  settle={settle_ms:8.2f} ms/笔   edit={edit_ms:8.2f} ms/笔"
          f"   settle 加速比 {edit_ms / max(settle_ms, .01):5.1f}x"
          f"   verify_seal={verify_ms:8.2f} ms   audit_ok={ok}")

print("audit:", m.audit()["ok"], " seal:", m.store.verify_seal())
