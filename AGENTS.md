# AGENTS.md — ai-money 项目指南

## 项目定位

给 AI Agent 的钱包 + 计件工资系统:AI 开工登记任务、干活,雇主按"对话即核算"记账
(+工资 / −罚款,美元)。**零第三方依赖**(Python 3.10+ 标准库),单文件 SQLite。
概念模型与完整文档见 `README.md`,改敏感区(职级/货币/防作弊)前先读它。
开源许可是 **Apache License 2.0**(`LICENSE`,署名 aifeifei798);改许可要走仓库维护者,别顺手换协议。

## 当前模型(改过三轮,勿回退)

- **三层结构 + 一层工号**:钱包(agent)→ **项目**(一次会话,按 `agent + session` 归组)→ **任务**(一件活)。钱只挂在任务上,没有 `settle_project`,别加回来。**工号(`tasks.employee`)是派生的分账维度,不是第四张资金账**:同一项目组里别的会话被罚款/断连击,不算到当前工号头上;分账靠查询算出来(`employee_view`/`employee_groups`),绝不落库成第二份余额
- **工号来源**:`identity.employee_of(explicit, session)` —— 显式声明(`AIMONEY_EMPLOYEE` / `--employee` / MCP 参数 / HTTP 头 `X-Aimoney-Employee`)> `session` id > `''`(未编号桶)。`X-Aimoney-Session` 同理兜底
- **改挂只是元数据**:`core.set_scope(task_id, session, project, agent=None, employee=None, employer=False)` 把已有任务重新归组(AI 忘了传 session、雇主整理散活都走它);传 `agent` 就只能挪该 agent 名下的活(CLI `task-move` 不带密钥传自己、MCP 传 `self.agent`,雇主侧不传即可代改),被掏空的老项目顺手删掉。它不碰流水、封条、status —— 别把它做成资金入口。工号只在**没记过账**的活上跟着换 session;已记账的活改工号 = 账面上挪钱,必须 `employer=True`(CLI/MCP 只有带正确密钥才传得进去)
- **干活即任务**:任务唯一来源是 AI 的 `start_work`(自己定价/分类);没有雇主挂任务、接单、交活、验收、打回——这些概念已删除,别加回来
- **任务 = 任务账户**:可反复记账(先 +1200 再补 −200,净额 = Σ流水),账户不封账、状态不再流转;settle_task 不得加「已完结不能重复记账」之类的限制
- **对话即核算**:雇主唯一资金动作 `settle_task(task_id, ±金额分)`,+ 连击+1、− 连击清零,任务记完即完结
- **连击分两层**:`wallets.streak` 是**全队**连击(`wallet_view` 里叫 `team_streak`,只在跟队友不同时才显示);真正影响报价的是**员工**连击,从该工号名下的流水按 id 倒序数连续好评派生(`_employee_streak`),别去改那个字段来"救"某个人
- **Google 职级**:L3-L10 职级表在 `core.py` 的 `LEVELS`(门槛/月薪带/单件价带都在这张表);价带口径统一走 `identity.band_for()`:下限照团队价带(月薪下限 1%~10%),上限 = `团队上限 × 员工信誉系数`,`start_work` 超带拒绝;雇主记账不受价带限制
- **信誉只折自己**:`identity.reputation_coef(entries, goods, bads, team_fresh)` = `clamp(good_rate, 0.2, 1.0)`,新工号按 `REPUTATION_FRESH=0.5` 起步;但项目组名下**一笔流水都没有**(`team_fresh`,由 `SELECT COUNT(*) FROM ledger WHERE agent=?` 派生)时给 1.0 —— 新团队的第一单不该被砍半
- **美元记账**:金额一律整数美分,展示走 `money.py` 的 `fmt`(带 $ 与千分位),解析用 `parse_money`/`parse_signed`(记账必须显式带符号)

## 架构与边界

