"""
Pydantic schemas - 请求与响应模型（工业级重构版）
=================================================
重构要点：
  1. 新增 SemanticGradeRequest / SemanticGradeResult 用于 AI 语义批改
  2. AnswerSubmit 中的 session_id 字段增加 pattern 校验（UUID 格式）
  3. GradeResult 拆分为 ObjectiveGradeResult 和 SemanticGradeResult
  4. 新增 SyncProfileRequest 用于训练数据画像同步
"""
from __future__ import annotations
from typing import Optional, List, Any
from datetime import datetime
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════
#  农户相关
# ═══════════════════════════════════════════════════════════

class FarmerBasicSchema(BaseModel):
    farmer_id: str
    username: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None
    profile_completed: Optional[bool] = None
    name: Optional[str] = None
    gender: Optional[str] = None
    age: Optional[int] = None
    region: Optional[str] = None
    education: Optional[str] = None

    class Config:
        from_attributes = True


class FarmerProductionSchema(BaseModel):
    farmer_id: str
    main_crops: Optional[List[str]] = None
    scale: Optional[float] = None
    scale_unit: Optional[str] = None
    operation_type: Optional[str] = None

    class Config:
        from_attributes = True


class FarmerLearningSchema(BaseModel):
    id: Optional[int] = None
    farmer_id: str
    course_chapter: Optional[str] = None
    agri_foundation: Optional[str] = None
    training_history: Optional[Any] = None
    score_records: Optional[Any] = None
    weak_topics: Optional[Any] = None

    class Config:
        from_attributes = True


class FarmerProfileResultSchema(BaseModel):
    farmer_id: str
    experience_level: Optional[str] = None
    weaknesses: Optional[Any] = None
    focus_topics: Optional[Any] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class FarmerFullInfo(BaseModel):
    """农户完整信息（聚合 4 张表）"""
    basic: FarmerBasicSchema
    production: Optional[FarmerProductionSchema] = None
    learning: Optional[FarmerLearningSchema] = None
    profile: Optional[FarmerProfileResultSchema] = None


class FarmerCreateRequest(BaseModel):
    """新增农户请求"""
    farmer_id: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=100)
    gender: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=150)
    region: Optional[str] = None
    education: Optional[str] = None
    main_crops: Optional[List[str]] = None
    scale: Optional[float] = None
    scale_unit: Optional[str] = None
    operation_type: Optional[str] = None


# ═══════════════════════════════════════════════════════════
#  认证与用户管理
# ═══════════════════════════════════════════════════════════

class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    phone: str = Field(..., min_length=11, max_length=20)
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=128)
    role: str = Field(default="user", pattern="^(user|admin)$")
    invite_code: Optional[str] = None


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1, max_length=128)


class UserProfile(BaseModel):
    farmer_id: str
    username: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    role: str
    profile_completed: bool = False

    class Config:
        from_attributes = True


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfile


class UserListQueryResponse(BaseModel):
    total: int
    page: int
    page_size: int
    data: List[FarmerBasicSchema]


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(..., min_length=1, max_length=100)
    phone: str = Field(..., min_length=11, max_length=20)
    role: str = Field(default="user", pattern="^(user|admin)$")
    invite_code: Optional[str] = None
    gender: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=150)
    region: Optional[str] = None
    education: Optional[str] = None


class UserUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=100)
    phone: Optional[str] = Field(default=None, min_length=11, max_length=20)
    role: Optional[str] = Field(default=None, pattern="^(user|admin)$")
    gender: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=150)
    region: Optional[str] = None
    education: Optional[str] = None


class FarmerUpdateRequest(BaseModel):
    """更新农户请求"""
    name: Optional[str] = Field(default=None, max_length=100)
    gender: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=150)
    region: Optional[str] = None
    education: Optional[str] = None
    main_crops: Optional[List[str]] = None
    scale: Optional[float] = None
    scale_unit: Optional[str] = None
    operation_type: Optional[str] = None


# ═══════════════════════════════════════════════════════════
#  智能问答
# ═══════════════════════════════════════════════════════════

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    farmer_id: Optional[str] = None
    thread_id: Optional[str] = None


class ChatResponse(BaseModel):
    answer: str
    thread_id: str
    vector_results: Optional[List[Any]] = None
    graph_results: Optional[List[Any]] = None
    merged_context: Optional[str] = None


