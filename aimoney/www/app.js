/* aimoney accounts-desk frontend: left account rail + right scope panel, EN·中文 bilingual.
   Vanilla fetch/DOM only; every piece of user data is rendered via textContent. */
"use strict";

const $ = (sel) => document.querySelector(sel);

/* ---------- i18n ---------- */

const I18N = {
  en: {
    appTitle: "aimoney · Accounts",
    brandTag: "AI work wallet",
    keyLabel: "Employer key",
    keyPh: "value of data/admin.key",
    settingsTitle: "Settings",
    closeSettings: "Close settings",
    rememberKey: "Remember this key in this browser",
    rememberHint: "On: stored in this browser and reused on your next visit. Off: kept in memory only, gone when you close the page.",
    saveKey: "Save key",
    forgetKey: "Forget saved key",
    keySaved: "Key saved in this browser, sent only to the local desk.",
    keyCleared: "Key removed from this browser.",
    keyInMemory: "Key kept for this session only — tick “Remember” to reuse it.",
    keyStoredOn: "Key saved in this browser",
    keyMissing: "No key yet — open Settings",
    keyNeeded: "This action needs the employer key.",
    keyMismatch: "Key mismatch.",
    keyWarn: "Heads up: the key is stored in plain text in this browser's local storage — anyone with access to this browser can read it. Don't do this on a shared machine.",
    keyHow: " Grab it from data/admin.key, paste it in Settings, then hit “Save key”.",
    keyLocked: "The ledger is locked with the employer key — paste it below and hit “Save key” to open the books.",
    appearanceTitle: "Appearance",
    themeDarkBtn: "Dark",
    themeLightBtn: "Light",
    rankTitle: "Earnings board",
    ledgerTitle: "Ledger",
    ledgerCount: "{n} entries",
    earnHead: "Top earners",
    loseHead: "Money losers",
    earnEmpty: "No paid tasks yet.",
    loseEmpty: "Zero losses. Keep it up!",
    ledgerEmpty: "The ledger is empty.",
    ledgerEmptyDo: "After the first entry, every + wage / − fine lands here.",
    catSummaryEmpty: "No tasks yet.",
    entryHistory: "Entry history",
    newEntry: "New entry",
    entryAmount: "Amount ($, unsigned)",
    entryAmountPh: "e.g. 1200 or 300.50",
    entryNote: "Employer note",
    entryNotePh: "e.g. Great work, +$300 bonus / crashed in prod, fined",
    btnCredit: "Record +",
    btnFine: "Fine −",
    delTask: "Delete this task",
    delTaskHint: "clears this task's entries and pay stubs together, balance is rolled back",
    delProjectGroup: "Delete whole project",
    delProjectGroupHint: "deletes every task inside it; entries, pay stubs and balance roll back",
    auditOk: "Books consistent ✓",
    auditBad: "{n} inconsistencies found",
    accountNone: "no account",
    ledgerEmptyTask: "No entries on this account yet — record the first one below.",
    entriesN: "{n} entries",
    netLabel: "task net",
    quoted: "quoted {p}",
    wage: "wage",
    fine: "fine",
    adjust: "adjustment",
    partial: "partial wage",
    amountEmpty: "Amount is empty: enter a number, e.g. 1200 or 300.50.",
    amountInvalid: "Invalid amount: digits and at most two decimals only, e.g. 1200 or 300.50.",
    amountPositiveOnly: "Enter a positive amount here; wage or fine is chosen by the button.",
    amountZero: "Amount cannot be 0.",
    entrySaved: "Recorded (entry #{id}):{amt} · task net {net}",
    entryEdited: "Entry #{id} updated:{amt} · task net {net}",
    entryDeleted: "Entry #{id} deleted · task net {net}",
    taskDeleted: "Task #{id} deleted, balance rolled back",
    projectGroupDeleted: "Project deleted, {n} tasks cleared, balance rolled back",
    confirmDeleteEntry: "Delete entry #{id} ({amt})? Balance and pay stub are rolled back together.",
    confirmDeleteTask: "Delete task #{id} “{title}”? Entries and pay stubs are cleared, balance rolled back by {amt}.",
    confirmDeleteProject: "Delete this whole project? Its {n} tasks, their entries and pay stubs are all cleared, balance rolled back by {amt}. This cannot be undone.",
    loadFailed: "Failed to load the books: {msg}",
    saving: "saving…",
    fatalError: "Something went wrong: {msg}",
    retry: "Retry",
    editAria: "Edit entry #{id}",
    delAria: "Delete entry #{id}",
    editAmount: "Amount ($, signed)",
    editNote: "Employer note",
    save: "Save",
    cancel: "Cancel",
    openedBy: "opened by",
    openedAt: "at",
    auditLabel: "audit",
    edit: "Edit",
    del: "Del",
    themeToDark: "Switch to dark theme",
    themeToLight: "Switch to light theme",
    langToZh: "Switch to Chinese",
    langToEn: "Switch to English",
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

    // rail + scope panel
    railTitle: "AI teams",
    railCount: "{n} teams",
    railAll: "All teams",
    railAllSub: "{n} teams · {e} employee splits · {m} entries",
    railEmpty: "No AI teams yet.",
    railEmptyDo: "A team appears when an agent calls start_work.",
    openTeamAria: "Open team {agent} — {n} projects, {e} employees, net {net}",
    railTeamEmps: "{n} numbers",
    railTeamProjects: "{n} projects",
    railTeamDismissed: "{n} dismissed",
    openEmpAria: "Open employee {emp} under {agent} — {n} tasks, net {net}",
    employeeLabel: "employee",
    unnumbered: "unnumbered",
    goodRateLabel: "good rate",
    reputationLabel: "reputation",
    streakLabel: "streak",
    noVerdict: "no verdicts yet",
    teamFreshLabel: "fresh team",
    untitledProject: "Untitled project",
    unfiledProject: "Unfiled work",
    untitledTask: "Untitled task",
    statusLabel: "status",
    scopeAllKicker: "Whole wallet",
    scopeAllTitle: "All teams",
    scopeAllLede: "Everything across teams: income and fines from every team wallet, plus the newest ledger entries.",
    scopeAcctKicker: "Team wallet",
    scopeAcctLede: "One team's wallet: income, fines and net come from the team account itself, since money only ever sits there. Its employee splits and projects are tabbed below and paginated — open a number for the split and the dismissal log, open a task to record against it.",
    scopeProjectKicker: "{agent} · project",
    scopeProjectLede: "One session's work: income, fines and net come from the tasks inside it. Open a task to record against it.",
    scopeTaskKicker: "{agent} · task",
    scopeTaskLede: "This task alone: income, fines and net come from its own entries, and bookkeeping here writes only to it.",
    incomeLabel: "Income",
    finesLabel: "Fines",
    splitNoteAll: "Income = Σ wallet earnings · Fines = earnings − balance (full history, not just the 30 shown)",
    splitNoteAcct: "Income = what this wallet has earned · Fines = earnings − current balance · Net = balance",
    splitNoteProject: "Split across {n} entries in this project · income = positive, fines = negative · net = income − fines",
    splitNoteOne: "Split across {n} entries · income = positive, fines = negative · net = income − fines",
    acctNoProjects: "No projects under this team yet.",
    acctNoEmps: "Nothing filed under an employee number yet.",
    empTasks: "Tasks for this employee",
    empTaskCount: "{n} tasks",
    empNoTasks: "No tasks for this employee number yet.",
    scopeEmpKicker: "{agent} · employee",
    scopeEmpLede: "One employee number's share of the team's books: income, fines and net are derived from the entries on its tasks. Money still lives in the team wallet.",
    splitNoteEmp: "Split across {n} entries on this employee's tasks · income = positive, fines = negative · net = income − fines",
    projectTasks: "Tasks in this project",
    projectTaskCount: "{n} tasks",
    projectNoTasks: "No tasks in this project yet.",
    unfiledHead: "Tasks with no project ({n})",
    lastActivity: "last activity",
    accountMissing: "This account no longer exists.",
    openProjectAria: "Open project {name} — {n} tasks, net {net}",
    openTaskAria: "Open task #{id} — {title}, net {net}",
    backToAcct: "← {agent}'s projects",
    backToProject: "← {name}",
    backToAll: "← All accounts",
    projectMissing: "This project no longer exists.",
    taskMissing: "This task no longer exists.",
    sessionLabel: "session",
    tasksInLabel: "{n} tasks",
    entriesInLabel: "{n} entries",

    // 账户页的两个标签页 + 分页 + 解雇/复职
    tabListAria: "Employee splits and projects under this team",
    tabEmployees: "Employees",
    tabProjects: "Projects",
    tabEmpCount: "{n} numbers",
    tabProjCount: "{n} projects",
    pagerPrev: "Previous page",
    pagerNext: "Next page",
    pagerPage: "page {p}/{n}",
    pagerTotal: "{n} total",
    pagerTotalFired: "{n} total, {f} dismissed",
    empDismissedBadge: "dismissed",
    /* 解雇是内部标记,不是拉黑:雇主照样能派活,赚够复职线自动回组 —— 徽标悬停要说清这点
       (悬停文案 = 这句 + rehireText(e),复职线关掉时后半句自带说明) */
    empDismissedHint: "aimoney's own flag, not a ban: the boss can keep assigning this number work.",
    rehireProgress: "net +{earned} since dismissal · +{gap} to come back",
    rehireReady: "already netted +{earned}, past the rehire line — comes back on the next settlement",
    rehireOff: "rehire line is off, so only a manual reinstatement brings it back",
    rehiredMeta: "back since {when} · dismissed {n}× before",
    fireBtn: "Dismiss this employee",
    reinstateBtn: "Reinstate this employee",
    /* 「未编号」不是一个真工号,它是没声明工号的散活集合 —— 服务端拒绝解雇它 */
    fireNeedsNumber: "The unnumbered bucket can't be dismissed: it holds everyone who didn't declare a number.",
    confirmFire: "Dismiss {emp}? Entries, pay stubs and balance stay intact, and the boss can keep giving it work — this is a flag on the roster, not a ban. Reversible.",
    confirmReinstate: "Reinstate {emp}? It rejoins the team and the fine window resets. No money changes.",
    firedToast: "{emp} marked dismissed — still assignable; net +{amt} brings it back.",
    firedToastOff: "{emp} marked dismissed — still assignable, but auto-rehire is off: it needs a manual reinstatement.",
    reinstatedToast: "{emp} reinstated — the fine window resets from now.",
    firedMeta: "dismissed {when}",
    firedReason: "reason: {why}",
    dismissalTitle: "Dismissal log",
    dismissalCount: "{n} events",
    dismissalEmpty: "No dismissals on record for this employee.",
    dismissalLine: "{mode} · {actor} · {when}",
    dismissalModeAuto: "auto",
    dismissalModeManual: "manual",
    dismissalModeReinstate: "reinstate",
    dismissalModeRehired: "auto rehire",
    dismissalUndone: "revoked",
    dismissalLoss: "loss {amt}",
    fireTitle: "Auto-dismiss policy",
    firePolicyPending: "Server thresholds not loaded yet.",
    fireRuleTotal: "cumulative fines reach {amt}",
    fireRuleSingle: "a single settlement nets {amt} or worse",
    firePolicyJoin: " · ",
    firePolicyOff: "Auto-dismiss is off: no settlement will flag a number on its own.",
    firePolicyPrefix: "A number is marked dismissed once ",
    firePolicySuffix: " (fines counted since its last reinstatement).",
    rehirePolicyPrefix: "It rejoins the team on its own once it nets ",
    rehirePolicySuffix: " after dismissal.",
    rehirePolicyOff: "The rehire line is off: only a manual reinstatement brings a number back.",
    fireHint: "Set on the server with AIMONEY_FIRE_TOTAL_FINES / AIMONEY_FIRE_SINGLE_LOSS / AIMONEY_REHIRE_NET (0 turns that rule off). Dismissing is aimoney's own flag, not a ban: the ledger, pay stubs and balance stay intact and the boss can keep assigning work to that number; it comes back automatically once it earns enough again.",
    askReason: "Optional: why? It goes in the dismissal log and in the pay stub.",
    missingNumber: "Can't dismiss the unnumbered bucket.",

    // AI self-report (finish_work) + structured reason tags + house rules
    reportTitle: "AI self-report",
    delivered: "delivered",
    reportNone: "No self-report yet — the agent hasn't called finish_work on this project.",
    submittedAt: "submitted",
    summaryLabel: "What the agent did",
    deliverableLabel: "Deliverable",
    selfGrade: "self-assessment",
    gradeGood: "good",
    gradeOk: "ok",
    gradeBad: "bad",
    tagsLabel: "Reason tags (optional)",
    tagsHint: "Why this is + or −, as chips. The agent reads them back in my_retro to stop repeating mistakes.",
    tagsMax: "At most {n} tags.",
    tagsClear: "Clear tags",
    rulesTitle: "House rules for AI",
    rulesHint: "What you expect from every agent: required checks, files not to touch, style rules. They read it before they start work (MCP house_rules).",
    rulesPh: "e.g. run the test suite before reporting; no hard-coded colors; keep diffs small",
    rulesSave: "Save rules",
    rulesClear: "Clear rules",
    confirmClearRules: "Clear all house rules? Every agent falls back to general engineering judgement.",
    rulesSaved: "House rules saved",
    rulesCleared: "House rules cleared",
    rulesChars: "{n} chars",
    rulesNoneCount: "Not set yet",
    rulesUnsaved: "unsaved",
  },
  zh: {
    appTitle: "aimoney · 记账台",
    brandTag: "AI 打工钱包",
    keyLabel: "雇主密钥",
    keyPh: "data/admin.key 的值",
    settingsTitle: "设置",
    closeSettings: "关闭设置",
    rememberKey: "在本浏览器记住这个密钥",
    rememberHint: "勾选:存在本浏览器里,下次打开自动填上。不勾选:只在本次会话内存里用,关闭页面就没了。",
    saveKey: "保存密钥",
    forgetKey: "清除本机密钥",
    keySaved: "密钥已保存在本浏览器,只发往本机记账台。",
    keyCleared: "已清除本浏览器里的密钥。",
    keyInMemory: "只在本次会话内存里用一下;想下次自动带上就勾上「记住」。",
    keyStoredOn: "密钥已存在本浏览器",
    keyMissing: "还没填密钥——打开设置",
    keyNeeded: "这个操作需要雇主密钥。",
    keyMismatch: "密钥不匹配。",
    keyWarn: "提醒:密钥将以明文存进本浏览器的本地存储,能访问这个浏览器的人都能读到它。别在共用机器上这么干。",
    keyHow: "去项目 data/admin.key 里取值,打开「设置」粘贴后点「保存密钥」。",
    keyLocked: "账本已用雇主密钥上锁 —— 粘贴密钥并按「保存密钥」即可打开账本。",
    appearanceTitle: "外观",
    themeDarkBtn: "暗色",
    themeLightBtn: "亮色",
    rankTitle: "任务收益榜",
    ledgerTitle: "流水",
    ledgerCount: "{n} 笔流水",
    earnHead: "赚钱榜",
    loseHead: "赔钱榜",
    earnEmpty: "还没有赚到钱的活。",
    loseEmpty: "零亏损,保持!",
    ledgerEmpty: "账本还是空的。",
    ledgerEmptyDo: "第一次记账后,每一笔 +工资 / −罚款都会记在这里。",
    catSummaryEmpty: "还没有任务。",
    entryHistory: "记账历史",
    newEntry: "新增一笔",
    entryAmount: "实际金额($,不带符号)",
    entryAmountPh: "例如:1200 或 300.50",
    entryNote: "雇主说明",
    entryNotePh: "例如:干得好,加 300 奖金 / 上线后崩了,罚",
    btnCredit: "记入账 +",
    btnFine: "记罚款 −",
    delTask: "删除此任务",
    delTaskHint: "连该任务的流水带工资条一起清,余额同步扣回",
    delProjectGroup: "删除整个项目",
    delProjectGroupHint: "把它名下所有任务一起删,流水、工资条、余额全部回滚",
    auditOk: "账本一致 ✓",
    auditBad: "发现 {n} 处不平账",
    accountNone: "未指派",
    ledgerEmptyTask: "任务上还没有流水,在下面记第一笔。",
    entriesN: "{n} 笔流水",
    netLabel: "任务净额",
    quoted: "申报工价 {p}",
    wage: "工资",
    fine: "罚款",
    adjust: "调账",
    partial: "部分工资",
    amountEmpty: "金额不能为空:填一个数字,例如 1200 或 300.50。",
    amountInvalid: "金额格式不对:只允许数字和最多两位小数,例如 1200 或 300.50。",
    amountPositiveOnly: "这里填正数金额,入账还是罚款用按钮选。",
    amountZero: "金额不能为 0。",
    entrySaved: "已记账(流水 #{id}):{amt} · 任务净额 {net}",
    entryEdited: "流水 #{id} 已更新:{amt} · 任务净额 {net}",
    entryDeleted: "流水 #{id} 已删除 · 任务净额 {net}",
    taskDeleted: "任务 #{id} 已删除,余额同步扣回",
    projectGroupDeleted: "项目已删除,{n} 个任务一并清掉,余额同步扣回",
    confirmDeleteEntry: "删除流水 #{id}({amt})?余额与工资条同步撤回。",
    confirmDeleteTask: "删除任务 #{id}「{title}」?流水、工资条一并清掉,余额同步扣回 {amt}。",
    confirmDeleteProject: "删除整个项目?它名下 {n} 个任务、所有流水和工资条都会一起清掉,余额同步扣回 {amt},不可撤销。",
    loadFailed: "读取账本失败:{msg}",
    saving: "保存中…",
    fatalError: "出错了:{msg}",
    retry: "重试",
    editAria: "编辑流水 #{id}",
    delAria: "删除流水 #{id}",
    editAmount: "金额($,带符号)",
    editNote: "雇主说明",
    save: "保存",
    cancel: "取消",
    openedBy: "开工",
    openedAt: "开工于",
    auditLabel: "对账",
    edit: "编辑",
    del: "删除",
    themeToDark: "切换到暗色",
    themeToLight: "切换到亮色",
    langToZh: "切换为中文",
    langToEn: "切换为 English",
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

    // rail + scope panel
    railTitle: "AI 项目组",
    railCount: "{n} 个项目组",
    railAll: "全部项目组",
    railAllSub: "{n} 个项目组 · {e} 条分账 · {m} 笔流水",
    railEmpty: "还没有 AI 项目组。",
    railEmptyDo: "AI 调 start_work 开工时就会创建项目组钱包。",
    openTeamAria: "打开项目组 {agent} 的账 — {n} 个项目,{e} 个工号,净额 {net}",
    railTeamEmps: "{n} 个工号",
    railTeamProjects: "{n} 个项目",
    railTeamDismissed: "{n} 个已解雇",
    openEmpAria: "打开 {agent} 的工号 {emp} — {n} 个任务,分账净额 {net}",
    employeeLabel: "工号",
    unnumbered: "未编号",
    goodRateLabel: "好评率",
    reputationLabel: "信誉",
    streakLabel: "连击",
    noVerdict: "还没有判定",
    teamFreshLabel: "项目组还没有账,新工号按满档起步",
    untitledProject: "未命名项目",
    unfiledProject: "未归组",
    untitledTask: "未命名任务",
    statusLabel: "状态",
    scopeAllKicker: "整体核算",
    scopeAllTitle: "全部项目组",
    scopeAllLede: "所有项目组的合计:入账与罚款按各项目组钱包汇总,下面列最近 30 笔流水。",
    scopeAcctKicker: "项目组钱包",
    scopeAcctLede: "单项目组核算:入账、罚款、净额都来自这个项目组自己的钱包 —— 钱只挂在这里,工号只是分账口径。下面先列它名下的工号分账,再列项目(一次会话的工作流),点进单个任务才能记账。",
    scopeProjectKicker: "{agent} · 项目",
    scopeProjectLede: "一次会话的活:入账、罚款、净额来自它名下所有任务;点进单个任务才能记账。",
    scopeTaskKicker: "{agent} · 任务",
    scopeTaskLede: "单任务核算:入账、罚款、净额都来自它自己的流水,记账也只写进这一个任务。",
    incomeLabel: "入账",
    finesLabel: "罚款",
    splitNoteAll: "入账 = 各钱包累计入账之和 · 罚款 = 累计入账 − 当前余额(全量历史,不受 30 笔限制)",
    splitNoteAcct: "入账 = 这个钱包累计赚到的钱 · 罚款 = 累计入账 − 当前余额 · 净额 = 钱包余额",
    splitNoteProject: "按该项目 {n} 笔流水拆分 · 入账为正、罚款为负 · 净额 = 入账 − 罚款",
    splitNoteOne: "按 {n} 笔流水拆分 · 入账为正、罚款为负 · 净额 = 入账 − 罚款",
    acctNoProjects: "这个项目组名下还没有项目。",
    acctNoEmps: "还没有按工号归类的活。",
    empTasks: "这个工号名下的活",
    empTaskCount: "{n} 个任务",
    empNoTasks: "这个工号还没有任务。",
    scopeEmpKicker: "{agent} · 工号",
    scopeEmpLede: "看一个工号在这套账里的分账:入账、罚款、净额由它名下任务的流水派生 —— 钱仍然挂在项目组钱包上。",
    splitNoteEmp: "按这个工号名下 {n} 笔流水拆分 · 入账为正、罚款为负 · 净额 = 入账 − 罚款",
    projectTasks: "该项目名下的任务",
    projectTaskCount: "{n} 个任务",
    projectNoTasks: "这个项目里还没有任务。",
    unfiledHead: "未归组任务({n})",
    lastActivity: "最近活动",
    accountMissing: "这个账户已不存在。",
    openProjectAria: "打开项目 {name} — {n} 个任务,净额 {net}",
    openTaskAria: "打开任务 #{id} — {title},净额 {net}",
    backToAcct: "← 返回 {agent} 的项目列表",
    backToProject: "← 返回「{name}」",
    backToAll: "← 返回全部账户",
    projectMissing: "这个项目已不存在。",
    taskMissing: "这个任务已不存在。",
    sessionLabel: "会话",
    tasksInLabel: "{n} 个任务",
    entriesInLabel: "{n} 笔流水",

    // 账户页的两个标签页 + 分页 + 解雇/复职
    tabListAria: "该项目组下的工号分账与项目",
    tabEmployees: "工号分账",
    tabProjects: "项目",
    tabEmpCount: "{n} 个工号",
    tabProjCount: "{n} 个项目",
    pagerPrev: "上一页",
    pagerNext: "下一页",
    pagerPage: "第 {p}/{n} 页",
    pagerTotal: "共 {n} 个",
    pagerTotalFired: "共 {n} 个,其中 {f} 个已解雇",
    empDismissedBadge: "已解雇",
    /* 解雇是内部标记,不是拉黑:雇主照样能派活,赚够复职线自动回组 —— 徽标悬停要说清这点
       (悬停文案 = 这句 + rehireText(e),复职线关掉时后半句自带说明) */
    empDismissedHint: "aimoney 自己的标记,不是拉黑:雇主照样能给这个工号派活。",
    rehireProgress: "解雇后已净赚 {earned} · 还差 {gap} 回组",
    rehireReady: "已净赚 {earned},越过复职线 —— 下一笔记账自动回组",
    rehireOff: "复职线已关掉,只有雇主手动放人才能回来",
    rehiredMeta: "{when} 起在岗 · 之前被解雇 {n} 次",
    fireBtn: "解雇这个工号",
    reinstateBtn: "给这个工号复职",
    /* 「未编号」不是一个真工号,它是没声明工号的散活集合 —— 服务端拒绝解雇它 */
    fireNeedsNumber: "「未编号」桶不能解雇:里面是没有声明工号的所有散活。",
    confirmFire: "解雇「{emp}」?流水、工资条、余额原样保留,雇主也照样能给它派活 —— 这是名单上的标记,不是拉黑。操作可撤销。",
    confirmReinstate: "给「{emp}」复职?它回到队伍,计罚起点重置。钱一分不动。",
    firedToast: "已把「{emp}」标成解雇 —— 它还能派活,净赚够 {amt} 就自动回组。",
    firedToastOff: "已把「{emp}」标成解雇 —— 它还能派活,但复职线已关掉,要放人得手动复职。",
    reinstatedToast: "已给「{emp}」复职 —— 计罚起点从此刻重新算。",
    firedMeta: "解雇于 {when}",
    firedReason: "原因:{why}",
    dismissalTitle: "解雇记录",
    dismissalCount: "{n} 条",
    dismissalEmpty: "这个工号没有解雇记录。",
    dismissalLine: "{mode} · {actor} · {when}",
    dismissalModeAuto: "自动",
    dismissalModeManual: "手动",
    dismissalModeReinstate: "复职",
    dismissalModeRehired: "自动复职",
    dismissalUndone: "已撤销",
    dismissalLoss: "亏损 {amt}",
    fireTitle: "自动解雇线",
    firePolicyPending: "还没取到服务端阈值。",
    fireRuleTotal: "累计罚款到 {amt}",
    fireRuleSingle: "单笔核算亏到 {amt} 及以下",
    firePolicyJoin: "、",
    firePolicyOff: "自动解雇已关闭:再大的亏损也不会自动打标记。",
    firePolicyPrefix: "某个工号一旦",
    firePolicySuffix: ",就会被标成解雇(罚款按上次复职之后重新累计)。",
    rehirePolicyPrefix: "解雇后净赚够 ",
    rehirePolicySuffix: " 就自动回组。",
    rehirePolicyOff: "复职线已关掉:只有雇主手动放人才能回来。",
    fireHint: "阈值在服务端用 AIMONEY_FIRE_TOTAL_FINES / AIMONEY_FIRE_SINGLE_LOSS / AIMONEY_REHIRE_NET 设(0 = 关掉这条)。解雇是 aimoney 的内部标记,不是拉黑:不动流水与工资条,雇主照常能给这个工号派活,赚够复职线自动回组。",
    askReason: "可选:为什么?会写进解雇记录和工资条。",
    missingNumber: "「未编号」桶不能解雇。",

    // AI 交活自述(finish_work) + 结构化扣分标签 + 验收标准
    reportTitle: "AI 交活自述",
    delivered: "已交活",
    reportNone: "还没有自述 —— 这个账户没调过 finish_work。",
    submittedAt: "交活于",
    summaryLabel: "AI 说它干了什么",
    deliverableLabel: "交付物",
    selfGrade: "自评",
    gradeGood: "干好了",
    gradeOk: "还行",
    gradeBad: "砸了",
    tagsLabel: "扣分/表扬原因(可选)",
    tagsHint: "用标签把「为什么加/扣」结构化下来,AI 在 my_retro 里能看到自己反复栽在哪。",
    tagsMax: "最多 {n} 个标签。",
    tagsClear: "清空标签",
    rulesTitle: "给 AI 的验收标准",
    rulesHint: "写给所有 AI 的干活规矩:必须过哪些检查、不许动哪些文件、风格要求。AI 开工前先读它(MCP house_rules)。",
    rulesPh: "例:报工前必须跑测试;不许写死颜色;改动保持小",
    rulesSave: "保存标准",
    rulesClear: "清空标准",
    confirmClearRules: "清空全部验收标准?之后所有 AI 都按常规工程常识干活。",
    rulesSaved: "验收标准已保存",
    rulesCleared: "验收标准已清空",
    rulesChars: "{n} 字",
    rulesNoneCount: "还没写",
    rulesUnsaved: "未保存",
  }
};


