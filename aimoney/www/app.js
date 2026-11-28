/* aimoney 结算台前端:只依赖原生 fetch/DOM,所有用户数据经 textContent 渲染。 */
"use strict";

const $ = (sel) => document.querySelector(sel);
const STATUS_LABEL = {
  open: "待领", claimed: "进行中", submitted: "待验收", done: "已核算",
};
const VERDICT_LABEL = {
  "+": "好评 ✅", "-": "差评 ❌",
  accept: "通过 ✅", partial: "部分通过 ◐", reject: "打回 ❌",
};

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}

function money(fen) {
  const s = (Math.abs(fen) / 100).toLocaleString("en-US", {
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  });
  return "$" + (fen < 0 ? "-" : "") + s;
}

let state = null;
let filter = "all";
let timer = null;

/* ---------- 数据 ---------- */

async function loadState() {
  try {
    const r = await fetch("/api/state", { headers: { "Accept": "application/json" } });
    if (!r.ok) throw new Error("HTTP " + r.status);
    state = await r.json();
    hideKeyError();
    renderAll();
  } catch (e) {
    showFatal(e);
  }
}

function showFatal(e) {
  const box = $("#reviewQueue");
  box.replaceChildren();
  const banner = el("div", "banner-error");
  banner.append(el("span", null, "读取账本失败:" + e.message + "。"));
  const retry = el("button", "btn btn-compact", "重试");
  retry.addEventListener("click", loadState);
  banner.append(retry);
  box.append(banner);
}

/* ---------- 渲染 ---------- */

function renderAll() {
  renderReview();
  renderTasks();
  renderWallets();
  renderBoard();
  renderLedger();
  renderAudit();
}

function renderReview() {
  const box = $("#reviewQueue");
  box.replaceChildren();
  const pending = state.tasks.filter((t) => t.status === "claimed");
  if (!pending.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, "没有待核算的活。"));
    empty.append(el("p", "do", "AI 用 start_work 开工后,卡片会出现在这里;对话/活一结束就记一笔。"));
    box.append(empty);
    return;
  }
  const list = el("div", "review-list");
  for (const t of pending) list.append(settleCard(t));
  box.append(list);
}

function settleCard(t) {
  const card = el("div", "review-card");

  const main = el("div", "review-main");
  const h3 = el("p", "review-title",
    "#" + t.id + " [" + (t.category || "其他") + "] " + t.title);
  main.append(h3);
  const meta = el("p", "meta");
  meta.append("开工 ");
  meta.append(el("b", null, t.assignee || "—"));
  meta.append(" · 开工于 " + (t.claimed_at || "—"));
  if (t.desc) {
    meta.append(" · ");
    meta.append(el("span", null, t.desc));
  }
  main.append(meta);

  const side = el("div", null);
  const big = el("div", "money money-big", money(t.bounty));
  side.append(big);
  side.append(el("div", "money-sub", "AI 申报工价 / 罚金 " + money(t.penalty)));

  card.append(main, side);

  const actions = el("div", "review-actions");

  const amountField = el("div", "field");
  const amountId = "amount-" + t.id;
  const amountLabel = el("label", null, "实记金额(元,可与申报不同)");
  amountLabel.htmlFor = amountId;
  const amount = el("input");
  amount.id = amountId;
  amount.type = "text";
  amount.inputMode = "decimal";
  amount.value = (t.bounty / 100).toFixed(2);
  amountField.append(amountLabel, amount);
  actions.append(amountField);

  const noteField = el("div", "field field-note");
  const noteId = "note-" + t.id;
  const noteLabel = el("label", null, "雇主评语");
  noteLabel.htmlFor = noteId;
  const note = el("input");
  note.id = noteId;
  note.type = "text";
  note.placeholder = "例如:很稳,直接合了";
  noteField.append(noteLabel, note);
  actions.append(noteField);

  const parseAmount = () => {
    const raw = amount.value.trim().replace(/^[$¥]/, "").replace(/,/g, "");
    if (!/^\d+(\.\d{1,2})?$/.test(raw)) {
      toast("金额格式不对:只允许数字和最多两位小数,例如 8 或 8.50。", true);
      amount.setAttribute("aria-invalid", "true");
      amount.focus();
      return null;
    }
    amount.removeAttribute("aria-invalid");
    return Math.round(parseFloat(raw) * 100);
  };

  const mkBtn = (label, cls, sign) => {
    const b = el("button", "btn " + cls, label);
    b.type = "button";
    b.addEventListener("click", async () => {
      const fen = parseAmount();
      if (fen === null || fen === 0) {
        if (fen === 0) toast("金额不能为 0:干好了 +,干砸了 −。", true);
        return;
      }
      b.setAttribute("aria-busy", "true");
      b.textContent = "记账中…";
      await settleTask(t, sign * fen, note.value, b, label);
    });
    return b;
  };
  actions.append(
    mkBtn("记 + 入账", "btn-primary", +1),
    mkBtn("记 − 罚款", "btn-danger", -1),
  );

  card.append(actions);
  return card;
}

