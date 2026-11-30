"""业务核心:开工登记 → 干活 → 雇主记账核算(+/−)→ 结算单。

规则要点:
- 金额一律整数「分」;余额可以为负(罚款才有牙齿)。
- 任务 = 项目账户:可反复记账,净额 = Σ流水;资金只能走 settle / adjust。
- 每条流水生成一张结算单(工资条),agent 通过 check_settlements 领取。
- 流水只在核算时写入,雇主纠错(edit/delete entry)可改删;每次流水变动后
  必须重算账本封条(store.seal),audit 校验封条与「从流水重算」的一致性。
"""
from __future__ import annotations

from . import paystub
from .errors import CoreError
from .money import MAX_FEN, fmt, parse_money  # noqa: F401  (re-export)
from .store import Store, now


def _check_amount_fen(amount_fen) -> int:
    """记账/调账金额的统一守卫:必须是范围内的 int(拒 bool/float/超 int64)。"""
    if isinstance(amount_fen, bool) or not isinstance(amount_fen, int):
        raise CoreError(f"记账金额必须是整数美分,收到 {amount_fen!r}")
    if not -MAX_FEN <= amount_fen <= MAX_FEN:
        raise CoreError(f"记账金额超出可记账上限 {fmt(MAX_FEN)}")
    return amount_fen


# 雇主验收标准与偏好,存在 meta 表里;经 MCP instructions / house_rules 工具
# 注入给 AI —— 改完不用重启 MCP server(每次工具调用现读)。
HOUSE_RULES_KEY = "house_rules"


def _norm_tags(tags) -> str:
    """把标签收敛成逗号串:去空白、ASCII 统一小写、去重、限个数与长度。

    标签是评语的元数据(不进封条字段),所以允许自由词,但太长的一律拒。
    """
    if tags is None:
        return ""
    if isinstance(tags, str):
        raw = tags.replace(",", " ").replace("，", " ").split()
    else:
        raw = list(tags)
    seen, out = set(), []
    for t in raw:
        t = str(t).strip().strip("#")
        if not t:
            continue
        if len(t) > MAX_TAG_LEN:
            raise CoreError(f"标签「{t}」太长(最多 {MAX_TAG_LEN} 字),"
                            f"推荐用:{'/'.join(SETTLE_TAGS)}")
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
        if len(out) == MAX_TAGS:
            break
    return ",".join(out)


def split_tags(tag_str: str) -> list[str]:
    """ledger.tags 的逗号串 → list(paystub / UI 用)。"""
    return [t for t in tag_str.split(",") if t]


def _norm_grade(grade) -> str | None:
    """AI 交活自评 → 'good'/'ok'/'bad';认中英写法,认不出为 None。"""
    if grade is None or not str(grade).strip():
        return None
    g = str(grade).strip().lower()
    alias = {"good": "good", "好": "good", "干好了": "good", "done": "good",
             "ok": "ok", "一般": "ok", "meh": "ok",
             "bad": "bad", "砸了": "bad", "差": "bad", "fail": "bad"}
    if g not in alias:
        raise CoreError(f"自评只能是 good/ok/bad(或 好/一般/砸了),收到 {grade!r}")
    return alias[g]

# 等级表:Google 式职级,月薪带为公开薪酬数据的约数(基数月薪,美元)。
# - threshold:进入该级的累计收入门槛 = 上一级一个月的月薪下限
#   ("你赚到上一级一个月的钱,证明你在干上一级的活,转正")
# - task band:单件申报价带 = 本级月薪下限的 1% ~ 10%
#   ("能干的等级":级别越高,能接的单越大;雇主记账时不受此限)
LEVELS = [
    # (threshold_分, 称号, 月薪下限_分, 月薪上限_分)
    (0,       "L3 赛博实习生 · SWE III · 月薪 $9k-12k",
     900000, 1200000),
    (900000,  "L4 正式打工人 · SWE · 月薪 $13k-17k",
     1300000, 1700000),
    (1300000, "L5 资深打工人 · Senior SWE · 月薪 $19k-25k",
     1900000, 2500000),
    (1900000, "L6 Staff 打工人 · Staff SWE · 月薪 $27k-35k",
     2700000, 3500000),
    (2700000, "L7 资深 Staff 打工人 · Senior Staff · 月薪 $38k-50k",
     3800000, 5000000),
    (3800000, "L8 首席打工人 · Principal · 月薪 $55k-75k",
     5500000, 7500000),
    (5500000, "L9 杰出打工人 · Distinguished · 月薪 $85k-125k",
     8500000, 12500000),
    (8500000, "L10 Google Fellow · 月薪 $130k-250k 👑",
     13000000, 25000000),
]