let lang = localStorage.getItem("aimoney_lang") || "en";
let theme = localStorage.getItem("aimoney_theme") || "dark";

/* 雇主密钥:liveKey 是真正发请求用的那把;remembered 决定它要不要进 localStorage */
const KEY_STORE = "aimoney_admin_key";
const KEY_REMEMBER = "aimoney_key_remember";
let liveKey = "";
let remembered = false;
let authLocked = false;   /* 账本接口 401:弹窗引导登录,期间不重复抢焦点 */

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
  syncIconButtons();
  syncRules();   /* 字数/未写提示也要跟着语言走 */
  syncFirePolicy();   /* 自动解雇线是服务端配置,换语言/换数据都要重取 */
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

/* ---------- 共享 helper ---------- */

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

/* 金额一律整数美分;展示走美元 */
function money(fen) {
  const s = (Math.abs(fen) / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return (fen < 0 ? "-" : "") + "$" + s;
}
function signedMoney(fen) {
  return (fen >= 0 ? "+" : "-") + money(Math.abs(fen));
}
function moneyClass(fen) {
  return fen > 0 ? "pos" : fen < 0 ? "neg" : "";
}

/* 本产品的 signature:数字变化时从边缘滑入并逐位定格。只在文本真的变过时播,
   且 prefers-reduced-motion 下直接跳过(动效只碰 transform/opacity,不碰布局属性)。 */
function rollMoney(node, text) {
  if (!node) return;
  if (node.textContent === text) return;
  node.textContent = text;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  node.classList.remove("roll");
  void node.offsetWidth;
  node.classList.add("roll");
}

const VERDICT_LABEL = {
  "+": { en: "good", zh: "好评" },
  "-": { en: "bad", zh: "差评" },
};

/* 扣分/表扬标签:ledger.tags 存逗号串(见 core.py 的 _norm_tags)。
   TAG_MAX 对齐 core.MAX_TAGS —— 前端只挡超限的点击,服务端才是权威。 */
const TAG_MAX = 6;
const splitTags = (raw) => String(raw || "").split(",").map((x) => x.trim()).filter(Boolean);
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/* 只读标签条:工资行的标签是表扬(走 pos),罚款行的标签是扣分原因(走 neg) */
function tagChips(tags, positive) {
  if (!tags || !tags.length) return null;
  const box = el("div", "tags");
  for (const tg of tags) box.appendChild(el("span", "tag-chip " + (positive ? "pos" : "neg"), tg));
  return box;
}

/* 记账表单里的标签 chip 按钮组:#e-tags 只建一次(词表不会变),
   之后只同步 aria-pressed —— 轮询每 8 秒重绘一次,别把焦点打掉。 */
let tagButtons = [];
let entryClearBtn = null;

function toggleEntryTag(tag) {
  if (entryTags.has(tag)) entryTags.delete(tag);
  else if (entryTags.size >= TAG_MAX) { toast(t("tagsMax", { n: TAG_MAX })); return; }
  else entryTags.add(tag);
  syncEntryTagChips();
}

function syncEntryTagChips() {
  for (const b of tagButtons) b.setAttribute("aria-pressed", entryTags.has(b.dataset.tag) ? "true" : "false");
  if (entryClearBtn) {
    /* 语言切换后文案要跟着走(标签词表本身中英混排,不用重建按钮) */
    entryClearBtn.textContent = t("tagsClear");
    entryClearBtn.hidden = entryTags.size === 0;
  }
}

function buildEntryTagPicker() {
  const box = $("#e-tags");
  const vocab = (state && state.settle_tags) || [];
  if (!box) return;
  if (box.dataset.vocab === vocab.join("\u0000")) { syncEntryTagChips(); return; }
  box.dataset.vocab = vocab.join("\u0000");
  box.innerHTML = "";
  tagButtons = [];
  for (const tag of vocab) {
    const b = el("button", "tag-toggle", tag);
    b.type = "button";
    b.dataset.tag = tag;
    b.setAttribute("aria-pressed", entryTags.has(tag) ? "true" : "false");
    b.addEventListener("click", () => toggleEntryTag(tag));
    box.appendChild(b);
    tagButtons.push(b);
  }
  /* 清空按钮:只在有选中时出现;点它把 entryTags 全清掉(保存时就是「无标签」) */
  entryClearBtn = el("button", "btn btn-compact btn-ghost tag-clear", t("tagsClear"));
  entryClearBtn.type = "button";
  entryClearBtn.addEventListener("click", () => { entryTags.clear(); syncEntryTagChips(); });
  box.appendChild(entryClearBtn);
  syncEntryTagChips();
}

/* ---------- 核算范围与派生数据 ---------- */

const SCOPE_KEY = "aimoney_scope";   /* 记住当前核算范围 */
let state = null;                 /* /api/state 的原始负载 */
let scope = localStorage.getItem(SCOPE_KEY) || "all";
let detail = null;                /* 选中任务账户的 /api/task/<id> 负载 */
let editingEntry = null;
let railSig = "";
let timer = null;
let entryTags = new Set();        /* 记账表单里选中的扣分/表扬标签 */
let editingTags = new Set();      /* 内联编辑那行选中的标签(不传则服务端保留原值) */

/* 账户页的两个标签页与分页。工号/项目都不再全量返回:左栏只有项目组行,
   这两个列表按 query 分页,页码存在内存里(轮询时带上,翻页才换)。 */
const TAB_KEY = "aimoney_acct_tab";
let acctTab = localStorage.getItem(TAB_KEY) === "projects" ? "projects" : "employees";
let empPage = 1;
let projPage = 1;
let empDetail = null;             /* 当前工号的 /api/employee 负载(可能不在当前页里) */
let projDetail = null;            /* 当前项目的 /api/project/<id> 负载(同上) */

/* 五档核算范围,scope 一律是字符串:all / acct:<agent> / emp:<agent>!<employee>
   / project:<id> / task:<id>。
   两级身份:agent(项目组)= 钱包 = 钱真正挂着的总账;employee(工号)= 分账,
   只是派生口径,没有第二份资金账。agent 与工号都可能带特殊字符,所以进 scope 前
   都先 encodeURIComponent —— 编码后不会出现裸 "!",拆第一个 "!" 就安全。
   旧版本存的是裸项目 id,认出来直接当 task 处理,老书签不用重开。 */
const ACCT_PREFIX = "acct:";
const EMP_PREFIX = "emp:";
const PROJECT_PREFIX = "project:";
const TASK_PREFIX = "task:";
const acctScope = (agent) => ACCT_PREFIX + encodeURIComponent(agent);
const empScope = (agent, employee) =>
  EMP_PREFIX + encodeURIComponent(agent) + "!" + encodeURIComponent(employee || "");
const projectScope = (id) => PROJECT_PREFIX + id;
const taskScope = (id) => TASK_PREFIX + id;
const scopeKind = (s) => {
  if (s === "all") return "all";
  if (s.startsWith(ACCT_PREFIX)) return "acct";
  if (s.startsWith(EMP_PREFIX)) return "emp";
  if (s.startsWith(PROJECT_PREFIX)) return "project";
  if (s.startsWith(TASK_PREFIX)) return "task";
  return /^\d+$/.test(s) ? "task" : "all";
};
const scopeAgent = (s) => {
  if (!s.startsWith(ACCT_PREFIX)) return "";
  try { return decodeURIComponent(s.slice(ACCT_PREFIX.length)); }
  catch { return s.slice(ACCT_PREFIX.length); }
};
/* 工号是自由文本,可能含 "!"(编码后不会),也可能为空串(未编号桶)。 */
const scopeEmp = (s) => {
  const rest = s.startsWith(EMP_PREFIX) ? s.slice(EMP_PREFIX.length) : "";
  const i = rest.indexOf("!");
  const raw = i < 0 ? [rest, ""] : [rest.slice(0, i), rest.slice(i + 1)];
  try {
    return { agent: decodeURIComponent(raw[0]), employee: decodeURIComponent(raw[1]) };
  } catch {
    return { agent: raw[0], employee: raw[1] };
  }
};
const scopeTaskId = (s) => Number(s.startsWith(TASK_PREFIX) ? s.slice(TASK_PREFIX.length) : s);
const scopeProjectId = (s) => s.startsWith(PROJECT_PREFIX) ? Number(s.slice(PROJECT_PREFIX.length)) : NaN;
const normalizeScope = (raw) => {
  const s = raw === undefined || raw === null || raw === "" ? "all" : String(raw);
  const kind = scopeKind(s);
  if (kind === "acct") return acctScope(scopeAgent(s));
  if (kind === "emp") {
    const e = scopeEmp(s);
    return empScope(e.agent, e.employee);
  }
  if (kind === "project") return projectScope(scopeProjectId(s));
  if (kind === "task") return taskScope(scopeTaskId(s));
  return "all";
};

function taskList() {
  return (state && state.tasks) || [];
}
function walletList() {
  return (state && state.wallets) || [];
}
/* 左栏的唯一单位 = 项目组行(core.team_summary 一次聚合出所有组,行数 = 项目组数)。
   服务端按「该组最后一次活动」降序排好,前端不再重排 —— 轮询时顺序稳定。 */
function teamList() {
  return (state && state.teams) || [];
}
/* 当前标签页的切片(按 query 分页)。总数与页数在 state.employee_total / pages 上。 */
function projectList() {
  return (state && state.projects) || [];
}
/* 工号分账行:{agent, employee, net, earned, fines, goods, bads, entries, tasks,
   good_rate(0..1 或 null), reputation(0.2..1), streak, team_fresh, status}。
   由 core.employee_accounts() 派生 —— 钱本身只在 wallets 上,这里只是口径。 */
function employeeList() {
  return (state && state.employees) || [];
}
/* 找某个工号的分账行:先查当前页,再退到 /api/employee 单独拉回来的那一份 ——
   分页之后工号大概率不在当前页上,而工号视图(与流水里的工号标注)都得能读到它。 */
function findEmployeeGroup(agent, employee) {
  const emp = employee || "";
  if (empDetail && empDetail.agent === agent && (empDetail.employee || "") === emp) return empDetail;
  return employeeList().find((x) => x.agent === agent && (x.employee || "") === emp) || null;
}
/* 工号还有没有东西可看:分账行在不在(当前页或单独拉过的),或者有没有任务挂着它。
   都没有就退回「全部」,别让右栏出现一片空白。 */
function employeeAlive(agent, employee) {
  if (findEmployeeGroup(agent, employee)) return true;
  const emp = employee || "";
  return taskList().some((x) => x.assignee === agent && (x.employee || "") === emp);
}
const empLabel = (employee) => employee || t("unnumbered");

/* 工号没显式声明时就是 session id(ses_ 开头 30+ 字符),原样贴进行里会把整行撑爆、
   还会逼出折行。展示时掐中间留前后各 4 位,完整值放 title 悬停可见;
   aria-label 一律给全值(读屏要的是完整标识)。 */
const LONG_ID = /^([A-Za-z]{3,6})_([0-9a-z]{16,})$/i;
function empShort(employee) {
  const s = empLabel(employee);
  const m = LONG_ID.exec(s);
  return m ? m[1] + "_" + m[2].slice(0, 4) + "…" + m[2].slice(-4) : s;
}
/* 带 tooltip 的工号片段:被掐过才挂 title,免得给短名字挂个一样的悬停。
   prefix 拼在短工号前面(如「工号 」),整段仍然只有一个节点。 */
function empSpan(tag, cls, employee, prefix) {
  const short = empShort(employee);
  const n = el(tag, cls, (prefix || "") + short);
  if (short !== empLabel(employee)) n.title = empLabel(employee);
  return n;
}
/* 好评率:null = 还没有 +/- 判定,别显示成 0%(会被读成「差评率 100%」) */
function goodRateText(r) {
  return r && r.good_rate != null ? Math.round(r.good_rate * 100) + "%" : t("noVerdict");
}
function findTask(id) {
  return taskList().find((x) => String(x.id) === String(id)) || null;
}
/* 项目行的来源有两处:/api/state 当前页的切片,以及进项目视图时单独拉回来的
   /api/project/<id>(分页后它多半不在当前页上 —— 书签与流水里的跳转都靠这条兜底)。 */
function findProject(id) {
  const hit = projectList().find((x) => String(x.id) === String(id));
  if (hit) return hit;
  if (projDetail && String(projDetail.project.id) === String(id)) return projDetail.project;
  return null;
}
/* 项目显示名:有名字用名字;没起名但归过组叫「未命名项目」;
   没 session 的桶叫「未归组」(它是该 agent 的散活集合,不是项目)。 */
function projectDisplayName(p) {
  if (p && p.name) return p.name;
  return p && p.session ? t("untitledProject") : t("unfiledProject");
}
function tasksOfProject(projectId) {
  const fromState = taskList().filter((x) => String(x.project_id) === String(projectId));
  if (fromState.length) return fromState;
  if (projDetail && String(projDetail.project.id) === String(projectId)) return projDetail.tasks || [];
  return [];
}

/* 项目组行 + 它当前页的工号/项目。工号与项目都是分页切片(stray 例外:
   未归组看的是 task.project_id 是否为空,跟分页无关)。 */
function accountList() {
  const accounts = new Map();
  const acct = (agent) => {
    let a = accounts.get(agent);
    if (!a) {
      a = { agent, net: 0, hasWallet: false, projects: [], employees: [], last: "",
            employeeTotal: 0, projectTotal: 0, dismissed: 0, stray: [] };
      accounts.set(agent, a);
    }
    return a;
  };
  for (const team of teamList()) {
    const a = acct(team.agent);
    a.net = team.balance || 0;
    a.hasWallet = !!team.has_wallet;
    a.employeeTotal = team.employees || 0;
    a.projectTotal = team.projects || 0;
    a.dismissed = team.dismissed || 0;
    a.last = team.last_activity || "";
  }
  /* 钱包行补职级/连击(左栏不显示,但工号视图与摘要要用) */
  for (const w of walletList()) {
    const a = acct(w.agent);
    a.net = w.balance || 0;
    a.hasWallet = true;
    a.level = w.level;
    a.levelIndex = w.level_index;
    a.streak = w.streak;
  }
  /* 当前页的项目挂进项目组行:账户视图只画这一页(服务端已按 updated_at 倒序) */
  for (const p of projectList()) {
    if (!p.agent) continue;
    const a = acct(p.agent);
    a.projects.push(p);
    const stamp = String(p.updated_at || p.created_at || "");
    if (stamp > a.last) a.last = stamp;
  }
  for (const e of employeeList()) {
    if (!e.agent) continue;
    acct(e.agent).employees.push(e);
  }
  /* 兜底段:没挂到任何项目(project_id 为空)的活 —— 老库没跑迁移或手工改过库时会出现。
     按「project_id 空」判定,不按「项目行在不在当前页」判定:分页后后者会把好数据误报成未归组。 */
  const stray = new Map();
  for (const task of taskList()) {
    const agent = task.assignee || "";
    if (!agent) continue;
    const a = acct(agent);
    if (!a.hasWallet) a.net += task.net || 0;
    if (String(task.created_at || "") > a.last) a.last = task.created_at || "";
    if (task.project_id) continue;
    const g = stray.get(agent);
    if (g) g.push(task); else stray.set(agent, [task]);
  }
  for (const a of accounts.values()) a.stray = stray.get(a.agent) || [];
  /* 排序控件已删:固定按「最近有活的在前」(同一时刻按账户名),选行稳定 */
  return Array.from(accounts.values()).sort(
    (a, b) => String(b.last).localeCompare(String(a.last)) || a.agent.localeCompare(b.agent));
}
function findAccount(agent) {
  return accountList().find((x) => x.agent === agent) || null;
}
function projectsOf(account) {
  return account ? account.projects : [];
}
function strayTasksOf(account) {
  return account ? account.stray : [];
}

/* ---------- 账户页的两个标签页与分页 ---------- */

/* 标签页只在项目组视图里出现,所以翻页请求永远带着当前组:跨组的第一页没有意义。
   页码只在内存里(标签选择进 localStorage):轮询带同样的参数,翻页才换 ——
   不带的话每 8 秒就被拽回第一页,雇主正在看的行会凭空跳走。 */
function tabAgent() {
  const kind = scopeKind(scope);
  if (kind === "acct") return scopeAgent(scope);
  if (kind === "emp") return scopeEmp(scope).agent;
  return null;
}
function stateQuery() {
  const q = new URLSearchParams();
  const agent = tabAgent();
  if (agent) q.set("agent", agent);
  q.set("emp_page", String(empPage));
  q.set("proj_page", String(projPage));
  return q.toString();
}

/* 翻页只取自己那一块(/api/employees 或 /api/projects),不重拉整份 state:
   左栏和流水不该因为翻一页工号就重建,焦点也不该被抢走。 */
async function goTab(kind, page) {
  const pages = (state && state[kind === "employees" ? "employee_pages" : "project_pages"]) || 1;
  const p = Math.min(Math.max(1, page), pages);
  if (kind === "employees") empPage = p; else projPage = p;
  const q = new URLSearchParams({ page: String(p) });
  const agent = tabAgent();
  if (agent) q.set("agent", agent);
  try {
    const r = await fetch("/api/" + kind + "?" + q.toString(), { headers: authHeaders() });
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) { showLocked(data.error); return; }
    if (!r.ok || data.error) throw new Error(data.error || "HTTP " + r.status);
    applySlice(kind, data);
    renderAccount();
  } catch (e) {
    toast(t("loadFailed", { msg: e.message || String(e) }), true);
  }
}

