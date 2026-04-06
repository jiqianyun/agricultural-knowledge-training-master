"""
models.py - SQLAlchemy ORM 模型定义
映射 PostgreSQL 的 ARRAY、JSONB 等特殊字段类型，
并定义表间 relationship 以支持级联查询。
"""

from datetime import datetime
from sqlalchemy import (
    Column, String, SmallInteger, Text, DECIMAL,
    Integer, TIMESTAMP, ForeignKey, text
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, relationship, Mapped, mapped_column
from typing import Optional, List


class Base(DeclarativeBase):
    """声明式基类，所有 ORM 模型继承此类"""
    pass


class FarmerBasic(Base):
    """农户基础信息表"""
    __tablename__ = "farmer_basic"

    farmer_id: Mapped[str] = mapped_column(
        String(32), primary_key=True, comment="农户唯一标识"
    )
    name: Mapped[str] = mapped_column(
        String(50), nullable=False, comment="姓名"
    )
    gender: Mapped[Optional[str]] = mapped_column(
        String(4), comment="性别"
    )
    age: Mapped[Optional[int]] = mapped_column(
        SmallInteger, comment="年龄"
    )
    region: Mapped[Optional[str]] = mapped_column(
        String(100), comment="所在地区"
    )
    education: Mapped[Optional[str]] = mapped_column(
        String(20), comment="学历"
    )

    # --- Relationships ---
    production: Mapped[Optional["FarmerProduction"]] = relationship(
        "FarmerProduction", back_populates="basic", uselist=False,
        cascade="all, delete-orphan"
    )
    learning_records: Mapped[List["FarmerLearning"]] = relationship(
        "FarmerLearning", back_populates="basic",
        cascade="all, delete-orphan"
    )
    profile_result: Mapped[Optional["FarmerProfileResult"]] = relationship(
        "FarmerProfileResult", back_populates="basic", uselist=False,
        cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<FarmerBasic(id={self.farmer_id}, name={self.name})>"


class FarmerProduction(Base):
    """农户生产信息表"""
    __tablename__ = "farmer_production"

    farmer_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE"),
        primary_key=True
    )
    # PostgreSQL ARRAY 类型，存储作物列表
    main_crops = Column(ARRAY(Text), comment="主要种植作物")
    scale: Mapped[Optional[float]] = mapped_column(
        DECIMAL(10, 2), comment="经营规模"
    )
    scale_unit: Mapped[str] = mapped_column(
        String(10), server_default=text("'亩'"), comment="规模单位"
    )
    operation_type: Mapped[Optional[str]] = mapped_column(
        String(30), comment="经营类型"
    )

    # --- Relationship ---
    basic: Mapped["FarmerBasic"] = relationship(
        "FarmerBasic", back_populates="production"
    )


class FarmerLearning(Base):
    """农户学习行为信息表"""
    __tablename__ = "farmer_learning"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True
    )
    farmer_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE")
    )
    course_chapter: Mapped[Optional[str]] = mapped_column(
        String(50), comment="当前学习章节"
    )
    agri_foundation: Mapped[Optional[str]] = mapped_column(
        String(20), comment="农业基础水平"
    )
    # JSONB 字段：存储结构化列表数据
    training_history = Column(
        JSONB, server_default=text("'[]'::jsonb"),
        comment="培训历史记录"
    )
    score_records = Column(
        JSONB, server_default=text("'[]'::jsonb"),
        comment="考试成绩记录"
    )
    weak_topics = Column(
        JSONB, server_default=text("'[]'::jsonb"),
        comment="薄弱知识点"
    )

    # --- Relationship ---
    basic: Mapped["FarmerBasic"] = relationship(
        "FarmerBasic", back_populates="learning_records"
    )


class FarmerProfileResult(Base):
    """农户画像结果表"""
    __tablename__ = "farmer_profile_result"

    farmer_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE"),
        primary_key=True
    )
    experience_level: Mapped[Optional[str]] = mapped_column(
        String(20), comment="经验等级"
    )
    weaknesses = Column(
        JSONB, server_default=text("'[]'::jsonb"),
        comment="薄弱环节"
    )
    focus_topics = Column(
        JSONB, server_default=text("'[]'::jsonb"),
        comment="关注领域"
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP, server_default=text("CURRENT_TIMESTAMP"),
        comment="更新时间"
    )

    # --- Relationship ---
    basic: Mapped["FarmerBasic"] = relationship(
        "FarmerBasic", back_populates="profile_result"
    )