```
store.py(SQLite 8 表:wallets/projects/tasks/ledger/settlements/employment/dismissals/meta 封条 + BEGIN IMMEDIATE 事务 + 旧库迁移)
  → core.py(业务:开工/归组/记账/项目查询/分页视图/收益榜/调账/解雇与复职/审计)
      → cli.py          命令行(AI 侧 / 雇主侧,含 serve / mcp-serve 子命令)
      → mcp_server.py   零依赖 stdio MCP server(AI 工具)
      → mcp_http.py     Streamable HTTP 版 MCP(Bearer token 鉴权,给远程客户端用)
      → webui.py + www/ 雇主记账台(stdlib http.server;GET 数据接口也要雇主密钥)
paystub.py   结算单(工资条)文本渲染,只在核算时刻生成存库
identity.py  身份与信誉:employee_of / reputation_coef / band_for / session_warning
             (core、cli、mcp、paystub 共用;只读,不许在这里碰钱或写库)
security.py  雇主密钥(AIMONEY_ADMIN_KEY 或 data/admin.key)
errors.py / money.py  公共基础(避免循环导入,别把 CoreError 挪回 core)
Dockerfile / docker-compose.yml / .github/workflows/docker.yml
              镜像(amd64/arm64/armv7,推 ghcr.io/aifeifei798/ai-money)+ webui:17788 + mcp:17790 成对部署
```

- **防自发自付是硬边界**:AI 侧(cli/MCP)不允许出现任何资金操作;`settle/adjust/entry-edit/entry-del/task-del/project-del/wallet-del` 不许进 MCP 工具列表;每笔资金变动必挂 task_id + verdict(+/−) + reviewer;核算时往 `ledger` 追加流水,雇主纠错(`entry-edit`/`entry-del`)可改删流水;每次流水变动后必须调 `store.seal(conn)` 更新账本封条(HMAC-SHA256 **哈希链**,密钥在 `data/ledger.key`):纯追加走增量(O(新行)),**改/删已有流水必须传 `append=False`** 全量重走链(漏传 = 把篡改洗白);`aimoney audit` 必须保持能查出篡改(从流水重算钱包 + 整条链重走 + 报 `seal_alarm()` 的链告警)
- **解雇不是资金操作,也不给 AI 侧**:`employment.status` + 追加一条 `dismissals` 是唯一副作用 —— 钱包、流水、结算单、余额一律原样保留,别在这里改钱,也别把 `fire`/`reinstate`/`dismissals` 加进 MCP 工具表(`tests/mcp_contract.py` 的 `MONEY_OPS` 盯着,AI 侧永远拿不到雇主的人事权)。它是**内部标记不是拉黑**:解雇期间雇主照样能派活,`start_work` 不拦,只把状态与「离复职线还差多少」报回(`employment_note`)。两条自动解雇线在 `core.fire_thresholds()`(默认累计罚款 $300 / 单笔净负 $150,`AIMONEY_FIRE_TOTAL_FINES` / `AIMONEY_FIRE_SINGLE_LOSS` 按美元改,`0` 关掉这条);复职线走 `core.rehire_threshold()`(`AIMONEY_REHIRE_NET`,默认 $100,`0` = 只许雇主手动放人)。触发点统一在 `settle_task`/`edit_entry` 落流水后的 `_employment_transition`:在职的查解雇线(`_maybe_auto_fire`,累计罚款**只数上次复职之后**的,`rehired_at` 兼作计罚起点 —— 否则刚放回来的人会在第一笔小罚款上被再开掉一次),已解雇的查复职线(`_maybe_auto_rehire`,解雇后在本项目组名下**净赚**(实收 − 罚款)够线就自动回组:解雇那条标 `undone`、补一条 `mode='rehired'`、结算单带 `[🔓 自动复职]`)。自动复职是单向闸门 —— 删流水只会让净额变小,不会把人再收回去;已解雇的也不再补记第二条解雇事件。手动 `fire` 拒空工号(「未编号」桶会连坐),但自动解雇能打进它,所以 `reinstate --employee ""` 必须能用。记账台对人事**只读** —— 不提供解雇/复职按钮,放人只有 CLI 一条路
- **项目是元数据,不是钱**:`projects(id, agent, session, name, created_at, updated_at)`,`UNIQUE (agent, session)`;分组键走 `_norm_session/_project_key`,没传 session 落进 `store.UNFILED_SESSION` 哨兵桶(显示为「未归组」/Unfiled work);`tasks.project_id` 不挂外键,级联删除在 core 里显式做(`_purge_tasks`)。`project_id`/`self_grade`/`tags` 刻意**不在** `LEDGER_SEAL_FIELDS` 里 —— 加了它们老库封条会全部作废
- **工号是派生账,不是资金入口**:`tasks.employee` 只是归属标签,余额永远只从 `wallets.agent` 走;`employee_view`/`employee_groups` 用查询现算,手工调账(`ledger.task_id IS NULL`)不进任何分账与战绩。`employee` 同样**不在** `LEDGER_SEAL_FIELDS` 里 —— 加了它老库封条全废。分账 scope 约定 `emp:<encodeURIComponent(agent)>!<encodeURIComponent(employee)>`,按第一个 `!` 拆
- **删东西有两个口径**:`task-del <task_id>` 删单个任务(流水 + 结算单一起清,余额按净额扣回,名下没任务的项目顺带删,结果带 `project_pruned`);`project-del <project_id>` 删整条会话级联扣回。v0.3 的 `project-del`(其实是删账户)在 v0.4 改名成 `task-del`,升级时别搞混
- `wallet-del` 只删「余额 0、无流水、无任务/项目」的钱包:`wallet()` 对不存在的 agent 会合成零钱包(查存在性要查表),留孤儿流水 audit 查不出,所以有内容的账户先 `task-del`/`project-del`
- 循环导入曾踩过坑:`fmt`/`parse_money` 放 `money.py`,`CoreError` 放 `errors.py`,谁都不准反向 import
- `mcp_server.py` 顶部有"直接以脚本运行"的 bootstrap(sys.path 兜底),测试用 `cwd=/` 验证过,别删