# 兼容旧账本 verdict 的遗留值
GRADES = ("accept", "partial", "reject")

# 任务分类:自由文本也认,这里只是推荐口径
CATEGORIES = ("功能", "修复", "重构", "测试", "文档", "运维", "调研", "其他")

# 雇主记账时的可选标签(结构化扣分/表扬原因):AI 通过 my_retro 能看见
# 「你被扣最多的是哪类」,这是让 AI 下次干得更好的核心反馈。
SETTLE_TAGS = ("bug", "超范围", "未测试", "风格", "文档", "太慢", "越权",
               "重复", "其他")
MAX_TAGS = 6
MAX_TAG_LEN = 12

# AI 交活时的自评(纯留痕,不动钱、不动状态)
SELF_GRADE_LABELS = {"good": "干好了", "ok": "还行", "bad": "砸了"}


def level_of(total_earned: int) -> dict:
    """累计收入 → 职级信息 {index, title, next, missing, maxed, task_band}。"""
    index, title = 0, LEVELS[0][1]
    for i, (th, t, _, _) in enumerate(LEVELS):
        if total_earned >= th:
            index, title = i, t
    maxed = index == len(LEVELS) - 1
    nxt = LEVELS[index + 1][0] if not maxed else None
    monthly_min, monthly_max = LEVELS[index][2], LEVELS[index][3]
    return {
        "index": index,
        "title": title,
        "next": nxt,
        "missing": (nxt - total_earned) if not maxed else 0,
        "maxed": maxed,
        # 单件申报价带 = 本级月薪下限的 1% ~ 10%
        "task_band": (monthly_min // 100, monthly_min // 10),
        "monthly": (monthly_min, monthly_max),
    }


class AImoney:
    def __init__(self, path=None):
        self.store = Store(path)

    # ---------- 雇主侧(资金操作,CLI 层负责验 key) ----------

    @staticmethod
    def _norm_category(category: str | None) -> str:
        c = (category or "").strip()
        return c or "其他"

    def start_work(self, agent: str, title: str, bounty_fen: int,
                   penalty_fen: int = 0, desc: str = "",
                   category: str | None = None) -> dict:
        """开工登记:AI 把正在干的活登记成任务(干活即任务,没有挂任务这一说)。

        这是任务的唯一来源。定价是 AI 自己申报的,但必须在当前职级的
        单件价带内 —— 级别越高能接的单越大(想接大活先攒战绩晋升);
        雇主记账时不受此限,金额说了算 —— 雇主的职能只是防止 AI 给自己
        发离谱工资;开工登记不动钱。
        """
        if not title or not title.strip():
            raise CoreError("开工必须写清要干的活(title)")
        if bounty_fen <= 0:
            raise CoreError("赏金必须大于 0 —— 给自己定的工价,雇主记账时说了算")
        if penalty_fen < 0:
            raise CoreError("罚金不能为负数")
        with self.store.tx() as conn:
            self._ensure_wallet(conn, agent)
            w = conn.execute("SELECT * FROM wallets WHERE agent=?",
                             (agent,)).fetchone()
            lvl = level_of(w["total_earned"])
            band_min, band_max = lvl["task_band"]
            if not (band_min <= bounty_fen <= band_max):
                raise CoreError(
                    f"申报工价 {fmt(bounty_fen)} 超出你的级别价带 "
                    f"{fmt(band_min)}-{fmt(band_max)}({lvl['title']})。"
                    f"想接更大的单,先攒累计收入晋升;雇主记账时可以多给。")
            cur = conn.execute(
                "INSERT INTO tasks(title, desc, category, bounty, penalty, status,"
                " assignee, claimed_at, created_at)"
                " VALUES(?,?,?,?,?, 'claimed', ?, ?, ?)",
                (title.strip(), desc.strip(), self._norm_category(category),
                 bounty_fen, penalty_fen, agent, now(), now()),
            )
            task_id = cur.lastrowid
        return self.task(task_id)

    def settle_task(self, task_id: int, amount_fen: int, note: str = "",
                    reviewer: str = "employer", tags=None) -> dict:
        """核算记账:往项目账户上记一条流水 —— 干好了 +,干砸了 −。

        任务 = 项目账户,可以反复记账:先 +1200(干得好,加奖金),
        过几天发现 bug 崩了再补 −200,项目净额 = Σ流水。
        - 金额由雇主定(AI 申报的工价只是参考);
        - amount > 0:挣到工资,连击 +1;amount < 0:扣罚款,连击清零;
        - tags 是结构化评语标签(如 bug/未测试/超范围),进 ledger.tags
          (不进封条字段),AI 用 my_retro 能看见自己最常栽在哪类原因上;
        - 每条流水都生成一张结算单(工资条),账本只追加、永不改写。
        """
        _check_amount_fen(amount_fen)
        if amount_fen == 0:
            raise CoreError("记账金额不能为 0:干好了 +,干砸了 −")
        tag_str = _norm_tags(tags)
        with self.store.tx() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise CoreError(f"任务 #{task_id} 不存在")
            agent = task["assignee"]
            if not agent:
                raise CoreError("任务还没有指派 agent,无从记账")

            kind = "pay" if amount_fen > 0 else "penalty"
            verdict = "+" if amount_fen > 0 else "-"
            memo = note.strip()[:500]

            ts = now()
            self._ensure_wallet(conn, agent)
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
            new_balance = w["balance"] + amount_fen
            new_earned = w["total_earned"] + max(amount_fen, 0)
            new_streak = w["streak"] + 1 if amount_fen > 0 else 0
            conn.execute(
                "UPDATE wallets SET balance=?, total_earned=?, streak=? WHERE agent=?",
                (new_balance, new_earned, new_streak, agent))
            conn.execute(
                "INSERT INTO ledger(ts, agent, amount, kind, task_id, verdict,"
                " reviewer, memo, tags) VALUES(?,?,?,?,?,?,?,?,?)",
                (ts, agent, amount_fen, kind, task_id, verdict, reviewer, memo, tag_str))
            ledger_id = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]

            net = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS n FROM ledger WHERE task_id=?",
                (task_id,)).fetchone()["n"]
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (task_id,)).fetchone()["c"]

            snapshot = self._snapshot(conn, agent)
            body = paystub.render_settlement(snapshot, dict(task), amount_fen,
                                             memo, reviewer, net=net, entries=entries,
                                             tags=split_tags(tag_str))
            conn.execute(
                "INSERT INTO settlements(ts, agent, task_id, amount, verdict,"
                " verdict_note, reviewer, body, ledger_id) VALUES(?,?,?,?,?,?,?,?,?)",
                (ts, agent, task_id, amount_fen, verdict, memo, reviewer, body, ledger_id))
            self.store.seal(conn)  # 流水动了,封条必须跟着重算
        return {"task_id": task_id, "agent": agent, "amount": amount_fen,
                "ledger_id": ledger_id, "net": net, "entries": entries,
                "balance": new_balance, "tags": split_tags(tag_str), "body": body}

    def edit_entry(self, ledger_id: int, amount_fen: int, note: str = "",
                   reviewer: str = "employer", tags=None) -> dict:
        """编辑流水(纠错):改金额/评语/标签,钱包余额与工资条同步修正。

        编辑后净额 = Σ流水依然成立;符号翻转时连击清零重新计数。
        tags 不传则保留原标签。
        """
        _check_amount_fen(amount_fen)
        if amount_fen == 0:
            raise CoreError("记账金额不能为 0")
        with self.store.tx() as conn:
            row = conn.execute("SELECT * FROM ledger WHERE id=?", (ledger_id,)).fetchone()
            if row is None:
                raise CoreError(f"流水 #{ledger_id} 不存在")
            task = conn.execute("SELECT * FROM tasks WHERE id=?",
                                (row["task_id"],)).fetchone()
            agent = row["agent"]
            delta = amount_fen - row["amount"]
            old_sign = "+" if row["amount"] > 0 else "-"
            new_sign = "+" if amount_fen > 0 else "-"
            tag_str = _norm_tags(tags) if tags is not None else row["tags"]

            self._ensure_wallet(conn, agent)
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
            new_balance = w["balance"] + delta
            new_earned = w["total_earned"] + (max(amount_fen, 0) - max(row["amount"], 0))
            new_streak = 0 if old_sign != new_sign else w["streak"]
            conn.execute(
                "UPDATE wallets SET balance=?, total_earned=?, streak=? WHERE agent=?",
                (new_balance, new_earned, new_streak, agent))

            kind = "pay" if amount_fen > 0 else "penalty"
            memo = note.strip()[:500]
            conn.execute(
                "UPDATE ledger SET amount=?, kind=?, verdict=?, memo=?, tags=? WHERE id=?",
                (amount_fen, kind, new_sign, memo, tag_str, ledger_id))

            net = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS n FROM ledger WHERE task_id=?",
                (task["id"],)).fetchone()["n"]
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (task["id"],)).fetchone()["c"]

            snapshot = self._snapshot(conn, agent)
            body = paystub.render_settlement(snapshot, dict(task), amount_fen,
                                             memo, reviewer, net=net, entries=entries,
                                             tags=split_tags(tag_str))
            conn.execute("DELETE FROM settlements WHERE ledger_id=?", (ledger_id,))
            conn.execute(
                "INSERT INTO settlements(ts, agent, task_id, amount, verdict,"
                " verdict_note, reviewer, body, ledger_id) VALUES(?,?,?,?,?,?,?,?,?)",
                (now(), agent, task["id"], amount_fen, new_sign, memo, reviewer,
                 body, ledger_id))
            self.store.seal(conn)
        return {"ledger_id": ledger_id, "task_id": task["id"], "agent": agent,
                "amount": amount_fen, "net": net, "entries": entries,
                "balance": new_balance, "tags": split_tags(tag_str), "body": body}

    def delete_entry(self, ledger_id: int) -> dict:
        """删除流水(纠错):钱包余额与工资条同步撤回。"""
        with self.store.tx() as conn:
            row = conn.execute("SELECT * FROM ledger WHERE id=?", (ledger_id,)).fetchone()
            if row is None:
                raise CoreError(f"流水 #{ledger_id} 不存在")
            agent = row["agent"]
            self._ensure_wallet(conn, agent)
            conn.execute(
                "UPDATE wallets SET balance=balance-?,"
                " total_earned=total_earned-MAX(?,0) WHERE agent=?",
                (row["amount"], row["amount"], agent))
            conn.execute("DELETE FROM ledger WHERE id=?", (ledger_id,))
            conn.execute("DELETE FROM settlements WHERE ledger_id=?", (ledger_id,))
            self.store.seal(conn)
            net = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS n FROM ledger WHERE task_id=?",
                (row["task_id"],)).fetchone()["n"]
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (row["task_id"],)).fetchone()["c"]
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
        return {"ledger_id": ledger_id, "task_id": row["task_id"], "agent": agent,
                "removed": row["amount"], "net": net, "entries": entries,
                "balance": w["balance"]}

    def delete_task(self, task_id: int) -> dict:
        """删除整个项目账户:流水、结算单一并清掉,钱包余额同步扣回。"""
        with self.store.tx() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise CoreError(f"任务 #{task_id} 不存在")
            agent = task["assignee"]
            sums = conn.execute(
                "SELECT COALESCE(SUM(amount),0) AS total,"
                " COALESCE(SUM(MAX(amount,0)),0) AS earned"
                " FROM ledger WHERE task_id=?", (task_id,)).fetchone()
            if agent:
                self._ensure_wallet(conn, agent)
                conn.execute(
                    "UPDATE wallets SET balance=balance-?,"
                    " total_earned=total_earned-? WHERE agent=?",
                    (sums["total"], sums["earned"], agent))
            conn.execute("DELETE FROM ledger WHERE task_id=?", (task_id,))
            conn.execute("DELETE FROM settlements WHERE task_id=?", (task_id,))
            conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            self.store.seal(conn)
            w = (conn.execute("SELECT * FROM wallets WHERE agent=?",
                              (agent,)).fetchone() if agent else None)
        return {"task_id": task_id, "agent": agent,
                "removed_net": sums["total"],
                "balance": w["balance"] if w else 0}

    def wallet_del(self, agent: str) -> dict:
        """删除空钱包(雇主):清掉误报工留下的僵尸账户。

        只允许删「余额为 0、没有流水、没有项目」的钱包 —— 带过钱或挂过项目的
        钱包删掉会留下孤儿流水(audit 是按钱包遍历的,查不出),等于抹掉发薪
        历史。要清有内容的账户先 project-del。
        """
        with self.store.tx() as conn:
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
            if w is None:
                raise CoreError(f"钱包 {agent} 不存在")
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE agent=?", (agent,)).fetchone()["c"]
            if entries:
                raise CoreError(
                    f"钱包 {agent} 有 {entries} 笔流水(余额 {fmt(w['balance'])}),"
                    f"不能删 —— 先 entry-del 逐笔撤回,或改用 adjust")
            tasks = conn.execute(
                "SELECT COUNT(*) AS c FROM tasks WHERE assignee=?", (agent,)).fetchone()["c"]
            if tasks:
                raise CoreError(
                    f"钱包 {agent} 名下还有 {tasks} 个项目,先 project-del 再删钱包")
            conn.execute("DELETE FROM wallets WHERE agent=?", (agent,))
            self.store.seal(conn)
        return {"agent": agent, "removed_balance": w["balance"]}

    def finish_work(self, task_id: int, agent: str, summary: str,
                    deliverable: str = "", self_grade=None) -> dict:
        """交活留痕:写下「这次实际干了什么 / 改了什么 / 跑了什么验证 / 自评」。

        纯留痕,不是验收闸门 —— 不动钱、不动 status,雇主记账不依赖它。
        价值有两处:① 雇主记账时有个可对照的底稿;② AI 把「哪里可能砸了」写清楚,
        下次同一账户被罚款时有据可查,报价也更有底气。
        只能往自己的账户上写(别的 agent 的账户一律拒绝)。
        """
        if not summary or not summary.strip():
            raise CoreError("交活必须写自述(summary):干了什么、改了哪里、跑了什么验证")
        grade = _norm_grade(self_grade)
        deliverable = (deliverable or "").strip()
        with self.store.tx() as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if task is None:
                raise CoreError(f"任务 #{task_id} 不存在")
            if task["assignee"] != agent:
                raise CoreError(f"任务 #{task_id} 不是你的账户"
                                f"(领活人 {task['assignee'] or '无'}),不能替别人交活")
            conn.execute(
                "UPDATE tasks SET submission=?, deliverable=?, self_grade=?,"
                " submitted_at=? WHERE id=?",
                (summary.strip()[:1000], deliverable.strip()[:1000], grade, now(),
                 task_id))
            entries = conn.execute(
                "SELECT COUNT(*) AS c FROM ledger WHERE task_id=?",
                (task_id,)).fetchone()["c"]
        return {"task_id": task_id, "agent": agent, "self_grade": grade,
                "entries": entries, "settled": entries > 0}

    def project_detail(self, task_id: int) -> dict:
        """项目账户详情:申报信息 + 净额 + 全部流水(给 AI/雇主查账)。"""
        task = self.task(task_id)
        if task is None:
            raise CoreError(f"任务 #{task_id} 不存在")
        entries = [dict(r) for r in self.store.q(
            "SELECT id, ts, amount, kind, verdict, reviewer, memo, tags FROM ledger"
            " WHERE task_id=? ORDER BY id DESC", (task_id,))]
        net = sum(e["amount"] for e in entries)
        return {"task": task, "net": net, "entries": entries}

    def adjust(self, agent: str, amount_fen: int, memo: str = "",
               actor: str = "employer") -> dict:
        """雇主手工调账(奖金/修正),不挂任务,ledger kind=adjust。"""
        _check_amount_fen(amount_fen)
        if amount_fen == 0:
            raise CoreError("调账金额不能为 0")
        with self.store.tx() as conn:
            self._ensure_wallet(conn, agent)
            conn.execute(
                "UPDATE wallets SET balance=balance+?,"
                " total_earned=total_earned+MAX(?,0) WHERE agent=?",
                (amount_fen, amount_fen, agent))
            conn.execute(
                "INSERT INTO ledger(ts, agent, amount, kind, task_id, verdict, reviewer, memo)"
                " VALUES(?,?,?, 'adjust', NULL, NULL, ?, ?)",
                (now(), agent, amount_fen, actor, memo.strip()))
            self.store.seal(conn)
            w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
        return {"agent": agent, "amount": amount_fen, "balance": w["balance"]}

    # ---------- 雇主写给 AI 的验收标准 ----------

    def house_rules(self) -> str:
        """雇主的验收标准与偏好(给 AI 看)。没写过就返回空串。"""
        row = self.store.q1("SELECT value FROM meta WHERE key=?",
                            (HOUSE_RULES_KEY,))
        return row["value"] if row else ""

    def set_house_rules(self, text: str) -> str:
        """设置/清空验收标准。经 MCP instructions 与 house_rules 工具注入给 AI。"""
        text = (text or "").strip()[:4000]
        with self.store.tx() as conn:
            if text:
                conn.execute(
                    "INSERT INTO meta(key, value) VALUES(?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (HOUSE_RULES_KEY, text))
            else:
                conn.execute("DELETE FROM meta WHERE key=?", (HOUSE_RULES_KEY,))
        return text

    def audit(self) -> dict:
        """对账:从流水重算钱包,核对结算单与流水一致。"""
        problems = []
        wallets = self.store.q("SELECT * FROM wallets")
        sums = {r["agent"]: r for r in self.store.q(
            "SELECT agent, SUM(amount) AS total, "
            "SUM(CASE WHEN amount>0 THEN amount ELSE 0 END) AS earned "
            "FROM ledger GROUP BY agent")}
        for w in wallets:
            s = sums.get(w["agent"])
            ledger_total = s["total"] if s else 0
            ledger_earned = s["earned"] if s else 0
            if ledger_total != w["balance"]:
                problems.append(
                    f"钱包 {w['agent']}: 记录余额 {fmt(w['balance'])} != 流水重算 {fmt(ledger_total)}")
            if ledger_earned != w["total_earned"]:
                problems.append(
                    f"钱包 {w['agent']}: 累计收入 {fmt(w['total_earned'])} != 流水重算 {fmt(ledger_earned)}")
        # 有钱包没流水(被直接改库/手工插入)
        for w in wallets:
            if w["agent"] not in sums and w["balance"] != 0:
                problems.append(
                    f"钱包 {w['agent']}: 有余额 {fmt(w['balance'])} 但没有任何流水记录")
        # 每张结算单必须有对应的任务流水
        settle_sums = self.store.q(
            "SELECT agent, task_id, SUM(amount) AS total FROM settlements"
            " GROUP BY agent, task_id")
        for s in settle_sums:
            pay = self.store.q1(
                "SELECT COALESCE(SUM(amount),0) AS total FROM ledger"
                " WHERE agent=? AND task_id=? AND kind IN ('pay','partial','penalty')",
                (s["agent"], s["task_id"]))
            if pay["total"] != s["total"]:
                problems.append(
                    f"结算单与流水不平: agent={s['agent']} task#{s['task_id']}"
                    f" 结算单合计 {fmt(s['total'])} vs 流水 {fmt(pay['total'])}")
        # pay/partial/penalty 流水必须挂真实任务
        for row in self.store.q(
                "SELECT id, task_id FROM ledger"
                " WHERE kind IN ('pay','partial','penalty') AND task_id IS NULL"):
            problems.append(f"流水 #{row['id']} 是任务结算却没有挂任务")
        # 封条:流水必须与 HMAC 封条一致 —— 直接改库(不经 core)必被发现
        if not self.store.verify_seal():
            problems.append(
                "账本封条不符或缺失:流水可能被直接改库(改库时封条未重算,"
                "或库与封条密钥目录不同步)")
        return {"ok": not problems, "problems": problems}

    # ---------- 查询 ----------

    def task(self, task_id: int) -> dict | None:
        row = self.store.q1("SELECT * FROM tasks WHERE id=?", (task_id,))
        return dict(row) if row else None

    def list_tasks(self, status: str | None = None) -> list[dict]:
        if status:
            rows = self.store.q(
                "SELECT * FROM tasks WHERE status=? ORDER BY id DESC", (status,))
        else:
            rows = self.store.q("SELECT * FROM tasks ORDER BY id DESC")
        return [dict(r) for r in rows]

    # 项目分页大小:任务列表/记账台一页 10 个
    PER_PAGE = 10

    def projects(self, page: int | None = 1) -> dict:
        """项目账户分页列表:每个项目带净额(Σ流水)与笔数。

        page=None 返回全部;page 从 1 起,每页 PER_PAGE 个,按 id 倒序。
        """
        rows = self.store.q(
            "SELECT t.*, COALESCE(SUM(l.amount),0) AS net, COUNT(l.id) AS entries"
            " FROM tasks t LEFT JOIN ledger l ON l.task_id=t.id"
            " GROUP BY t.id ORDER BY t.id DESC")
        items = [dict(r) for r in rows]
        total = len(items)
        pages = max(1, -(-total // self.PER_PAGE))
        if page is None:
            view = items
            page = 1
        else:
            page = max(1, page)
            view = items[(page - 1) * self.PER_PAGE: page * self.PER_PAGE]
        return {"tasks": view, "page": page, "pages": pages, "total": total}

    def my_tasks(self, agent: str) -> list[dict]:
        rows = self.store.q(
            "SELECT * FROM tasks WHERE assignee=? AND status IN"
            " ('claimed','submitted') ORDER BY id", (agent,))
        return [dict(r) for r in rows]

    def check_settlements(self, agent: str) -> list[str]:
        """领取未读结算单(工资条),领完标记已读。

        读取与标记在同一事务里完成,避免并发窗口里工资条被标已读却没送达。
        """
        with self.store.tx() as conn:
            rows = conn.execute(
                "SELECT * FROM settlements WHERE agent=? AND read=0 ORDER BY id",
                (agent,)).fetchall()
            if rows:
                conn.execute(
                    "UPDATE settlements SET read=1 WHERE agent=? AND read=0",
                    (agent,))
        return [r["body"] for r in rows]

    def history(self, agent: str, limit: int = 20) -> list[dict]:
        rows = self.store.q(
            "SELECT * FROM ledger WHERE agent=? ORDER BY id DESC LIMIT ?",
            (agent, limit))
        return [dict(r) for r in rows]

    def task_board(self, category: str | None = None, limit: int = 10) -> dict:
        """任务收益榜:按任务的结算净收益排,赚钱榜 + 赔钱榜,附分类小结。

        - earn: 收益 > 0 的任务,收益降序
        - lose: 收益 < 0 的任务,亏得最多的排前面
        - summary: 每个分类的净收益(不受 category 过滤影响,始终全量)
        """
        cat = self._norm_category(category) if category else None
        rows = self.store.q(
            "SELECT t.id, t.title, t.category, t.assignee, t.status,"
            " COALESCE(SUM(l.amount),0) AS earned, COUNT(l.id) AS settles,"
            " MAX(l.ts) AS last_ts"
            " FROM tasks t"
            " LEFT JOIN ledger l ON l.task_id=t.id AND l.kind IN ('pay','partial','penalty')"
            " WHERE ? IS NULL OR t.category=?"
            " GROUP BY t.id ORDER BY earned DESC, t.id DESC",
            (cat, cat if cat else ""))
        earn = [dict(r) for r in rows if r["earned"] > 0][:limit]
        lose = sorted((dict(r) for r in rows if r["earned"] < 0),
                      key=lambda r: r["earned"])[:limit]
        summary = [dict(r) for r in self.store.q(
            "SELECT t.category AS category, COALESCE(SUM(l.amount),0) AS total,"
            " COUNT(DISTINCT t.id) AS tasks"
            " FROM tasks t"
            " LEFT JOIN ledger l ON l.task_id=t.id AND l.kind IN ('pay','partial','penalty')"
            " GROUP BY t.category ORDER BY total DESC")]
        return {"earn": earn, "lose": lose, "summary": summary}

    def my_retro(self, agent: str) -> dict:
        """个人复盘(只读):按分类看 申报价 vs 实发价、好评率、扣分标签、交活等待。

        这是让 AI 下次干得更好的东西 —— 它看得见自己哪类活最亏、最常栽在
        什么标签上、报价是不是习惯性报满上限。不涉及任何资金操作。
        """
        per_task = self.store.q(
            "SELECT t.category AS category, COUNT(*) AS tasks,"
            " SUM(t.bounty) AS quoted,"
            " SUM(t.submitted_at IS NOT NULL) AS delivered"
            " FROM tasks t WHERE t.assignee=? GROUP BY t.category", (agent,))
        per_cat = self.store.q(
            "SELECT t.category AS category,"
            " SUM(CASE WHEN l.amount > 0 THEN l.amount ELSE 0 END) AS paid,"
            " SUM(CASE WHEN l.amount < 0 THEN -l.amount ELSE 0 END) AS fines,"
            " SUM(CASE WHEN l.verdict = '+' THEN 1 ELSE 0 END) AS goods,"
            " SUM(CASE WHEN l.verdict = '-' THEN 1 ELSE 0 END) AS bads,"
            " SUM(CASE WHEN t.submitted_at IS NOT NULL AND"
            "          julianday(l.ts) >= julianday(t.submitted_at) THEN 1 ELSE 0 END)"
            "     AS waited,"
            " AVG(CASE WHEN t.submitted_at IS NOT NULL AND"
            "          julianday(l.ts) >= julianday(t.submitted_at)"
            "     THEN (julianday(l.ts) - julianday(t.submitted_at)) * 24 END) AS wait_h"
            " FROM ledger l JOIN tasks t ON t.id = l.task_id"
            " WHERE l.agent = ? AND l.kind IN ('pay','partial','penalty')"
            " GROUP BY t.category", (agent,))
        settled = {r["category"]: dict(r) for r in per_cat}

        categories = []
        for r in per_task:
            s = settled.get(r["category"], {})
            goods, bads = s.get("goods", 0), s.get("bads", 0)
            net = s.get("paid", 0) - s.get("fines", 0)
            quoted = r["quoted"] or 0
            categories.append({
                "category": r["category"],
                "tasks": r["tasks"],
                "delivered": r["delivered"],
                "entries": goods + bads,
                "quoted": quoted,
                "paid": s.get("paid", 0),
                "fines": s.get("fines", 0),
                "net": net,
                "goods": goods,
                "bads": bads,
                "ratio": (net / quoted) if quoted else None,
                "good_rate": (goods / (goods + bads)) if (goods + bads) else None,
                "wait_h": s.get("wait_h"),
                "waited": s.get("waited") or 0,
            })
        categories.sort(key=lambda c: (-c["net"], c["category"]))

        tag_counts: dict[str, int] = {}
        labels: dict[str, str] = {}
        for row in self.store.q(
                "SELECT tags FROM ledger WHERE agent=? AND tags <> ''", (agent,)):
            for t in split_tags(row["tags"]):
                key = t.lower()
                labels.setdefault(key, t)
                tag_counts[key] = tag_counts.get(key, 0) + 1
        tags = [(labels[k], tag_counts[k]) for k in sorted(
            tag_counts, key=lambda k: (-tag_counts[k], k))[:10]]

        pending = [dict(r) for r in self.store.q(
            "SELECT t.id, t.title, t.category, t.submitted_at FROM tasks t"
            " WHERE t.assignee=? AND t.submitted_at IS NOT NULL"
            " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)"
            " ORDER BY t.submitted_at DESC LIMIT 5", (agent,))]

        total_tasks = sum(c["tasks"] for c in categories)
        quoted_total = sum(c["quoted"] for c in categories)
        goods_total = sum(c["goods"] for c in categories)
        bads_total = sum(c["bads"] for c in categories)
        net_total = sum(c["net"] for c in categories)
        # 交活→记账的等待:只按「交活之后才记的流水」加权,没交活的账户不计入
        waited_total = sum(c["waited"] for c in categories)
        wait_avg = (sum((c["wait_h"] or 0) * c["waited"] for c in categories)
                    / waited_total) if waited_total else None
        return {
            "agent": agent,
            "categories": categories,
            "tags": tags,
            "pending": pending,
            "overall": {
                "tasks": total_tasks,
                "entries": goods_total + bads_total,
                "quoted": quoted_total,
                "paid": sum(c["paid"] for c in categories),
                "fines": sum(c["fines"] for c in categories),
                "net": net_total,
                "ratio": (net_total / quoted_total) if quoted_total else None,
                "good_rate": (goods_total / (goods_total + bads_total))
                             if (goods_total + bads_total) else None,
                "wait_h": wait_avg,
            },
        }

    def wallet(self, agent: str) -> dict:
        """读钱包(个人钱包视角,不存在则视为零钱包,不落库)。"""
        row = self.store.q1("SELECT * FROM wallets WHERE agent=?", (agent,))
        if row:
            w = dict(row)
        else:
            w = {"agent": agent, "balance": 0, "total_earned": 0, "streak": 0}
        w["level"] = level_of(w["total_earned"])
        w["n_my_claimed"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM tasks WHERE assignee=? AND status='claimed'",
            (agent,))["c"]
        w["n_delivered_unsettled"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=? AND"
            " t.submitted_at IS NOT NULL"
            " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)",
            (agent,))["c"]
        w["n_open_accounts"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=?"
            " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)",
            (agent,))["c"]
        w["n_unread_settlements"] = self.store.q1(
            "SELECT COUNT(*) AS c FROM settlements WHERE agent=? AND read=0",
            (agent,))["c"]
        return w

    # ---------- 内部 ----------

    def _ensure_wallet(self, conn, agent: str):
        conn.execute(
            "INSERT INTO wallets(agent, balance, total_earned, streak, created_at)"
            " VALUES(?, 0, 0, 0, ?) ON CONFLICT(agent) DO NOTHING",
            (agent, now()))

    def _snapshot(self, conn, agent: str) -> dict:
        """结算事务内取发钱后的快照,供工资条渲染(个人钱包视角)。"""
        w = conn.execute("SELECT * FROM wallets WHERE agent=?", (agent,)).fetchone()
        return {
            "agent": agent,
            "balance": w["balance"],
            "total_earned": w["total_earned"],
            "streak": w["streak"],
            "level": level_of(w["total_earned"]),
            "n_my_claimed": conn.execute(
                "SELECT COUNT(*) AS c FROM tasks WHERE assignee=? AND status='claimed'",
                (agent,)).fetchone()["c"],
            "n_delivered_unsettled": conn.execute(
                "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=? AND"
                " t.submitted_at IS NOT NULL"
                " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)",
                (agent,)).fetchone()["c"],
            "n_open_accounts": conn.execute(
                "SELECT COUNT(*) AS c FROM tasks t WHERE t.assignee=?"
                " AND NOT EXISTS (SELECT 1 FROM ledger l WHERE l.task_id = t.id)",
                (agent,)).fetchone()["c"],
            "n_unread_settlements": conn.execute(
                "SELECT COUNT(*) AS c FROM settlements WHERE agent=? AND read=0",
                (agent,)).fetchone()["c"],
        }
