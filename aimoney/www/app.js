/* aimoney 记账台前端:看板 / 记账台 双 Tab。
   只依赖原生 fetch/DOM,所有用户数据经 textContent 渲染。 */
"use strict";

const $ = (sel) => document.querySelector(sel);
const VERDICT_LABEL = {
  "+": "好评 ✅", "-": "差评 ❌",
  accept: "通过 ✅", partial: "部分通过 ◐", reject: "打回 ❌",
};
const TASK_PAGE_SIZE = 10;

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

function signedMoney(fen) {
  return (fen >= 0 ? "+" : "") + money(fen);
}

let state = null;      // /api/state
let tab = "board";     // board | desk
let taskPage = 1;
let selectedTaskId = null;
let detail = null;     // /api/project/<id>
let editingEntry = null; // 正在编辑的流水号
let timer = null;

/* ---------- 数据 ---------- */

async function loadState() {
  try {
    const r = await fetch("/api/state", { headers: { "Accept": "application/json" } });
    if (!r.ok) throw new Error("HTTP " + r.status);
    state = await r.json();
    hideKeyError();
    render();
  } catch (e) {
    showFatal(e);
  }
}

async function loadDetail(taskId) {
  const r = await fetch("/api/project/" + taskId);
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || "HTTP " + r.status);
  detail = data;
}

function showFatal(e) {
  const box = $("#deskList");
  box.replaceChildren();
  const banner = el("div", "banner-error");
  banner.append(el("span", null, "读取账本失败:" + e.message + "。"));
  const retry = el("button", "btn btn-compact", "重试");
  retry.addEventListener("click", loadState);
  banner.append(retry);
  box.append(banner);
}

/* ---------- 渲染总入口 ---------- */

function render() {
  $("#tabBoard").hidden = tab !== "board";
  $("#tabDesk").hidden = tab !== "desk";
  $("#tabBtnBoard").setAttribute("aria-selected", tab === "board" ? "true" : "false");
  $("#tabBtnDesk").setAttribute("aria-selected", tab === "desk" ? "true" : "false");
  if (state) {
    renderBoard();
    renderDesk();
  }
}

/* ---------- Tab 1:看板 ---------- */

function renderBoard() {
  renderWallets();
  renderRank();
  renderLedger();
  renderAudit();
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
  if (r.settles) title.append(el("small", null, r.settles + " 笔流水"));
  row.append(title);
  row.append(el("span", "money " + (r.earned < 0 ? "neg" : "pos"), signedMoney(r.earned)));
  return row;
}

function renderRank() {
  const earnBox = $("#earnList");
  const loseBox = $("#loseList");
  earnBox.replaceChildren();
  loseBox.replaceChildren();
  const cats = (state.board.summary || [])
    .map((s) => `${s.category} ${s.total >= 0 ? "+" : ""}${money(s.total)}`)
    .join(" · ");
  $("#catSummary").textContent = cats ? "分类净收益: " + cats : "还没有项目";
  const fill = (box, rows, head, empty) => {
    box.append(el("div", "list-head", head));
    if (!rows.length) {
      box.append(el("div", "empty", empty));
      return;
    }
    for (const r of rows) box.append(boardRow(r));
  };
  fill(earnBox, state.board.earn || [], "赚钱榜", "还没有赚到钱的项目。");
  fill(loseBox, state.board.lose || [], "赔钱榜", "零亏损,保持!");
}

