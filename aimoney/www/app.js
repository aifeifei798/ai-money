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
    settingsTitle: "Settings", closeSettings: "Close settings",
    rememberKey: "Remember this key in this browser",
    rememberHint: "On: stored in this browser and reused on your next visit. Off: kept in memory only, gone when you close the page.",
    saveKey: "Save key", forgetKey: "Forget saved key",
    keySaved: "Key saved in this browser, sent only to the local desk.",
    keyCleared: "Key removed from this browser.",
    keyInMemory: "Key kept for this session only — tick “Remember” to reuse it.",
    keyStoredOn: "Key saved in this browser",
    keyMissing: "No key yet — open Settings",
    keyNeeded: "This action needs the employer key.",
    keyMismatch: "Key mismatch.",
    keyHow: " Grab it from data/admin.key, paste it in Settings, then hit “Save key”.",
    appearanceTitle: "Appearance", themeDarkBtn: "Dark", themeLightBtn: "Light",
    walletTitle: "AI wallet",
    walletLede: "The cyber worker's purse: do well and it's +, mess up and it's −. The balance can go negative. Click an account to filter the ledger and the projects.",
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
    filterLabel: "Account", filterAria: "Filter everything on this page by account",
    filterAll: "All accounts ({n})",
    accountsTitle: "Accounts", accountsCount: "{n} accounts",
    clickToFilter: "Filter by account {agent}",
    accountNone: "no account",
    acctStatsOne: "{p} project", acctStatsMany: "{p} projects",
    entryOne: "entry", entryMany: "entries", netShort: "net {net}",
    taskEmptyAgent: "No projects for account {agent}.",
    ledgerEmptyAgent: "No entries for account {agent} in the last 30.",
    clearFilter: "Show all accounts",
    ledgerFiltered: "{n} of last 30 · {agent}",
    totalNFiltered: "{n} projects · account {agent}",
    accountsEmpty: "No accounts yet.",
    accountsEmptyDo: "An account appears as soon as an agent starts work.",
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
    auditLabel: "audit", edit: "Edit", del: "Del",
    themeToDark: "Switch to dark theme", themeToLight: "Switch to light theme",
    langToZh: "Switch to Chinese", langToEn: "Switch to English",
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
    settingsTitle: "设置", closeSettings: "关闭设置",
    rememberKey: "在本浏览器记住这个密钥",
    rememberHint: "勾选:存在本浏览器里,下次打开自动填上。不勾选:只在本次会话内存里用,关闭页面就没了。",
    saveKey: "保存密钥", forgetKey: "清除本机密钥",
    keySaved: "密钥已保存在本浏览器,只发往本机记账台。",
    keyCleared: "已清除本浏览器里的密钥。",
    keyInMemory: "只在本次会话内存里用一下;想下次自动带上就勾上「记住」。",
    keyStoredOn: "密钥已存在本浏览器",
    keyMissing: "还没填密钥——打开设置",
    keyNeeded: "这个操作需要雇主密钥。",
    keyMismatch: "密钥不匹配。",
    keyHow: "去项目 data/admin.key 里取值,打开「设置」粘贴后点「保存密钥」。",
    appearanceTitle: "外观", themeDarkBtn: "暗色", themeLightBtn: "亮色",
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
    filterLabel: "账户", filterAria: "按账户过滤本页全部内容",
    filterAll: "全部账户（{n}）",
    accountsTitle: "账户", accountsCount: "{n} 个账户",
    clickToFilter: "按账户 {agent} 过滤",
    accountNone: "未指派",
    acctStatsOne: "{p} 个项目", acctStatsMany: "{p} 个项目",
    entryOne: "笔流水", entryMany: "笔流水", netShort: "净额 {net}",
    taskEmptyAgent: "账户 {agent} 还没有项目。",
    ledgerEmptyAgent: "账户 {agent} 在最近 30 笔里没有流水。",
    clearFilter: "显示全部账户",
    ledgerFiltered: "最近 30 笔中 {n} 笔 · {agent}",
    totalNFiltered: "{n} 个项目 · 账户 {agent}",
    accountsEmpty: "还没有账户。",
    accountsEmptyDo: "AI 一开工就会开出账户,这里自动列出来。",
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
    auditLabel: "对账", edit: "编辑", del: "删除",
    themeToDark: "切换到暗色", themeToLight: "切换到亮色",
    langToZh: "切换为中文", langToEn: "切换为 English",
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

