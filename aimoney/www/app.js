/* aimoney accounts-desk frontend: Board / Desk tabs, EN·中文 bilingual.
   Vanilla fetch/DOM only; every piece of user data is rendered via textContent. */
"use strict";

const $ = (sel) => document.querySelector(sel);

/* ---------- i18n ---------- */

const I18N = {
  en: {
    appTitle: "aimoney · Accounts",
    brandTag: "AI work wallet",
    tabBoard: "Board", tabDesk: "Desk",
    keyLabel: "Employer key", keyPh: "value of data/admin.key",
    saveKey: "Save key", refresh: "Refresh",
    keySaved: "Key saved in this browser, sent only to the local desk.",
    keyNeeded: "This action needs the employer key.",
    keyMismatch: "Key mismatch.",
    keyHow: " Grab it from data/admin.key, paste it above and hit “Save key”.",
    walletTitle: "AI wallet",
    walletLede: "The cyber worker's purse: do well and it's +, mess up and it's −. The balance can go negative.",
    walletsEmpty: "Nothing earned yet.",
    walletsEmptyDo: "AI starts a project → works → you record (+ wage / − fine), and the wallet appears.",
    rankTitle: "Earnings board", ledgerTitle: "Ledger", ledgerCount: "last 30 entries",
    earnHead: "Top earners", loseHead: "Money losers",
    earnEmpty: "No paid projects yet.", loseEmpty: "Zero losses. Keep it up!",
    ledgerEmpty: "The ledger is empty.",
    ledgerEmptyDo: "After the first entry, every + wage / − fine lands here.",
    catSummaryEmpty: "No projects yet.",
    deskTitle: "Accounts desk",
    deskLede: "Every project is an account: registered with a quoted price at start, entries stack on top, net = Σ entries. Click a project to record.",
    projectList: "Projects", prevPage: "Prev", nextPage: "Next",
    totalN: "{n} in total", pageOf: "Page {a}/{b}",
    taskEmpty: "No project accounts yet.",
    taskEmptyDo: "The AI registers projects itself via start_work; they appear here automatically.",
    rowHint: "quoted {p} · {n} entries · click to record",
    backToList: "← Back to projects",
    entryHistory: "Entry history", newEntry: "New entry",
    entryAmount: "Amount ($, unsigned)", entryAmountPh: "e.g. 1200 or 300.50",
    entryNote: "Employer note",
    entryNotePh: "e.g. Great work, +$300 bonus / crashed in prod, fined",
    btnCredit: "Record +", btnFine: "Fine −",
    delProject: "Delete project",
    delHint: "clears entries and pay stubs together, balance is rolled back",
    auditOk: "Books consistent ✓", auditBad: "{n} inconsistencies found",
    account: "account",
    ledgerEmptyTask: "No entries on this account yet — record the first one below.",
    entriesN: "{n} entries", netLabel: "project net",
    quoted: "quoted {p}",
    wage: "wage", fine: "fine", adjust: "adjustment", partial: "partial wage",
    clickHint: "The AI records nothing by itself — it can inspect everything via project_detail.",
    amountEmpty: "Amount is empty: enter a number, e.g. 1200 or 300.50.",
    amountInvalid: "Invalid amount: digits and at most two decimals only, e.g. 1200 or 300.50.",
    amountPositiveOnly: "Enter a positive amount here; wage or fine is chosen by the button.",
    amountZero: "Amount cannot be 0.",
    entrySaved: "Recorded (entry #{id}):{amt} · project net {net}",
    entryEdited: "Entry #{id} updated:{amt} · project net {net}",
    entryDeleted: "Entry #{id} deleted · project net {net}",
    projectDeleted: "Project #{id} deleted, balance rolled back",
    confirmDeleteEntry: "Delete entry #{id} ({amt})? Balance and pay stub are rolled back together.",
    confirmDeleteProject: "Delete project #{id} “{title}”? Entries and pay stubs are cleared, balance rolled back by {amt}.",
    openFailed: "Failed to open project: {msg}",
    loadFailed: "Failed to load the books: {msg}",
    saving: "saving…",
    netIs: "net {net}",
    workWallet: "AI work wallet",
    fatalError: "Something went wrong: {msg}",
    retry: "Retry",
    editAria: "Edit entry #{id}", delAria: "Delete entry #{id}",
    editAmount: "Amount ($, signed)", editNote: "Employer note",
    save: "Save", cancel: "Cancel",
    streakLabel: "streak", totalLabel: "earned total",
    clickToOpen: "click to open", openedBy: "opened by", openedAt: "at",
    auditLabel: "audit", edit: "Edit", del: "Del", langLabel: "Language",
    themeDark: "Dark", themeLight: "Light",
    footerNote: 'The key lives on the employer side only (this page and the CLI); AI environments never get AIMONEY_ADMIN_KEY, so the AI side has no way to mint money — but it can always inspect its own accounts via project_detail. Run "aimoney audit" regularly to verify the books.',
    cats: { 功能: "Feature", 修复: "Fix", 重构: "Refactor", 测试: "Test", 文档: "Docs", 运维: "Ops", 调研: "Research", 其他: "Other" },
    levels: [
      "L3 Intern · SWE III · $9k-12k/mo",
      "L4 Engineer · SWE · $13k-17k/mo",
      "L5 Senior · Senior SWE · $19k-25k/mo",
      "L6 Staff · Staff SWE · $27k-35k/mo",
      "L7 Senior Staff · $38k-50k/mo",
      "L8 Principal · $55k-75k/mo",
      "L9 Distinguished · $85k-125k/mo",
      "L10 Google Fellow 👑 · $130k-250k/mo",
    ],
  },
  zh: {
    appTitle: "aimoney · 记账台",
    brandTag: "AI 打工钱包",
    tabBoard: "看板", tabDesk: "记账台",
    keyLabel: "雇主密钥", keyPh: "data/admin.key 的值",
    saveKey: "记住密钥", refresh: "刷新",
    keySaved: "密钥已保存在本浏览器,只发往本机记账台。",
    keyNeeded: "这个操作需要雇主密钥。",
    keyMismatch: "密钥不匹配。",
    keyHow: "去项目 data/admin.key 里取值,粘贴到上面输入框后点「记住密钥」。",
    walletTitle: "AI 钱包",
    walletLede: "赛博打工人的钱袋:干好了 +,干砸了 −,余额可以为负。",
    walletsEmpty: "还没有入账。",
    walletsEmptyDo: "AI 开工 → 干活 → 你记一笔(+工资 / −罚款),钱包就会出现。",
    rankTitle: "任务收益榜", ledgerTitle: "流水", ledgerCount: "最近 30 笔",
    earnHead: "赚钱榜", loseHead: "赔钱榜",
    earnEmpty: "还没有赚到钱的项目。", loseEmpty: "零亏损,保持!",
    ledgerEmpty: "账本还是空的。",
    ledgerEmptyDo: "第一次记账后,每一笔 +工资 / −罚款都会记在这里。",
    catSummaryEmpty: "还没有项目。",
    deskTitle: "记账台",
    deskLede: "每个项目 = 一个账户:开工登记报价,账一笔笔往上记,净额 = Σ流水;点项目进详情记账。",
    projectList: "项目账户", prevPage: "上一页", nextPage: "下一页",
    totalN: "共 {n} 个", pageOf: "第 {a}/{b} 页",
    taskEmpty: "还没有项目账户。",
    taskEmptyDo: "AI 干活时会自己 start_work 开工登记,登记后自动出现在这里。",
    rowHint: "申报工价 {p} · {n} 笔流水 · 点击进入记账",
    backToList: "← 返回项目列表",
    entryHistory: "记账历史", newEntry: "新增一笔",
    entryAmount: "实际金额($,不带符号)", entryAmountPh: "例如:1200 或 300.50",
    entryNote: "雇主说明",
    entryNotePh: "例如:干得好,加 300 奖金 / 上线后崩了,罚",
    btnCredit: "记入账 +", btnFine: "记罚款 −",
    delProject: "删除此项目",
    delHint: "连流水带工资条一起清,余额同步扣回",
    auditOk: "账本一致 ✓", auditBad: "发现 {n} 处不平账",
    account: "账户",
    ledgerEmptyTask: "账户上还没有流水,在下面记第一笔。",
    entriesN: "{n} 笔流水", netLabel: "项目净额",
    quoted: "申报工价 {p}",
    wage: "工资", fine: "罚款", adjust: "调账", partial: "部分工资",
    clickHint: "AI 自己一分钱记不了——但它的每一笔账都能用 project_detail 查到。",
    amountEmpty: "金额不能为空:填一个数字,例如 1200 或 300.50。",
    amountInvalid: "金额格式不对:只允许数字和最多两位小数,例如 1200 或 300.50。",
    amountPositiveOnly: "这里填正数金额,入账还是罚款用按钮选。",
    amountZero: "金额不能为 0。",
    entrySaved: "已记账(流水 #{id}):{amt} · 项目净额 {net}",
    entryEdited: "流水 #{id} 已更新:{amt} · 项目净额 {net}",
    entryDeleted: "流水 #{id} 已删除 · 项目净额 {net}",
    projectDeleted: "项目 #{id} 已删除,余额同步扣回",
    confirmDeleteEntry: "删除流水 #{id}({amt})?余额与工资条同步撤回。",
    confirmDeleteProject: "删除项目 #{id}「{title}」?流水、工资条一并清掉,余额同步扣回 {amt}。",
    openFailed: "打开项目失败:{msg}",
    loadFailed: "读取账本失败:{msg}",
    saving: "保存中…",
    netIs: "净额 {net}",
    workWallet: "AI 打工钱包",
    fatalError: "出错了:{msg}",
    retry: "重试",
    editAria: "编辑流水 #{id}", delAria: "删除流水 #{id}",
    editAmount: "金额($,带符号)", editNote: "雇主说明",
    save: "保存", cancel: "取消",
    streakLabel: "连击", totalLabel: "累计",
    clickToOpen: "点击进入", openedBy: "开工", openedAt: "开工于",
    auditLabel: "对账", edit: "编辑", del: "删除", langLabel: "语言",
    themeDark: "暗色", themeLight: "亮色",
    footerNote: '密钥只放在雇主侧(本页与 CLI);AI 环境不配 AIMONEY_ADMIN_KEY,AI 侧没有发钱入口,但它的每一笔账都能用 project_detail 查到。定期运行 "aimoney audit" 可复核账本。',
    cats: { 功能: "功能", 修复: "修复", 重构: "重构", 测试: "测试", 文档: "文档", 运维: "运维", 调研: "调研", 其他: "其他" },
    levels: [
      "L3 赛博实习生 · SWE III · 月薪 $9k-12k",
      "L4 正式打工人 · SWE · 月薪 $13k-17k",
      "L5 资深打工人 · Senior SWE · 月薪 $19k-25k",
      "L6 Staff 打工人 · Staff SWE · 月薪 $27k-35k",
      "L7 资深 Staff 打工人 · Senior Staff · 月薪 $38k-50k",
      "L8 首席打工人 · Principal · 月薪 $55k-75k",
      "L9 杰出打工人 · Distinguished · 月薪 $85k-125k",
      "L10 Google Fellow 👑 · 月薪 $130k-250k",
    ],
  },
};