## 常用命令

```bash
python3 -m unittest discover -s tests   # 231 个测试,改动后必须全绿
python3 tools/stress.py --mode direct --agents 100 --ops 20 --writers 8 --fill 100000   # 并发压测
python3 tools/seal_bench.py --sizes 1000,10000,100000   # 封条热路径微基准(settle/edit/verify)
./serve.sh start|stop|restart|status|logs   # 服务管理(本机),默认端口 17788
./serve.sh agents                       # 把 MCP 注册进 ZCode/OpenCode + systemd 服务
python3 -m aimoney mcp-serve --port 17790 --token <T>   # Streamable HTTP 版 MCP
docker compose up -d                    # webui + mcp 成对起,共用 ./data 卷
node ~/.agents/skills/design-forge/scripts/forge.mjs aimoney/www   # 改 www/ 后跑检查器(需 fail 0)
```

## 已知坑

- **端口 7788 与本机 bili-context 冲突**,固定用 17788;临时调试实例用 18888 等高位端口
- 起 `serve` 时不带 `AIMONEY_ADMIN_KEY` 会回退读 `data/admin.key`(不存在则随机生成一把);用错密钥访问会 401——这不是 bug,是防作弊机制
- `data/serve.pid` 是"PID 端口"格式;`./serve.sh` 检测到 systemd 托管(`aimoney.service`,用户级)会自动转交 systemctl,别绕过它双开实例
- 前端 `www/app.js` 用 DOM `textContent` 构建(防 XSS),所有颜色走 `www/forge-tokens.css` + `app.css :root` token,禁止字面色值/新字体;UI 改动过 design-forge Floor 红线
- 结算单文本(`paystub.render_settlement`)生成后存库原样发放,渲染函数签名改动会影响历史记录展示;新增的 `project_name`/`employee`/`sub` 都是可选参数(带默认值),未归组时不输出那行;`[👤 工号]` 行排在 `[📁 项目]` 之后
- **工号别当资金入口用**:`set_scope()` 返回的是 `task_detail()`,顶层没有 `employee` —— 工号要读 `r["task"]["employee"]`
- **`--employee` 不进 `common`**:它只挂在 `status/start/task-move/retro` 上,默认同样 `argparse.SUPPRESS`;`main()` 先存 `args.employee_explicit` 再补 env 兜底 —— `task-move` 只认显式传的工号(env 不参与,否则队友的 env 会悄悄挪已记账的活)
- **测试要清 `AIMONEY_EMPLOYEE`/`AIMONEY_SESSION`**:`test_cli.py`/`test_mcp.py` 的 setUp 接管这两个变量,否则本机残留的身份会让「没传工号」的断言失去意义
- **MCP server 是长驻进程,改完代码不会自动重载**:客户端(OpenCode/ZCode)把 `mcp_server.py` 当 stdio 子进程一直挂着,老进程还在跑旧实现 —— 最典型的症状是 `start_work` 不带 `employee`,新活全部落进「未编号」桶(记账台「该项目组下的工号」与工资条里多出一条 `emp:<agent>!`)。改完身份/价带/工号逻辑要重启客户端(或 kill 那个进程);已经落错桶的活用 `aimoney task-move <id> --employee <id>` 补挂 —— 只有没记过账的活才改得动,已记账的活得雇主带 `--key`
- **v0.4 改名兼容层**:core 里 `projects = task_accounts`、`project_detail(task_id)` → `task_detail` 是别名(不是旧实现);MCP 只列 `task_detail`,旧名 `project_detail` 留在 `HANDLERS` 里但不进 `TOOLS`。CLI 的 `task-del`/`project-del` 语义不同,别为了兼容把 `project-del` 改回删单任务
- `AIMONEY_DB` 环境变量覆盖库路径;测试全用临时目录,不要往 `data/aiwallet.db`(真实钱包)写测试数据
- **压测会删掉并重建目标库**:真踩过一次 —— 在 worktree 里跑 `tools/stress.py`,`REPO`
  跟着脚本走(不是生产 checkout),旧护栏只比 `REPO/data/aiwallet.db`,于是
  `--db /home/…/ai-money/data/aiwallet.db` 畅通无阻,线上账本被重建成压测库(线上进程
  还握着被删的旧 inode,靠 `cat /proc/<pid>/fd/3` 把真数据捞了回来)。现在护栏看的是
  **目标本身**:在任何 git 工作区里 / 已有流水或结算单 / 被别的进程开着 → 一律拒
  (`--force` 才放行)。改 `guard()`/`make_db()` 必须同步 `tests/test_stress_guard.py`