/* 雇主密钥:liveKey 是真正发请求用的那把;remembered 决定它要不要进 localStorage */
const KEY_STORE = "aimoney_admin_key";
const KEY_REMEMBER = "aimoney_key_remember";
let liveKey = "";
let remembered = false;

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
  document.querySelectorAll("[data-i18n]").forEach((n) => {
    n.textContent = t(n.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-ph]").forEach((n) => {
    n.placeholder = t(n.dataset.i18nPh);
  });
  document.querySelectorAll("[data-i18n-aria]").forEach((n) => {
    n.setAttribute("aria-label", t(n.dataset.i18nAria));
  });
  /* 下拉里的 option 文本不在 data-i18n 覆盖范围内,换语言时强制重建一次 */
  filterSignature = "";
  syncAccountFilter();
  syncIconButtons();
}

/* 顶栏的两个图标按钮不带文字:说明全靠 aria + tooltip,换语言/换主题都要跟着刷新 */
function syncIconButtons() {
  const themeBtn = $("#themeBtn");
  const themeLabel = theme === "dark" ? t("themeToLight") : t("themeToDark");
  themeBtn.setAttribute("aria-label", themeLabel);
  themeBtn.title = themeLabel;
  const langBtn = $("#langBtn");
  const langLabel = lang === "en" ? t("langToZh") : t("langToEn");
  langBtn.setAttribute("aria-label", langLabel);
  langBtn.title = langLabel;
  syncSettingsBtn();
}