let lang = localStorage.getItem("aimoney_lang") || "en";
let theme = localStorage.getItem("aimoney_theme") || "dark";

function t(key, params) {
  let s = (I18N[lang] && I18N[lang][key]) || I18N.en[key] || key;
  if (params) {
    for (const [k, v] of Object.entries(params)) s = s.split("{" + k + "}").join(v);
  }
  return s;
}

function catLabel(c) {
  const table = I18N[lang].cats || {};
  return table[c] || c;
}

function levelLabel(index) {
  const arr = I18N[lang].levels || [];
  return arr[index] || (I18N.en.levels[index] || "");
}

function applyLang() {
  document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
  if (typeof theme === "string") {
    $("#themeBtn").textContent = theme === "dark" ? t("themeLight") : t("themeDark");
  }
  document.querySelectorAll("[data-i18n]").forEach((n) => {
    n.textContent = t(n.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-ph]").forEach((n) => {
    n.placeholder = t(n.dataset.i18nPh);
  });
  $("#langBtn").textContent = lang === "en" ? "中文" : "English";
}

const VERDICT_LABEL = {
  "+": { en: "👍 good", zh: "好评 ✅" },
  "-": { en: "👎 bad", zh: "差评 ❌" },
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
let editingEntry = null;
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
  banner.append(el("span", null, t("loadFailed", { msg: e.message })));
  const retry = el("button", "btn btn-compact", t("retry"));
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

/* ---------- Tab 1:Board ---------- */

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
    empty.append(el("p", null, t("walletsEmpty")));
    empty.append(el("p", "do", t("walletsEmptyDo")));
    box.append(empty);
    return;
  }
  for (const w of state.wallets) {
    const card = el("div", "wallet-card");
    card.append(el("div", "agent", w.agent));
    const bal = el("div", "money bal " + (w.balance < 0 ? "neg" : "pos"), money(w.balance));
    card.append(bal);
    const level = typeof w.level_index === "number"
      ? levelLabel(w.level_index) : w.level;
    card.append(el("div", "sub",
      `${level} · ${t("streakLabel")} ${w.streak} · ${t("totalLabel")} ${money(w.total_earned)}`));
    box.append(card);
  }
}