/* 把翻页回来的切片写回 state 的同名槽位 —— 下游(findEmployeeGroup、totalsForScope)
   都读 state,所以只有一个真相来源。 */
function applySlice(kind, data) {
  if (!state) return;
  if (kind === "employees") {
    state.employees = data.employees || [];
    state.employee_page = data.page;
    state.employee_pages = data.pages;
    state.employee_total = data.total;
    state.employee_dismissed = data.dismissed;
  } else {
    state.projects = data.projects || [];
    state.project_page = data.page;
    state.project_pages = data.pages;
    state.project_total = data.total;
  }
}

/* 标签切换 = 纯显隐:两块切片都在 /api/state 里带回来了,不用重新请求。 */
function setTab(kind) {
  acctTab = kind === "projects" ? "projects" : "employees";
  localStorage.setItem(TAB_KEY, acctTab);
  renderTabs();
}

/* aria-selected / hidden / roving tabindex 三处必须一起改,否则读屏和键盘都错位 */
function renderTabs() {
  const emp = $("#tabEmployees");
  const proj = $("#tabProjects");
  if (!emp || !proj) return;
  const on = acctTab === "employees";
  emp.setAttribute("aria-selected", on ? "true" : "false");
  proj.setAttribute("aria-selected", on ? "false" : "true");
  /* roving tabindex:整组只留一个停靠点 —— 选中那个 0,另一个 -1。
     原来两条都写 on ? 0 : -1,结果「选中态」两边一样:工号标签页时两个都可 Tab
     到(读屏会念到两个都 selected 之外的可聚焦项),项目标签页时两个都是 -1,
     整组键盘根本进不去。 */
  emp.tabIndex = on ? 0 : -1;
  proj.tabIndex = on ? -1 : 0;
  $("#acctEmpSec").hidden = !on;
  $("#acctProjectsSec").hidden = on;
  $("#tabEmpCount").textContent = t("tabEmpCount", { n: (state && state.employee_total) || 0 });
  $("#tabProjCount").textContent = t("tabProjCount", { n: (state && state.project_total) || 0 });
}

