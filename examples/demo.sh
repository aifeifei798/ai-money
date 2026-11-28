#!/usr/bin/env bash
# aimoney 端到端演示(干活即任务 · 对话即核算 · Google 职级 · 美元记账):
#   AI 开工登记(在 L3 价带 \$90-900/单 内自己定价) → 干活(对话)
#   → 雇主记账(+工资 / −罚款) → 领结算单 → 任务收益榜 → 对账。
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

say "1) AI 开工登记:干活即任务,在 L3 价带(月薪下限的 1%-10%,即 \$90-900)内自己定价"
python3 -m aimoney start --title "修复订单导出的乱码 bug" --bounty 400 --penalty 150 \
  --category 修复 --desc "复现 → 修复 → 回归测试"
python3 -m aimoney start --title "完成登录模块" --bounty 900 --penalty 300 \
  --category 功能 --desc "实现登录 API 与单测"
python3 -m aimoney start --title "补齐接口文档" --bounty 300 --penalty 100 \
  --category 文档

say "2) 申报价超带会被拒:实习打工人的价带就是 \$90-900"
python3 -m aimoney start --title "想一口吃成胖子" --bounty 5000 2>&1 || true

say "3) 看看手上有哪些活(没有交活/验收环节,干完雇主直接记账)"
python3 -m aimoney list

say "4) 雇主记账:干好了 +,干砸了 −,金额雇主说了算(不受价带限制)"
python3 -m aimoney settle 1 +400 --note "很稳,直接合了" --reviewer boss
python3 -m aimoney settle 2 +500 --note "活不错,但比申报的简单,给 500" --reviewer boss
python3 -m aimoney settle 3 -150 --note "示例都没跑就收工?罚" --reviewer boss

say "5) 防作弊演示:没有密钥想记账发钱,直接被拒"
AIMONEY_ADMIN_KEY="" python3 -m aimoney settle 1 +99999 2>&1 || true

say "6) AI 领结算单(工资条)"
python3 -m aimoney settlements

say "7) 任务收益榜:赚钱榜 / 赔钱榜 / 分类小结"
python3 -m aimoney board

say "8) 工资条现状(累计 \$750,距 L4 还差 \$8,250)"
python3 -m aimoney status

say "9) 对账审计"
python3 -m aimoney audit

echo
echo "✅ 演示完成。想看图形界面:"
echo "   AIMONEY_DB=$DB AIMONEY_ADMIN_KEY=demo-key ./serve.sh run"
echo "   浏览器开 http://127.0.0.1:17788,雇主密钥粘贴 demo-key 即可记账。"