function renderLedger() {
  const box = $("#ledgerList");
  box.replaceChildren();
  if (!state.ledger.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, "账本还是空的。"));
    empty.append(el("p", "do", "第一次记账后,每一笔 +工资 / −罚款都会记在这里。"));
    box.append(empty);
    return;
  }
  const KIND = { pay: "工资", partial: "部分工资", penalty: "罚款", adjust: "调账" };
  for (const r of state.ledger) {
    const row = el("div", "row");
    row.append(el("span", "id", r.ts));
    const kind = el("span", "kind id", KIND[r.kind] || r.kind);
    row.append(kind);
    const memo = el("div", "title");
    memo.append(el("span", null, r.agent));
    if (r.task_id) memo.append(el("small", null,
      "任务 #" + r.task_id + (r.verdict ? " · " + (VERDICT_LABEL[r.verdict] || r.verdict) : "")
      + (r.memo ? " · " + r.memo : "")));
    row.append(memo);
    row.append(el("span", "money " + (r.amount < 0 ? "neg" : "pos"), signedMoney(r.amount)));
    box.append(row);
  }
}

function renderAudit() {
  const line = $("#auditLine");
  line.replaceChildren();
  if (state.audit_ok) {
    line.append("对账:", el("span", "ok", " 账本一致 ✓"));
  } else {
    line.append("对账:", el("span", "bad", " 发现 " + state.audit_problems.length + " 处不平账"));
    const ul = el("ul");
    for (const p of state.audit_problems) ul.append(el("li", null, p));
    line.append(ul);
  }
}

/* ---------- Tab 2:记账台 ---------- */

function renderDesk() {
  if (selectedTaskId !== null) {
    $("#deskList").hidden = true;
    $("#projectDetail").hidden = false;
    renderDetail();
  } else {
    $("#deskList").hidden = false;
    $("#projectDetail").hidden = true;
    renderTaskList();
  }
}

function renderTaskList() {
  const box = $("#taskList");
  box.replaceChildren();
  const all = state.tasks;
  const pages = Math.max(1, Math.ceil(all.length / TASK_PAGE_SIZE));
  if (taskPage > pages) taskPage = pages;
  const shown = all.slice((taskPage - 1) * TASK_PAGE_SIZE, taskPage * TASK_PAGE_SIZE);
  $("#taskCount").textContent = "共 " + all.length + " 个";
  $("#pageInfo").textContent = `第 ${taskPage}/${pages} 页`;
  $("#prevPage").disabled = taskPage <= 1;
  $("#nextPage").disabled = taskPage >= pages;
  if (!shown.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, "还没有项目账户。"));
    empty.append(el("p", "do", "AI 干活时会自己 start_work 开工登记,登记后自动出现在这里。"));
    box.append(empty);
    return;
  }
  for (const t of shown) {
    const net = t.net || 0;
    const row = el("button", "row project-row");
    row.type = "button";
    row.append(el("span", "id", "#" + t.id));
    const title = el("div", "title");
    title.append(el("span", "cat", "[" + (t.category || "其他") + "] "));
    title.append(el("span", null, t.title));
    title.append(el("small", null,
      `申报工价 ${money(t.bounty)} · ${t.entries || 0} 笔流水 · 点击进入记账`));
    row.append(title);
    row.append(el("span", "money " + (net < 0 ? "neg" : "pos"), signedMoney(net)));
    row.setAttribute("aria-label",
      `项目 ${t.title},净额 ${money(net)},进入详情`);
    row.addEventListener("click", () => openProject(t.id));
    box.append(row);
  }
}

async function openProject(taskId) {
  try {
    await loadDetail(taskId);
    selectedTaskId = taskId;
    editingEntry = null;
    render();
    $("#projectDetail").scrollIntoView({ block: "start" });
  } catch (e) {
    toast("打开项目失败:" + e.message, true);
  }
}

function backToList() {
  selectedTaskId = null;
  detail = null;
  editingEntry = null;
  render();
}