/* 设置按钮是图标,密钥状态全靠 aria 文字 + 小圆点(颜色不单独承载信息) */
function syncSettingsBtn() {
  const btn = $("#settingsBtn");
  if (!btn) return;
  const state = liveKey ? (remembered ? "ok" : "session") : "missing";
  btn.dataset.keyState = state;
  const hint = state === "ok" ? t("keyStoredOn") : state === "session" ? t("keyInMemory") : t("keyMissing");
  const label = t("settingsTitle") + " · " + hint;
  btn.setAttribute("aria-label", label);
  btn.title = label;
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
let accountFilter = localStorage.getItem("aimoney_account_filter") || "";

/* ---------- 账户过滤:顶栏一个 select,Board 流水与 Desk 项目共用同一状态 ---------- */

const FILTER_KEY = "aimoney_account_filter";

/* state 在第一次 loadState 之前是 null:这几个 helper 也会被 applyLang 用到,必须容错 */
function accountStats(agent) {
  const tasks = (state?.tasks || []).filter((x) => x.assignee === agent);
  return {
    projects: tasks.length,
    net: tasks.reduce((s, x) => s + (x.net || 0), 0),
    entries: tasks.reduce((s, x) => s + (x.entries || 0), 0),
  };
}

function accountList() {
  const seen = new Set();
  const list = [];
  for (const w of state?.wallets || []) {
    if (seen.has(w.agent)) continue;
    seen.add(w.agent);
    list.push({
      agent: w.agent, balance: w.balance, total_earned: w.total_earned,
      streak: w.streak, level_index: w.level_index, level: w.level,
    });
  }
  for (const x of state?.tasks || []) {
    if (x.assignee && !seen.has(x.assignee)) {
      seen.add(x.assignee);
      list.push({ agent: x.assignee, balance: 0, total_earned: 0, streak: 0, level: "" });
    }
  }
  for (const item of list) Object.assign(item, accountStats(item.agent));
  return list;
}

function matchesAccount(agent) {
  return !accountFilter || agent === accountFilter;
}

function visibleTasks() {
  return (state?.tasks || []).filter((x) => matchesAccount(x.assignee));
}

function visibleLedger() {
  return (state?.ledger || []).filter((r) => matchesAccount(r.agent));
}

function plural(n, oneKey, manyKey) {
  return n === 1 ? t(oneKey) : t(manyKey);
}

function accountStatsLine(item) {
  return [
    `${item.projects} ${plural(item.projects, "acctStatsOne", "acctStatsMany")}`,
    t("netShort", { net: signedMoney(item.net) }),
    `${item.entries} ${plural(item.entries, "entryOne", "entryMany")}`,
  ].join(" · ");
}

function setAccountFilter(agent) {
  accountFilter = agent || "";
  if (accountFilter) localStorage.setItem(FILTER_KEY, accountFilter);
  else localStorage.removeItem(FILTER_KEY);
  taskPage = 1;
  syncAccountFilter();
  render();
}

let filterSignature = "";
function syncAccountFilter() {
  const sel = $("#accountFilter");
  const list = accountList();
  const sig = list.map((a) => a.agent).join("|");
  if (sig !== filterSignature) {
    filterSignature = sig;
    sel.replaceChildren();
    const all = el("option", null, t("filterAll", { n: list.length }));
    all.value = "";
    sel.append(all);
    for (const a of list) {
      const opt = el("option", null, `${a.agent} · ${money(a.balance)}`);
      opt.value = a.agent;
      sel.append(opt);
    }
  }
  if (accountFilter && !list.some((a) => a.agent === accountFilter)) accountFilter = "";
  sel.value = accountFilter;
}

/* 账户卡即筛选器:点一下过滤全站,再点一下取消 */
function accountCard(item) {
  const card = el("button", "account-card");
  card.type = "button";
  card.setAttribute("aria-pressed", accountFilter === item.agent ? "true" : "false");
  card.setAttribute("aria-label", t("clickToFilter", { agent: item.agent }));
  card.append(el("div", "agent", item.agent));
  card.append(el("div", "money bal " + (item.balance < 0 ? "neg" : "pos"), money(item.balance)));
  const level = typeof item.level_index === "number"
    ? levelLabel(item.level_index) : item.level;
  card.append(el("div", "sub",
    `${level} · ${t("streakLabel")} ${item.streak} · ${t("totalLabel")} ${money(item.total_earned)}`));
  card.append(el("div", "acct-stats", accountStatsLine(item)));
  card.addEventListener("click", () =>
    setAccountFilter(accountFilter === item.agent ? "" : item.agent));
  return card;
}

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
    const card = accountCard({
      agent: w.agent, balance: w.balance, total_earned: w.total_earned,
      streak: w.streak, level_index: w.level_index, level: w.level,
      ...accountStats(w.agent),
    });
    card.classList.add("wallet-card");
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
  const rows = visibleLedger();
  $("#ledgerCount").textContent = accountFilter
    ? t("ledgerFiltered", { n: rows.length, agent: accountFilter })
    : t("ledgerCount");
  if (!rows.length) {
    const empty = el("div", "empty");
    if (accountFilter) {
      empty.append(el("p", null, t("ledgerEmptyAgent", { agent: accountFilter })));
      const all = el("button", "btn btn-compact", t("clearFilter"));
      all.type = "button";
      all.addEventListener("click", () => setAccountFilter(""));
      empty.append(all);
    } else {
      empty.append(el("p", null, t("ledgerEmpty")));
      empty.append(el("p", "do", t("ledgerEmptyDo")));
    }
    box.append(empty);
    return;
  }
  const KIND = { pay: t("wage"), partial: t("partial"), penalty: t("fine"), adjust: t("adjust") };
  for (const r of rows) {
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
  syncAccountFilter();
  $("#accountsSection").hidden = selectedTaskId !== null;
  if (selectedTaskId !== null) {
    $("#deskList").hidden = true;
    $("#projectDetail").hidden = false;
    renderDetail();
  } else {
    $("#deskList").hidden = false;
    $("#projectDetail").hidden = true;
    renderAccounts();
    renderTaskList();
  }
}

function renderAccounts() {
  const box = $("#accountGrid");
  box.replaceChildren();
  const list = accountList();
  $("#accountsCount").textContent = t("accountsCount", { n: list.length });
  if (!list.length) {
    const empty = el("div", "empty");
    empty.append(el("p", null, t("accountsEmpty")));
    empty.append(el("p", "do", t("accountsEmptyDo")));
    box.append(empty);
    return;
  }
  for (const item of list) box.append(accountCard(item));
}

function renderTaskList() {
  const box = $("#taskList");
  box.replaceChildren();
  const all = visibleTasks();
  const pages = Math.max(1, Math.ceil(all.length / TASK_PAGE_SIZE));
  if (taskPage > pages) taskPage = pages;
  const shown = all.slice((taskPage - 1) * TASK_PAGE_SIZE, taskPage * TASK_PAGE_SIZE);
  $("#taskCount").textContent = accountFilter
    ? t("totalNFiltered", { n: all.length, agent: accountFilter })
    : t("totalN", { n: all.length });
  $("#pageInfo").textContent = t("pageOf", { a: taskPage, b: pages });
  $("#prevPage").disabled = taskPage <= 1;
  $("#nextPage").disabled = taskPage >= pages;
  if (!shown.length) {
    const empty = el("div", "empty");
    if (accountFilter) {
      empty.append(el("p", null, t("taskEmptyAgent", { agent: accountFilter })));
      const allBtn = el("button", "btn btn-compact", t("clearFilter"));
      allBtn.type = "button";
      allBtn.addEventListener("click", () => setAccountFilter(""));
      empty.append(allBtn);
    } else {
      empty.append(el("p", null, t("taskEmpty")));
      empty.append(el("p", "do", t("taskEmptyDo")));
    }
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
    row.append(el("span", "acct", item.assignee || t("accountNone")));
    row.append(el("span", "money " + (net < 0 ? "neg" : "pos"), signedMoney(net)));
    row.setAttribute("aria-label",
      `${item.title}, ${t("account")} ${item.assignee || t("accountNone")}, ` +
      `${t("netLabel")} ${money(net)}, open`);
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
  syncThemeSeg();
  syncIconButtons();
}

function setTheme(next) {
  theme = next;
  localStorage.setItem("aimoney_theme", theme);
  applyTheme();
}

function setupTheme() {
  applyTheme();
  $("#themeBtn").addEventListener("click", () => setTheme(theme === "dark" ? "light" : "dark"));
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
  return $("#adminKey").value.trim() || liveKey;
}

/* ---------- 设置弹窗:密钥只留在本机 ---------- */

function openSettings() {
  const dlg = $("#settingsDialog");
  if (dlg && !dlg.open) dlg.showModal();
  $("#settingsBtn").setAttribute("aria-expanded", "true");
}

function closeSettings() {
  const dlg = $("#settingsDialog");
  if (dlg && dlg.open) dlg.close();
  $("#settingsBtn").setAttribute("aria-expanded", "false");
}

function syncThemeSeg() {
  $("#themeDark").setAttribute("aria-checked", theme === "dark" ? "true" : "false");
  $("#themeLight").setAttribute("aria-checked", theme === "light" ? "true" : "false");
}

function setupSettings() {
  const dlg = $("#settingsDialog");
  $("#settingsBtn").addEventListener("click", () => {
    if (dlg && dlg.open) closeSettings();
    else openSettings();
  });
  $("#settingsClose").addEventListener("click", closeSettings);
  /* Esc / 原生 close 事件也要把 aria-expanded 落回 false */
  if (dlg) dlg.addEventListener("close", () => $("#settingsBtn").setAttribute("aria-expanded", "false"));
  $("#themeDark").addEventListener("click", () => setTheme("dark"));
  $("#themeLight").addEventListener("click", () => setTheme("light"));
}

function hideKeyError() {
  $("#keyHint").hidden = true;
  $("#adminKey").setAttribute("aria-invalid", "false");
}

function showKeyError(msg) {
  /* 输入框在弹窗里:先打开弹窗再报错,否则焦点会落进看不见的地方 */
  openSettings();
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
  const input = $("#adminKey");
  remembered = localStorage.getItem(KEY_REMEMBER) === "1";
  const saved = localStorage.getItem(KEY_STORE);
  /* 没勾「记住」就什么都不读:上次勾过但这次想临时换 key 时,不该被旧值污染 */
  if (saved && remembered) {
    liveKey = saved;
    input.value = saved;
  } else {
    liveKey = "";
    remembered = false;
  }
  $("#rememberKey").checked = remembered;

  $("#rememberKey").addEventListener("change", (ev) => {
    remembered = ev.target.checked;
    localStorage.setItem(KEY_REMEMBER, remembered ? "1" : "0");
    const v = input.value.trim();
    if (remembered && v) localStorage.setItem(KEY_STORE, v);
    else localStorage.removeItem(KEY_STORE);
    syncSettingsBtn();
  });

  $("#saveKey").addEventListener("click", () => {
    const v = input.value.trim();
    if (!v) { showKeyError(""); return; }
    liveKey = v;
    hideKeyError();
    if (remembered) {
      localStorage.setItem(KEY_STORE, v);
      toast(t("keySaved"));
    } else {
      localStorage.removeItem(KEY_STORE);
      toast(t("keyInMemory"));
    }
    syncSettingsBtn();
  });

  $("#forgetKey").addEventListener("click", () => {
    liveKey = "";
    localStorage.removeItem(KEY_STORE);
    input.value = "";
    hideKeyError();
    toast(t("keyCleared"));
    syncSettingsBtn();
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

function setupFilter() {
  $("#accountFilter").addEventListener("change", (ev) => setAccountFilter(ev.target.value));
}

setupTabs();
setupTheme();
setupSettings();
setupLang();
setupKey();
setupEntryForm();
setupPager();
setupFilter();
setupPolling();
applyLang();
loadState();