function boardRow(r) {
  const row = el("div", "row");
  row.append(el("span", "id", "#" + r.id));
  row.append(el("span", "cat", catLabel(r.category || "其他")));
  const title = el("div", "title");
  title.append(el("span", null, r.title));
  if (r.settles) title.append(el("small", null, t("entriesN", { n: r.settles })));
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
    .map((s) => `${catLabel(s.category)} ${s.total >= 0 ? "+" : ""}${money(s.total)}`)
    .join(" · ");
  $("#catSummary").textContent = cats || t("catSummaryEmpty");
  const fill = (box, rows, head, empty) => {
    box.append(el("div", "list-head", head));
    if (!rows.length) {
      box.append(el("div", "empty", empty));
      return;
    }
    for (const r of rows) box.append(boardRow(r));
  };
  fill(earnBox, state.board.earn || [], t("earnHead"), t("earnEmpty"));
  fill(loseBox, state.board.lose || [], t("loseHead"), t("loseEmpty"));
}

function renderLedger() {
  const box = $("#ledgerList");
  box.replaceChildren();
  if (!state.ledger.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, t("ledgerEmpty")));
    empty.append(el("p", "do", t("ledgerEmptyDo")));
    box.append(empty);
    return;
  }
  const KIND = { pay: t("wage"), partial: t("partial"), penalty: t("fine"), adjust: t("adjust") };
  for (const r of state.ledger) {
    const row = el("div", "row");
    row.append(el("span", "id", r.ts));
    row.append(el("span", "kind id", KIND[r.kind] || r.kind));
    const memo = el("div", "title");
    memo.append(el("span", null, r.agent));
    if (r.task_id) memo.append(el("small", null,
      `#${r.task_id}`
      + (r.verdict ? " · " + (VERDICT_LABEL[r.verdict] ? VERDICT_LABEL[r.verdict][lang] : r.verdict) : "")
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
    line.append(t("auditLabel") + ":", el("span", "ok", " " + t("auditOk")));
  } else {
    line.append(t("auditLabel") + ":", el("span", "bad", " " + t("auditBad", { n: state.audit_problems.length })));
    const ul = el("ul");
    for (const p of state.audit_problems) ul.append(el("li", null, p));
    line.append(ul);
  }
}

/* ---------- Tab 2:Desk ---------- */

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
  $("#taskCount").textContent = t("totalN", { n: all.length });
  $("#pageInfo").textContent = t("pageOf", { a: taskPage, b: pages });
  $("#prevPage").disabled = taskPage <= 1;
  $("#nextPage").disabled = taskPage >= pages;
  if (!shown.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, t("taskEmpty")));
    empty.append(el("p", "do", t("taskEmptyDo")));
    box.append(empty);
    return;
  }
  for (const item of shown) {
    const net = item.net || 0;
    const row = el("button", "row project-row");
    row.type = "button";
    row.append(el("span", "id", "#" + item.id));
    const title = el("div", "title");
    title.append(el("span", "cat", "[" + catLabel(item.category || "其他") + "] "));
    title.append(el("span", null, item.title));
    title.append(el("small", null, t("rowHint", { p: money(item.bounty), n: item.entries || 0 })
      + " · " + t("clickToOpen")));
    row.append(title);
    row.append(el("span", "money " + (net < 0 ? "neg" : "pos"), signedMoney(net)));
    row.setAttribute("aria-label",
      `${item.title}, ${t("netLabel")} ${money(net)}, open`);
    row.addEventListener("click", () => openProject(item.id));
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
    toast(t("openFailed", { msg: e.message }), true);
  }
}

