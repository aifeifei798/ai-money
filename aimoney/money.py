"""金额工具:美分(整数)与美元(字符串)之间的转换,全项目唯一格式化入口。"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .errors import CoreError

# SQLite 的 INTEGER 是 64 位:分超过它会在绑参时 OverflowError,解析阶段就拦下。
_MAX_FEN = 2 ** 63 - 1


def fmt(fen: int) -> str:
    """分 → "$12.34";负数 → "$-12.34";大数带千分位 "$1,300,000.00"。"""
    return f"${fen / 100:,.2f}"


def parse_money(text: str) -> int:
    """"10" / "10.5" / "$10.50" / "$1,200" / "-3" → 分;非有限数、超两位小数、
    超出 SQLite int64 上限都直接报 CoreError(绝不往外抛裸异常)。"""
    s = str(text).strip().lstrip("¥$").replace(",", "").strip()
    if not s:
        raise CoreError("金额不能为空")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise CoreError(f"金额格式不对: {text!r}") from None
    if not d.is_finite():
        raise CoreError(f"金额必须是有限数值,收到 {text!r}")
    try:
        cents = d.quantize(Decimal("0.01"))
    except InvalidOperation:  # 超出 Decimal 精度范围的指数,如 1e400
        raise CoreError(f"金额格式不对: {text!r}") from None
    if d != cents:
        raise CoreError(f"金额最多两位小数: {text!r}")
    if abs(cents) * 100 > _MAX_FEN:
        raise CoreError(f"金额超出可记账上限 {fmt(_MAX_FEN)}: {text!r}")
    return int(cents * 100)


def parse_signed(text: str) -> int:
    """记账金额:必须显式带正负号 —— "+6" → 600(挣到),"-2" → -200(罚掉)。"""
    s = str(text).strip().lstrip("$¥").replace(",", "").replace(" ", "")
    if not s or s[0] not in "+-":
        raise CoreError("记账金额必须显式带正负号:干好了写 +6,干砸了写 -2")
    return parse_money(s)