async function settleTask(t, amountFen, note, btn, label) {
  const res = await postJSON("/api/settle", {
    task_id: t.id, amount_fen: amountFen, note,
  }, btn, label);
  if (!res) return;
  toast(`已记账 #${t.id} ${t.title}:${amountFen >= 0 ? "+" : ""}${money(res.amount)}`);
  await loadState();
}

function renderTasks() {
  const box = $("#taskList");
  box.replaceChildren();
  const shown = state.tasks.filter((t) =>
    filter === "all" ? true : filter === "claimed" ? t.status === "claimed" || t.status === "submitted" : t.status === filter);
  $("#taskCount").textContent = "共 " + shown.length + " 个";
  if (!shown.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, "还没有任务记录。"));
    empty.append(el("p", "do", "AI 干活时会自己 start_work 开工登记,登记后自动出现在这里。"));
    box.append(empty);
    return;
  }
  for (const t of shown) {
    const row = el("div", "row");
    row.append(el("span", "id", "#" + t.id));
    const title = el("div", "title");
    title.append(el("span", "cat", "[" + (t.category || "其他") + "] "));
    title.append(el("span", null, t.title));
    if (t.assignee) title.append(el("small", null,
      "领活 " + t.assignee + (t.status === "claimed" ? " · 进行中,待核算" : "")));
    row.append(title);
    const money1 = el("span", "money", money(t.bounty));
    money1.title = "AI 申报工价";
    row.append(money1);
    row.append(el("span", "state state-" + t.status, STATUS_LABEL[t.status] || t.status));
    box.append(row);
  }
}

function renderWallets() {
  const box = $("#walletGrid");
  box.replaceChildren();
  if (!state.wallets.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, "还没有入账。"));
    empty.append(el("p", "do", "AI 开工 → 干活 → 你记一笔(+工资 / −罚款),钱包就会出现。"));
    box.append(empty);
    return;
  }
  for (const w of state.wallets) {
    const card = el("div", "wallet-card");
    card.append(el("div", "agent", w.agent));
    const bal = el("div", "money bal " + (w.balance < 0 ? "neg" : "pos"), money(w.balance));
    card.append(bal);
    card.append(el("div", "sub",
      w.level + " · 连击 " + w.streak + " · 累计 " + money(w.total_earned)));
    box.append(card);
  }
}

function boardRow(r) {
  const row = el("div", "row");
  row.append(el("span", "id", "#" + r.id));
  row.append(el("span", "cat", r.category || "其他"));
  const title = el("div", "title");
  title.append(el("span", null, r.title));
  if (r.settles) title.append(el("small", null, r.settles + " 次结算"));
  row.append(title);
  row.append(el("span", "money " + (r.earned < 0 ? "neg" : "pos"),
    (r.earned >= 0 ? "+" : "") + money(r.earned)));
  return row;
}

function renderBoard() {
  const earnBox = $("#earnList");
  const loseBox = $("#loseList");
  earnBox.replaceChildren();
  loseBox.replaceChildren();
  const cats = (state.board.summary || [])
    .map((s) => `${s.category} ${s.total >= 0 ? "+" : ""}${money(s.total)}`)
    .join(" · ");
  $("#catSummary").textContent = cats ? "分类净收益: " + cats : "还没有任务";
  const fill = (box, rows, head, empty) => {
    box.append(el("div", "list-head", head));
    if (!rows.length) {
      box.append(el("div", "empty", empty));
      return;
    }
    for (const r of rows) box.append(boardRow(r));
  };
  fill(earnBox, state.board.earn || [], "赚钱榜", "还没有赚到钱的任务。");
  fill(loseBox, state.board.lose || [], "赔钱榜", "零亏损,保持!");
}