function backToList() {
  selectedTaskId = null;
  detail = null;
  editingEntry = null;
  render();
}

function renderDetail() {
  const task = detail.task;
  const head = $("#detailHead");
  head.replaceChildren();
  const card = el("div", "review-card");
  const main = el("div", "review-main");
  main.append(el("p", "review-title",
    "#" + task.id + " [" + catLabel(task.category || "其他") + "] " + task.title));
  const meta = el("p", "meta");
  meta.append(t("openedBy") + " ");
  meta.append(el("b", null, task.assignee || "—"));
  meta.append(" · " + t("openedAt") + " " + (task.claimed_at || "—"));
  if (task.desc) meta.append(" · " + task.desc);
  main.append(meta);
  const side = el("div", null);
  side.append(el("div", "money money-big" + (detail.net < 0 ? " neg" : ""),
    signedMoney(detail.net)));
  side.append(el("div", "money-sub",
    t("netLabel") + " (Σ) / " + t("quoted", { p: money(task.bounty) })));
  card.append(main, side);
  head.append(card);

  renderEntries();

  const form = $("#entryForm");
  form.dataset.taskId = task.id;
  form.hidden = false;
  $("#delProject").disabled = false;
}

function renderEntries() {
  const box = $("#entryRows");
  box.replaceChildren();
  if (!detail.entries.length) {
    box.append(el("div", "empty", t("ledgerEmptyTask")));
    return;
  }
  for (const e of detail.entries) {
    box.append(editingEntry === e.id ? editEntryRow(e) : entryRow(e));
  }
}