function renderDetail() {
  const t = detail.task;
  const head = $("#detailHead");
  head.replaceChildren();
  const card = el("div", "review-card");
  const main = el("div", "review-main");
  main.append(el("p", "review-title",
    "#" + t.id + " [" + (t.category || "其他") + "] " + t.title));
  const meta = el("p", "meta");
  meta.append("开工 ");
  meta.append(el("b", null, t.assignee || "—"));
  meta.append(" · 开工于 " + (t.claimed_at || "—"));
  if (t.desc) meta.append(" · " + t.desc);
  main.append(meta);
  const side = el("div", null);
  side.append(el("div", "money money-big" + (detail.net < 0 ? " neg" : ""),
    signedMoney(detail.net)));
  side.append(el("div", "money-sub",
    `项目净额(Σ流水) / 申报工价 ${money(t.bounty)}`));
  card.append(main, side);
  head.append(card);

  renderEntries();

  const form = $("#entryForm");
  form.dataset.taskId = t.id;
  form.hidden = false;
  $("#delProject").disabled = false;
}

function renderEntries() {
  const box = $("#entryRows");
  box.replaceChildren();
  if (!detail.entries.length) {
    box.append(el("div", "empty", "账户上还没有流水,在下面记第一笔。"));
    return;
  }
  for (const e of detail.entries) {
    if (editingEntry === e.id) {
      box.append(editEntryRow(e));
    } else {
      box.append(entryRow(e));
    }
  }
}

function entryRow(e) {
  const row = el("div", "row entry-row");
  row.append(el("span", "id", "流水 #" + e.id));
  const kind = el("span", "cat", e.amount >= 0 ? "工资" : "罚款");
  row.append(kind);
  const memo = el("div", "title");
  memo.append(el("span", null, e.ts));
  if (e.memo) memo.append(el("small", null, e.memo));
  row.append(memo);
  row.append(el("span", "money " + (e.amount < 0 ? "neg" : "pos"), signedMoney(e.amount)));
  const ops = el("div", "entry-ops");
  const editBtn = el("button", "btn btn-compact", "编辑");
  editBtn.type = "button";
  editBtn.setAttribute("aria-label", "编辑流水 #" + e.id);
  editBtn.addEventListener("click", () => { editingEntry = e.id; renderEntries(); });
  const delBtn = el("button", "btn btn-compact btn-danger", "删除");
  delBtn.type = "button";
  delBtn.setAttribute("aria-label", "删除流水 #" + e.id);
  delBtn.addEventListener("click", () => deleteEntry(e));
  ops.append(editBtn, delBtn);
  row.append(ops);
  return row;
}

function editEntryRow(e) {
  const row = el("div", "row entry-row editing");
  const form = el("form", "edit-form");
  form.addEventListener("submit", (ev) => ev.preventDefault());

  const amountField = el("div", "field");
  const amountLabel = el("label", null, "金额($,带符号)");
  amountLabel.htmlFor = "edit-amount";
  const amount = el("input");
  amount.id = "edit-amount";
  amount.type = "text";
  amount.value = (e.amount / 100).toFixed(2);
  amountField.append(amountLabel, amount);

  const noteField = el("div", "field");
  const noteLabel = el("label", null, "雇主说明");
  noteLabel.htmlFor = "edit-note";
  const note = el("input");
  note.id = "edit-note";
  note.type = "text";
  note.value = e.memo || "";
  noteField.append(noteLabel, note);

  const save = el("button", "btn btn-primary btn-compact", "保存");
  save.type = "submit";
  const cancel = el("button", "btn btn-compact", "取消");
  cancel.type = "button";
  cancel.addEventListener("click", () => { editingEntry = null; renderEntries(); });
  form.append(amountField, noteField, save, cancel);
  form.addEventListener("submit", async () => {
    const fen = parseAmountClient(amount.value, true);
    if (fen === null || fen === 0) return;
    save.disabled = true;
    save.textContent = "保存中…";
    const res = await postJSON("/api/entry/edit", {
      ledger_id: e.id, amount_fen: fen, note: note.value,
    }, save, "保存");
    if (res) {
      editingEntry = null;
      toast(`流水 #${e.id} 已更新:${signedMoney(res.amount)} · 项目净额 ${money(res.net)}`);
      await Promise.all([loadDetail(detail.task.id), loadState()]);
      render();
    }
  });
  row.append(form);
  return row;
}

