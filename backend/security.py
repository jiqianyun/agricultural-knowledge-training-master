"""JWT 鉴权与密码工具。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.database import get_db
from backend.models import FarmerBasic

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """使用 bcrypt 生成密码哈希。"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    """校验明文密码与哈希是否匹配。"""
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_access_token(*, subject: str, role: str, username: str) -> str:
    """生成 JWT 访问令牌。"""
    expire_at = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": subject,
        "role": role,
        "username": username,
        "exp": expire_at,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def _decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"无效或过期的登录令牌: {e}",
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> FarmerBasic:
    """获取当前登录用户。"""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="未登录或缺少 Bearer Token")

    payload = _decode_token(credentials.credentials)
    farmer_id = payload.get("sub")
    username = payload.get("username")
    if not farmer_id or not username:
        raise HTTPException(status_code=401, detail="Token 载荷缺失")

    result = await db.execute(
        select(FarmerBasic).where(
            FarmerBasic.farmer_id == farmer_id,
            FarmerBasic.username == username,
            FarmerBasic.is_deleted.is_(False),
        )
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在或已被禁用")
    return user


def require_admin(current_user: FarmerBasic = Depends(get_current_user)) -> FarmerBasic:
    """管理员权限校验。"""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可执行该操作")
    return current_user


def ensure_user_or_admin(current_user: FarmerBasic, target_farmer_id: str) -> None:
    """仅本人或管理员可访问目标农户信息。"""
    if current_user.role != "admin" and current_user.farmer_id != target_farmer_id:
        raise HTTPException(status_code=403, detail="无权限访问其他农户信息")

