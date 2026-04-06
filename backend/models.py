"""
SQLAlchemy ORM 模型 - 对应 PostgreSQL 表结构（工业级重构版）
===========================================================
重构要点：
  1. FarmerBasic.name 和 FarmerBasic.region 增加数据库索引，加速搜索
  2. 新增复合索引 ix_chat_farmer_thread 优化会话列表查询
  3. 新增复合索引 ix_quiz_session_index 优化批改查询
  4. ChatHistory 增加 farmer_id + created_at 复合索引，加速历史记录分页
  5. 所有时间戳字段统一使用 server_default=func.now()
"""
from sqlalchemy import (
    Column, String, SmallInteger, Numeric, Text, TIMESTAMP,
    ForeignKey, Integer, Boolean, Index,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from backend.database import Base


# ─── 农户基础信息 ─────────────────────────────────────────
class FarmerBasic(Base):
    __tablename__ = "farmer_basic"

    farmer_id = Column(String(50), primary_key=True)
    # 账号信息与农户信息统一存储在同一张表
    username = Column(String(50), unique=True, index=True)
    phone = Column(String(20), unique=True, index=True)
    password_hash = Column(String(255))
    role = Column(String(20), nullable=False, default="user")
    is_deleted = Column(Boolean, nullable=False, default=False)
    profile_completed = Column(Boolean, nullable=False, default=False)
    name = Column(String(100), index=True)       # 新增索引：按姓名搜索
    gender = Column(String(10))
    age = Column(SmallInteger)
    region = Column(String(100), index=True)      # 新增索引：按地区搜索
    education = Column(String(50))
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())

    # 级联关系：删除 FarmerBasic 时自动删除所有关联记录
    production = relationship(
        "FarmerProduction",
        back_populates="farmer",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    learning_records = relationship(
        "FarmerLearning",
        back_populates="farmer",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    profile = relationship(
        "FarmerProfileResult",
        back_populates="farmer",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    chat_messages = relationship(
        "ChatHistory",
        back_populates="farmer",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    quiz_questions = relationship(
        "QuizQuestion",
        back_populates="farmer",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


# ─── 农户生产经营 ─────────────────────────────────────────
class FarmerProduction(Base):
    __tablename__ = "farmer_production"

    farmer_id = Column(
        String(50),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE"),
        primary_key=True,
    )
    main_crops = Column(ARRAY(Text))
    scale = Column(Numeric(10, 2))
    scale_unit = Column(String(20))
    operation_type = Column(String(50))

    farmer = relationship("FarmerBasic", back_populates="production")


# ─── 农户学习记录 ─────────────────────────────────────────
class FarmerLearning(Base):
    __tablename__ = "farmer_learning"

    id = Column(Integer, primary_key=True, autoincrement=True)
    farmer_id = Column(
        String(50),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE"),
        index=True,
    )
    course_chapter = Column(String(200))
    agri_foundation = Column(String(50))
    training_history = Column(JSONB)
    score_records = Column(JSONB)
    weak_topics = Column(JSONB)

    farmer = relationship("FarmerBasic", back_populates="learning_records")


# ─── 农户画像分析结果 ──────────────────────────────────────
class FarmerProfileResult(Base):
    __tablename__ = "farmer_profile_result"

    farmer_id = Column(
        String(50),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE"),
        primary_key=True,
    )
    experience_level = Column(String(50))
    weaknesses = Column(JSONB)
    focus_topics = Column(JSONB)
    updated_at = Column(
        TIMESTAMP,
        server_default=func.now(),
        onupdate=func.now(),
    )

    farmer = relationship("FarmerBasic", back_populates="profile")


# ─── 聊天记录 ─────────────────────────────────────────────
class ChatHistory(Base):
    __tablename__ = "chat_history"
    __table_args__ = (
        # 复合索引：加速 "获取某农户某会话的聊天记录" 查询
        Index("ix_chat_farmer_thread", "farmer_id", "thread_id"),
        # 复合索引：加速 "按时间排序的历史记录" 查询
        Index("ix_chat_farmer_created", "farmer_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    farmer_id = Column(
        String(50),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE"),
    )
    thread_id = Column(String(100), index=True)
    role = Column(String(20))           # "user" / "assistant"
    content = Column(Text)
    meta_info = Column("meta_info", JSONB)
    created_at = Column(TIMESTAMP, server_default=func.now())

    farmer = relationship("FarmerBasic", back_populates="chat_messages")


# ─── 题目持久化 ──────────────────────────────────────────
class QuizQuestion(Base):
    """
    存储 Agent 生成的题目。
    批改时后端从此表查询标准答案，不再依赖前端传入。
    """
    __tablename__ = "quiz_question"
    __table_args__ = (
        # 复合索引：批改时精确定位题目
        Index("ix_quiz_session_index", "session_id", "question_index", unique=True),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    farmer_id = Column(
        String(50),
        ForeignKey("farmer_basic.farmer_id", ondelete="CASCADE"),
        index=True,
    )
    session_id = Column(String(100), index=True)
    question_index = Column(Integer, nullable=False)
    category = Column(String(200))
    question_type = Column(String(20))
    stem = Column(Text, nullable=False)
    options = Column(JSONB)
    correct_answer = Column(Text, nullable=False)
    analysis = Column(Text)
    difficulty = Column(String(20))
    knowledge_point = Column(String(200))
    is_graded = Column(Boolean, default=False)
    user_answer = Column(Text)
    is_correct = Column(Boolean)
    created_at = Column(TIMESTAMP, server_default=func.now())

    farmer = relationship("FarmerBasic", back_populates="quiz_questions")


# ─── 农业课程 ─────────────────────────────────────────────
class Course(Base):
    __tablename__ = "course"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False, index=True)
    category = Column(String(20), nullable=False, index=True)  # planting/livestock/forestry
    description = Column(Text)
    created_by = Column(
        String(50),
        ForeignKey("farmer_basic.farmer_id", ondelete="SET NULL"),
        nullable=True,
    )
    is_deleted = Column(Boolean, nullable=False, default=False)
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())

    videos = relationship(
        "CourseVideo",
        back_populates="course",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


# ─── 课程视频 ─────────────────────────────────────────────
class CourseVideo(Base):
    __tablename__ = "course_video"
    __table_args__ = (
        Index("ix_course_video_course_sort", "course_id", "sort_order"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    course_id = Column(
        Integer,
        ForeignKey("course.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = Column(String(200), nullable=False)
    description = Column(Text)
    file_name = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    content_type = Column(String(100), nullable=False, default="video/mp4")
    file_size = Column(Integer, nullable=False, default=0)
    sort_order = Column(Integer, nullable=False, default=0)
    is_deleted = Column(Boolean, nullable=False, default=False)
    created_at = Column(TIMESTAMP, server_default=func.now())
    updated_at = Column(TIMESTAMP, server_default=func.now(), onupdate=func.now())

    course = relationship("Course", back_populates="videos")

