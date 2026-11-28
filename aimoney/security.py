"""雇主密钥:资金操作的门槛。

- 密钥来源:环境变量 AIMONEY_ADMIN_KEY 优先;否则读 data/admin.key
  (不存在则自动生成,chmod 600)。
- CLI / Web 的雇主侧命令必须显式提供密钥并校验通过;agent 环境不配
  这个密钥,就没有任何发钱/罚款的入口。

注意(诚实威胁模型):同一 OS 用户下能跑任意 shell 的 agent 理论上
可以读 key 文件或改库。本模块的目标是「杜绝顺手自发自付 + 全程留痕
可审计」,不是对抗恶意 agent;加固路径见 README。
"""
from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path

from .store import DATA_DIR


class AuthError(Exception):
    """密钥缺失或不匹配。"""


def key_file() -> Path:
    return DATA_DIR / "admin.key"


def _file_key() -> str:
    kf = key_file()
    if kf.exists():
        return kf.read_text(encoding="utf-8").strip()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(16)
    kf.write_text(key + "\n", encoding="utf-8")
    os.chmod(kf, 0o600)
    return key


def expected_key() -> str:
    env = os.environ.get("AIMONEY_ADMIN_KEY")
    return env.strip() if env else _file_key()


def ensure_admin_key() -> str:
    """确保密钥存在并返回(供展示/引导用,不校验)。"""
    return expected_key()


def verify(provided: str | None):
    """校验雇主密钥,失败抛 AuthError。"""
    if not provided:
        raise AuthError(
            "缺少雇主密钥:用 --key 传入,或设置环境变量 AIMONEY_ADMIN_KEY"
            f"(密钥文件在 {key_file()})")
    if not hmac.compare_digest(provided.strip(), expected_key()):
        raise AuthError("雇主密钥不匹配,拒绝执行资金操作")