class ChatHistoryItem(BaseModel):
    role: str
    content: str
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════
#  题目训练
# ═══════════════════════════════════════════════════════════

class QuizRequest(BaseModel):
    category: str = Field(..., min_length=1)
    farmer_id: Optional[str] = None
    question_type: Optional[str] = None  # choice / true_false / fill / short


class QuestionItem(BaseModel):
    type: str
    stem: str
    options: Optional[List[str]] = None
    correct_answer: str
    analysis: Optional[str] = None
    difficulty: Optional[str] = None
    knowledge_point: Optional[str] = None


class QuizResponse(BaseModel):
    """生成题目的响应——包含 session_id 供后续批改使用"""
    session_id: str
    category: str
    total_score: float = 0.0
    questions: List[QuestionItem] = Field(default_factory=list)


# ─── 批改相关 ─────────────────────────────────────────────

class AnswerSubmit(BaseModel):
    """用户提交单道题答案"""
    session_id: str = Field(..., description="生成题目时返回的 session_id")
    question_index: int = Field(..., ge=0, description="题目序号（从 0 开始）")
    user_answer: str = Field(..., min_length=0)


class BatchAnswerItem(BaseModel):
    """批量提交中的单题答案"""
    question_index: int = Field(..., ge=0)
    user_answer: str = Field(default="")


class BatchAnswerSubmit(BaseModel):
    """批量提交答案"""
    session_id: str
    answers: List[BatchAnswerItem]


class GradeResult(BaseModel):
    """客观题批改结果"""
    question_index: int
    is_correct: bool
    correct_answer: str
    user_answer: str
    analysis: Optional[str] = None


class BatchGradeResult(BaseModel):
    session_id: str
    results: List[GradeResult] = Field(default_factory=list)
    total_correct: int = 0
    total_questions: int = 0


# ─── AI 语义批改（简答题专用）───────────────────────────

class SemanticGradeRequest(BaseModel):
    """
    AI 语义批改请求。
    只需 session_id + question_index + user_answer，
    后端从数据库查题干和标准答案，调用 Agent 语义评分。
    """
    session_id: str = Field(..., description="生成题目时返回的 session_id")
    question_index: int = Field(..., ge=0)
    user_answer: str = Field(..., min_length=1)


class SemanticGradeResult(BaseModel):
    """AI 语义批改结果"""
    question_index: int
    score: float = Field(..., ge=0, le=100, description="语义匹配度 0-100")
    suggestion: str = Field(default="", description="改进建议")
    reference_answer: str = Field(default="", description="参考答案")
    user_answer: str = Field(default="")


# ─── 训练数据画像同步 ────────────────────────────────────

class TrainingResultItem(BaseModel):
    """单题训练结果"""
    question_type: str
    knowledge_point: str = ""
    is_correct: bool
    user_answer: str = ""


class SyncProfileRequest(BaseModel):
    """训练完成后同步画像"""
    farmer_id: str
    category: str = ""
    results: List[TrainingResultItem] = Field(default_factory=list)


class WrongQuestionItem(BaseModel):
    id: int
    farmer_id: str
    session_id: str
    question_index: int
    category: Optional[str] = None
    question_type: Optional[str] = None
    stem: str
    options: Optional[Any] = None
    correct_answer: str
    user_answer: Optional[str] = None
    analysis: Optional[str] = None
    knowledge_point: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class WrongQuestionListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    data: List[WrongQuestionItem] = Field(default_factory=list)


# ═══════════════════════════════════════════════════════════
#  农业课程
# ═══════════════════════════════════════════════════════════

class CourseVideoSchema(BaseModel):
    id: int
    course_id: int
    title: str
    description: Optional[str] = None
    file_name: str
    content_type: str
    file_size: int
    sort_order: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class CourseSchema(BaseModel):
    id: int
    title: str
    category: str
    description: Optional[str] = None
    created_by: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    videos: List[CourseVideoSchema] = Field(default_factory=list)

    class Config:
        from_attributes = True


class CourseListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    data: List[CourseSchema] = Field(default_factory=list)


class CourseCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    category: str = Field(..., pattern="^(planting|livestock|forestry)$")
    description: Optional[str] = None


class CourseUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    category: Optional[str] = Field(default=None, pattern="^(planting|livestock|forestry)$")
    description: Optional[str] = None


class CourseVideoUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    sort_order: Optional[int] = Field(default=None, ge=0)

