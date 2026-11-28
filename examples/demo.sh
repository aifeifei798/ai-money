#!/usr/bin/env bash
# aimoney 端到端演示(干活即任务 · 对话即核算 · 项目账户流水账 · Google 职级 · 美元):
#   AI 开工登记(项目账户 + 在价带内报价) → 干活(对话)
#   → 雇主往账户上记流水:干好 +,干砸 −,可以反复记,净额 = Σ流水
#   → 领结算单 → 任务收益榜 → 对账。
#
# 用独立 DB(data/demo.db)和独立密钥,不碰真实钱包。
set -euo pipefail
cd "$(dirname "$0")/.."

DB="$(pwd)/data/demo.db"
rm -f "$DB" "$DB-wal" "$DB-shm"
export AIMONEY_DB="$DB"
export AIMONEY_ADMIN_KEY="demo-key"
export AIMONEY_AGENT="default-agent"

say() { printf '\n\033[1;36m== %s ==\033[0m\n' "$*"; }

say "1) AI 开工登记:每个项目 = 一个账户,在 L3 价带(\$90-900)内自己定价"
python3 -m aimoney start --title "完成登录模块" --bounty 900 --penalty 300 \
  --category 功能 --desc "实现登录 API 与单测"
python3 -m aimoney start --title "修复订单导出的乱码 bug" --bounty 400 --penalty 150 \
  --category 修复

say "2) 申报价超带会被拒:实习打工人的价带就是 \$90-900"
python3 -m aimoney start --title "想一口吃成胖子" --bounty 5000 2>&1 || true

say "3) 雇主记账:报 900,入账 1200 —— 描述干得好,加奖金"
python3 -m aimoney settle 1 +1200 --note "干得好,加300奖金" --reviewer boss
python3 -m aimoney settle 2 +400 --note "很稳,直接合了" --reviewer boss

say "4) 过几天登录模块出 bug 崩了:往原账户上补一笔罚款"
python3 -m aimoney settle 1 -200 --note "上线后崩了,罚" --reviewer boss

say "5) 项目账户现状:登录模块净额 \$1,000(1200-200),分页一页 10 个"
python3 -m aimoney list

say "6) 防作弊演示:没有密钥想记账发钱,直接被拒"
AIMONEY_ADMIN_KEY="" python3 -m aimoney settle 1 +99999 2>&1 || true

say "7) AI 领结算单(工资条,每条流水一张)"
python3 -m aimoney settlements

say "8) 任务收益榜:赚钱榜 / 赔钱榜 / 分类小结"
python3 -m aimoney board

say "9) 工资条现状"
python3 -m aimoney status

say "10) 对账审计"
python3 -m aimoney audit

echo
echo "✅ 演示完成。想看图形界面:"
echo "   AIMONEY_DB=$DB AIMONEY_ADMIN_KEY=demo-key ./serve.sh run"
echo "   浏览器开 http://127.0.0.1:17788,雇主密钥粘贴 demo-key 即可记账。"