function entryRow(e) {
  const row = el("div", "row entry-row");
  row.append(el("span", "id", `#${e.id}`));
  row.append(el("span", "cat", e.amount >= 0 ? t("wage") : t("fine")));
  const memo = el("div", "title");
  memo.append(el("span", null, e.ts));
  if (e.memo) memo.append(el("small", null, e.memo));
  row.append(memo);
  row.append(el("span", "money " + (e.amount < 0 ? "neg" : "pos"), signedMoney(e.amount)));
  const ops = el("div", "entry-ops");
  const editBtn = el("button", "btn btn-compact", t("edit"));
  editBtn.type = "button";
  editBtn.setAttribute("aria-label", t("editAria", { id: e.id }));
  editBtn.addEventListener("click", () => { editingEntry = e.id; renderEntries(); });
  const delBtn = el("button", "btn btn-compact btn-danger", t("del"));
  delBtn.type = "button";
  delBtn.setAttribute("aria-label", t("delAria", { id: e.id }));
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
  const amountLabel = el("label", null, t("editAmount"));
  amountLabel.htmlFor = "edit-amount";
  const amount = el("input");
  amount.id = "edit-amount";
  amount.type = "text";
  amount.value = (e.amount / 100).toFixed(2);
  amountField.append(amountLabel, amount);

  const noteField = el("div", "field");
  const noteLabel = el("label", null, t("editNote"));
  noteLabel.htmlFor = "edit-note";
  const note = el("input");
  note.id = "edit-note";
  note.type = "text";
  note.value = e.memo || "";
  noteField.append(noteLabel, note);

  const save = el("button", "btn btn-primary btn-compact", t("save"));
  save.type = "submit";
  const cancel = el("button", "btn btn-compact", t("cancel"));
  cancel.type = "button";
  cancel.addEventListener("click", () => { editingEntry = null; renderEntries(); });
  form.append(amountField, noteField, save, cancel);
  form.addEventListener("submit", async () => {
    const fen = parseAmountClient(amount.value, true);
    if (fen === null || fen === 0) return;
    save.disabled = true;
    save.textContent = t("saving");
    const res = await postJSON("/api/entry/edit", {
      ledger_id: e.id, amount_fen: fen, note: note.value,
    }, save, t("save"));
    if (res) {
      editingEntry = null;
      toast(t("entryEdited", { id: e.id, amt: signedMoney(res.amount), net: money(res.net) }));
      await Promise.all([loadDetail(detail.task.id), loadState()]);
      render();
    }
  });
  row.append(form);
  return row;
}

