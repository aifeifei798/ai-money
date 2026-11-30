"""两级身份:项目组(agent) + 员工编号(工号)。

钱包行 = **项目组**(agent 列),钱只有这一行。工号是项目组内部的工位标记,用来
派生「分账」与「信誉」:它**不参与钱、也不进账本封条**,所以改工号不会破封条、
audit 也不受影响 —— 分账是从 tasks/ledger 现算出来的派生视图。

工号来源优先级:显式声明(AIMONEY_EMPLOYEE / --employee / X-Aimoney-Employee,
雇主给工位或长期分支起名)> 会话 id(session)> ''(「未编号」桶)。
显式声明能兜住「会话库被清 → session id 换一批」:否则老员工集体重入职。

放在独立模块是为了让 core 与 paystub 都能复用而不开环:core → identity、
paystub → identity,identity 谁都不 import(连 store 都不碰)。
"""
from __future__ import annotations

# 都只做截断与去空白,不报错 —— AI 传什么脏值都不该把开工登记挡死。
MAX_SESSION_LEN = 64
MAX_PROJECT_NAME_LEN = 60
MAX_EMPLOYEE_LEN = 64

REPUTATION_FLOOR = 0.2   # 好评率再差也不低于这个,免得价带直接归零
REPUTATION_FRESH = 0.5   # 名下还没流水的新工号:半档信誉,新会话报不出天价


def _norm_session(session) -> str:
    """会话标识 → 项目键;空串就是「未归组」桶(见 store.UNFILED_SESSION)。"""
    return str(session or "").strip()[:MAX_SESSION_LEN]


def _norm_project(name) -> str:
    """项目显示名 → 存库值;空则留空,前端按「未命名」渲染。"""
    return str(name or "").strip()[:MAX_PROJECT_NAME_LEN]


def _norm_employee(employee) -> str:
    """工号 → 存库值;空串就是「未编号」桶。"""
    return str(employee or "").strip()[:MAX_EMPLOYEE_LEN]


def employee_of(employee=None, session=None) -> str:
    """本次干活的工号:显式声明优先,退回会话 id;都没有 → ''(未编号)。"""
    return _norm_employee(employee) or _norm_session(session)


def reputation_coef(entries: int, goods: int, bads: int,
                    team_fresh: bool = False) -> float:
    """员工信誉系数 0.2~1.0:该工号名下的好评率。

    这是「升级不带着扯淡的人走」的答案 —— 项目组累计收入定天花板,个人信誉定你
    这一次能报到多高。系数最低 0.2 = 价带上限的 1/5,刚好等于价带下限,不会出现
    空价带。`entries`(含 0 的手工调账)用来判断「有没有战绩」,好评率只看带判定
    的流水(goods + bads)。

    `team_fresh`:项目组还没记过账 → 1.0。刚开张的组没有队友可拖,第一单不该被砍半;
    老组里的新工号才按 REPUTATION_FRESH(半档)起步 —— 那是「新来的人别一上来就
    报天价」的意思。
    """
    if team_fresh:
        return 1.0
    if entries <= 0:
        return REPUTATION_FRESH
    judged = goods + bads
    rate = goods / judged if judged else 1.0
    return max(REPUTATION_FLOOR, min(1.0, rate))


def band_for(band_min: int, band_max: int, coef: float) -> tuple[int, int]:
    """本次能报的价带:下限不动,上限 = 团队上限 × 个人信誉系数。"""
    return band_min, min(band_max, int(band_max * coef))


def session_warning(session) -> str | None:
    """会话 id 长得像手打错的,给个提醒(不拒绝干活)。

    OpenCode 的 id 是 `ses_` + 26 位;曾经有上下文把 id 抄多一个字符,同一个客户端
    就多出一条幽灵会话(= 幽灵员工,分账与信誉全被它冲散)。格式不对就提示,别猜。
    """
    s = _norm_session(session)
    if s.startswith("ses_") and len(s) != 30:
        return (f"session「{s}」不像标准会话 id(`ses_` 后应为 26 位)—— "
                "原样从 $OPENCODE_SESSION_ID 取,别手打抄错")
    return None