/* 翻页条:页码 + 上下页。总数只在总数那一行出现一次,标签上的计数是同一份数。 */
function renderPager(box, kind, page, pages, total, dismissed) {
  if (!box) return;
  box.innerHTML = "";
  box.hidden = true;
  if (!total) return;
  const totalLine = dismissed
    ? t("pagerTotalFired", { n: total, f: dismissed })
    : t("pagerTotal", { n: total });
  box.hidden = false;
  const label = pages > 1
    ? t("pagerPage", { p: page, n: pages }) + " · " + totalLine
    : totalLine;
  box.appendChild(el("span", "pager-label", label));
  if (pages <= 1) return;
  const nav = el("div", "pager-nav");
  const mk = (key, p, disabled) => {
    const b = el("button", "btn btn-compact btn-ghost", t(key));
    b.type = "button";
    b.disabled = disabled;
    b.addEventListener("click", () => goTab(kind, p));
    return b;
  };
  nav.appendChild(mk("pagerPrev", page - 1, page <= 1));
  nav.appendChild(mk("pagerNext", page + 1, page >= pages));
  box.appendChild(nav);
}
/* 左栏高亮:只认项目组行。工号/项目/任务视图都高亮它们所属的那一行 ——
   左栏里已经没有工号行了,跟着工号走只会选不中任何东西。 */
function currentRailScope() {
  const agent = railFocusAgent();
  return agent ? acctScope(agent) : "all";
}

/* 当前范围所属的项目组:项目组行在它名下任何视图里都该有一层浅底 */
function railFocusAgent() {
  const kind = scopeKind(scope);
  if (kind === "acct") return scopeAgent(scope);
  if (kind === "emp") return scopeEmp(scope).agent;
  if (kind === "project") {
    const p = findProject(scopeProjectId(scope));
    return p ? p.agent || "" : "";
  }
  const task = findTask(scopeTaskId(scope));
  return task ? task.assignee || "" : "";
}

/* 入账/罚款取的是钱包累计:total_earned 只加正流水(见 core.py 的 new_earned),
   所以 Σtotal_earned = 入账、Σ(total_earned − balance) = 罚款、Σbalance = 净额。
   全量精确,不受 /api/state 只给最近 30 笔流水的限制。 */
function totalsForScope(s) {
  const kind = scopeKind(s);
  if (kind === "all") {
    let income = 0, fines = 0, balance = 0;
    for (const w of walletList()) {
      income += w.total_earned || 0;
      balance += w.balance || 0;
      fines += (w.total_earned || 0) - (w.balance || 0);
    }
    return { income, fines: Math.max(0, fines), net: balance, exact: true };
  }
  if (kind === "acct") {
    const w = walletList().find((x) => x.agent === scopeAgent(s));
    if (w) {
      const income = w.total_earned || 0, balance = w.balance || 0;
      return { income, fines: Math.max(0, income - balance), net: balance, exact: true };
    }
    /* 没有钱包行时退回到任务净额:入账取正项、罚款取负项(净额仍自洽) */
    let income = 0, fines = 0;
    for (const t of taskList()) {
      if (t.assignee !== scopeAgent(s)) continue;
      const v = t.net || 0;
      if (v > 0) income += v; else fines -= v;
    }
    return { income, fines, net: income - fines, exact: false };
  }
  if (kind === "emp") {
    /* 工号分账走 employee_groups(全量流水聚合,不受 /api/state 只给最近 30 笔的限制)。
       找不到这一组就退回任务净额,别退成 0 —— 0 会被读成「这个工号没赚到钱」。 */
    const { agent, employee } = scopeEmp(s);
    const g = findEmployeeGroup(agent, employee);
    if (g) return { income: g.earned || 0, fines: g.fines || 0, net: g.net || 0, exact: true };
    let income = 0, fines = 0;
    for (const t of taskList()) {
      if (t.assignee !== agent || (t.employee || "") !== employee) continue;
      const v = t.net || 0;
      if (v > 0) income += v; else fines -= v;
    }
    return { income, fines, net: income - fines, exact: false };
  }
  if (kind === "project") {
    const pid = scopeProjectId(s);
    let income = 0, fines = 0;
    for (const t of taskList()) {
      if (String(t.project_id) !== String(pid)) continue;
      const v = t.net || 0;
      if (v > 0) income += v; else fines -= v;
    }
    return { income, fines, net: income - fines, exact: true };
  }
  /* 单个任务:用该任务自己的流水正负分拆 */
  const entries = (detail && detail.entries) || [];
  let income = 0, fines = 0, net = 0;
  for (const e of entries) {
    const a = e.amount || 0;
    if (a >= 0) income += a; else fines -= a;
    net += a;
  }
  return { income, fines, net, exact: !!detail };
}

/* ---------- 左栏:只有项目组行 ---------- */

/* 工号不再铺在左栏:一个项目组几百上千个工号时,左栏会长到几千行,滚动条本身就是
   信息量为零的噪音。它们挪进账户页的「工号分账」标签页里分页。
   行内 = 组名 + 一行计数(工号数 / 项目数 / 已解雇数)+ 最近活动,右侧 = 钱包余额。 */
function railTeamRow(acct) {
  const row = el("button", "rail-row rail-team");
  row.type = "button";
  row.dataset.scope = acctScope(acct.agent);
  const on = currentRailScope() === row.dataset.scope;
  row.setAttribute("aria-current", on ? "true" : "false");
  row.tabIndex = on ? 0 : -1;

  const main = el("div", "rail-team-main");
  main.appendChild(el("span", "rail-agent", acct.agent));
  const bits = [t("railTeamEmps", { n: acct.employeeTotal }),
    t("railTeamProjects", { n: acct.projectTotal })];
  if (acct.dismissed) bits.push(t("railTeamDismissed", { n: acct.dismissed }));
  const when = String(acct.last || "").slice(0, 10);
  if (when) bits.push(t("lastActivity") + " " + when);
  main.appendChild(el("span", "rail-team-sub", bits.join(" · ")));
  row.appendChild(main);

  row.appendChild(el("span", "money rail-net " + moneyClass(acct.net), signedMoney(acct.net)));
  row.setAttribute("aria-label", t("openTeamAria", {
    agent: acct.agent,
    n: acct.projectTotal,
    e: acct.employeeTotal,
    net: money(acct.net),
  }));
  return row;
}

/* 一个项目组 = 一条 listitem:行本身是按钮,role 挂在包裹层上(button 语义不能覆盖掉)。 */
function railGroup(acct) {
  const group = el("div", "rail-group");
  group.setAttribute("role", "listitem");
  group.dataset.active = railFocusAgent() === acct.agent ? "true" : "false";
  group.appendChild(railTeamRow(acct));
  return group;
}

/* 整条 rail 只留一个 tab 停靠点:当前账户行;没选中(全部)就停在「全部」 */
function syncRailTab() {
  const rows = Array.from($("#rail").querySelectorAll(".rail-row"));
  rows.forEach((r) => { r.tabIndex = -1; });
  const cur = currentRailScope();
  const keep = cur === "all"
    ? $("#railAll")
    : ($("#railList .rail-row[data-scope=\"" + cur + "\"]") || $("#railList .rail-row") || $("#railAll"));
  if (keep) keep.tabIndex = 0;
}

function renderRail() {
  const all = $("#railAll");
  const list = $("#railList");
  if (!all || !list || !state) return;

  const accounts = accountList();
  const cur = currentRailScope();
  /* 轮询每 8s 跑一次:数据没变就整块不重建,免得打断键盘焦点。
     带上组名/余额/工号数/项目数/已解雇数/最后活动 —— 这几项变了才值得重建。 */
  const sig = cur + "|" + accounts.map((x) =>
    x.agent + ":" + x.net + ":" + x.employeeTotal + ":" + x.projectTotal +
    ":" + x.dismissed + ":" + x.last
  ).join("\x01");
  const active = document.activeElement;
  const hadFocus = active && active.closest && active.closest(".rail-row") ? active.dataset.scope : null;

  const totals = totalsForScope("all");
  rollMoney($("#railAllNet"), signedMoney(totals.net));
  /* 工号总数取各组的聚合值,不是当前页的行数(左栏已经不再分页列工号了) */
  $("#railAllSub").textContent = t("railAllSub", {
    n: accounts.length,
    e: employeeList().length,
    m: taskList().reduce((acc, x) => acc + (x.entries || 0), 0),
  });
  $("#railCount").textContent = t("railCount", { n: accounts.length });
  $("#railAll").setAttribute("aria-current", cur === "all" ? "true" : "false");

  if (sig === railSig) { syncRailTab(); return; }
  railSig = sig;

  list.innerHTML = "";
  if (!accounts.length) {
    const empty = el("div", "empty rail-empty");
    empty.appendChild(el("p", "", t("railEmpty")));
    empty.appendChild(el("p", "do", t("railEmptyDo")));
    list.appendChild(empty);
    syncRailTab();
    return;
  }

  for (const acct of accounts) list.appendChild(railGroup(acct));

  /* 重建后把焦点还给原来那一行;没有的话给当前选中行 */
  const back = hadFocus ? list.querySelector('.rail-row[data-scope="' + hadFocus + '"]')
    : list.querySelector('.rail-row[aria-current="true"]');
  if (back && hadFocus) back.focus();

  /* 当前账户行滚进可视区(只在 rail 自己的滚动容器里滚) */
  const curRow = cur !== "all" ? list.querySelector('.rail-row[data-scope="' + cur + '"]') : null;
  if (curRow && $("#railScroll")) $("#railScroll").scrollTop = Math.max(0, curRow.offsetTop - $("#railScroll").clientHeight + curRow.offsetHeight + 12);

  syncRailTab();
}

/* 键盘在 rail 里用方向键走位,避免 100 个账户要按 100 次 Tab */
function railKeyboard(ev) {
  const rows = Array.from($("#rail").querySelectorAll(".rail-row"));
  if (!rows.length) return;
  const idx = rows.findIndex((r) => r === document.activeElement);
  if (idx < 0) return;
  let next = null;
  if (ev.key === "ArrowDown") next = rows[idx + 1];
  else if (ev.key === "ArrowUp") next = rows[idx - 1];
  else if (ev.key === "Home") next = rows[0];
  else if (ev.key === "End") next = rows[rows.length - 1];
  if (!next) return;
  ev.preventDefault();
  rows.forEach((r) => { r.tabIndex = -1; });
  next.tabIndex = 0;
  next.focus();
  if (next.dataset.scope !== "all") $("#railScroll").scrollTop = Math.max(0, next.offsetTop - $("#railScroll").clientHeight + next.offsetHeight + 12);
}

/* 切核算范围。分页状态跟着一起清:进项目组/工号视图时两个页码归 1,
   带着旧页码进新组会停在一片空列表上。实体详情与存活判断都交给 loadState 统一做。 */
async function setScope(next) {
  scope = normalizeScope(next);
  detail = null;
  projDetail = null;
  empDetail = null;
  editingEntry = null;
  const kind = scopeKind(scope);
  if (kind === "acct" || kind === "emp") {
    empPage = 1;
    projPage = 1;
  }
  localStorage.setItem(SCOPE_KEY, scope);
  await loadState();
}

/* ---------- 右栏:核算范围头 + 入账/罚款/净额 ---------- */

