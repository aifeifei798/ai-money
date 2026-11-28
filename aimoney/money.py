"""金额工具:美分(整数)与美元(字符串)之间的转换,全项目唯一格式化入口。"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .errors import CoreError


def fmt(fen: int) -> str:
    """分 → "$12.34";负数 → "$-12.34";大数带千分位 "$1,300,000.00"。"""
    return f"${fen / 100:,.2f}"


def parse_money(text: str) -> int:
    """"10" / "10.5" / "$10.50" / "$1,200" / "-3" → 分;超过两位小数直接报错。"""
    s = str(text).strip().lstrip("¥$").replace(",", "").strip()
    if not s:
        raise CoreError("金额不能为空")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise CoreError(f"金额格式不对: {text!r}") from None
    cents = d.quantize(Decimal("0.01"))
    if d != cents:
        raise CoreError(f"金额最多两位小数: {text!r}")
    return int(cents * 100)


def parse_signed(text: str) -> int:
    """记账金额:必须显式带正负号 —— "+6" → 600(挣到),"-2" → -200(罚掉)。"""
    s = str(text).strip().lstrip("$¥").replace(",", "").replace(" ", "")
    if not s or s[0] not in "+-":
        raise CoreError("记账金额必须显式带正负号:干好了写 +6,干砸了写 -2")
    return parse_money(s)