- **CLI 的 `--db/--agent/--key` 必须是 `argparse.SUPPRESS` 默认**:subparser 会把「子命令前面写的值」用默认覆盖掉(`aimoney --db /tmp/x.db start …` 曾直接写进真实钱包)。兜底统一在 `cli.main()`;把默认改回 `None`/env 就会重新踩这个坑
- **库是 WAL 模式**:判断测试有没有污染 `data/aiwallet.db` 别用 `md5sum`(主文件不随写变动),查表行数;`tests/test_cli.py` 的 tearDown 有护栏
- **`fire`/`reinstate` 的空工号是有意义的显式值**:自动解雇能打进「未编号」桶(`employee=""`),所以复职必须能传空。`main()` 里不能用 `args.employee or env` —— 那样 env 里的 `AIMONEY_EMPLOYEE` 会顶掉 `--employee ""`,解雇/复职错人;手动 `fire` 则明确拒绝空工号,只给自动解雇留这条路
- **`/api/state` 只给当前页的切片**:`employees`/`projects` 是分页结果,不是全量。判断「这个工号/项目还在不在」要查 `teams`、`tasks`,或用 `/api/employee`、`/api/project/<id>` 的详情缓存(`empDetail`/`projDetail`),别拿页内切片当存在性依据 —— 否则翻页时会把还在的对象判成「已消失」
- **分页/排序测试要 fake `core.now()`**:`store.now()` 是秒级精度,同一秒内造完的活与流水时刻全同,排序断言里同刻打平会被 `employee` 字典序抢走。`tests/test_fire.py` 的 `FakeClock` 与 `tests/test_webui.py` 的 `_clock()` 每次推一秒,断言才是在断言「谁最后动过」
- **自带 `display` 的容器被 `hidden` 切换时必须自己补 `[hidden]`**:UA 的 `[hidden]{display:none}` 是属性选择器(0,1,0),被同样 0,1,0 的 `.tabpanel{display:flex}` / `.pager{display:flex}` 盖掉(作者样式后来者胜),结果 `hidden` 形同虚设 —— 两个标签页会同时露出来。改样式时新加 flex/grid 容器若会被 JS 的 `.hidden` 切换,就写一条 `.x[hidden]{display: none}`(`tests/test_webui.py::test_assets_are_not_heuristically_cached` 盯着 tabpanel/pager 这两条)。同理 roving tabindex:整组只能有一个 `tabIndex=0`,两边都写 `on ? 0 : -1` 会让键盘进不去或两个都可 Tab 到