function renderScopeHead() {
  const kind = scopeKind(scope);
  const isAll = kind === "all";
  const task = kind === "task" ? findTask(scopeTaskId(scope)) : null;
  const acct = kind === "acct" ? findAccount(scopeAgent(scope)) : null;
  const project = kind === "project" ? findProject(scopeProjectId(scope)) : null;
  const empRef = kind === "emp" ? scopeEmp(scope) : null;
  const emp = kind === "emp" ? findEmployeeGroup(empRef.agent, empRef.employee) : null;
  const totals = totalsForScope(scope);

  $("#scopeKicker").textContent = isAll
    ? t("scopeAllKicker")
    : kind === "acct" ? t("scopeAcctKicker")
    : kind === "emp" ? t("scopeEmpKicker", { agent: empRef.agent || t("accountNone") })
    : kind === "project"
      ? t("scopeProjectKicker", { agent: project ? project.agent || t("accountNone") : t("accountNone") })
      : t("scopeTaskKicker", { agent: task ? task.assignee || t("accountNone") : t("accountNone") });
  $("#scopeTitle").textContent = isAll
    ? t("scopeAllTitle")
    : kind === "acct" ? (acct ? acct.agent : t("accountMissing"))
    : kind === "emp" ? empShort(empRef.employee)
    : kind === "project"
      ? (project ? projectDisplayName(project) : t("projectMissing"))
      : (task ? task.title || t("untitledTask") : t("taskMissing"));
  /* 工号被掐过时把全值挂到 title,长标题折行/悬停都能看出来 */
  $("#scopeTitle").title = kind === "emp" ? empLabel(empRef.employee) : "";
  $("#scopeLede").textContent = isAll
    ? t("scopeAllLede")
    : kind === "acct" ? t("scopeAcctLede")
    : kind === "emp" ? t("scopeEmpLede")
    : kind === "project" ? t("scopeProjectLede") : t("scopeTaskLede");

  const bar = $("#splitBar");
  bar.innerHTML = "";
  const cells = [
    { label: t("incomeLabel"), text: signedMoney(totals.income), cls: "pos", key: "income" },
    { label: t("finesLabel"), text: totals.fines ? signedMoney(-totals.fines) : "$0.00", cls: "neg", key: "fines" },
    { label: t("netLabel"), text: signedMoney(totals.net), cls: moneyClass(totals.net), key: "net" },
  ];
  for (const c of cells) {
    const cell = el("div", "split-cell");
    cell.appendChild(el("span", "split-label", c.label));
    const num = el("span", "split-num money " + c.cls);
    num.dataset.splitKey = c.key;
    cell.appendChild(num);
    bar.appendChild(cell);
    /* 只在数字变化时播签名动效 */
    rollMoney(num, c.text);
  }
  $("#splitNote").textContent = isAll ? t("splitNoteAll")
    : kind === "acct" ? t("splitNoteAcct")
    : kind === "emp" ? t("splitNoteEmp", { n: emp ? emp.entries || 0 : 0 })
    : kind === "project" ? t("splitNoteProject", { n: project ? project.entries || 0 : 0 })
    : t("splitNoteOne", { n: (detail && detail.entries ? detail.entries.length : 0) });
}

/* ---------- 右栏:全部账户(收益榜 + 流水) ---------- */
/* AI 钱包按账户分卡片已删掉:左 rail 已经按账户列了,右栏只留收益榜与流水。 */

function boardRow(r) {
  const row = el("div", "row");
  row.appendChild(el("span", "id", "#" + r.id));
  row.appendChild(el("span", "cat", catLabel(r.category || "其他")));
  const title = el("div", "title");
  title.appendChild(el("span", "", r.title));
  if (r.settles) title.appendChild(el("small", "", t("entriesN", { n: r.settles || 0 })));
  row.appendChild(title);
  row.appendChild(el("span", "money " + moneyClass(r.earned), signedMoney(r.earned)));
  return row;
}

function renderRank() {
  const board = (state && state.board) || {};
  const catSummary = $("#catSummary");
  const earn = $("#earnList");
  const lose = $("#loseList");

  const summary = board.summary || [];
  catSummary.textContent = summary.length
    ? summary.map((s) => catLabel(s.category) + " " + (s.total >= 0 ? "+" : "-") + money(s.total)).join(" · ")
    : t("catSummaryEmpty");

  const fill = (box, rows, head, emptyText) => {
    box.innerHTML = "";
    box.appendChild(el("p", "list-head", head));
    if (!rows.length) {
      box.appendChild(el("p", "empty", emptyText));
      return;
    }
    for (const r of rows) box.appendChild(boardRow(r));
  };
  fill(earn, board.earn || [], t("earnHead"), t("earnEmpty"));
  fill(lose, board.lose || [], t("loseHead"), t("loseEmpty"));
}

const KIND = { pay: () => t("wage"), partial: () => t("partial"), penalty: () => t("fine"), adjust: () => t("adjust") };

/* 判定去掉 emoji（craft：不用 emoji 当图标）。好评/差评靠颜色区分，
   所以元信息行要能挂染色片段 —— metaBits 同时收字符串和节点。 */
function metaBits(bits) {
  const line = el("small", "", "");
  bits.forEach((b, i) => {
    if (i) line.appendChild(document.createTextNode(" · "));
    if (typeof b === "string") line.appendChild(document.createTextNode(b));
    else line.appendChild(b);
  });
  return line;
}

function renderLedger() {
  const box = $("#ledgerList");
  const rows = (state && state.ledger) || [];
  $("#ledgerCount").textContent = t("ledgerCount", { n: rows.length });
  box.innerHTML = "";
  if (!rows.length) {
    box.appendChild(el("div", "empty", t("ledgerEmpty")));
    box.appendChild(el("p", "empty do", t("ledgerEmptyDo")));
    return;
  }
  /* 流水行只有 agent,工号要从任务上取(state.tasks 是全量,查得到);
     手工调账没有 task_id,就不标工号 —— 它不算进任何人的分账。 */
  const empOf = new Map(taskList().map((x) => [String(x.id), x.employee || ""]));
  for (const r of rows) {
    const row = el("div", "row");
    row.appendChild(el("span", "id", r.ts));
    row.appendChild(el("span", "kind", KIND[r.kind] ? KIND[r.kind]() : r.kind));
    const title = el("div", "title");
    title.appendChild(el("span", "", r.agent));
    const bits = [];
    const emp = r.task_id ? empOf.get(String(r.task_id)) : "";
    if (emp) bits.push(empSpan("span", "emp-id", emp, t("employeeLabel") + " "));
    if (r.task_id) bits.push("#" + r.task_id);
    if (r.verdict) {
      const label = VERDICT_LABEL[r.verdict] ? VERDICT_LABEL[r.verdict][lang] : r.verdict;
      bits.push(el("span", r.verdict === "+" ? "v-good" : "v-bad", label));
    }
    if (r.memo) bits.push(r.memo);
    title.appendChild(metaBits(bits));
    const chips = tagChips(splitTags(r.tags), r.amount >= 0);
    if (chips) title.appendChild(chips);
    row.appendChild(title);
    row.appendChild(el("span", "money " + moneyClass(r.amount), signedMoney(r.amount)));
    box.appendChild(row);
  }
}

/* ---------- 右栏:单个 AI 账户下的项目 ---------- */

/* 可点行的通用外壳:账户视图的项目行与项目视图的任务行共用同一块面板语言。
   行内只放主体 + 净额,日期/笔数走 title 下面的小字。 */
function rowBtn(cls) {
  const row = el("button", "row-btn " + cls);
  row.type = "button";
  return row;
}

/* 项目行:显示名(未归组/未命名都有本地化文案)+ 会话 id + 任务数 + 最近活动 */
function projectRow(p) {
  const row = rowBtn("project-row");
  row.dataset.projectId = String(p.id);

  const name = projectDisplayName(p);
  const title = el("div", "title");
  title.appendChild(el("span", "", name));
  const bits = [];
  if (p.session) bits.push(t("sessionLabel") + " " + p.session);
  bits.push(t("tasksInLabel", { n: p.task_count || 0 }));
  bits.push((p.updated_at || p.created_at || "").slice(0, 10));
  title.appendChild(el("small", "", bits.join(" · ")));
  row.appendChild(title);

  row.appendChild(el("span", "money " + moneyClass(p.net || 0), signedMoney(p.net || 0)));
  row.setAttribute("aria-label", t("openProjectAria", {
    name,
    n: p.task_count || 0,
    net: money(p.net || 0),
  }));
  row.addEventListener("click", () => setScope(projectScope(p.id)));
  return row;
}

/* 任务行:活本身,点进去才切到 task 范围(记账只在 task 视图里做)。
   形参刻意叫 task —— 别叫 t,会盖掉全局的 i18n 取词函数。 */
function taskRow(task) {
  const row = rowBtn("task-row has-meta");
  row.dataset.taskId = String(task.id);

  row.appendChild(el("span", "id", "#" + task.id));
  row.appendChild(el("span", "cat", catLabel(task.category || "其他")));

  const title = el("div", "title");
  title.appendChild(el("span", "", task.title || t("untitledTask")));
  const bits = [];
  bits.push((task.created_at || "").slice(0, 10));
  bits.push(t("entriesN", { n: task.entries || 0 }));
  if (task.submitted_at) bits.push(t("delivered"));
  title.appendChild(el("small", "", bits.join(" · ")));
  row.appendChild(title);

  row.appendChild(el("span", "money " + moneyClass(task.net || 0), signedMoney(task.net || 0)));
  row.setAttribute("aria-label",
    t("openTaskAria", { id: task.id, title: task.title || t("untitledTask"), net: money(task.net || 0) }));
  row.addEventListener("click", () => setScope(taskScope(task.id)));
  return row;
}

/* ---------- 右栏:单个项目组(钱包)与它的工号分账 ---------- */

/* 复职进度:已解雇的工号离「自动回组」还差多少。复职线关掉就明说只能手动放人。
   `e.net_since_fire` 是解雇之后的净额(实收 − 罚款),负数也照实报 —— 越亏越远。 */
function rehireText(e) {
  const th = e.rehire_net_fen ?? 0;
  if (th <= 0) return t("rehireOff");
  const got = e.net_since_fire || 0;
  return got >= th
    ? t("rehireReady", { earned: money(got) })
    : t("rehireProgress", { earned: money(got), gap: money(th - got) });
}

/* 已解雇徽标:悬停说清「这不是拉黑」+「离自动回组还差多少」 */
function firedBadge(e) {
  const badge = el("span", "badge badge-fired", t("empDismissedBadge"));
  badge.title = t("empDismissedHint") + "; " + rehireText(e);
  return badge;
}

/* 工号行:一个分账口径。行内 = 工号(完整值悬停可见)+ 战绩 + 最后活动,右侧 = 分账净额。
   写的是「分账」不是「余额」:钱只挂在项目组钱包上。已解雇的挂徽标 + 复职进度 ——
   解雇只是内部标记,雇主照样能派活,所以它们留在名单里,但要看得出谁离回组还有多远。 */
function empRow(acct, e) {
  const row = rowBtn("emp-row");
  row.dataset.scope = empScope(acct.agent, e.employee);
  if (e.status === "dismissed") row.dataset.dismissed = "true";

  const title = el("div", "title");
  const line = el("div", "emp-line");
  line.appendChild(empSpan("span", "emp-id", e.employee));
  if (e.status === "dismissed") {
    const badge = el("span", "badge badge-fired", t("empDismissedBadge"));
    badge.title = t("empDismissedHint") + "; " + rehireText(e);
    line.appendChild(badge);
  }
  title.appendChild(line);
  const bits = [t("tasksInLabel", { n: e.tasks || 0 }),
    t("goodRateLabel") + " " + goodRateText(e),
    t("reputationLabel") + " " + (e.reputation ?? 1).toFixed(2)];
  if (e.streak) bits.push(t("streakLabel") + " " + e.streak);
  if (e.team_fresh) bits.push(t("teamFreshLabel"));
  if (e.last_activity) bits.push(t("lastActivity") + " " + String(e.last_activity).slice(0, 10));
  if (e.status === "dismissed") bits.push(rehireText(e));
  title.appendChild(el("small", "", bits.join(" · ")));
  row.appendChild(title);

  row.appendChild(el("span", "money " + moneyClass(e.net || 0), signedMoney(e.net || 0)));
  row.setAttribute("aria-label", t("openEmpAria", {
    agent: acct.agent, emp: empLabel(e.employee), n: e.tasks || 0, net: money(e.net || 0),
  }));
  row.addEventListener("click", () => setScope(row.dataset.scope));
  return row;
}

function renderAccount() {
  if (scopeKind(scope) === "emp") { renderEmployee(); return; }
  $("#empHead").innerHTML = "";
  $("#empTaskSec").hidden = true;
  $("#acctLists").hidden = false;

  const acct = findAccount(scopeAgent(scope));
  /* 切片可能来自上一次带别的 agent 的请求(切组与轮询之间有一拍):按当前组再过滤一遍,
     别让 A 组的工号出现在 B 组的账上。 */
  const emps = employeeList().filter((x) => x.agent === (acct && acct.agent));
  const ps = projectList().filter((x) => x.agent === (acct && acct.agent));

  renderTabs();

  /* 工号分账排在项目前面(标签顺序 = 阅读顺序):雇主先看「谁赚到钱」 */
  const empBox = $("#acctEmpRows");
  empBox.innerHTML = "";
  if (!acct) {
    empBox.appendChild(el("div", "empty", t("accountMissing")));
  } else if (!emps.length) {
    empBox.appendChild(el("div", "empty", t("acctNoEmps")));
  } else {
    for (const e of emps) empBox.appendChild(empRow(acct, e));
  }
  renderPager($("#empPager"), "employees",
    (state && state.employee_page) || 1, (state && state.employee_pages) || 1,
    (state && state.employee_total) || 0, (state && state.employee_dismissed) || 0);

  const box = $("#acctProjectRows");
  box.innerHTML = "";
  if (!ps.length) {
    box.appendChild(el("div", "empty", acct ? t("acctNoProjects") : t("accountMissing")));
  } else {
    for (const p of ps) box.appendChild(projectRow(p));
  }
  renderPager($("#projPager"), "projects",
    (state && state.project_page) || 1, (state && state.project_pages) || 1,
    (state && state.project_total) || 0, 0);

  /* 兜底段:没挂到任何项目的活列在这里,点它直接进任务视图。
     文案挂在小标题上 —— section 本身只负责显隐,别拿它的 textContent 覆写。 */
  const strays = strayTasksOf(acct);
  const strayBox = $("#acctStrayRows");
  const strayHead = $("#acctStrayHead");
  if (strays.length) {
    strayHead.hidden = false;
    $("#unfiledTitle").textContent = t("unfiledHead", { n: strays.length });
    for (const task of strays) strayBox.appendChild(taskRow(task));
  } else {
    strayHead.hidden = true;
  }
}

/* 工号视图:这个工号在这套账里的分账。钱不在这里 —— 它只是把项目组的流水
   按 employee 切开,所以摘要卡写「分账净额」,项目行也不出现(直接看任务)。 */