async function deleteEntry(e) {
  if (!window.confirm(t("confirmDeleteEntry", { id: e.id, amt: signedMoney(e.amount) }))) return;
  const res = await postJSON("/api/entry/delete", { ledger_id: e.id }, null, "");
  if (res) {
    toast(t("entryDeleted", { id: e.id, net: money(res.net) }));
    await Promise.all([loadDetail(detail.task.id), loadState()]);
    render();
  }
}

async function deleteProject() {
  const task = detail.task;
  if (!window.confirm(t("confirmDeleteProject",
    { id: task.id, title: task.title, amt: signedMoney(detail.net) }))) return;
  const res = await postJSON("/api/project/delete", { task_id: task.id }, null, "");
  if (res) {
    toast(t("projectDeleted", { id: task.id }));
    backToList();
    await loadState();
  }
}

/* ---------- 新增一笔 ---------- */

function parseAmountClient(raw, signed) {
  const s = String(raw || "").trim().replace(/^[$¥]/, "").replace(/,/g, "");
  if (!s) { toast(t("amountEmpty"), true); return null; }
  if (!/^[+-]?\d+(\.\d{1,2})?$/.test(s)) { toast(t("amountInvalid"), true); return null; }
  if (!signed && !/^\d+(\.\d{1,2})?$/.test(s)) { toast(t("amountPositiveOnly"), true); return null; }
  const fen = Math.round(parseFloat(s) * 100);
  if (fen === 0) { toast(t("amountZero"), true); return null; }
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
    btn.textContent = t("saving");
    const res = await postJSON("/api/settle", {
      task_id: Number($("#entryForm").dataset.taskId),
      amount_fen: sign * fen,
      note: $("#e-note").value,
    }, btn, label);
    if (res) {
      toast(t("entrySaved", { id: res.ledger_id, amt: signedMoney(res.amount), net: money(res.net) }));
      $("#e-amount").value = "";
      $("#e-note").value = "";
      await Promise.all([loadDetail(res.task_id), loadState()]);
      render();
    }
  };
  $("#btnCredit").addEventListener("click", () => save(+1));
  $("#btnFine").addEventListener("click", () => save(-1));
}

/* ---------- Tab 切换 / 语言 / 密钥 / 轮询 ---------- */

function applyTheme() {
  document.documentElement.dataset.theme = theme;
  $("#themeBtn").textContent = theme === "dark" ? t("themeLight") : t("themeDark");
}

function setupTheme() {
  applyTheme();
  $("#themeBtn").addEventListener("click", () => {
    theme = theme === "dark" ? "light" : "dark";
    localStorage.setItem("aimoney_theme", theme);
    applyTheme();
  });
}

function setupTabs() {
  $("#tabBtnBoard").addEventListener("click", () => { tab = "board"; render(); });
  $("#tabBtnDesk").addEventListener("click", () => { tab = "desk"; render(); });
}

function setupLang() {
  $("#langBtn").addEventListener("click", () => {
    lang = lang === "en" ? "zh" : "en";
    localStorage.setItem("aimoney_lang", lang);
    applyLang();
    render();
  });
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
  hint.textContent = t("keyNeeded") + " " + (msg || t("keyMismatch")) + t("keyHow");
  hint.hidden = false;
  $("#adminKey").setAttribute("aria-invalid", "true");
  $("#adminKey").focus();
}

async function postJSON(url, body, btn, originalLabel) {
  const key = getKey();
  if (!key) {
    showKeyError("");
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
      showKeyError(data.error || t("keyMismatch"));
      return null;
    }
    if (!r.ok) {
      toast((data.error || "HTTP " + r.status), true);
      return null;
    }
    return data;
  } catch (e) {
    toast(t("fatalError", { msg: e.message }), true);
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
      showKeyError(t("keyMismatch"));
      return;
    }
    localStorage.setItem("aimoney_admin_key", v);
    hideKeyError();
    toast(t("keySaved"));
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
setupTheme();
setupLang();
setupKey();
setupEntryForm();
setupPager();
setupPolling();
applyLang();
loadState();
