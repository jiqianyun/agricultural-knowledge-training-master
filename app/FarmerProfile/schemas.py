"""
schemas.py - Pydantic 数据校验模型
定义 API 层的请求/响应数据结构，
确保类型安全和数据验证。
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Any
from datetime import datetime


# ========================
# 请求模型 (Input)
# ========================

class FarmerCreate(BaseModel):
    """农户注册请求模型"""
    farmer_id: str = Field(..., max_length=32, description="农户ID")
    name: str = Field(..., max_length=50, description="姓名")
    gender: Optional[str] = Field(None, max_length=4, description="性别")
    age: Optional[int] = Field(None, ge=0, le=120, description="年龄")
    region: Optional[str] = Field(None, max_length=100, description="地区")
    education: Optional[str] = Field(None, max_length=20, description="学历")

    model_config = {"json_schema_extra": {
        "examples": [{
            "farmer_id": "F001",
            "name": "张三",
            "gender": "男",
            "age": 45,
            "region": "河南省郑州市",
            "education": "高中"
        }]
    }}


class ProductionUpdate(BaseModel):
    """生产信息更新请求模型（Upsert 语义）"""
    main_crops: Optional[List[str]] = Field(
        None, description="主要种植作物列表"
    )
    scale: Optional[float] = Field(
        None, ge=0, description="经营规模数值"
    )
    scale_unit: str = Field(
        default="亩", max_length=10, description="规模单位"
    )
    operation_type: Optional[str] = Field(
        None, max_length=30, description="经营类型"
    )


class TrainingRecordInput(BaseModel):
    """单条培训记录"""
    course: str = Field(..., description="课程名称")
    date: str = Field(..., description="培训日期")
    duration: str = Field(..., description="培训时长")


class ScoreRecordInput(BaseModel):
    """单条考试成绩"""
    subject: str = Field(..., description="科目")
    score: float = Field(..., ge=0, le=100, description="分数")
    date: str = Field(..., description="考试日期")


class LearningUpdate(BaseModel):
    """学习行为更新请求模型"""
    course_chapter: Optional[str] = None
    agri_foundation: Optional[str] = None
    new_training: Optional[TrainingRecordInput] = Field(
        None, description="新增的培训记录（追加）"
    )
    new_score: Optional[ScoreRecordInput] = Field(
        None, description="新增的考试成绩（追加）"
    )
    add_weak_topics: Optional[List[str]] = Field(
        None, description="新增的薄弱知识点（追加）"
    )


# ========================
# 响应模型 (Output)
# ========================

class ProductionInfo(BaseModel):
    """生产信息响应"""
    main_crops: List[str] = []
    scale: Optional[float] = None
    scale_unit: str = "亩"
    operation_type: Optional[str] = None
    model_config = {"from_attributes": True}


class LearningInfo(BaseModel):
    """学习信息响应"""
    course_chapter: Optional[str] = None
    agri_foundation: Optional[str] = None
    training_history: List[Any] = []
    score_records: List[Any] = []
    weak_topics: List[Any] = []
    model_config = {"from_attributes": True}


class ProfileResultInfo(BaseModel):
    """画像结果响应"""
    experience_level: Optional[str] = None
    weaknesses: List[Any] = []
    focus_topics: List[Any] = []
    updated_at: Optional[datetime] = None
    model_config = {"from_attributes": True}


class FarmerContext(BaseModel):
    """
    农户完整上下文（聚合响应模型）
    用于向其他智能体输出用户画像信息。
    """
    farmer_id: str
    name: str
    gender: Optional[str] = None
    age: Optional[int] = None
    region: Optional[str] = None
    education: Optional[str] = None
    production: Optional[ProductionInfo] = None
    learning: Optional[LearningInfo] = None
    profile_result: Optional[ProfileResultInfo] = None

    model_config = {"from_attributes": True}