function renderEmployee() {
  const head = $("#empHead");
  head.innerHTML = "";
  const { agent, employee } = scopeEmp(scope);
  const acct = findAccount(agent);
  const g = findEmployeeGroup(agent, employee);

  $("#acctLists").hidden = true;
  $("#acctStrayHead").hidden = true;
  $("#empTaskSec").hidden = false;

  const box = $("#empTaskRows");
  box.innerHTML = "";
  $("#empTaskCount").textContent = "";

  if (!acct) {
    head.appendChild(el("div", "empty", t("accountMissing")));
    $("#empTaskTitle").textContent = t("empTasks");
    return;
  }

  const nav = el("div", "detail-nav");
  const back = el("button", "btn btn-compact btn-ghost", t("backToAcct", { agent }));
  back.type = "button";
  back.addEventListener("click", () => setScope(acctScope(agent)));
  nav.appendChild(back);
  const toAll = el("button", "btn btn-compact btn-ghost", t("backToAll"));
  toAll.type = "button";
  toAll.addEventListener("click", () => setScope("all"));
  nav.appendChild(toAll);
  head.appendChild(nav);

  const totals = totalsForScope(scope);
  const fired = g && g.status === "dismissed";
  const card = el("div", "review-card");
  const main = el("div", "review-main");
  const title = el("p", "review-title");
  title.appendChild(empSpan("span", "emp-id", employee));
  title.appendChild(el("span", "review-cat", t("employeeLabel")));
  if (fired) title.appendChild(firedBadge(g));
  main.appendChild(title);

  const meta = el("p", "meta");
  meta.appendChild(el("span", "", t("scopeEmpKicker", { agent }) + " · "));
  meta.appendChild(el("b", "", g ? t("tasksInLabel", { n: g.tasks || 0 }) : "—"));
  if (g) {
    meta.appendChild(el("span", "", " · " + t("goodRateLabel") + " "));
    meta.appendChild(el("b", "", goodRateText(g)));
    meta.appendChild(el("span", "", " · " + t("reputationLabel") + " "));
    meta.appendChild(el("b", "", (g.reputation ?? 1).toFixed(2)));
    meta.appendChild(el("span", "", " · " + t("streakLabel") + " "));
    meta.appendChild(el("b", "", String(g.streak || 0)));
    if (g.team_fresh) meta.appendChild(el("span", "", " · " + t("teamFreshLabel")));
  }
  if (g && g.last_ts) {
    meta.appendChild(el("span", "", " · " + t("lastActivity") + " "));
    meta.appendChild(el("b", "", g.last_ts));
  }
  main.appendChild(meta);
  card.appendChild(main);

  const right = el("div", "");
  const big = el("div", "money money-big " + moneyClass(totals.net));
  big.dataset.splitKey = "net";
  right.appendChild(big);
  right.appendChild(el("div", "money-sub",
    t("incomeLabel") + " " + money(totals.income) + " / "
    + t("finesLabel") + " " + money(totals.fines) + " / " + t("netLabel")));
  card.appendChild(right);
  rollMoney(big, signedMoney(totals.net));
  rollMoney($("#splitBar .split-num[data-split-key='net']"), signedMoney(totals.net));
  head.appendChild(card);

  /* 人事:解雇与复职都不碰钱,只改在职状态 —— 所以按钮放在摘要卡下面,
     而不是藏在设置弹窗里(雇主看到「已解雇」的同时就该能把它放回去)。
     已解雇的还要报「离复职线还差多少」:它不是死号,雇主照样能派活。 */
  if (g) {
    const firedMeta = el("p", "meta");
    if (fired) {
      if (g.fired_at) firedMeta.appendChild(el("span", "", t("firedMeta", { when: g.fired_at })));
      if (g.reason) firedMeta.appendChild(el("span", "", " · " + t("firedReason", { why: g.reason })));
      /* 徽标在标题上(带悬停说明),这里只报进度:解雇不是死号,差多少就能回来 */
      firedMeta.appendChild(el("span", "", " · " + rehireText(g)));
      head.appendChild(firedMeta);
    } else if (g.fire_count > 0) {
      /* 复职过的人留个痕:雇主的派活决定可以参考「它被开掉过几次」 */
      firedMeta.appendChild(el("span", "", t("rehiredMeta", {
        when: g.rehired_at || "?", n: g.fire_count,
      })));
      head.appendChild(firedMeta);
    }

    const ops = el("div", "emp-ops");
    if (fired) {
      const btn = el("button", "btn btn-compact btn-ghost", t("reinstateBtn"));
      btn.type = "button";
      btn.addEventListener("click", () => reinstateFromWeb(agent, employee));
      ops.appendChild(btn);
    } else {
      const btn = el("button", "btn btn-compact btn-danger", t("fireBtn"));
      btn.type = "button";
      /* 「未编号」桶是散活的集合,不是一个真工号:服务端拒绝解雇空工号 */
      btn.disabled = !employee;
      if (!employee) btn.title = t("fireNeedsNumber");
      btn.addEventListener("click", () => fireFromWeb(agent, employee));
      ops.appendChild(btn);
    }
    head.appendChild(ops);
  }

  renderDismissalLog(head, g ? g.dismissals : null);

  const tasks = taskList().filter(
    (x) => x.assignee === agent && (x.employee || "") === employee)
    .sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || ""))
      || String(b.id).localeCompare(String(a.id)));
  $("#empTaskCount").textContent = t("empTaskCount", { n: tasks.length });
  if (!tasks.length) {
    box.appendChild(el("div", "empty", t("empNoTasks")));
  } else {
    for (const task of tasks) box.appendChild(taskRow(task));
  }
}

/* ---------- 右栏:单个项目(一次会话的活) ---------- */

function renderProject() {
  const head = $("#projectHead");
  head.innerHTML = "";
  const p = findProject(scopeProjectId(scope));
  const del = $("#delProjectGroup");
  if (!p) {
    del.disabled = true;
    head.appendChild(el("div", "empty", t("projectMissing")));
    $("#projectTaskRows").innerHTML = "";
    $("#projectTaskCount").textContent = "";
    return;
  }

  /* 回程路:项目所属的账户还在就回账户视图(左栏高亮跟着走),没了就回全量 */
  const nav = el("div", "detail-nav");
  const owner = p.agent ? findAccount(p.agent) : null;
  const back = el("button", "btn btn-compact btn-ghost", "");
  back.type = "button";
  back.textContent = owner ? t("backToAcct", { agent: p.agent }) : t("backToAll");
  back.addEventListener("click", () => setScope(owner ? acctScope(p.agent) : "all"));
  nav.appendChild(back);
  if (owner) {
    const toAll = el("button", "btn btn-compact btn-ghost", t("backToAll"));
    toAll.type = "button";
    toAll.addEventListener("click", () => setScope("all"));
    nav.appendChild(toAll);
  }
  head.appendChild(nav);

  const card = el("div", "review-card");
  const main = el("div", "review-main");
  const title = el("p", "review-title");
  title.appendChild(el("span", "", projectDisplayName(p)));
  if (p.session) title.appendChild(el("span", "review-cat", t("sessionLabel") + " " + p.session));
  main.appendChild(title);

  const meta = el("p", "meta");
  meta.appendChild(el("span", "", t("openedBy") + " "));
  meta.appendChild(el("b", "", p.agent || t("accountNone")));
  if (p.created_at) {
    meta.appendChild(el("span", "", " · " + t("openedAt") + " "));
    meta.appendChild(el("b", "", p.created_at));
  }
  if (p.updated_at) {
    meta.appendChild(el("span", "", " · " + t("lastActivity") + " "));
    meta.appendChild(el("b", "", p.updated_at));
  }
  main.appendChild(meta);
  card.appendChild(main);

  const right = el("div", "");
  const big = el("div", "money money-big " + moneyClass(p.net || 0));
  big.dataset.splitKey = "net";
  right.appendChild(big);
  right.appendChild(el("div", "money-sub",
    t("netLabel") + " (Σ) / " + t("tasksInLabel", { n: p.task_count || 0 })
      + " / " + t("entriesInLabel", { n: p.entries || 0 })));
  card.appendChild(right);
  rollMoney(big, signedMoney(p.net || 0));
  rollMoney($("#splitBar .split-num[data-split-key='net']"), signedMoney(totalsForScope(scope).net));
  head.appendChild(card);

  const box = $("#projectTaskRows");
  const tasks = tasksOfProject(p.id).sort(
    (a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")) ||
      String(b.id).localeCompare(String(a.id)));
  $("#projectTaskCount").textContent = t("projectTaskCount", { n: tasks.length });
  box.innerHTML = "";
  if (!tasks.length) {
    box.appendChild(el("div", "empty", t("projectNoTasks")));
  } else {
    for (const task of tasks) box.appendChild(taskRow(task));
  }
  del.disabled = false;
}

/* 验收标准住在设置弹窗里(雇主侧配置,AI 侧用 MCP house_rules 读走)。
   轮询每 8 秒调一次 syncRules:雇主正在打字时不回填文本,但按钮状态必须
   立刻跟着走 —— 所以 input 事件单独接一次 updateRuleControls。
   Save 只在文本偏离已存值时可用,计数跟着当前输入走。 */
function savedRules() {
  return (state && state.house_rules) || "";
}

function updateRuleControls(text) {
  const saved = savedRules();
  const save = $("#saveRules");
  if (save) save.disabled = text === saved;
  const clear = $("#clearRules");
  if (clear) clear.disabled = !saved.trim();   /* 本来就没写,「清空」没意义 */

  const count = $("#rulesState");
  if (!count) return;
  const n = text.trim().length;
  count.textContent = (n ? t("rulesChars", { n }) : t("rulesNoneCount")) +
    (text === saved ? "" : " · " + t("rulesUnsaved"));
}

function syncRules() {
  const ta = $("#rulesText");
  if (!ta) return;
  if (document.activeElement !== ta) ta.value = savedRules();   /* 别吃掉正在写的字 */
  updateRuleControls(ta.value);
}

/* 保存/清空都是资金无关的雇主配置,但要密钥:postJSON 会带上当前密钥。 */
function setupRules() {
  const ta = $("#rulesText");
  ta.addEventListener("input", () => updateRuleControls(ta.value));
  $("#saveRules").addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    const label = btn.textContent;
    btn.setAttribute("aria-busy", "true");
    btn.textContent = t("saving");
    const data = await postJSON("/api/rules", { text: $("#rulesText").value }, btn, label);
    if (!data) return;
    toast(data.cleared ? t("rulesCleared") : t("rulesSaved"));
    await loadState();
  });

  $("#clearRules").addEventListener("click", async (ev) => {
    if (!window.confirm(t("confirmClearRules"))) return;
    const btn = ev.currentTarget;
    const label = btn.textContent;
    btn.setAttribute("aria-busy", "true");
    btn.textContent = t("saving");
    const data = await postJSON("/api/rules", { text: "" }, btn, label);
    if (!data) return;
    toast(data.cleared ? t("rulesCleared") : t("rulesSaved"));
    await loadState();
  });
}

function renderAudit() {
  const line = $("#auditLine");
  line.innerHTML = "";
  const ok = state && state.audit_ok;
  const problems = (state && state.audit_problems) || [];
  line.appendChild(el("span", "count-label", t("auditLabel") + " "));
  if (ok) {
    line.appendChild(el("span", "ok", t("auditOk")));
  } else {
    line.appendChild(el("span", "bad", t("auditBad", { n: problems.length })));
    if (problems.length) {
      const ul = el("ul", "count");
      for (const p of problems) ul.appendChild(el("li", "", p));
      line.appendChild(ul);
    }
  }
}

/* ---------- 右栏:单个项目账户 ---------- */

function renderDetail() {
  const head = $("#detailHead");
  head.innerHTML = "";
  if (!detail || !detail.task) {
    head.appendChild(el("div", "empty", t("projectMissing")));
    $("#delTask").disabled = true;
    return;
  }
  const task = detail.task;
  const totals = totalsForScope(scope);

  /* 回程路:项目还在就先给「回项目」,账户还在给「回账户」,都没了给「回全部」 */
  const nav = el("div", "detail-nav");
  const owner = task.assignee;
  const ownerLive = owner ? findAccount(owner) : null;
  const proj = task.project_id ? findProject(task.project_id) : null;
  const back = el("button", "btn btn-compact btn-ghost", "");
  back.type = "button";
  if (proj) {
    back.textContent = t("backToProject", { name: projectDisplayName(proj) });
    back.addEventListener("click", () => setScope(projectScope(proj.id)));
  } else if (ownerLive) {
    back.textContent = t("backToAcct", { agent: owner });
    back.addEventListener("click", () => setScope(acctScope(owner)));
  } else {
    back.textContent = t("backToAll");
    back.addEventListener("click", () => setScope("all"));
  }
  nav.appendChild(back);
  head.appendChild(nav);

  const card = el("div", "review-card");
  const main = el("div", "review-main");
  const title = el("p", "review-title");
  title.appendChild(el("span", "", "#" + task.id));
  title.appendChild(el("span", "review-cat", "[" + catLabel(task.category) + "]"));
  title.appendChild(el("span", "review-project", task.title || ""));
  main.appendChild(title);

  const meta = el("p", "meta");
  meta.appendChild(el("span", "", t("openedBy") + " "));
  const who = el("b", "", task.assignee || t("accountNone"));
  meta.appendChild(who);
  meta.appendChild(el("span", "", " · " + t("openedAt") + " "));
  const when = el("b", "", task.created_at || task.claimed_at || "—");
  meta.appendChild(when);
  if (task.status) meta.appendChild(el("span", "", " · " + t("statusLabel") + " " + el("b", "", task.status).textContent));
  if (task.employee) {
    meta.appendChild(el("span", "", " · " + t("employeeLabel") + " "));
    meta.appendChild(empSpan("b", "emp-id", task.employee));
  }
  if (task.desc) meta.appendChild(el("span", "", " · " + task.desc));
  main.appendChild(meta);
  card.appendChild(main);

  const right = el("div", "");
  const big = el("div", "money money-big " + moneyClass(detail.net));
  big.dataset.splitKey = "net";
  right.appendChild(big);
  right.appendChild(el("div", "money-sub",
    t("netLabel") + " (Σ) / " + t("quoted", { p: money(task.bounty) })));
  card.appendChild(right);
  rollMoney(big, signedMoney(detail.net));
  rollMoney($("#splitBar .split-num[data-split-key='net']"), signedMoney(totals.net));

  head.appendChild(card);

  /* AI 的交活自述(finish_work 留的痕):干了什么、交了什么、自己打几分。
     它不动钱也不动状态,是雇主决定 + 还是 − 的依据。 */
  const rep = el("div", "report");
  const repHead = el("p", "report-head");
  repHead.appendChild(el("span", "", t("reportTitle")));
  if (task.submitted_at) repHead.appendChild(el("span", "", " · " + t("submittedAt") + " " + task.submitted_at));
  if (task.self_grade) {
    const grade = el("span", "grade grade-" + task.self_grade, t("grade" + cap(task.self_grade)));
    grade.title = t("selfGrade");   /* 悬停说明这是 AI 自评,不是雇主的判定 */
    repHead.appendChild(grade);
  }
  rep.appendChild(repHead);
  if (task.submission) rep.appendChild(el("p", "report-text", t("summaryLabel") + ": " + task.submission));
  if (task.deliverable) rep.appendChild(el("p", "report-text", t("deliverableLabel") + ": " + task.deliverable));
  if (!task.submission && !task.deliverable) rep.appendChild(el("p", "hint", t("reportNone")));
  head.appendChild(rep);

  const form = $("#entryForm");
  /* 换了项目就丢掉上次选的标签 */
  if (Number(form.dataset.taskId) !== task.id) entryTags.clear();
  form.dataset.taskId = task.id;
  form.hidden = false;
  $("#delTask").disabled = false;
  buildEntryTagPicker();
}