function renderLedger() {
  const box = $("#ledgerList");
  box.replaceChildren();
  if (!state.ledger.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, "账本还是空的。"));
    empty.append(el("p", "do", "第一次核算记账后,每一笔 +工资 / −罚款都会记在这里,只增不改。"));
    box.append(empty);
    return;
  }
  const KIND = { pay: "工资", partial: "部分工资", penalty: "罚款", adjust: "调账" };
  for (const r of state.ledger) {
    const row = el("div", "row");
    row.append(el("span", "id", r.ts));
    const kind = el("span", "kind", KIND[r.kind] || r.kind);
    kind.className = "kind id";
    row.append(kind);
    const memo = el("div", "title");
    memo.append(el("span", null, r.agent));
    if (r.task_id) memo.append(el("small", null, "任务 #" + r.task_id + (r.verdict ? " · " + (VERDICT_LABEL[r.verdict] || r.verdict) : "") + (r.memo ? " · " + r.memo : "")));
    row.append(memo);
    const amt = el("span", "money " + (r.amount < 0 ? "neg" : "pos"),
      (r.amount >= 0 ? "+" : "") + money(r.amount));
    row.append(amt);
    box.append(row);
  }
}

function renderAudit() {
  const line = $("#auditLine");
  if (state.audit_ok) {
    line.innerHTML = "";
    line.append("对账:", el("span", "ok", " 账本一致 ✓"));
  } else {
    line.replaceChildren("对账:", el("span", "bad", " 发现 " + state.audit_problems.length + " 处不平账"));
    const ul = el("ul");
    for (const p of state.audit_problems) ul.append(el("li", null, p));
    line.append(ul);
  }
}

/* ---------- 密钥与请求 ---------- */

function getKey() {
  return $("#adminKey").value.trim() || localStorage.getItem("aimoney_admin_key") || "";
}

function hideKeyError() {
  $("#keyHint").hidden = true;
  $("#adminKey").setAttribute("aria-invalid", "false");
}

function showKeyError(msg) {
  const hint = $("#keyHint");
  hint.textContent = msg + " 去项目 data/admin.key 里取值,粘贴到上面输入框后点「记住密钥」。";
  hint.hidden = false;
  $("#adminKey").setAttribute("aria-invalid", "true");
  $("#adminKey").focus();
}

async function postJSON(url, body, btn, originalLabel) {
  const key = getKey();
  if (!key) {
    showKeyError("这个操作需要雇主密钥。");
    if (btn) resetBtn(btn, originalLabel);
    return null;
  }
  try {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Admin-Key": key },
      body: JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) {
      showKeyError(data.error || "密钥不匹配。");
      return null;
    }
    if (!r.ok) {
      toast(data.error || ("请求失败:HTTP " + r.status), true);
      return null;
    }
    return data;
  } catch (e) {
    toast("网络错误:" + e.message, true);
    return null;
  } finally {
    if (btn) resetBtn(btn, originalLabel);
  }
}

function resetBtn(btn, label) {
  btn.removeAttribute("aria-busy");
  btn.textContent = label;
}

/* ---------- 密钥按钮 ---------- */

function setupKey() {
  const saved = localStorage.getItem("aimoney_admin_key");
  if (saved) $("#adminKey").value = saved;
  $("#saveKey").addEventListener("click", () => {
    const v = $("#adminKey").value.trim();
    if (!v) {
      showKeyError("密钥为空。");
      return;
    }
    localStorage.setItem("aimoney_admin_key", v);
    hideKeyError();
    toast("密钥已保存在本浏览器,只发往本机结算台。");
  });
}

/* ---------- toast / 轮询 / 筛选 ---------- */

let toastTimer = null;
function toast(msg, isErr) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("err", !!isErr);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 4000);
}

function setupFilters() {
  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      filter = chip.dataset.f;
      document.querySelectorAll(".chip").forEach((c) =>
        c.setAttribute("aria-pressed", c === chip ? "true" : "false"));
      renderTasks();
    });
  });
}

function setupPolling() {
  timer = setInterval(() => { if (!document.hidden) loadState(); }, 8000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) loadState();
  });
}

setupKey();
setupFilters();
setupPolling();
loadState();
