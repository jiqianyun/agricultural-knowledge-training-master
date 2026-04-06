"""
农户信息管理 API（JWT + RBAC 版本）
=================================
权限约束：
- 管理员：admin 可执行农户全量增删改查
- 普通用户:user 只能查看/修改自己的农户信息
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from backend.database import get_db
from backend.models import FarmerBasic, FarmerProduction, FarmerLearning, FarmerProfileResult
from backend.schemas import (
    FarmerBasicSchema, FarmerProductionSchema, FarmerLearningSchema,
    FarmerProfileResultSchema, FarmerFullInfo,
    FarmerCreateRequest, FarmerUpdateRequest,
)
from backend.security import get_current_user, require_admin, ensure_user_or_admin

router = APIRouter(prefix="/api/farmer", tags=["农户管理"])


def _is_profile_completed(basic: FarmerBasic) -> bool:
    """基础资料完整判定。"""
    return bool(
        basic.name and basic.gender and basic.age is not None and basic.region and basic.education
    )


async def _load_full_farmer_info(db: AsyncSession, farmer_id: str) -> FarmerFullInfo:
    """聚合读取农户完整信息。"""
    basic = await db.get(FarmerBasic, farmer_id)
    if not basic or basic.is_deleted:
        raise HTTPException(status_code=404, detail="农户不存在")

    prod = (
        await db.execute(
            select(FarmerProduction).where(FarmerProduction.farmer_id == farmer_id)
        )
    ).scalar_one_or_none()

    learning = (
        await db.execute(
            select(FarmerLearning).where(FarmerLearning.farmer_id == farmer_id)
        )
    ).scalar_one_or_none()

    profile = (
        await db.execute(
            select(FarmerProfileResult).where(FarmerProfileResult.farmer_id == farmer_id)
        )
    ).scalar_one_or_none()

    return FarmerFullInfo(
        basic=FarmerBasicSchema.model_validate(basic),
        production=FarmerProductionSchema.model_validate(prod) if prod else None,
        learning=FarmerLearningSchema.model_validate(learning) if learning else None,
        profile=FarmerProfileResultSchema.model_validate(profile) if profile else None,
    )


# ─── 普通用户专用：获取自己的农户信息 ───────────────────────
@router.get("/me", response_model=FarmerFullInfo)
async def get_my_farmer_info(
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _load_full_farmer_info(db, current_user.farmer_id)


# ─── 获取农户列表（分页 + 搜索，仅管理员）───────────────────
@router.get("/list", response_model=dict)
async def list_farmers(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    keyword: Optional[str] = None,
    region: Optional[str] = None,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    query = select(FarmerBasic).where(FarmerBasic.is_deleted.is_(False), FarmerBasic.role == "user")
    count_query = (
        select(func.count())
        .select_from(FarmerBasic)
        .where(FarmerBasic.is_deleted.is_(False), FarmerBasic.role == "user")
    )

    if keyword:
        like_filter = (
            FarmerBasic.name.ilike(f"%{keyword}%")
            | FarmerBasic.farmer_id.ilike(f"%{keyword}%")
            | FarmerBasic.username.ilike(f"%{keyword}%")
            | FarmerBasic.phone.ilike(f"%{keyword}%")
        )
        query = query.where(like_filter)
        count_query = count_query.where(like_filter)

    if region:
        region_filter = FarmerBasic.region.ilike(f"%{region}%")
        query = query.where(region_filter)
        count_query = count_query.where(region_filter)

    total = (await db.execute(count_query)).scalar() or 0
    query = query.order_by(FarmerBasic.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    farmers = result.scalars().all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "data": [FarmerBasicSchema.model_validate(f) for f in farmers],
    }


# ─── 获取单个农户完整信息（管理员或本人）────────────────────
@router.get("/{farmer_id}", response_model=FarmerFullInfo)
async def get_farmer(
    farmer_id: str,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ensure_user_or_admin(current_user, farmer_id)
    return await _load_full_farmer_info(db, farmer_id)


# ─── 新增农户（仅管理员）──────────────────────────────────
@router.post("/create", response_model=dict)
async def create_farmer(
    req: FarmerCreateRequest,
    _: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    existing = await db.get(FarmerBasic, req.farmer_id)
    if existing and not existing.is_deleted:
        raise HTTPException(status_code=400, detail="农户 ID 已存在")

    basic = FarmerBasic(
        farmer_id=req.farmer_id,
        username=req.farmer_id,
        name=req.name,
        gender=req.gender,
        age=req.age,
        region=req.region,
        education=req.education,
        role="user",
        profile_completed=False,
        is_deleted=False,
    )
    db.add(basic)

    if any([req.main_crops, req.scale, req.operation_type]):
        db.add(FarmerProduction(
            farmer_id=req.farmer_id,
            main_crops=req.main_crops,
            scale=req.scale,
            scale_unit=req.scale_unit,
            operation_type=req.operation_type,
        ))

    await db.commit()
    return {"message": "创建成功", "farmer_id": req.farmer_id}


# ─── 更新农户（管理员或本人）──────────────────────────────
@router.put("/{farmer_id}", response_model=dict)
async def update_farmer(
    farmer_id: str,
    req: FarmerUpdateRequest,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ensure_user_or_admin(current_user, farmer_id)

    basic = await db.get(FarmerBasic, farmer_id)
    if not basic or basic.is_deleted:
        raise HTTPException(status_code=404, detail="农户不存在")

    update_fields = req.model_dump(exclude_none=True)
    basic_fields = {"name", "gender", "age", "region", "education"}
    prod_fields = {"main_crops", "scale", "scale_unit", "operation_type"}

    for field in basic_fields & update_fields.keys():
        setattr(basic, field, update_fields[field])

    prod_update = {k: v for k, v in update_fields.items() if k in prod_fields}
    if prod_update:
        prod = (
            await db.execute(
                select(FarmerProduction).where(FarmerProduction.farmer_id == farmer_id)
            )
        ).scalar_one_or_none()

        if prod:
            for field, value in prod_update.items():
                setattr(prod, field, value)
        else:
            db.add(FarmerProduction(farmer_id=farmer_id, **prod_update))

    # 普通用户更新后自动刷新资料完成状态
    if basic.role == "user":
        basic.profile_completed = _is_profile_completed(basic)

    await db.commit()
    return {"message": "更新成功", "profile_completed": bool(basic.profile_completed)}


# ─── 更新本人资料（普通用户首次完善资料入口）────────────────
@router.put("/me/profile", response_model=dict)
async def update_my_profile(
    req: FarmerUpdateRequest,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # 复用统一更新逻辑
    return await update_farmer(
        farmer_id=current_user.farmer_id,
        req=req,
        current_user=current_user,
        db=db,
    )


# ─── 删除农户（软删除，仅管理员）──────────────────────────
@router.delete("/{farmer_id}", response_model=dict)
async def delete_farmer(
    farmer_id: str,
    current_admin: FarmerBasic = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    basic = await db.get(FarmerBasic, farmer_id)
    if not basic or basic.is_deleted:
        raise HTTPException(status_code=404, detail="农户不存在")
    if basic.farmer_id == current_admin.farmer_id:
        raise HTTPException(status_code=400, detail="不能删除当前登录管理员")

    basic.is_deleted = True
    await db.commit()
    return {"message": "删除成功（软删除）"}


# ─── 获取农户简要列表（管理员全量 / 普通用户仅本人）──────────
@router.get("/simple/all", response_model=List[dict])
async def get_all_farmers_simple(
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if current_user.role == "admin":
        result = await db.execute(
            select(FarmerBasic.farmer_id, FarmerBasic.name)
            .where(FarmerBasic.is_deleted.is_(False), FarmerBasic.role == "user")
            .order_by(FarmerBasic.created_at.desc())
        )
        return [{"farmer_id": r[0], "name": r[1]} for r in result.all()]

    return [{"farmer_id": current_user.farmer_id, "name": current_user.name or current_user.username or "我"}]