function renderEntries() {
  const box = $("#entryRows");
  box.innerHTML = "";
  const entries = (detail && detail.entries) || [];
  $("#entryCount").textContent = t("entriesN", { n: entries.length });
  if (!entries.length) {
    box.appendChild(el("div", "empty", t("ledgerEmptyTask")));
    return;
  }
  for (const e of entries) {
    box.appendChild(editingEntry === e.id ? editEntryRow(e) : entryRow(e));
  }
}

function entryRow(e) {
  const row = el("div", "row entry-row");
  row.appendChild(el("span", "id", "#" + e.id));
  row.appendChild(el("span", "cat", e.amount >= 0 ? t("wage") : t("fine")));
  const title = el("div", "title");
  title.appendChild(el("span", "", e.ts));
  if (e.memo) title.appendChild(el("small", "", e.memo));
  const chips = tagChips(splitTags(e.tags), e.amount >= 0);
  if (chips) title.appendChild(chips);
  row.appendChild(title);
  row.appendChild(el("span", "money " + moneyClass(e.amount), signedMoney(e.amount)));

  const ops = el("div", "entry-ops");
  const edit = el("button", "btn btn-compact", t("edit"));
  edit.type = "button";
  edit.setAttribute("aria-label", t("editAria", { id: e.id }));
  edit.addEventListener("click", () => { editingEntry = e.id; editingTags = new Set(splitTags(e.tags)); renderEntries(); });
  ops.appendChild(edit);

  const del = el("button", "btn btn-compact btn-danger", t("del"));
  del.type = "button";
  del.setAttribute("aria-label", t("delAria", { id: e.id }));
  del.addEventListener("click", () => deleteEntry(e));
  ops.appendChild(del);
  row.appendChild(ops);
  return row;
}

/* 内联编辑:金额可以带符号,改完立刻重新拉流水 */
function editEntryRow(e) {
  const wrap = el("div", "row entry-row editing");
  const form = el("form", "edit-form");
  const amount = el("input", "");
  amount.id = "edit-amount";
  amount.type = "text";
  amount.inputMode = "decimal";
  amount.value = (e.amount / 100).toFixed(2);
  const amountField = el("div", "field");
  amountField.appendChild(el("label", "", t("editAmount")));
  amountField.querySelector("label").htmlFor = "edit-amount";
  amountField.appendChild(amount);
  const amountErr = el("p", "err");
  amountErr.id = "edit-amountErr";
  amountErr.setAttribute("role", "alert");
  amountErr.hidden = true;
  amount.setAttribute("aria-describedby", "edit-amountErr");
  amountField.appendChild(amountErr);
  form.appendChild(amountField);

  const note = el("input", "");
  note.id = "edit-note";
  note.type = "text";
  note.value = e.memo || "";
  const noteField = el("div", "field");
  noteField.appendChild(el("label", "", t("editNote")));
  noteField.querySelector("label").htmlFor = "edit-note";
  noteField.appendChild(note);
  form.appendChild(noteField);

  /* 标签也能改:传数组 = 覆盖(空数组就是清空),不传才保留原值 */
  const tagsWrap = el("div", "field edit-tags");
  const editTagsLabel = el("p", "field-label", t("tagsLabel"));
  editTagsLabel.id = "editTagsLabel";
  tagsWrap.appendChild(editTagsLabel);
  const editPicker = el("div", "tag-picker");
  editPicker.setAttribute("role", "group");
  editPicker.setAttribute("aria-labelledby", "editTagsLabel");
  for (const tag of ((state && state.settle_tags) || [])) {
    const b = el("button", "tag-toggle", tag);
    b.type = "button";
    b.dataset.tag = tag;   /* 与 #e-tags 的勾选器同一约定:测试与样式都靠它定位 */
    b.setAttribute("aria-pressed", editingTags.has(tag) ? "true" : "false");
    b.addEventListener("click", () => {
      if (editingTags.has(tag)) editingTags.delete(tag);
      else if (editingTags.size >= TAG_MAX) { toast(t("tagsMax", { n: TAG_MAX })); return; }
      else editingTags.add(tag);
      b.setAttribute("aria-pressed", editingTags.has(tag) ? "true" : "false");
      clearTags.hidden = editingTags.size === 0;   /* 有选中才显示「清空」 */
    });
    editPicker.appendChild(b);
  }
  tagsWrap.appendChild(editPicker);

  /* 清空按钮:内联编辑里它就是「取消标签」(传空数组覆盖原值) */
  const clearTags = el("button", "btn btn-compact btn-ghost tag-clear", t("tagsClear"));
  clearTags.type = "button";
  clearTags.hidden = editingTags.size === 0;
  clearTags.addEventListener("click", () => {
    editingTags.clear();
    for (const b of editPicker.querySelectorAll(".tag-toggle")) b.setAttribute("aria-pressed", "false");
    clearTags.hidden = true;
  });
  /* 清空按钮跟新记账表单一样住在 chip 组里(不是 .field 的直属子元素),
     否则会按 .field 的 flex 拉伸成整行宽。 */
  editPicker.appendChild(clearTags);

  form.appendChild(tagsWrap);

  const save = el("button", "btn btn-primary", t("save"));
  save.type = "submit";
  const cancel = el("button", "btn", t("cancel"));
  cancel.type = "button";
  cancel.addEventListener("click", () => { editingEntry = null; renderEntries(); });
  const ops = el("div", "edit-ops");
  ops.appendChild(save);
  ops.appendChild(cancel);
  form.appendChild(ops);

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const { fen, error } = amountInput(amount.value, true);
    if (error) {
      setFieldError(amount, amountErr, error);
      amount.focus();
      return;
    }
    setFieldError(amount, amountErr, "");
    const data = await postJSON("/api/entry/edit",
      { ledger_id: e.id, amount_fen: fen, note: note.value, tags: [...editingTags] }, save, t("save"));
    if (!data) return;
    toast(t("entryEdited", { id: e.id, amt: signedMoney(data.amount), net: money(data.net) }));
    hrToast(data.employment_note);
    editingEntry = null;
    await Promise.all([loadDetail(detail.task.id), loadState()]);
    render();
  });

  wrap.appendChild(form);
  return wrap;
}

async function deleteEntry(e) {
  if (!window.confirm(t("confirmDeleteEntry", { id: e.id, amt: signedMoney(e.amount) }))) return;
  const data = await postJSON("/api/entry/delete", { ledger_id: e.id }, null, "");
  if (!data) return;
  toast(t("entryDeleted", { id: e.id, net: money(data.net) }));
  await Promise.all([loadDetail(detail.task.id), loadState()]);
  render();
}

async function deleteTask() {
  const task = detail && detail.task;
  if (!task) return;
  if (!window.confirm(t("confirmDeleteTask", { id: task.id, title: task.title || "", amt: money(detail.net) }))) return;
  const data = await postJSON("/api/task/delete", { task_id: task.id }, null, "");
  if (!data) return;
  toast(t("taskDeleted", { id: task.id }));
  /* 删完回到它所属的项目;项目整个没了就退回账户,账户也没了就退回「全部」
     (setScope 会兜底,所以这里不用自己判断是否存在) */
  await setScope(task.project_id ? projectScope(task.project_id)
    : task.assignee ? acctScope(task.assignee) : "all");
}

/* 删整个项目 = 连它名下所有任务一起删,余额按流水回滚。
   这是不可逆操作,所以先算好「几个任务、多少钱」写进确认文案里。 */
async function deleteProjectGroup() {
  const p = findProject(scopeProjectId(scope));
  if (!p) return;
  if (!window.confirm(t("confirmDeleteProject", { n: p.task_count || 0, amt: money(p.net || 0) }))) return;
  const data = await postJSON("/api/project/delete", { project_id: p.id }, null, "");
  if (!data) return;
  toast(t("projectGroupDeleted", { n: data.tasks || 0 }));
  /* 项目没了,唯一还活着的上级是它的账户 —— 账户也没了就退全部 */
  await setScope(p.agent ? acctScope(p.agent) : "all");
}

/* ---------- 详情拉取与人事操作 ---------- */

/* 项目详情:/api/state 的 projects 只是当前页的切片,书签与流水里的跳转多半落在
   别页上,所以按 id 单独拉一次。顺手把列表行要的聚合字段补上(详情接口不带聚合)。 */
async function loadProjectDetail(id) {
  const r = await fetch("/api/project/" + id, { headers: authHeaders() });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) { showLocked(data.error); return; }
  if (!r.ok || data.error) throw new Error(data.error || "HTTP " + r.status);
  projDetail = {
    project: Object.assign({}, data.project, {
      task_count: (data.tasks || []).length,
      net: data.total_net || 0,
      entries: data.total_entries || 0,
    }),
    tasks: data.tasks || [],
  };
}

/* 工号档案:在职状态与解雇记录都不在 /api/state 里(那是左栏要的聚合),按 agent+工号拉。
   「未编号」桶照样能查 —— 它只是 employee='' 的一个分账口径。 */
async function loadEmployeeDetail(agent, employee) {
  const q = new URLSearchParams({ agent, employee: employee || "" });
  const r = await fetch("/api/employee?" + q.toString(), { headers: authHeaders() });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) { showLocked(data.error); return; }
  if (!r.ok || data.error) throw new Error(data.error || "HTTP " + r.status);
  /* 工号在这套账里什么都没有就当不存在:留 null,让调用方按「没了」退回全部视图 */
  empDetail = (data.tasks || data.entries || data.status === "dismissed")
    ? data
    : null;
}

/* 解雇/复职:都不碰钱,只改在职状态 + 记一条人事流水。所以先确认再发 —— 雇主误点
   「解雇」会立刻关掉一个正在接活的工号,虽然可撤销,但那一拍里它报不了工。 */
async function fireFromWeb(agent, employee) {
  if (!employee) { toast(t("missingNumber"), true); return; }
  if (!window.confirm(t("confirmFire", { emp: empLabel(employee) }))) return;
  const reason = window.prompt(t("askReason"), "") || "";
  const data = await postJSON("/api/fire", { agent, employee, reason }, null, "");
  if (!data) return;
  empDetail = null;
  /* 复职线从 state 里取(服务端配置):放人的提示要说清「它还能派活,净赚多少回来」,
     复职线关掉时换成「只有手动放人」 */
  const th = state && state.fire_policy ? state.fire_policy.rehire_net_fen : 0;
  toast(th
    ? t("firedToast", { emp: empLabel(employee), amt: money(th) })
    : t("firedToastOff", { emp: empLabel(employee) }));
  await loadState();
}

async function reinstateFromWeb(agent, employee) {
  /* 「未编号」桶照样能复职(与解雇不同):它会被自动解雇线扫到(散活里一笔大罚款),
     而服务端也认 employee=""。拦在这里的话,雇主就只剩 CLI 一条放人路了。 */
  if (!window.confirm(t("confirmReinstate", { emp: empLabel(employee) }))) return;
  const data = await postJSON("/api/reinstate", { agent, employee }, null, "");
  if (!data) return;
  empDetail = null;
  toast(t("reinstatedToast", { emp: empLabel(employee) }));
  await loadState();
}

/* 解雇流水:人事记录,不是钱。有就列出来 —— 「已解雇」这个徽标要有依据:
   为什么被除名、谁动的手、后来有没有复职。 */
function renderDismissalLog(head, events) {
  if (!events || !events.length) return;
  const log = el("div", "dismissal-log");
  const title = el("h3", "", t("dismissalTitle"));
  title.appendChild(el("span", "count", t("dismissalCount", { n: events.length })));
  log.appendChild(title);
  const list = el("ul", "dismissal-list");
  for (const d of events) {
    const li = el("li", "dismissal-item");
    const modeKey = d.mode === "auto" ? "dismissalModeAuto"
      : d.mode === "rehired" ? "dismissalModeRehired"
      : d.mode === "reinstate" ? "dismissalModeReinstate" : "dismissalModeManual";
    const bits = [t(modeKey), d.actor || "employer", (d.ts || "").slice(0, 16)];
    if (d.loss) bits.push(t("dismissalLoss", { amt: money(d.loss) }));
    if (d.undone) bits.push(t("dismissalUndone"));
    li.appendChild(el("span", "dismissal-what", bits.join(" · ")));
    if (d.reason) li.appendChild(el("span", "dismissal-reason", d.reason));
    list.appendChild(li);
  }
  log.appendChild(list);
  head.appendChild(log);
}

/* ---------- 数据加载 ---------- */

/* 账本接口(GET/POST)都要带雇主密钥:没密钥就 401,前端弹登录提示 */
function authHeaders() {
  const h = { Accept: "application/json" };
  const key = getKey();
  if (key) h["X-Admin-Key"] = key;
  return h;
}

async function loadDetail(taskId) {
  const r = await fetch("/api/task/" + taskId, { headers: authHeaders() });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) { showLocked(data.error); return; }
  if (!r.ok || data.ok === false) throw new Error(data.error || "HTTP " + r.status);
  detail = data;
}

