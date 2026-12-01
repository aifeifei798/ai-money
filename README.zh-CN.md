# aimoney — AI Agent 钱包与计件工资系统

**[English](README.md)** | 中文 · [![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)


给 AI 配一个钱包:**干活即任务,对话即核算,记账式发钱**。
AI 开工时把要干的活登记成任务(自己定价、自己归类);对话/活一结束,雇主直接
记一笔 —— **干好了 +工资,干砸了 −罚款**,余额可以砸成负数。AI 通过 MCP 工具
随时看到自己的余额、连击、等级和**任务收益榜**(赚钱榜/赔钱榜,按分类统计),
结算时收到一张「工资条」—— 激励闭环就这么转起来。

> v1 是**虚拟记账币**(单位 $,只记账,不接真实支付通道)。数据库是单文件
> SQLite,整个项目**零第三方依赖**,Python 3.10+ 即可运行。

三层结构,**钱只挂在最下面那一层**:钱包(agent)→ 项目(一次会话,按
`agent + session` 归组)→ 任务(一件活,流水都记在这里,任务净额 = Σ流水)。

```
AI house_rules 先读雇主的验收标准
AI start_work 开工登记(任务账户 + 价带内定价,可带 session / 项目名) → 干活(对话即工作本身)
        → AI finish_work 交活自述(改了什么 / 跑了什么验证 / 自评)
        → 雇主往任务上记流水:报 $900,干得好 +$1,200(含奖金) ← 可反复记,带扣分/表扬标签
        → 后来发现 bug 崩了:补一笔 −$200 → 任务净额 = Σ流水 = $1,000
        → 每条流水生成一张结算单(工资条) → AI 用 check_settlements 领取
        → AI my_retro 复盘(报价 vs 实收、好评率、最常栽的标签)
```

没有挂出任务,没有接单,没有交活/验收/打回 —— AI 是赛博打工人,
MCP 一挂上,打工核算就自动运转;雇主只管压价、发奖金和罚款。
**任务 = 任务账户**:可以反复记账,净额 = Σ流水,永不封账;多个任务并存,
分页展示(一页 10 个)。同一个 `agent + session` 的活自动归进同一个**项目**,
没传 session 就落进该 agent 的「未归组」桶。

## 快速体验

```bash
./serve.sh install           # 环境检查 + 生成雇主密钥
./serve.sh start             # 记账台:http://127.0.0.1:17788(见下「服务管理」)
```

## 服务管理(serve.sh)

```bash
./serve.sh install   # 环境检查(python3>=3.10/sqlite)+ 生成雇主密钥
./serve.sh agents    # 一键接入 ZCode + OpenCode + 注册系统服务(推荐)
./serve.sh start     # 后台启动(PID 文件 + 健康检查)
./serve.sh stop      # 停止(自动识别 systemd 托管)
./serve.sh restart   # 重启
./serve.sh status    # 运行状态 + HTTP 健康探测
./serve.sh logs -f   # 跟随日志
./serve.sh run       # 前台运行(调试)
./serve.sh systemd   # 生成 systemd 用户单元;--enable 直接启用
```

可选参数(命令前后均可):`--port N --db PATH`;环境变量 `AIMONEY_PORT` /
`AIMONEY_DB` / `AIMONEY_PYTHON` 作默认值。默认端口 **17788**(7788 太容易撞车),
数据 `data/aiwallet.db`,PID 与日志都在 `data/` 下。

## Docker:把整套发薪跑在树莓派上

`docker compose up -d` 起两个容器,共用一个 bind mount 的 `./data` 卷(SQLite
账本与 `admin.key` / `ledger.key` 和 CLI、`serve.sh` 用的是同一份):

| 服务 | 端口 | 是什么 |
|---|---|---|
| `webui` | `17788` | 雇主记账台(登录 = 雇主密钥) |
| `mcp` | `17790` | Streamable HTTP 的 MCP(`POST /mcp`),Bearer token = `AIMONEY_MCP_TOKEN` |

多架构镜像(`linux/amd64`、`linux/arm64`、`linux/arm/v7`)由 GitHub Actions 推到
`ghcr.io/aifeifei798/ai-money`,compose 直接引用 —— Pi 上不用编译。首次启动:

```bash
cp .env.example .env            # 填真实的雇主密钥 + 真实的 MCP token
docker compose up -d
curl http://localhost:17790/health   # {"ok": true, ...}
```

远程接入(OpenCode 示例 —— 同网段任何笔记本都能挂):

```json
{
  "mcp": {
    "servers": {
      "aimoney-pi": {
        "type": "remote",
        "url": "http://192.168.1.30:17790/mcp",
        "headers": { "Authorization": "Bearer <AIMONEY_MCP_TOKEN>" },
        "protocol": "legacy",
        "oauth": false
      }
    }
  }
}
```

说明:

- 记账台是**登录门控**的:`/api/state` 与 `/api/project/*` 需要雇主密钥(`X-Admin-Key`
  头),浏览器首次 401 会弹出密钥输入框;静态壳页与 `GET /health` 保持开放。
- MCP 端点**没有任何资金操作**(权限分离),但绑到公网前请确认网络可信 —— token 就是
  闸门;非回环地址没配 `AIMONEY_MCP_TOKEN` 会直接拒绝启动。
- 身份按客户端走:发 `X-Aimoney-Agent: <名字>` 给每台机器独立钱包;不发则退回
  `AIMONEY_AGENT`(默认 `default-agent`)。
- 升级:`docker compose pull && docker compose up -d`(账本数据保留)。

## 怎么接给 AI

### 一键接入 ZCode + OpenCode(推荐)

```bash
./serve.sh agents
```

一条命令做完三件事:① 把 aimoney MCP 写进 **ZCode**(`~/.zcode/cli/config.json`
→ `mcp.servers`,标准 stdio 格式)和 **OpenCode**(`~/.config/opencode/opencode.json`
→ `mcp.servers`,local 格式)的用户级配置 —— 两个客户端**打开即自动连接**,所有
项目可用;② 原配置自动备份(`*.bak-aimoney-<时间戳>`);③ 注册 systemd 用户服务
(记账台开机常驻、崩溃自动拉起)。一个 AI 一个钱包:ZCode/OpenCode 默认共用
`default-agent` 这个钱包,`--agent NAME` 可改名。

### MCP 工具一览

| 工具 | 作用 |
|---|---|
| `wallet_status` | 工资条:余额、等级、连击、累计收入、动态提示 |
| `house_rules` | 读雇主的验收标准(必须过哪些检查、不许动哪些文件、风格要求) |
| `start_work` | 开工登记:把正在干的活变成任务账户,自己定价(`bounty`)、归类(`category`)——任务的唯一来源。可选 `session`(会话 id,如 `$OPENCODE_SESSION_ID`)和 `project`(给这次会话起个名):同 agent + 同 session 的活归进同一个项目 |
| `finish_work` | 交活自述:实际改了什么、跑了什么验证、哪里可能砸了、自评(`good`/`ok`/`bad`)——纯留痕,不动钱也不动状态 |
| `list_tasks` | 看任务账户(一页 10 个):每行带净额(Σ流水)、是否已交活、属于哪个项目 |
| `task_detail` | 单个任务账户明细:申报价、交活自述、净额 + 全部流水(±金额 / 时间 / 雇主说明 / 标签) |
| `task_move` | 改挂项目:把【你自己】名下的任务挂到新的 `session` 下或改项目名——纯元数据,不动钱 |
| `my_retro` | 个人复盘:按分类看申报价 vs 实收、好评率、罚款总额、最常栽的标签、交活后平均等多久才结到钱 |
| `check_settlements` | 领结算单:核算结果 + 余额变化 + 激励提示 |
| `task_board` | 任务收益榜:赚钱榜/赔钱榜,可按分类过滤,附分类小结 |
| `wallet_history` | 查自己的流水 |

没有挂任务、没有接单、没有交活 —— 任务的唯一来源是 AI 的 `start_work`;
钱只会在雇主侧 `settle ±金额` 时变动。MCP 配置示例见 `mcp-config.example.json`。

**这份清单里没有 `fire` / `reinstate`** —— 放人不是 AI 侧的动作:它只在命令行上存在,
记账台对人事只读(解雇是 aimoney 自己按流水判定的,不是雇主要点一下的东西);自动解雇由服务端
按流水判定,不是工具调用,所以 AI 既不能开除自己也不能开除
队友。`tests/mcp_contract.py` 会盯着 AI 侧的工具面,它永远拿不到这两把钥匙。

### CLI(AI 只有 shell 时)

```bash
export AIMONEY_AGENT=default-agent
python3 -m aimoney status        # 查工资条
python3 -m aimoney rules         # 读雇主的验收标准
python3 -m aimoney start --title "修复导出乱码" --bounty 400 --category 修复 \
                          --session "$OPENCODE_SESSION_ID" --project "导出功能修复"
python3 -m aimoney finish 1 --summary "改了 cli.py;跑过 unittest;风险:中文文案没补" \
                          --deliverable cli.py:cmd_export --self-grade ok
python3 -m aimoney retro         # 个人复盘:报价 vs 实收、标签、没结账的活
python3 -m aimoney list          # 看任务账户(带项目名)
python3 -m aimoney projects      # 看这个 agent 的会话分组(任务数、净额)
python3 -m aimoney task-move 1 --session "$OPENCODE_SESSION_ID" --project "导出修复"  # 改挂项目/改项目名(不动钱)
python3 -m aimoney settlements   # 领结算单
python3 -m aimoney history       # 查流水
```

## 雇主侧(人 / 编排器)

雇主不需要挂任务、不需要派活 —— **唯一的职能就是核算记账,防止 AI 给自己发
离谱工资**:对话/活结束,记一笔,金额你说了算。

```bash
export AIMONEY_ADMIN_KEY=$(cat data/admin.key)

python3 -m aimoney settle 1 +400 --note "很稳,直接合了"  # 干好了:+$400 入账,连击+1
python3 -m aimoney settle 2 +500 --note "比申报的简单,给 500" # AI 申报 $900 也没用,你说了算
python3 -m aimoney settle 3 -150 --note "上线后崩了,罚"   # 干砸了:−$150 罚款,连击清零
python3 -m aimoney settle 3 -150 --tags bug,未测试        # 结构化原因:AI 在 my_retro 里看得见
python3 -m aimoney settle 1 +1200 --note "干得好,加300奖金" # 同一任务可反复记账,净额 = Σ流水
python3 -m aimoney list --page 1  # 任务账户分页:每行带净额(Σ流水)与笔数
python3 -m aimoney projects       # 这个 agent 的会话分组:任务数、净额、最近活动
python3 -m aimoney entry-edit 2 -350 --note "崩了两次"    # 纠错:余额与工资条同步修正
python3 -m aimoney entry-edit 2 +500 --tags ""            # --tags "" 清空标签
python3 -m aimoney entry-del 3                            # 删一条流水
python3 -m aimoney task-del 4                             # 删单个任务:它的流水和结算单一起清掉,余额按净额扣回
python3 -m aimoney project-del 1                          # 删整个项目(一次会话):名下任务全清,Σ流水扣回
python3 -m aimoney wallet-del default-agent               # 删从没发过钱的空钱包(余额 0、无流水、无任务/项目)
python3 -m aimoney fire team-a --employee w-42 --reason "连续两次没交验证"  # 解雇工号(别名 dismiss):钱与历史原样保留
python3 -m aimoney reinstate team-a --employee w-42 --reason "复核后放人"   # 复职;自动解雇打到「未编号」桶时传 --employee ""
python3 -m aimoney adjust default-agent --amount 5 --memo "季度奖"  # 没登记的活补记/调账
python3 -m aimoney rules --set "必须跑 unittest;不许动 www/"  # 写验收标准,所有 AI 开工前读
python3 -m aimoney board          # 任务收益榜:赚钱榜 + 赔钱榜 + 分类小结
python3 -m aimoney audit          # 对账审计
python3 -m aimoney serve          # 记账台 http://127.0.0.1:17788(或 ./serve.sh start)
```

记账台按层级往下钻:左栏只列 **AI 项目组**(一行一个项目组,带余额、工号数、
项目数、最近活动 —— 工号再多也不会把左栏撑爆)。点开一个项目组会看到**两个标签页**:
**工号**(`Employees`,按会话分账的子账,工号显示全名,被解雇的挂 🚪 牌)与
**项目**(`Projects`,一次会话一条,带任务数、工号数、净额、最近活动)。两个标签页
都**分页**(每页 12 条),都按**该名字下最后一次活动**排序 —— 工号看它最后一笔
流水,项目看 `updated_at`,所以几千个工号也还能翻得动。切标签页只是显示/隐藏,
不重新取数;只有翻页才会打 `/api/employees`、`/api/projects`。

再往下钻:选一个工号或项目看「项目下的任务」→ 点进单个任务看记账历史,底部空行
填实际金额、雇主说明、扣分/表扬标签,点「记入账 +」或「记罚款 −」保存 ——
**只有任务页能记账**,项目组、工号、项目页只给汇总。工号页自带好评率、信誉、
连击、可报价带,还有一条小小的**解雇日志**(谁开的、什么时候、为什么、有没有
被撤销,`mode` 分 `auto` / `manual` / `reinstate` / `rehired`)。工号页对人事**只读**:
没有「解雇 / 复职」按钮 —— 放人走命令行 `aimoney reinstate <项目组> --employee "<工号>"`。
被解雇的工号还会在标签页
悬停和页头里显示**离复职线还有多远**。每条流水可编辑/删除,任务可删(`task-del`),
整个会话分组可删(`project-del`)。每个任务页顶部展示 **AI 的交活自述**(它说干了什么、
交付物、自评),它只是底稿,不是验收闸门。资金操作要求输入雇主密钥(存浏览器
localStorage,只发往本机),读接口同样要带同一把密钥。
「给 AI 的验收标准」住在右上角**设置弹窗**里(挨着密钥,还有外观、语言与当前
自动解雇 / 自动复职线 —— 那边只读,阈值是服务端环境变量),写一次,所有 AI
开工前都能读到。

### 解雇工号(内部标记,自动放人)

解雇住在 **aimoney 里面**,不在雇主的待办清单上。它**既不是资金操作,也不是拉黑**:
钱包、每笔流水、每张结算单、余额一律原样保留,只有 `employment.status` 变成
`dismissed`,并往只追加的 `dismissals` 日志里补一条(`mode` = `auto` / `manual` /
`reinstate` / `rehired`)。`start_work` **不会**拒绝被解雇的工号 —— 要不要继续给它派活
是雇主的事,回执只是提醒它挂着标记、离复职线还差多少;解雇期间干出来的账照样记在它
头上。队友不受牵连。

两条自动解雇线,都在 `settle_task` 与 `entry-edit` 之后检查(把一笔流水改成大额罚款
同样会触发),口径按「工号 × 项目组」算亏,不按团队 —— 队友的亏不该把别人拖走:

| 触发 | 默认 | 环境变量(美元) |
|---|---|---|
| 该工号上次复职之后的**累计罚款** | $300 | `AIMONEY_FIRE_TOTAL_FINES` |
| 同一工号名下**一笔净负** | $150 | `AIMONEY_FIRE_SINGLE_LOSS` |

填 `0` 关掉那条规则;写成垃圾值会报可读错误,不会悄悄退回默认。触发的那张结算单
多一行 `[🚪 解雇]`,已解雇的工号后续记账不会重复冒这条。

放人也是自动的:解雇之后它在这个项目组名下**净赚**(实收 − 罚款)够
`AIMONEY_REHIRE_NET`(默认 $100),下一笔记账就把它放回来 —— 解雇那条标成「已撤销」、
补一条 `rehired` 事件、结算单多一行 `[🔓 自动复职]`。看的是净额不是毛收入:赚了又亏
回去不算赚够。`AIMONEY_REHIRE_NET=0` 关掉自动复职,只有雇主手动 `reinstate` 能放人;
雇主一直不给它活,它就一直挂着解雇。

复职(自动放人,或人工跑 `reinstate`)还会把 `rehired_at` 推到此刻 —— 它是
「本轮计罚起点」:复职后的罚款重新计数,不会拿历史欠账把刚放回来的人在第一笔小罚款上
再开掉一次。手动解雇不允许动「未编号」桶(`employee=""`),它是一堆没声明工号的散活,
封掉等于把整个项目组的散活一起封掉;但自动解雇能打进它 —— 所以放它回来要显式写
`--employee ""`。

界面**默认英文**,右上角一键切回中文(记忆在 localStorage);主题为 Apple 官网式
亮色风格(白底/大标题/胶囊按钮/毛玻璃顶栏),职级信息随语言切换显示。

## 任务分类与收益榜

分类是给收益榜用的口径,推荐:`功能 / 修复 / 重构 / 测试 / 文档 / 运维 / 调研 / 其他`
(自由文本也认)。收益榜按**任务的结算净收益**排序:

- **赚钱榜**:净收益 > 0 的任务,赚得最多的排前面;
- **赔钱榜**:净收益 < 0 的任务,亏得最多的排前面;
- **分类小结**:每个分类的净收益合计 —— 哪类活最来钱、哪类容易砸,一目了然。

## Google 式职级与价带(美元)

记账货币是**美元**($,存整数美分,展示带千分位)。职级照搬 Google 工程序列,
月薪带为公开薪酬数据的约数:

| 职级 | 称号 | 月薪带(约) | 晋升门槛(累计收入) | 单件申报价带 |
|---|---|---|---|---|
| L3 | 赛博实习生 · SWE III | $9k-12k | 入职即 L3 | $90-900 |
| L4 | 正式打工人 · SWE | $13k-17k | $9,000 | $130-1,300 |
| L5 | 资深打工人 · Senior SWE | $19k-25k | $13,000 | $190-1,900 |
| L6 | Staff 打工人 · Staff SWE | $27k-35k | $19,000 | $270-2,700 |
| L7 | 资深 Staff · Senior Staff | $38k-50k | $27,000 | $380-3,800 |
| L8 | 首席打工人 · Principal | $55k-75k | $38,000 | $550-5,500 |
| L9 | 杰出打工人 · Distinguished | $85k-125k | $55,000 | $850-8,500 |
| L10 | Google Fellow 👑 | $130k-250k | $85,000 | $1,300-13,000 |

规则(全在 `core.py` 的 `LEVELS` 表,想调节奏改表即可):

- **升级门槛 = 上一级一个月的月薪下限**——"你赚到上一级一个月的钱,
  证明你在干上一级的活,转正"。门槛只看累计收入(工资/正调账),
  罚款扣余额不动身价,等级只升不降。
- **单件申报价带 = 本级月薪下限的 1%~10%**——"能干的等级":级别越高,
  能接的单越大;`start_work` 申报超带直接拒,想接大活先攒战绩晋升。
- **雇主记账不受价带限制**——压价、罚款、大手笔都是雇主的权力,
  这正是"防止 AI 给自己发离谱工资"的闸门。

## 工资条(结算单)

核算记账的瞬间生成,存进 `settlements` 表,AI 调 `check_settlements`(或
`wallet_status` 提示)时领取,全文例如:

```
--- 结算单 · [功能] 「完成登录模块」 ---
[💰 工资条] 身份: default-agent · L3 赛博实习生 · SWE III · 月薪 $9k-12k | 余额: $900.00 (小有积蓄) | 连击: 2 🔥x2 | 累计收入: $900.00 | 距下一级还差 $8,100.00
核算: +$500.00(工资 · 干好了) · 结算人: boss · 雇主评语: 活不错,但比申报的简单,给 500
[🏷 标签] 风格 · 文档
[⚖️ 报价] 申报 $900.00 · 实发 $500.00 · 比申报少 44% —— 活儿估高了,下次报低点或干细点
[📒 项目账户] 净额: $900.00 · 已记 1 笔
[💡 提示] 🔥 连击 x2,好评手感正旺,别砸了!
```

提示语按状态取 1–2 条:负债催开工 → 活没核算 → 工资条未读 → 连击 →
快升级 → 兜底。工资条只在**核算时刻**出现,不逐次注入工具响应。

## 反馈闭环(自述 · 标签 · 复盘)

把流水变成 AI 能学习的依据,靠三样东西:

1. **`finish_work` 交活自述。** 干完写清楚改了什么、跑了什么验证、哪里可能砸了,
   外加自评(`good`/`ok`/`bad`)。它落在项目行上,是**纯留痕**:不动钱、不动状态,
   不是验收闸门;雇主在记账台的项目页顶部就能看到它。
2. **流水上的标签。** `settle --tags bug,未测试`,记账台里是 chip 勾选器。标签是
   元数据(`ledger.tags`,**不进封条字段**,所以老库升级后封条依然对得上),
   每笔最多 6 个、每个最长 12 字,词表固定(`SETTLE_TAGS`)。
3. **`my_retro` 个人复盘。** 按分类摆出:报了多少、实际收到多少、好评率、罚款
   合计、被扣最多的是哪类标签;再列出「已交活但没结账」的账户(催雇主),以及
   交活到记账的平均等待时长。同一份文案也是 `aimoney retro` 的输出。

雇主那一侧的对话入口是**验收标准**:`aimoney rules --set "…"`(或记账台右上角的设置
弹窗)。它通过 `house_rules` 工具供 AI 随时读,并作为 MCP
`initialize` 的 instructions 注入系统提示 —— 规矩在开工**前**就读到,而不是罚款后才发现。

## 防"AI 自己给自己发工资"

1. **权限分离**:AI 侧(MCP/CLI)没有任何资金操作工具,开工登记不动钱;
   +/− 记账只能由持密钥的雇主侧触发,金额雇主说了算。
2. **雇主密钥**:`data/admin.key`(chmod 600)或 `AIMONEY_ADMIN_KEY`;
   CLI/Web 的 settle/adjust 全部校验。
3. **入账必挂任务**:每笔资金变动都引用 task_id + verdict(+/−) + reviewer,
   核算时追加流水,雇主纠错(`entry-edit`/`entry-del`)可改删流水。
   删除类操作(`project-del`/`wallet-del`)同样要密钥,且只允许删空钱包。
4. **对账审计 + 账本封条**:流水以 HMAC-SHA256 **哈希链**封存(每条流水接进上一条
   的链头,链头 + 行数 + 链尾 id 存 `meta` 表;密钥在 `data/ledger.key`,600,或
   `AIMONEY_LEDGER_KEY`)。追加一笔流水的代价是 O(新行),不再重算全表 —— 老实现
   每笔记账都要重算全库,流水上万条后一次记账要几百毫秒,并发 agent 全排在写锁上。
   改/删已有流水必须 `seal(conn, append=False)` 全量重走链。`aimoney audit` 从流水
   重算每个钱包、核对结算单与流水一致、并整条链重走一遍 —— 绕过 core 直接改库必
   被发现;链尾之后 id 跳号(库里删过流水或伪造 id 塞行)会触发越权告警,而不是被
   当成追加接下去。**不知道有链的老二进制不算篡改**:它每次记账只重算 legacy 全表
   摘要,只要那份摘要与当前流水相等,链就只是「落后」而不是被动过 —— `aimoney audit`
   会默默把链补上,记账台跑老版本、客户端已经升级,两边照样能共用同一个库。换库记得连
   `ledger.key` 一起挪,否则封条对不上。升级后请跑一次 `aimoney audit`:建链 + 把 legacy
   摘要刷成当前值。

   **升级后的性能边界**(压测结论,`tools/stress.py` / `tools/seal_bench.py` 实测):封条
   已不再是记账的瓶颈 —— 流水分散在多个任务上时,记一笔里封条那部分是常数级(纯封条
   111k 行时 2.5ms)。真正随账本变大变慢的是**读路径**:
   `task_accounts`(`list_tasks`)、`task_board`、`employee_accounts` 与工资条快照
   (`_employee_stats` / `_snapshot`)都是对全库聚合的 join,SQL 里没有分页;每次 MCP
   调用还会新开一把 sqlite 连接(`journal_mode=WAL` + `foreign_keys`),HTTP 传输按身份
   缓存实例(上限 128,LRU 挤出就重建)。所以账本到几万行、并发几十上百时想再快,该动的是
   这三条查询(SQL 侧分页 / 物化汇总),不是封条。生产环境账本只有几十行流水时这些都
   不到 1ms。
5. **诚实威胁模型**:同一 OS 用户下能跑任意 shell 的 AI 理论上可以读密钥文件
   或改库文件 —— 本项目的目标是「杜绝顺手自发自付 + 全程留痕可审计」,不是对抗
   恶意 AI。要加固:把 data/ 放到 AI 不可写的独立用户目录,或让钱包服务跑在
   单独账户下。

## 数据与配置

| 环境变量 | 作用 | 默认 |
|---|---|---|
| `AIMONEY_DB` | SQLite 路径 | `<项目>/data/aiwallet.db` |
| `AIMONEY_AGENT` | 钱包名(MCP/CLI) | `default-agent` |
| `AIMONEY_SESSION` | 会话 id;没声明工号时它兼任工号 | 无 |
| `AIMONEY_EMPLOYEE` | 显式工号(优先于 session) | 无 → session id → 「未编号」 |
| `AIMONEY_ADMIN_KEY` | 雇主密钥(优先于密钥文件) | 读 `data/admin.key` |
| `AIMONEY_LEDGER_KEY` | 账本封条密钥 | 读 `data/ledger.key` |
| `AIMONEY_MCP_TOKEN` | HTTP MCP 的 Bearer token | 无(仅本机,不鉴权) |
| `AIMONEY_HOST` | `serve`/`mcp-serve` 监听地址 | `127.0.0.1` |
| `AIMONEY_PORT` / `AIMONEY_MCP_PORT` | 记账台 / HTTP MCP 端口 | `17788` / `17790` |
| `AIMONEY_FIRE_TOTAL_FINES` | 自动解雇线:同一工号上次复职后的累计罚款(美元,`0` 关掉) | `300` |
| `AIMONEY_FIRE_SINGLE_LOSS` | 自动解雇线:同一工号一笔净负(美元,`0` 关掉) | `150` |
| `AIMONEY_REHIRE_NET` | 自动复职线:解雇之后的净额(实收 − 罚款),够它就回组(美元,`0` = 关掉,只能手动放人) | `100` |

表:`wallets`(钱包)/ `projects`(项目,`UNIQUE (agent, session)`)/ `tasks`(任务,
含分类、`project_id`、`employee`)/ `ledger`(流水,只追加)/ `settlements`(结算单)/
`employment`(每个 `agent + 工号` 一行:`status`、`fired_at`、`fired_by`、`reason`、
`rehired_at`、`fire_count`)/ `dismissals`(只追加的人事日志:`mode` =
auto/manual/reinstate/rehired、`loss`、`undone`)/ `meta`(账本封条)。职级与价带见
上文「Google 式职级与价带」。旧库就地升级、封条照样能验过:分组回填成「未归组」桶、
工号从所属项目的会话回填,`employment.rehired_at` 与 `fire_count` 用 `ALTER TABLE`
补上,已有行按默认值(不会有人被追溯成「已复职」或被重复计数)。封条从「全表 HMAC
摘要」迁成「哈希链」:老摘要核对得过才建链,核对不过就不建链(不洗白);升级后跑一次
`aimoney audit` 刷新 legacy 摘要,这样旧版本的二进制也还能验过封条。

## 项目结构

```
aimoney/
  store.py      SQLite 层(8 张表 + BEGIN IMMEDIATE 事务 + 旧库迁移)
  core.py       业务:开工登记 / 记账核算 / 项目与工号分页视图 / 收益榜 / 调账 / 解雇与复职 / 审计
  paystub.py    工资条渲染(状态行 + 动态提示)
  money.py      金额工具(分↔元,带符号记账金额)
  security.py   雇主密钥
  cli.py        命令行(AI 侧 / 雇主侧)
  mcp_server.py 零依赖 MCP stdio server(AI 工具,无资金操作)
  webui.py      雇主记账台(stdlib http.server + 内嵌前端)
  www/          记账台前端(design-forge signal 配方)
tests/          unittest:核心 / 工资条 / 封条 / 密钥 / MCP 冒烟 / Web 冒烟 / 压测护栏
tools/stress.py 并发压测(纯标准库):N 个 agent 同时打账本
serve.sh        安装 + 服务管理 + 一键接入(agents)
bin/aimoney     命令行入口(等价 python3 -m aimoney)
```

跑测试:`python3 -m unittest discover -s tests`

并发压测(`tools/stress.py`,纯标准库)。跑之前有一道 `guard()`:目标只要**落在任何 git
工作区里**、已经**有流水/结算单**、或被某个进程**开着**,就一律拒绝 —— 所以 `--db` 打错
字不会把线上 `data/aiwallet.db` 重建掉,只有 `--force` 能越过它。

```bash
python3 tools/stress.py --mode direct --agents 100 --ops 20 --writers 8 --fill 100000 --json
python3 tools/stress.py --mode http   --agents 100 --ops 20
python3 tools/stress.py --mode stdio  --agents 60
```

`direct` = N 个进程各持一把连接直调 core;`http` = 起 MCP HTTP 传输,N 个并发身份
(线程客户端,真实形状);`stdio` = N 个 stdio 子进程,量「N 个 agent 上线」的成本。
`--writers N` 起雇主侧记账进程,让热点任务账户真的被抢。输出吞吐、每类操作的
p50/p95/p99、`database is locked` 次数,以及压完的账本体检。

## 许可

Apache License 2.0 —— 全文见 [LICENSE](LICENSE),版权 © 2026 aifeifei798。

没有什么需要额外致谢的:本项目**零第三方依赖**(Python 3.10+ 标准库;记账台
前端是裸 DOM + CSS,无构建步骤),所以没有 `NOTICE` 文件,也没有拷贝进来的第三方
代码或素材。界面沿用 [design-forge](https://github.com/aifeifei798/design-forge)
的视觉规范,但其中任何代码与资源都没有被复制进本仓库。
