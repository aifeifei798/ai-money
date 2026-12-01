"""MCP 工具面的契约:stdio 版与 HTTP 版共用同一个 handle(),两侧必须同一份清单。

放在非 test_ 命名的模块里,unittest discover 不会把它当成测试收集。
"""

EXPECTED_TOOLS = {"wallet_status", "start_work", "finish_work", "list_tasks",
                  "task_detail", "task_move", "check_settlements", "my_retro",
                  "house_rules", "task_board", "wallet_history"}

# agent 端绝不暴露的东西:资金操作(含雇主纠错与删除),以及人事(解雇/复职),
# 还有已删除的接单/验收概念。
# project_detail 是 v0.3 的旧名,不在工具清单里 —— 只在 HANDLERS 留作兼容入口。
# 人事工具也归雇主:AI 能解雇自己就等于没有解雇这回事。
MONEY_OPS = {"settle", "settle_task", "post", "claim", "review", "adjust",
             "entry-edit", "entry_edit", "entry-del", "entry_delete",
             "task-del", "task_delete", "delete_task",
             "project-del", "project_delete", "delete_project", "project_groups",
             "house-rules", "house_rules_set", "set_house_rules", "wallet-del",
             "fire", "dismiss", "fire_employee", "reinstate", "reinstate_employee",
             "dismissals"}
