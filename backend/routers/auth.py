"""认证与用户管理 API。"""

from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_db
from backend.models import FarmerBasic
from backend.schemas import (
    RegisterRequest,
    LoginRequest,
    LoginResponse,
    UserProfile,
    UserListQueryResponse,
    UserCreateRequest,
    UserUpdateRequest,
    FarmerBasicSchema,
)
from backend.security import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user,
    require_admin,
)

router = APIRouter(prefix="/api", tags=["认证与用户管理"])

ADMIN_INVITE_CODE = "AGRI-ADMIN-2024"
PHONE_PATTERN = re.compile(r"^1[3-9]\d{9}$")


def _build_profile_completed(user: FarmerBasic) -> bool:
    """按基础字段是否完整判断资料完成状态。"""
    return bool(
        user.name
        and user.gender
        and user.age is not None
        and user.region
        and user.education
    )


async def _ensure_unique_account(db: AsyncSession, username: str, phone: str) -> None:
    """校验 username/phone 唯一性（排除软删除记录）。"""
    exists = await db.execute(
        select(FarmerBasic).where(
            FarmerBasic.is_deleted.is_(False),
            (FarmerBasic.username == username) | (FarmerBasic.phone == phone),
        )
    )
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="账户名或手机号已存在")


@router.post("/auth/register", response_model=dict)
async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """用户注册：账号信息与农户基础信息写入同一张 farmer_basic 表。"""
    if not PHONE_PATTERN.match(req.phone):
        raise HTTPException(status_code=400, detail="手机号格式不正确")
    if req.role == "admin" and (req.invite_code or "").strip() != ADMIN_INVITE_CODE:
        raise HTTPException(status_code=400, detail="管理员邀请码错误")

    await _ensure_unique_account(db, req.username, req.phone)

    user = FarmerBasic(
        farmer_id=req.username,
        username=req.username,
        phone=req.phone,
        password_hash=hash_password(req.password),
        role=req.role,
        name=req.name,
        profile_completed=False if req.role == "user" else True,
    )
    db.add(user)
    await db.commit()
    return {"message": "注册成功"}


@router.post("/auth/login", response_model=LoginResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    """真实登录：校验哈希密码并签发 JWT。"""
    result = await db.execute(
        select(FarmerBasic).where(
            FarmerBasic.username == req.username,
            FarmerBasic.is_deleted.is_(False),
        )
    )
    user = result.scalar_one_or_none()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="账户名或密码错误")

    user.profile_completed = _build_profile_completed(user) if user.role == "user" else True
    await db.commit()

    token = create_access_token(subject=user.farmer_id, role=user.role, username=user.username or "")
    return LoginResponse(
        access_token=token,
        user=UserProfile(
            farmer_id=user.farmer_id,
            username=user.username,
            name=user.name,
            phone=user.phone,
            role=user.role,
            profile_completed=bool(user.profile_completed),
        ),
    )


@router.get("/auth/me", response_model=UserProfile)
async def me(current_user: FarmerBasic = Depends(get_current_user)):
    """获取当前登录用户信息。"""
    return UserProfile(
        farmer_id=current_user.farmer_id,
        username=current_user.username,
        name=current_user.name,
        phone=current_user.phone,
        role=current_user.role,
        profile_completed=bool(current_user.profile_completed),
    )


@router.get("/users", response_model=UserListQueryResponse)
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    keyword: Optional[str] = None,
    include_deleted: bool = Query(False),
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员分页查询用户列表。"""
    query = select(FarmerBasic)
    count_query = select(func.count()).select_from(FarmerBasic)

    if not include_deleted:
        query = query.where(FarmerBasic.is_deleted.is_(False))
        count_query = count_query.where(FarmerBasic.is_deleted.is_(False))

    if keyword:
        like = f"%{keyword.strip()}%"
        cond = (
            FarmerBasic.username.ilike(like)
            | FarmerBasic.name.ilike(like)
            | FarmerBasic.phone.ilike(like)
            | FarmerBasic.farmer_id.ilike(like)
        )
        query = query.where(cond)
        count_query = count_query.where(cond)

    total = (await db.execute(count_query)).scalar() or 0
    query = query.order_by(FarmerBasic.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(query)).scalars().all()

    return UserListQueryResponse(
        total=total,
        page=page,
        page_size=page_size,
        data=[FarmerBasicSchema.model_validate(r) for r in rows],
    )


@router.post("/users", response_model=dict)
async def create_user(
    req: UserCreateRequest,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员创建用户（真实落库）。"""
    if not PHONE_PATTERN.match(req.phone):
        raise HTTPException(status_code=400, detail="手机号格式不正确")
    if req.role == "admin" and (req.invite_code or "").strip() != ADMIN_INVITE_CODE:
        raise HTTPException(status_code=400, detail="管理员邀请码错误")

    await _ensure_unique_account(db, req.username, req.phone)

    user = FarmerBasic(
        farmer_id=req.username,
        username=req.username,
        phone=req.phone,
        password_hash=hash_password(req.password),
        role=req.role,
        name=req.name,
        gender=req.gender,
        age=req.age,
        region=req.region,
        education=req.education,
        profile_completed=False if req.role == "user" else True,
    )
    db.add(user)
    await db.commit()
    return {"message": "创建成功", "farmer_id": user.farmer_id}


@router.put("/users/{farmer_id}", response_model=dict)
async def update_user(
    farmer_id: str,
    req: UserUpdateRequest,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员编辑用户基础信息。"""
    user = await db.get(FarmerBasic, farmer_id)
    if not user or user.is_deleted:
        raise HTTPException(status_code=404, detail="用户不存在")

    updates = req.model_dump(exclude_none=True)
    if "phone" in updates and updates["phone"]:
        if not PHONE_PATTERN.match(updates["phone"]):
            raise HTTPException(status_code=400, detail="手机号格式不正确")
        duplicate = await db.execute(
            select(FarmerBasic).where(
                FarmerBasic.phone == updates["phone"],
                FarmerBasic.farmer_id != farmer_id,
                FarmerBasic.is_deleted.is_(False),
            )
        )
        if duplicate.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="手机号已存在")

    for field, value in updates.items():
        setattr(user, field, value)

    if user.role == "user":
        user.profile_completed = bool(
            user.name and user.gender and user.age is not None and user.region and user.education
        )
    else:
        user.profile_completed = True

    await db.commit()
    return {"message": "更新成功"}


@router.delete("/users/{farmer_id}", response_model=dict)
async def soft_delete_user(
    farmer_id: str,
    current_admin: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员软删除用户。"""
    user = await db.get(FarmerBasic, farmer_id)
    if not user or user.is_deleted:
        raise HTTPException(status_code=404, detail="用户不存在")
    if user.farmer_id == current_admin.farmer_id:
        raise HTTPException(status_code=400, detail="不能删除当前登录管理员")

    user.is_deleted = True
    await db.commit()
    return {"message": "删除成功（软删除）"}