async function deleteEntry(e) {
  if (!window.confirm(`删除流水 #${e.id}(${signedMoney(e.amount)})?余额与工资条同步撤回。`)) return;
  const res = await postJSON("/api/entry/delete", { ledger_id: e.id }, null, "");
  if (res) {
    toast(`流水 #${e.id} 已删除 · 项目净额 ${money(res.net)}`);
    await Promise.all([loadDetail(detail.task.id), loadState()]);
    render();
  }
}

async function deleteProject() {
  const t = detail.task;
  if (!window.confirm(
    `删除项目 #${t.id}「${t.title}」?流水、工资条一并清掉,余额同步扣回 ${signedMoney(detail.net)}。`)) return;
  const res = await postJSON("/api/project/delete", { task_id: t.id }, null, "");
  if (res) {
    toast(`项目 #${t.id} 已删除,余额同步扣回`);
    backToList();
    await loadState();
  }
}

/* ---------- 新增一笔(空行记账) ---------- */

function parseAmountClient(raw, signed) {
  const s = String(raw || "").trim().replace(/^[$¥]/, "").replace(/,/g, "");
  if (!s) {
    toast("金额不能为空:填一个数字,例如 1200 或 300.50。", true);
    return null;
  }
  if (!/^[+-]?\d+(\.\d{1,2})?$/.test(s)) {
    toast("金额格式不对:只允许数字和最多两位小数,例如 1200 或 300.50。", true);
    return null;
  }
  if (!signed && !/^\d+(\.\d{1,2})?$/.test(s)) {
    toast("这里填正数金额,入账还是罚款用按钮选。", true);
    return null;
  }
  const fen = Math.round(parseFloat(s) * 100);
  if (fen === 0) {
    toast("金额不能为 0。", true);
    return null;
  }
  return fen;
}

function setupEntryForm() {
  const save = async (sign) => {
    const amountField = $("#e-amount");
    const fen = parseAmountClient(amountField.value, false);
    if (fen === null) return;
    const btn = sign > 0 ? $("#btnCredit") : $("#btnFine");
    const label = btn.textContent;
    btn.setAttribute("aria-busy", "true");
    btn.textContent = "记账中…";
    const res = await postJSON("/api/settle", {
      task_id: Number($("#entryForm").dataset.taskId),
      amount_fen: sign * fen,
      note: $("#e-note").value,
    }, btn, label);
    if (res) {
      toast(`已记账(流水 #${res.ledger_id}):${signedMoney(res.amount)}`
        + ` · 项目净额 ${money(res.net)}`);
      $("#e-amount").value = "";
      $("#e-note").value = "";
      await Promise.all([loadDetail(res.task_id), loadState()]);
      render();
    }
  };
  $("#btnCredit").addEventListener("click", () => save(+1));
  $("#btnFine").addEventListener("click", () => save(-1));
}

/* ---------- Tab 切换 / 密钥 / 轮询 ---------- */

function setupTabs() {
  $("#tabBtnBoard").addEventListener("click", () => { tab = "board"; render(); });
  $("#tabBtnDesk").addEventListener("click", () => { tab = "desk"; render(); });
}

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
    toast("密钥已保存在本浏览器,只发往本机记账台。");
  });
}

let toastTimer = null;
function toast(msg, isErr) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("err", !!isErr);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 4000);
}

function setupPager() {
  $("#prevPage").addEventListener("click", () => { taskPage -= 1; renderDesk(); });
  $("#nextPage").addEventListener("click", () => { taskPage += 1; renderDesk(); });
  $("#backToList").addEventListener("click", backToList);
  $("#delProject").addEventListener("click", deleteProject);
}

function setupPolling() {
  timer = setInterval(() => { if (!document.hidden) loadState(); }, 8000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) loadState();
  });
}

setupTabs();
setupKey();
setupEntryForm();
setupPager();
setupPolling();
loadState();
