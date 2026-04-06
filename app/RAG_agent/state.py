"""
AgentState 定义 — LangGraph 状态机的核心数据结构

所有节点共享同一份 AgentState，每个节点可读取和修改任意字段。
使用 Annotated[list, add_messages] 让消息自动追加而非覆盖。
"""

from typing import TypedDict, Optional, Literal, Annotated
from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage
from pydantic import BaseModel, Field


# ============================================================
# 嵌套数据模型
# ============================================================

class PlanStep(BaseModel):
    """单个执行计划步骤"""
    step_id: int = Field(description="步骤编号")
    action: str = Field(
        description="动作名称: fetch_profile | search_vector "
                    "| search_graph | generate | reflect"
    )
    description: str = Field(description="步骤描述")
    depends_on: list[int] = Field(
        default_factory=list,
        description="依赖的步骤 ID（空 = 可并行）",
    )
    status: Literal["pending", "running", "done", "failed"] = "pending"


class UserProfile(BaseModel):
    """农户画像"""
    farmer_id: str = ""
    name: str = ""
    region: str = ""              # 地区, e.g. "吉林省长春市"
    crops: list[str] = Field(default_factory=list)
    growth_stage: str = ""        # 当前生长阶段
    soil_type: str = ""           # 土壤类型
    recent_issues: list[str] = Field(default_factory=list)
    weak_topics: list[str] = Field(default_factory=list)


class QuizQuestion(BaseModel):
    """单道题目"""
    type: Literal["choice", "true_false", "fill", "short"] = "choice"
    stem: str = ""
    options: Optional[list[str]] = None
    correct_answer: str = ""
    analysis: str = ""
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    knowledge_point: str = ""


class QuizData(BaseModel):
    """刷题模块完整数据"""
    category: str = ""
    questions: list[QuizQuestion] = Field(default_factory=list)
    user_answers: list[str] = Field(default_factory=list)
    scores: list[dict] = Field(default_factory=list)
    total_score: float = 0.0


class ReflectionResult(BaseModel):
    """反思节点的输出"""
    is_satisfactory: bool = False
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    retry_count: int = 0
    max_retries: int = 2


# ============================================================
# 核心状态类型
# ============================================================

class AgentState(TypedDict):
    """
    RAG Agent 完整状态

    LangGraph 的状态在每个节点间传递，
    每个节点可以读取和修改状态的任意字段。
    """

    # === 核心消息流 ===
    messages: Annotated[list[BaseMessage], add_messages]

    # === 模式标识 ===
    mode: Literal["qa", "quiz", "grading"]

    # === Plan-Execute-Reflect 状态 ===
    plan: list[PlanStep]
    current_step: int

    # === 检索上下文 ===
    query: str
    extracted_keywords: list[str]      # ✅ 新增：从问题中提取的关键词（用于图谱检索）
    vector_results: list[str]          # Milvus Top-K
    graph_results: list[dict]          # Neo4j 实体/关系
    merged_context: str                # 合并后的上下文

    # === 用户画像 ===
    user_profile: Optional[UserProfile]
    farmer_id: str

    # === 生成结果 ===
    answer: str

    # === 刷题数据 ===
    quiz_data: Optional[QuizData]

    # === 反思结果 ===
    reflection: Optional[ReflectionResult]

    # === 错误处理 ===
    error: Optional[str]
