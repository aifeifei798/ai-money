"""公共错误类型(独立文件避免循环导入)。"""


class CoreError(Exception):
    """业务错误,信息直接面向用户/agent 展示。"""
