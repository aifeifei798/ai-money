"""MCP 工具面的契约:stdio 版与 HTTP 版共用同一个 handle(),两侧必须同一份清单。

放在非 test_ 命名的模块里,unittest discover 不会把它当成测试收集。
"""

EXPECTED_TOOLS = {"wallet_status", "start_work", "finish_work", "list_tasks",
                  "project_detail", "check_settlements", "my_retro", "house_rules",
                  "task_board", "wallet_history"}

# agent 端绝不暴露的东西:资金操作(含雇主纠错),以及已删除的接单/验收概念
MONEY_OPS = {"settle", "settle_task", "post", "claim", "review", "adjust",
             "entry-edit", "entry_edit", "entry-del", "project-del",
             "house-rules", "house_rules_set", "set_house_rules"}
