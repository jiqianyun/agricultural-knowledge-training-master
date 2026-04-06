"""
db_manager.py - 数据库 CRUD 操作封装
处理 SQLAlchemy 会话管理和 PostgreSQL 特殊类型操作，
特别是 JSONB 字段的追加更新。
"""

import copy
from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .models import (
    FarmerBasic, FarmerProduction,
    FarmerLearning, FarmerProfileResult
)
from .schemas import (
    FarmerCreate, ProductionUpdate,
    LearningUpdate, FarmerContext,
    ProductionInfo, LearningInfo, ProfileResultInfo
)


class FarmerDBManager:
    """
    农户数据库管理器
    封装所有数据库 CRUD 操作，供 agent_core 调用。
    """

    def __init__(self, session: Session):
        self.session = session

    # ========================================
    # CREATE: 创建农户基础信息
    # ========================================
    def create_farmer(self, data: FarmerCreate) -> FarmerBasic:
        """
        注册新农户，写入 farmer_basic 表。
        如果 farmer_id 已存在，抛出异常。
        """
        existing = self.session.get(FarmerBasic, data.farmer_id)
        if existing:
            raise ValueError(
                f"农户 {data.farmer_id} 已存在"
            )

        farmer = FarmerBasic(
            farmer_id=data.farmer_id,
            name=data.name,
            gender=data.gender,
            age=data.age,
            region=data.region,
            education=data.education,
        )
        self.session.add(farmer)
        self.session.commit()
        self.session.refresh(farmer)
        return farmer

    # ========================================
    # UPDATE: 更新/插入生产信息 (Upsert)
    # ========================================
    def update_production(
            self, farmer_id: str, data: ProductionUpdate
    ) -> FarmerProduction:
        """
        Upsert 生产信息：如果存在则更新，不存在则插入。
        利用 PostgreSQL ON CONFLICT 特性。
        """
        # 先检查农户是否存在
        farmer = self.session.get(FarmerBasic, farmer_id)
        if not farmer:
            raise ValueError(f"农户 {farmer_id} 不存在")

        production = self.session.get(FarmerProduction, farmer_id)

        if production:
            # UPDATE
            if data.main_crops is not None:
                production.main_crops = data.main_crops
            if data.scale is not None:
                production.scale = data.scale
            if data.scale_unit:
                production.scale_unit = data.scale_unit
            if data.operation_type is not None:
                production.operation_type = data.operation_type
        else:
            # INSERT
            production = FarmerProduction(
                farmer_id=farmer_id,
                main_crops=data.main_crops or [],
                scale=data.scale,
                scale_unit=data.scale_unit,
                operation_type=data.operation_type,
            )
            self.session.add(production)

        self.session.commit()
        self.session.refresh(production)
        return production

    # ========================================
    # UPDATE: 追加学习记录 (JSONB Append)
    # ========================================
    def add_learning_record(
            self, farmer_id: str, data: LearningUpdate
    ) -> FarmerLearning:
        """
        添加/更新学习行为记录。

        关键实现：JSONB 追加策略
        ------------------------------------
        SQLAlchemy 默认不会检测到 JSONB 字段内部的变化
        （如 list.append），因此需要：
        1. 读取旧的 List -> 深拷贝
        2. append 新数据到拷贝
        3. 将拷贝赋值回字段（触发脏检测）

        或者使用 flag_modified() 标记字段已变更。
        这里采用 "深拷贝 + 重新赋值" 的方式，更安全。
        """
        farmer = self.session.get(FarmerBasic, farmer_id)
        if not farmer:
            raise ValueError(f"农户 {farmer_id} 不存在")

        # 查找最近的学习记录，或创建新的
        stmt = (
            select(FarmerLearning)
            .where(FarmerLearning.farmer_id == farmer_id)
            .order_by(FarmerLearning.id.desc())
        )
        learning = self.session.execute(stmt).scalar_one_or_none()

        if not learning:
            learning = FarmerLearning(
                farmer_id=farmer_id,
                training_history=[],
                score_records=[],
                weak_topics=[],
            )
            self.session.add(learning)

        # 更新基础字段
        if data.course_chapter:
            learning.course_chapter = data.course_chapter
        if data.agri_foundation:
            learning.agri_foundation = data.agri_foundation

        # ---------- JSONB 追加：培训记录 ----------
        if data.new_training:
            history = copy.deepcopy(
                learning.training_history or []
            )
            history.append(data.new_training.model_dump())
            # 重新赋值以触发 ORM 脏检测
            learning.training_history = history

        # ---------- JSONB 追加：考试成绩 ----------
        if data.new_score:
            scores = copy.deepcopy(
                learning.score_records or []
            )
            scores.append(data.new_score.model_dump())
            learning.score_records = scores

        # ---------- JSONB 追加：薄弱知识点 ----------
        if data.add_weak_topics:
            topics = copy.deepcopy(
                learning.weak_topics or []
            )
            # 去重追加
            for topic in data.add_weak_topics:
                if topic not in topics:
                    topics.append(topic)
            learning.weak_topics = topics

        self.session.commit()
        self.session.refresh(learning)
        return learning

    # ========================================
    # READ: 联表查询完整画像
    # ========================================
    def get_full_profile(
            self, farmer_id: str
    ) -> Optional[FarmerContext]:
        """
        联表查询，获取农户的所有关联信息。
        使用 joinedload 实现 eager loading，
        减少 N+1 查询问题。
        """
        stmt = (
            select(FarmerBasic)
            .options(
                joinedload(FarmerBasic.production),
                joinedload(FarmerBasic.learning_records),
                joinedload(FarmerBasic.profile_result),
            )
            .where(FarmerBasic.farmer_id == farmer_id)
        )

        farmer = self.session.execute(stmt) \
            .unique() \
            .scalar_one_or_none()

        if not farmer:
            return None

        # 取最新的学习记录
        latest_learning = None
        if farmer.learning_records:
            latest_learning = sorted(
                farmer.learning_records,
                key=lambda x: x.id, reverse=True
            )[0]

        return FarmerContext(
            farmer_id=farmer.farmer_id,
            name=farmer.name,
            gender=farmer.gender,
            age=farmer.age,
            region=farmer.region,
            education=farmer.education,
            production=(
                ProductionInfo.model_validate(farmer.production)
                if farmer.production else None
            ),
            learning=(
                LearningInfo.model_validate(latest_learning)
                if latest_learning else None
            ),
            profile_result=(
                ProfileResultInfo.model_validate(
                    farmer.profile_result
                )
                if farmer.profile_result else None
            ),
        )