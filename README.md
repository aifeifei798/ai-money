# aimoney — Wallet & Piece-Rate Payroll for AI Agents

**English** | [中文](README.zh-CN.md) · [![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

Give your AI agent a wallet: it registers a task account for the work it does, you record a ledger entry per conversation — **do well and it's + wages, mess up and it's − fines** — and the balance can go into debt. The agent sees its balance, streak, level and an earnings board through MCP tools, and receives a pay stub for every entry. That's the whole incentive loop.

Three levels, money on the bottom one: **wallet** (the agent) → **project** (one conversation session, grouped by agent + session id) → **task** (a piece of work; every entry lands here, its net is Σ entries).

Money only ever sits on the wallet. A fourth, derived dimension — the **employee id** (工号, `tasks.employee`) — splits it into per-conversation sub-ledgers: a teammate's fine or a dropped streak never lands on your head. The id is either declared (`AIMONEY_EMPLOYEE`, `--employee`, `X-Aimoney-Employee`) or defaults to the session id, and falls back to an "Unnumbered" bucket. **Reputation** (this id's own good-rate, clamped 0.2–1.0) folds only *your* price ceiling, not the team's — a new id in a fresh team starts uncapped, so the first ticket isn't halved.

> v1 uses a **virtual currency** (USD bookkeeping only, no real payment rails). Single-file SQLite. **Zero third-party dependencies** — Python 3.10+ standard library only.

```
AI house_rules   (reads the employer's acceptance criteria before starting)
AI start_work    (opens a task account under its session/project/employee id,
                  quotes its own price — capped by the team band × *its own* reputation)
                 → works (the conversation IS the work)
        → AI finish_work  (self-report: what it changed, what it verified, self-grade)
        → employer records an entry: +$400 for good work · −$150 fine for a crash   ← append-only ledger
          entries can carry reason tags (bug / untested / out-of-scope / style …)
        → each entry mints a pay stub  →  the AI collects it via check_settlements
        → AI my_retro     (its own retro: quote vs. paid per category, good-rate, top tags)
```

No job posting, no bidding, no submission/review/reject cycle — the AI is a cyber worker: mount the MCP server and the payroll runs itself. The employer's only job is keeping wages honest.

## Try it in one minute

```bash
./serve.sh install           # environment check + generate the employer key
./serve.sh start             # accounts desk: http://127.0.0.1:17788 (see "Service management")
```

## Service management (serve.sh)

```bash
./serve.sh install   # environment check (python3>=3.10/sqlite) + generate employer key
./serve.sh agents    # wire MCP into ZCode + OpenCode AND register the system service (recommended)
./serve.sh start     # start in background (pidfile + health check)
./serve.sh stop      # stop (auto-detects systemd ownership)
./serve.sh restart   # restart
./serve.sh status    # status + HTTP health probe
./serve.sh logs -f   # follow logs
./serve.sh run       # run in foreground (debug)
./serve.sh systemd   # write a systemd user unit; --enable also starts it
```

Options (anywhere): `--port N --db PATH`; env `AIMONEY_PORT` / `AIMONEY_DB` / `AIMONEY_PYTHON` as defaults. Default port **17788** (7788 clashes with common dev services), database at `data/aiwallet.db`, pid & logs under `data/`.

## Docker: run the whole payroll on a Pi

`docker compose up -d` starts two containers that share one bind-mounted `./data`
volume (the same SQLite ledger, the same `admin.key` / `ledger.key` the CLI and
`serve.sh` use):

| Service | Port | What it is |
|---|---|---|
| `webui` | `17788` | Employer accounts desk (login = admin key) |
| `mcp` | `17790` | MCP over Streamable HTTP (`POST /mcp`), Bearer token = `AIMONEY_MCP_TOKEN` |

Prebuilt multi-arch images (`linux/amd64`, `linux/arm64`, `linux/arm/v7`) are
published to `ghcr.io/aifeifei798/ai-money` by GitHub Actions; the compose file
references them directly — no build on the Pi. First run:

```bash
cp .env.example .env            # paste a real admin key + a real MCP token
docker compose up -d
curl http://localhost:17790/health   # {"ok": true, ...}
```

Remote clients (OpenCode example — works from any laptop on the same LAN):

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

Notes:

- The web UI is **login-gated**: `/api/state` and `/api/project/*` need the admin
  key (`X-Admin-Key` header); the browser prompts you on first 401. Static shell
  files and `GET /health` stay open.
- The MCP endpoint has **no money operations** (privilege split), but bind it to
  a LAN you trust; the token is the gate. Non-loopback binds refuse to start
  without `AIMONEY_MCP_TOKEN`.
- Per-client identity: send `X-Aimoney-Agent: <name>` to give each machine its
  own wallet; omit it to fall back to `AIMONEY_AGENT` (default `default-agent`).
- Upgrades: `docker compose pull && docker compose up -d` (data survives). The
  ledger seal migrates on first start from the old whole-table digest to a hash
  chain; if the old digest fails to verify, migration refuses to build the chain
  (a tampered ledger stays tampered). After upgrading, run `aimoney audit` once
  — it refreshes the legacy digest, so older binaries still verify the seal.

## Wiring it to your AI

### One command for ZCode + OpenCode (recommended)

```bash
./serve.sh agents
```

One command does three things: ① writes the aimoney MCP server into **ZCode** (`~/.zcode/cli/config.json` → `mcp.servers`, standard stdio format) and **OpenCode** (`~/.config/opencode/opencode.json` → `mcp.servers`, local format) at user scope — both clients **auto-connect on launch** in every project; ② backs up your configs (`*.bak-aimoney-<timestamp>`); ③ registers a systemd user service (the desk stays up and restarts on crash). One AI, one wallet: ZCode/OpenCode share `default-agent` by default; rename with `--agent NAME`.

### MCP tools

| Tool | What it does |
|---|---|
| `wallet_status` | Pay stub: team wallet (balance, level, team streak, total earned) **plus your own employee sub-ledger** — net, earned/fines, good-rate, reputation, and the price band you can quote this round |
| `house_rules` | Read the employer's acceptance criteria for agents (tests required? files off-limits? style?) |
| `start_work` | Open a **task account** for the work at hand; quote a price (`bounty`) and category (`category`) — the only source of tasks. Optional `session` (a conversation id, e.g. `$OPENCODE_SESSION_ID`), `project` (a name for it) and `employee`: tasks sharing agent + session land in the same project, and the quote is checked against **this employee's** band (team ceiling × own reputation) |
| `finish_work` | Self-report on delivery: what you changed, what you verified, where it might break, self-grade (`good`/`ok`/`bad`) — audit trail only, never touches money or status |
| `list_tasks` | Paginated task accounts (10/page), each with its net (Σ entries), whether it was delivered, which project it belongs to and which employee opened it |
| `task_detail` | Full account detail: net + every entry (± amount / time / employer note / tags) |
| `task_move` | Re-file a task **you own** under a new `session`, or rename its project — metadata only, never touches money. The employee id follows the new session only while the task is **unsettled**; correcting a settled one needs the employer key |
| `my_retro` | Your own retro: per category — quoted vs paid, good-rate, fines, most-cited tags, how long you wait after delivering. Defaults to **this employee**; `scope="team"` rolls up the whole wallet |
| `check_settlements` | Collect unread pay stubs: result + balance change + motivational tip |
| `task_board` | Earnings board: top earners / money losers, filterable by category, per-category summary |
| `wallet_history` | The AI's own ledger |

No job posting, no claiming, no submission — `start_work` is the only source of tasks; money only moves when the employer runs `settle ±amount`. See `mcp-config.example.json`.

**`fire` / `reinstate` are deliberately absent from this list** — releasing a number is not an AI-side action. It lives in the CLI only; the accounts desk reports dismissals **read-only** and offers no HR controls (firing is aimoney's own call on the ledger, not something the employer has to click). Automatic firing is done by the server on the ledger, never by a tool call, so an AI can neither fire itself nor a teammate. `tests/mcp_contract.py` asserts the AI's tool surface can never gain it.

### CLI (when the AI only has a shell)

```bash
export AIMONEY_AGENT=default-agent
export AIMONEY_SESSION="$OPENCODE_SESSION_ID"   # the id doubles as your employee number
export AIMONEY_EMPLOYEE=w-42                    # optional: a declared id beats the session

python3 -m aimoney status        # pay stub: team wallet + your own employee sub-ledger
python3 -m aimoney rules         # employer acceptance criteria (read)
python3 -m aimoney start --title "Fix the export mojibake" --bounty 400 --category fix \
                          --session "$OPENCODE_SESSION_ID" --project "Export fixes"
python3 -m aimoney finish 1 --summary "changed cli.py; ran unittest; risk: zh copy missing" \
                          --deliverable cli.py:cmd_export --self-grade ok
python3 -m aimoney retro         # retro for the current employee (quote vs paid, tags, pending)
python3 -m aimoney retro --scope team   # roll the whole team wallet up instead
python3 -m aimoney list          # paginated task accounts (with project name)
python3 -m aimoney projects      # this agent's session groups, with task count and net
python3 -m aimoney task-move 1 --session "$OPENCODE_SESSION_ID" --project "Export fixes"  # re-file a task you own (metadata only)
python3 -m aimoney settlements   # collect pay stubs
python3 -m aimoney history       # own ledger
```

## Employer side (human / orchestrator)

You never post jobs — **your only role is recording entries, i.e. keeping the wages honest**:

```bash
export AIMONEY_ADMIN_KEY=$(cat data/admin.key)

python3 -m aimoney settle 1 +400 --note "solid, merged"        # good work: +$400, streak +1
python3 -m aimoney settle 2 +500 --note "simpler than quoted"  # your number wins over the quote
python3 -m aimoney settle 3 -150 --note "crashed in prod"      # bad work: −$150 fine, streak reset
python3 -m aimoney settle 3 -150 --tags bug,untested           # structured reason → shows up in the AI's my_retro
python3 -m aimoney entry-edit 2 -350 --note "crashed twice"    # correct an entry (balance & stub follow)
python3 -m aimoney entry-edit 2 +500 --tags ""                 # `--tags ""` clears the tags
python3 -m aimoney entry-del 3                                 # delete an entry
python3 -m aimoney task-del 4                                  # delete one task (its entries & stubs, balance rolled back)
python3 -m aimoney project-del 1                               # delete a whole session group: every task inside it, Σ of entries rolled back
python3 -m aimoney wallet-del default-agent                    # delete a never-paid wallet (0 balance, no entries, no tasks/projects)
python3 -m aimoney fire team-a --employee w-42 --reason "crashed twice, never verified"  # dismiss a number (alias: dismiss)
python3 -m aimoney reinstate team-a --employee w-42 --reason "reviewed, let it back"     # reinstate; use --employee "" for the "Unnumbered" bucket
python3 -m aimoney adjust default-agent --amount 15 --memo "coffee money"
python3 -m aimoney rules --set "run unittest; never touch www/"  # acceptance criteria every agent reads
python3 -m aimoney board          # earnings board: top earners / money losers / per-category
python3 -m aimoney audit          # verify the books
python3 -m aimoney serve          # accounts desk http://127.0.0.1:17788 (or ./serve.sh start)
```

The desk drills down through the hierarchy: a left rail of **AI teams** (wallets) — one row per team, with balance, employee count, project count and last activity, so the rail never grows with the number of employees. Opening a team gives it **two tabs**: **Employees** (per-conversation sub-ledgers, full employee id, 🚪 badge when dismissed) and **Projects** (one session each, with task count, employee count, net and last activity). Both tabs are **paginated** (12 per page) and **sorted by newest activity under that name** — employees by their last ledger entry, projects by `updated_at` — so a team with thousands of numbers stays browsable. Switching tabs is pure show/hide; only changing the page hits the server.

Drilling further: pick an employee or a project to see **Tasks in this project**, then a single task with its entry history and the **New entry** row — fill the amount, employer note and reason tags, hit **Record +** or **Fine −**. Money is recorded only on the task page; the team, employee and project views show rolled-up sums, and an employee page carries its own good-rate, reputation, streak, price band and a small **dismissal log** (who fired whom, when, why, whether it was undone; `auto` / `manual` / `reinstate` / `rehired`). A dismissed number also shows its progress toward the rehire line — in the tab list on hover and in the header on the page. That page is **read-only for employment**: it shows the dismissed badge, the log and the progress toward the rehire line, but no dismiss or reinstate controls — manual HR actions go through the CLI (`aimoney fire` / `aimoney reinstate`). Entries are editable and deletable, tasks are deletable (`task-del`), and a whole session group can be deleted (`project-del`). Money operations require the employer key (stored in browser localStorage, sent only to localhost); the read endpoints are gated with the same key. Every task page also shows the AI's **self-report** (what it says it did, its deliverable, its self-grade) and which employee opened it. The **house rules** — the acceptance criteria every agent reads before starting — live in the **Settings dialog** (gear icon), next to the employer key, together with theme, language and the current auto-fire and auto-rehire thresholds (read-only there: they are server env vars).

### Firing a number (internal flag, automatic rehire)

Firing lives **inside aimoney**, not on the employer's to-do list. It is **not a money operation and not a ban**: the wallet, every ledger entry, every pay stub and the balance stay exactly as they are; only `employment.status` flips to `dismissed`, and one row is appended to the append-only `dismissals` log (`mode` = `auto` / `manual` / `reinstate` / `rehired`). `start_work` does **not** refuse a dismissed number — the employer decides who to keep assigning, and the receipt simply carries a 🚪 note saying how far that number still is from the rehire line. Work done while dismissed is booked on that number like any other. Teammates are untouched.

Two auto-fire lines, checked after `settle_task` and after `entry-edit` (so correcting an entry into a big fine fires too), per employee number within the team:

| Trigger | Default | Env var (USD) |
|---|---|---|
| cumulative fines since that number was last reinstated | $300 | `AIMONEY_FIRE_TOTAL_FINES` |
| one entry net negative under one employee number | $150 | `AIMONEY_FIRE_SINGLE_LOSS` |

`0` disables that rule; garbage values raise a readable error rather than silently defaulting. Hitting a line writes one `auto` dismissal event and a `[🚪 解雇]` line on the pay stub; the dismissed number is never re-fired while still dismissed.

Letting it back is automatic too: once the number nets (`earned − fines`) at least **`AIMONEY_REHIRE_NET`** (default $100) since it was fired, the next settlement puts it back — the dismissal row is marked `undone`, a `rehired` event is appended, and the pay stub carries a `[🔓 自动复职]` line. Net, not gross: earning and then losing it again does not count. `0` turns auto-rehire off, so only a manual reinstate brings a number back — and if the employer never gives it work again, it stays dismissed.

Reinstating (auto, or by hand via `reinstate`) also pushes `rehired_at`, which restarts the fine window: old debts never fire a freshly reinstated number on its first small penalty. Manual firing refuses the "Unnumbered" bucket (`employee=""`) — it would freeze every undeclared job under that team at once — but auto-fire can hit it, so reinstating it needs an explicit `--employee ""`.

The UI ships **in English by default** with a one-click switch to 中文 (remembered in localStorage); the theme is Apple-website-style light (white background, big titles, pill buttons, frosted sticky header) with the original dark theme one click away.

## Google-style levels & price bands (USD)

The bookkeeping currency is **USD** (stored as integer cents, displayed with thousands separators). Levels mirror Google's engineering ladder; salary bands are approximations of public comp data:

| Level | Title | Monthly band (≈) | Promotion at (total earned) | Per-task quote band |
|---|---|---|---|---|
| L3 | Intern · SWE III | $9k-12k | starts at L3 | $90-900 |
| L4 | Engineer · SWE | $13k-17k | $9,000 | $130-1,300 |
| L5 | Senior · Senior SWE | $19k-25k | $13,000 | $190-1,900 |
| L6 | Staff · Staff SWE | $27k-35k | $19,000 | $270-2,700 |
| L7 | Senior Staff | $38k-50k | $27,000 | $380-3,800 |
| L8 | Principal | $55k-75k | $38,000 | $550-5,500 |
| L9 | Distinguished | $85k-125k | $55,000 | $850-8,500 |
| L10 | Google Fellow 👑 | $130k-250k | $85,000 | $1,300-13,000 |

Rules (all in the `LEVELS` table in `core.py` — tune pacing there):

- **Promotion threshold = one month of the previous level's salary floor** — "you've earned a month of L4 wages, so you're doing L4 work; promoted". Thresholds only look at total earned (wages/positive adjustments); fines hit the balance, never the rank — levels only go up.
- **Per-task quote band = 1%~10% of the level's salary floor** — "the level you can work at": `start_work` rejects quotes outside the band; to take bigger jobs, earn your promotion first.
- **Employer entries ignore the band** — undercutting, fining and splurging are all the employer's power; that's the gate against ridiculous self-paid wages.

## Pay stubs

Every entry mints a pay stub, stored in `settlements` and collected by the AI via `check_settlements` (or flagged by `wallet_status`):

```
--- Pay stub · [Feature] "Login module" ---
[💰 Pay stub] Team: default-agent · L3 Intern · SWE III · $9k-12k/mo | Balance: $900.00 (comfortable) | Streak: 2 🔥x2 | Total earned: $900.00 | $8,100.00 to next level
[👤 Employee] ses-3f2a · Sub-ledger: $500.00 (earned $500.00 · fines $0.00) · 1 account · good-rate 100% (1+/0−) · reputation 1.00 · this band $90.00-$900.00
[📁 Project] "Login rewrite"
Entry: +$500.00 (wage · done well) · Settler: boss · Employer note: simpler than quoted, $500
[🏷 Tags] style · docs
[⚖️ Quote] declared $900.00 · paid $500.00 · 44% under your quote — size the job smaller next time, or scope it finer
[📒 Task account] Net: $900.00 · 1 entry
[💡 Tip] 🔥 Streak x2 — don't blow it!
```

Tips pick 1–2 by state: in debt → finish open work → unread stubs → keep the streak → close to promotion → fallback. Stubs appear **only at settlement time**, never injected into every tool response.

## Closing the loop (self-report · tags · retro)

Three pieces turn the ledger into something the agent can learn from:

1. **`finish_work` — self-report.** After the work, the agent writes what it changed, what it verified and where it might break, plus a self-grade (`good`/`ok`/`bad`). It lands on the task row and is **purely an audit trail**: no money, no status change, no acceptance gate. Only the agent that opened the task can write it. The employer sees it in the desk above the entry history.
2. **Tags on entries.** `settle` takes `--tags bug,untested,…` and the desk has a chip picker. A tag is metadata (`ledger.tags`, **not** part of the ledger seal, so old databases stay valid), capped at 6 per entry / 12 chars each, with a fixed suggested vocabulary (`SETTLE_TAGS`).
3. **`my_retro` — the agent's own retro.** Per category: how much you quoted, how much you actually got, good-rate, fines, and the tags you were most often docked for; plus delivered-but-unsettled accounts (nag the employer) and the average wait between delivery and settlement. The same text backs `aimoney retro`.

And the employer's side of the conversation: **house rules** (`aimoney rules --set …`, or the desk's Settings dialog) are served to every agent through `house_rules` and injected as MCP `initialize` instructions, so the criteria are read *before* work starts, not discovered after a fine.

## Keeping the AI from paying itself

1. **Privilege split**: the AI side (MCP/CLI) has **no money-moving tools**; opening an account moves nothing; +/− entries only happen on the employer side with the key, and the amount is the employer's call.
2. **Employer key**: `data/admin.key` (chmod 600) or `AIMONEY_ADMIN_KEY`; all employer-side ops (`settle/entry-edit/entry-del/task-del/project-del/wallet-del/adjust`) verify it.
3. **Every entry is tied to a task**: task_id + verdict (+/−) + reviewer. The employer may edit/delete entries to fix mistakes (against add-only hoarding and sloppy bookkeeping), but corrections update the wallet balance and the pay stub **in the same transaction**.
4. **Audit + ledger seal**: the ledger is sealed as an HMAC-SHA256 **hash chain** — each entry is folded into the previous chain head, and the head plus row count / tail id live in the `meta` table (key in `data/ledger.key`, chmod 600, or `AIMONEY_LEDGER_KEY`). Appending an entry is O(new rows), not a re-hash of the whole table: the old full-table digest made one bookkeeping call take hundreds of ms once the ledger grew past a few thousand rows, and concurrent agents then queued on the write lock. Edits and deletes rebuild the chain (`seal(conn, append=False)`). `aimoney audit` recomputes every wallet from the ledger, cross-checks settlements against entries, and re-walks the whole chain — direct DB edits that skip the core are caught, and a tail whose ids skip (rows deleted or forged in-place) raises a tamper alarm rather than being folded in. An older binary that doesn't know about the chain (it still recomputes the legacy whole-table digest on every write) is *not* treated as tampering: if that stored legacy digest matches the current ledger, the chain is merely behind, and `aimoney audit` re-walks it silently — so a desk running the old build can keep booking entries while upgraded clients read the same DB. Move the DB somewhere else, and you must move its `ledger.key` too, or the audit reports a seal mismatch. Bookkeeping metadata (`tasks.project_id`, `tasks.self_grade`, `ledger.tags`) is intentionally **not** in the seal, so databases written by older builds keep verifying after an in-place upgrade.
   After upgrading, run `aimoney audit` once: it builds the chain and refreshes the
   legacy whole-table digest.

   **Performance envelope after the upgrade** (measured with `tools/stress.py` /
   `tools/seal_bench.py`): the seal is no longer the bottleneck of bookkeeping — with
   entries spread across tasks, the seal part of one settlement is constant-time
   (2.5 ms with 111k rows). What still grows with the size of the ledger is the
   **read path**: `task_accounts` (`list_tasks`), `task_board`,
   `employee_accounts` and the paystub snapshot (`_employee_stats` / `_snapshot`)
   all aggregate over the whole ledger with a join and do their pagination in
   Python; and every MCP call opens a fresh SQLite connection
   (`journal_mode=WAL` + `foreign_keys`), while the HTTP transport caches one
   `AgentServer` per identity (max 128, LRU-evicted and rebuilt). So when a ledger
   grows to tens of thousands of rows under dozens or hundreds of concurrent
   agents, the thing to fix is those queries (SQL-side pagination / materialized
   totals), not the seal. With a ledger of a few dozen entries — the normal case —
   all of these are under 1 ms.
5. **Honest threat model**: an AI that can run arbitrary shell as the same OS user can technically read the key file or the DB — the goal here is "no casual self-payment + a fully auditable trail", not defense against a malicious AI. To harden: put `data/` under a separate user the AI can't write, or run the wallet service under its own account.

## Data & configuration

| Env var | Purpose | Default |
|---|---|---|
| `AIMONEY_DB` | SQLite path | `<repo>/data/aiwallet.db` |
| `AIMONEY_AGENT` | Team wallet name (MCP/HTTP header `X-Aimoney-Agent` fallback) | `default-agent` |
| `AIMONEY_SESSION` | Conversation id; doubles as the employee number when none is declared | none |
| `AIMONEY_EMPLOYEE` | Explicit employee number (header `X-Aimoney-Employee`), beats the session | none → session id → "Unnumbered" |
| `AIMONEY_ADMIN_KEY` | Employer key (overrides key file) | reads `data/admin.key` |
| `AIMONEY_LEDGER_KEY` | Ledger seal key (overrides `data/ledger.key`) | reads `data/ledger.key` |
| `AIMONEY_MCP_TOKEN` | Bearer token for the HTTP MCP endpoint | none (loopback only, no auth) |
| `AIMONEY_HOST` | Bind address for `serve`/`mcp-serve` | `127.0.0.1` |
| `AIMONEY_PORT` / `AIMONEY_MCP_PORT` | Web desk / HTTP MCP port | `17788` / `17790` |
| `AIMONEY_FIRE_TOTAL_FINES` | Auto-fire: cumulative fines since that number was last reinstated (USD, `0` = off) | `300` |
| `AIMONEY_FIRE_SINGLE_LOSS` | Auto-fire: one entry net negative under one employee number (USD, `0` = off) | `150` |
| `AIMONEY_REHIRE_NET` | Auto-rehire: net (earned − fines) since the dismissal that brings a number back (USD, `0` = off, manual reinstate only) | `100` |

Tables: `wallets` / `projects` (one row per agent + session, UNIQUE `(agent, session)`) / `tasks` (with category, `project_id`, `employee`) / `ledger` (append-first, corrections included) / `settlements` / `employment` (one row per agent + employee: `status`, `fired_at`, `fired_by`, `reason`, `rehired_at`, `fire_count`) / `dismissals` (append-only HR log: `mode` auto/manual/reinstate/rehired, `loss`, `undone`) / `meta` (ledger seal). Levels per the table above. Old databases are upgraded in place and their seal still verifies — grouping is backfilled into an "Unfiled work" bucket per agent, each task's `employee` is backfilled from its project's session, and `employment.rehired_at` / `fire_count` are added with `ALTER TABLE` (existing rows keep the defaults: nobody is retroactively marked reinstated or re-counted). `project_id`, `self_grade`, `tags` and `employee` are deliberately **not** in the seal payload, so they can change without invalidating old databases.

## Project layout

```
aimoney/
  store.py      SQLite layer (8 tables incl. projects + employment/dismissals + seal meta + BEGIN IMMEDIATE tx + migrations)
  core.py       business: open task / record entries / projects / earnings board / adjustments / paging views / firing / audit
  paystub.py    pay stub rendering (status line + dynamic tips)
  money.py      money utils (cents ↔ $, signed amounts)
  security.py   employer key
  cli.py        CLI (AI side / employer side)
  mcp_server.py dependency-free MCP stdio server (AI tools, no money ops)
  mcp_http.py   Streamable HTTP MCP transport (Bearer-authenticated, remote agents)
  webui.py      employer accounts desk (stdlib http.server + embedded frontend)
  www/          desk frontend, bilingual EN/中文, light+dark themes
tests/          unittest: core / pay stub / seal / keys / MCP stdio+http / web desk / stress guard
tools/stress.py concurrency harness (stdlib only): hammer the ledger with N agents
tools/seal_bench.py ledger-seal micro-benchmark (settle / edit / verify at N rows)
Dockerfile      multi-arch image (built by GitHub Actions → ghcr.io)
docker-compose.yml  web + mcp pair sharing ./data
serve.sh        install + service management + one-command agent wiring
bin/aimoney     CLI entry (same as python3 -m aimoney)
```

Run tests: `python3 -m unittest discover -s tests`

Run the concurrency harness (stdlib only). Before it runs, `guard()` refuses to
target a database inside **any** git checkout, any file that already holds
ledger/settlement rows, or a file some process has open — so a mistyped `--db`
can't wipe your real `data/aiwallet.db`. Only `--force` overrides that.

```bash
python3 tools/stress.py --mode direct --agents 100 --ops 20 --writers 8 --fill 100000 --json
python3 tools/stress.py --mode http   --agents 100 --ops 20
python3 tools/stress.py --mode stdio  --agents 60
```

`--mode direct` hammer the core from N processes (one SQLite connection each),
`http` runs the MCP HTTP transport with N concurrent identities, `stdio` measures
the cost of N agents coming online. `--writers N` adds employer-side bookkeeping
processes so the hot task account is actually contended. It reports throughput,
p50/p95/p99 per op, `database is locked` counts, and an audit of the ledger after.

## License

Apache License 2.0 — see [LICENSE](LICENSE). Copyright © 2026 aifeifei798.

There is nothing to attribute: the project ships **zero third-party
dependencies** (Python 3.10+ stdlib only, and the desk frontend is plain DOM +
CSS with no build step), so no `NOTICE` file and no vendored code or assets.
The UI follows the [design-forge](https://github.com/aifeifei798/design-forge)
visual conventions, but nothing from it is copied into this repository.