async function loadState() {
  try {
    /* 带上当前的组与两个页码:不带的话轮询会把正在看的工号/项目页拽回第一页 */
    const q = stateQuery();
    const r = await fetch("/api/state" + (q ? "?" + q : ""), { headers: authHeaders() });
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) { showLocked(data.error); return; }
    if (!r.ok || data.error) throw new Error(data.error || "HTTP " + r.status);
    state = data;
    hideKeyError();
    authLocked = false;
    const lb = document.querySelector(".locked-banner");
    if (lb) lb.remove();

    /* 分页之后实体不在当前页上 ≠ 实体没了:先按 id 补一次详情再判存活。
       工号的在职状态与解雇记录只在 /api/employee 里,所以工号视图每轮都重拉一次
       (一次极小的 GET),不然自动解雇发生后徽标和流水会停在旧值上。 */
    const kind = scopeKind(scope);
    if (kind === "project" && !findProject(scopeProjectId(scope))) {
      try { await loadProjectDetail(scopeProjectId(scope)); } catch { projDetail = null; }
    } else if (kind === "emp") {
      const e = scopeEmp(scope);
      try { await loadEmployeeDetail(e.agent, e.employee); } catch { empDetail = null; }
    }

    /* 选中的范围没了就退回「全部」:账户没了退 acct,工号没了退 emp,
       项目没了退 project,任务没了退 task —— 三种 kind 各自查自己的实体,别互相串门。 */
    const alive = kind === "all"
      ? true
      : kind === "acct" ? !!findAccount(scopeAgent(scope))
      : kind === "emp" ? employeeAlive(scopeEmp(scope).agent, scopeEmp(scope).employee)
      : kind === "project" ? !!findProject(scopeProjectId(scope))
      : !!findTask(scopeTaskId(scope));
    if (!alive) {
      scope = "all"; detail = null; projDetail = null; empDetail = null;
      localStorage.setItem(SCOPE_KEY, "all");
    } else if (kind === "task" && !detail) {
      /* 刷新/重开页面时 scope 从 localStorage 恢复,但 detail 是空的:
         这里补一次详情拉取,否则任务页会显示「任务不存在」。 */
      try { await loadDetail(scopeTaskId(scope)); }
      catch { detail = null; }
    }
    render();
  } catch (e) {
    showFatal(e);
  }
}

function showFatal(e) {
  const panel = $("#panel");
  if (!panel) return;
  const banner = el("div", "banner-error");
  banner.appendChild(el("span", "", t("loadFailed", { msg: e.message || String(e) })));
  const retry = el("button", "btn btn-compact", t("retry"));
  retry.type = "button";
  retry.addEventListener("click", () => { banner.remove(); loadState(); });
  banner.appendChild(retry);
  panel.prepend(banner);
}

/* 未登录时主区提示:账本上锁,去设置里输密钥 */
function renderLocked() {
  const panel = $("#panel");
  if (!panel || panel.querySelector(".locked-banner")) return;
  const banner = el("div", "banner-error locked-banner");
  banner.setAttribute("role", "status");
  banner.appendChild(el("span", "", t("keyLocked")));
  const login = el("button", "btn btn-compact", t("keyNeeded"));
  login.type = "button";
  login.addEventListener("click", openSettings);
  banner.appendChild(login);
  panel.prepend(banner);
}

/* 解雇/复职线:阈值只在服务端环境变量里改,这里给雇主看当前生效的口径(只读)。
   两句话分开说 —— 解雇线是「什么时候打标记」,复职线是「什么时候自动放回来」。 */
function syncFirePolicy() {
  const box = $("#firePolicy");
  if (!box) return;
  const p = state && state.fire_policy;
  if (!p) { box.textContent = t("firePolicyPending"); return; }
  const parts = [];
  if (p.total_fines_fen) parts.push(t("fireRuleTotal", { amt: money(p.total_fines_fen) }));
  if (p.single_loss_fen) parts.push(t("fireRuleSingle", { amt: money(p.single_loss_fen) }));
  const fire = parts.length
    ? t("firePolicyPrefix") + parts.join(t("firePolicyJoin")) + t("firePolicySuffix")
    : t("firePolicyOff");
  box.textContent = p.rehire_net_fen
    ? fire + t("rehirePolicyPrefix") + money(p.rehire_net_fen) + t("rehirePolicySuffix")
    : fire + " " + t("rehirePolicyOff");
}

/* 账户页的两个标签页。切换 = 显隐(两块切片都已经在 state 里),方向键走位。 */
function setupTabs() {
  const tabs = [$("#tabEmployees"), $("#tabProjects")];
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => setTab(tab.dataset.tab));
    tab.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
      ev.preventDefault();
      const i = tabs.findIndex((x) => x === document.activeElement);
      const next = tabs[(i + (ev.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
      next.focus();
      setTab(next.dataset.tab);
    });
  });
}

function render() {
  if (!state) { if (authLocked) renderLocked(); return; }
  renderRail();
  renderScopeHead();
  syncRules();   /* 验收标准在设置弹窗里,跟核算范围无关,每轮都同步一次 */
  syncFirePolicy();
  const kind = scopeKind(scope);
  $("#scopeAll").hidden = kind !== "all";
  /* 账户视图与工号视图共用同一块面板容器:工号只是账户的一个下钻口径 */
  $("#scopeAcct").hidden = kind !== "acct" && kind !== "emp";
  $("#scopeProject").hidden = kind !== "project";
  $("#scopeOne").hidden = kind !== "task";
  if (kind === "all") {
    renderRank();
    renderLedger();
  } else if (kind === "acct" || kind === "emp") {
    renderAccount();
  } else if (kind === "project") {
    renderProject();
  } else {
    renderDetail();
    renderEntries();
  }
  renderAudit();
}

/* ---------- 记账表单 ---------- */

/* 金额输入校验:返回 { fen, error };error 是给用户看的提示语。
   表单里内联显示在字段下面(见 setFieldError),不做 toast。 */
function amountInput(raw, signed) {
  const s = String(raw || "").replace(/[$¥]/g, "").replace(/,/g, "").trim();
  if (!s) return { fen: null, error: t("amountEmpty") };
  if (!/^[+-]?\d+(\.\d{1,2})?$/.test(s)) return { fen: null, error: t("amountInvalid") };
  if (!signed && !/^\d+(\.\d{1,2})?$/.test(s)) return { fen: null, error: t("amountPositiveOnly") };
  const fen = Math.round(parseFloat(s) * 100);
  if (fen === 0) return { fen: null, error: t("amountZero") };
  return { fen, error: "" };
}

/* 内联字段错误:aria-invalid + aria-describedby,错误文本用 role="alert" 播报 */
function setFieldError(input, errEl, message) {
  if (!errEl) return;
  if (message) {
    errEl.textContent = message;
    errEl.hidden = false;
    input.setAttribute("aria-invalid", "true");
  } else {
    errEl.textContent = "";
    errEl.hidden = true;
    input.removeAttribute("aria-invalid");
  }
}

function setupEntryForm() {
  const amount = $("#e-amount");
  const amountErr = $("#e-amountErr");
  const note = $("#e-note");
  const btnCredit = $("#btnCredit");
  const btnFine = $("#btnFine");
  const msg = $("#entryMsg");

  const save = async (sign) => {
    const { fen, error } = amountInput(amount.value, false);
    if (error) {
      setFieldError(amount, amountErr, error);
      amount.focus();
      return;
    }
    setFieldError(amount, amountErr, "");
    const btn = sign > 0 ? btnCredit : btnFine;
    const label = btn.textContent;
    btn.setAttribute("aria-busy", "true");
    btn.textContent = t("saving");
    msg.textContent = "";

    const data = await postJSON("/api/settle", {
      task_id: Number($("#entryForm").dataset.taskId),
      amount_fen: sign * fen,
      note: note.value,
      tags: [...entryTags],
    }, btn, label);
    if (!data) return;

    msg.textContent = t("entrySaved", { id: data.ledger_id, amt: signedMoney(data.amount), net: money(data.net) });
    /* 这笔核算顺带做了人事判定(自动解雇 / 自动复职)就把那行弹出来 —— 雇主不该去翻工资条 */
    hrToast(data.employment_note);
    amount.value = "";
    note.value = "";
    entryTags.clear();
    await Promise.all([loadDetail(Number(data.task_id)), loadState()]);
    render();
  };

  btnCredit.addEventListener("click", () => save(+1));
  btnFine.addEventListener("click", () => save(-1));
  /* 用户重新输入时立刻撤掉内联错误,别让旧提示挂在屏幕上 */
  amount.addEventListener("input", () => { if (!amountErr.hidden) setFieldError(amount, amountErr, ""); });
}

/* ---------- 外观 / 语言 ---------- */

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

function setupLang() {
  $("#langBtn").addEventListener("click", () => {
    lang = lang === "en" ? "zh" : "en";
    localStorage.setItem("aimoney_lang", lang);
    applyLang();
    railSig = "";                 /* 换语言后 rail 的文案要重建 */
    render();
  });
}

/* ---------- 雇主密钥与设置 ---------- */

function getKey() {
  const field = $("#adminKey");
  return (field && field.value.trim()) || liveKey;
}

function openSettings() {
  const dlg = $("#settingsDialog");
  $("#settingsBtn").setAttribute("aria-expanded", "true");
  dlg.showModal();
  syncRules();   /* 刚打开时按最新 state 回填一次 */
}

function closeSettings() {
  $("#settingsBtn").setAttribute("aria-expanded", "false");
  $("#settingsDialog").close();
}

function syncThemeSeg() {
  const dark = $("#themeDark");
  const light = $("#themeLight");
  if (dark) dark.setAttribute("aria-checked", theme === "dark" ? "true" : "false");
  if (light) light.setAttribute("aria-checked", theme === "light" ? "true" : "false");
}

function setupSettings() {
  const dlg = $("#settingsDialog");
  $("#settingsBtn").addEventListener("click", () => {
    if (dlg.open) closeSettings();
    else openSettings();
  });
  $("#settingsClose").addEventListener("click", closeSettings);
  dlg.addEventListener("close", () => $("#settingsBtn").setAttribute("aria-expanded", "false"));
  $("#themeDark").addEventListener("click", () => setTheme("dark"));
  $("#themeLight").addEventListener("click", () => setTheme("light"));
  setupRules();
}

function hideKeyError() {
  const hint = $("#keyHint");
  if (!hint) return;
  hint.hidden = true;
  $("#adminKey").setAttribute("aria-invalid", "false");
}

/* 输入框藏在弹窗里:报密钥问题时必须先把弹窗打开,否则焦点落进看不见的地方 */
function showKeyError(msg) {
  openSettings();
  const key = $("#adminKey");
  const hint = $("#keyHint");
  hint.textContent = t("keyNeeded") + " " + (msg || t("keyMismatch")) + " " + t("keyHow");
  hint.hidden = false;
  key.setAttribute("aria-invalid", "true");
  key.focus();
}

/* 账本接口 401(未登录/密钥不对):开弹窗提示;轮询再撞 401 不重复抢焦点 */
function showLocked(msg) {
  authLocked = true;
  const wasOpen = $("#settingsDialog").open;
  openSettings();
  const hint = $("#keyHint");
  hint.textContent = t("keyLocked") + (msg ? " · " + msg : "");
  hint.hidden = false;
  $("#adminKey").setAttribute("aria-invalid", "true");
  if (!$("#settingsDialog").open) $("#adminKey").focus();
}

async function postJSON(url, body, btn, originalLabel) {
  const key = getKey();
  if (!key) {
    showKeyError("");
    resetBtn(btn, originalLabel);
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
    if (!r.ok || data.ok === false) {
      toast(data.error || t("fatalError", { msg: "HTTP " + r.status }), true);
      return null;
    }
    return data;
  } catch (e) {
    toast(t("fatalError", { msg: e.message }), true);
    return null;
  } finally {
    resetBtn(btn, originalLabel);
  }
}

function resetBtn(btn, label) {
  if (!btn) return;
  btn.removeAttribute("aria-busy");
  if (label) btn.textContent = label;
}

function setupKey() {
  const saved = localStorage.getItem(KEY_STORE) || "";
  remembered = localStorage.getItem(KEY_REMEMBER) === "1";
  liveKey = saved && remembered ? saved : "";
  $("#rememberKey").checked = remembered;
  $("#adminKey").value = liveKey;
  syncSettingsBtn();

  $("#rememberKey").addEventListener("change", (ev) => {
    remembered = ev.target.checked;
    localStorage.setItem(KEY_REMEMBER, remembered ? "1" : "0");
    if (!remembered) localStorage.removeItem(KEY_STORE);
    else if (liveKey) localStorage.setItem(KEY_STORE, liveKey);
    if (remembered) toast(t("keyWarn"));
    syncSettingsBtn();
  });

  $("#saveKey").addEventListener("click", () => {
    const v = $("#adminKey").value.trim();
    if (!v) { toast(t("keyNeeded"), true); return; }
    liveKey = v;
    if ($("#rememberKey").checked) {
      localStorage.setItem(KEY_STORE, v);
      localStorage.setItem(KEY_REMEMBER, "1");
      remembered = true;
      toast(t("keySaved") + " · " + t("keyWarn"));
    } else {
      localStorage.removeItem(KEY_STORE);
      remembered = false;
      toast(t("keyInMemory"));
    }
    hideKeyError();
    authLocked = false;
    syncSettingsBtn();
    loadState();   /* 登录成功立刻重试:上锁提示消失、账本进来 */
  });

  $("#forgetKey").addEventListener("click", () => {
    liveKey = "";
    remembered = false;
    localStorage.removeItem(KEY_STORE);
    localStorage.setItem(KEY_REMEMBER, "0");
    $("#rememberKey").checked = false;
    $("#adminKey").value = "";
    toast(t("keyCleared"));
    state = null;       /* 忘记密钥 = 退出登录:缓存的账本数据清掉 */
    detail = null;
    authLocked = true;  /* 主区换成「未登录」提示条 */
    syncSettingsBtn();
    render();
    loadState();        /* 再撞一次 401,把提示条内容刷成最新的 */
  });
}

/* ---------- 提示条 ---------- */

let toastTimer = null;
function toast(msg, isErr) {
  const box = $("#toast");
  box.textContent = msg;
  box.classList.toggle("is-err", !!isErr);
  box.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("show"), 4200);
}

/* 服务端在这笔核算里做了人事判定(自动解雇 / 自动复职)就把那行原样弹出来:
   雇主在记账台上就该看见「谁被开掉了 / 谁回来了」,不用去翻工资条。 */
function hrToast(note) {
  if (note) toast(note);
}

/* ---------- 事件与轮询 ---------- */

function setupRail() {
  $("#rail").addEventListener("click", (ev) => {
    const row = ev.target.closest(".rail-row");
    if (row) setScope(row.dataset.scope || "all");
  });
  $("#rail").addEventListener("keydown", railKeyboard);
  /* 左栏只有账户行一种可点的东西:行内不再有搜索框和排序段,所以这里不再挂那些监听 */
}

/* 危险区:删单个任务(#delTask,任务视图)与删整个项目(#delProjectGroup,项目视图)。
   两个都是资金敏感的不可逆操作,确认文案里必须带上金额 —— 所以每次都要现取现算。 */
function setupDanger() {
  $("#delTask").addEventListener("click", deleteTask);
  $("#delProjectGroup").addEventListener("click", deleteProjectGroup);
}

function setupPolling() {
  if (timer) clearInterval(timer);
  timer = setInterval(() => {
    if (document.hidden) return;
    if (authLocked && $("#settingsDialog").open) return;   /* 等用户输密钥,别空转 */
    loadState();
  }, 8000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loadState(); });
}

/* ---------- 启动 ---------- */

applyLang();
setupRail();
setupTabs();
setupEntryForm();
setupDanger();
setupTheme();
setupLang();
setupSettings();
setupKey();
setupPolling();
loadState();
