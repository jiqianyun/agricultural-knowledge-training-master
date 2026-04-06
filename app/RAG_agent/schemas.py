"""
Pydantic 数据模型 — 用于 LLM 结构化输出约束

配合 ChatOpenAI.with_structured_output() 使用，
确保 LLM 输出严格符合 JSON Schema。

✅ 修复：LLM 生成判断题时 correct_answer 可能返回 bool 类型（true/false），
   添加 field_validator 自动转为字符串，避免 Pydantic 校验报错。
"""

from typing import Optional, Literal, Any
from pydantic import BaseModel, Field, field_validator, model_validator


# ============================================================
# 执行计划
# ============================================================

class PlanStep(BaseModel):
    """单个执行步骤"""
    step_id: int = Field(description="步骤编号")
    action: Literal[
        "fetch_profile", "search_vector",
        "search_graph", "generate", "reflect",
    ] = Field(description="动作")
    description: str = Field(description="步骤描述")
    depends_on: list[int] = Field(
        default_factory=list,
        description="依赖步骤 ID",
    )

    # ✅ 新增验证器：自动将 null 转换为 []
    @field_validator("depends_on", mode="before")
    @classmethod
    def set_empty_list_if_none(cls, v: Any) -> Any:
        if v is None:
            return []
        if isinstance(v, list):
            # 过滤掉空字符串和无法转为 int 的值
            cleaned = []
            for item in v:
                if item is None or item == "":
                    continue
                try:
                    cleaned.append(int(item))
                except (ValueError, TypeError):
                    continue
            return cleaned
        return v


class ExecutionPlan(BaseModel):
    """完整执行计划"""
    mode: Literal["qa", "quiz", "grading"] = Field(
        description="运行模式"
    )
    plan: list[PlanStep] = Field(description="步骤列表")
    reasoning: str = Field(description="推理过程")


# ============================================================
# 关键词提取（用于知识图谱检索）
# ============================================================

class KeywordExtractionOutput(BaseModel):
    """从用户问题中提取的关键实体/关键词，用于知识图谱检索"""
    keywords: list[str] = Field(
        default_factory=list,
        description="提取的关键词列表，每个关键词应是简短的实体名称，"
                    "例如：['鸡', '不采食', '产蛋下降', '新城疫', '禽流感']"
    )

    # ✅ 兼容 LLM 返回中文字段名 {"关键词": [...]} 的情况
    @model_validator(mode="before")
    @classmethod
    def map_chinese_field(cls, data: Any) -> Any:
        if isinstance(data, dict):
            # 如果有 "关键词" 但没有 "keywords"，自动映射
            if "关键词" in data and "keywords" not in data:
                data["keywords"] = data.pop("关键词")
            # # 如果有 "提取结果" 但没有 "keywords"
            # if "提取结果" in data and "keywords" not in data:
            #     data["keywords"] = data.pop("提取结果")
        return data


# ============================================================
# 题目
# ============================================================

class QuizQuestionSchema(BaseModel):
    """单道题目"""
    type: Literal[
        "choice", "true_false", "fill", "short"
    ] = Field(description="题型")
    stem: str = Field(description="题干")
    options: Optional[list[str]] = Field(
        default=None,
        description="选项（选择/判断题需要）",
    )
    correct_answer: str = Field(description="标准答案")
    analysis: str = Field(description="解析")
    difficulty: Literal["easy", "medium", "hard"] = Field(
        default="medium",
        description="难度",
    )
    knowledge_point: str = Field(
        default="", description="知识点"
    )

    # ✅ 修复：LLM 生成判断题时 correct_answer 可能返回 bool（true/false）
    #    或者返回数字（如 1、0），统一转为字符串
    @field_validator("correct_answer", mode="before")
    @classmethod
    def coerce_correct_answer_to_str(cls, v: Any) -> str:
        if isinstance(v, bool):
            return "正确" if v else "错误"
        if v is None:
            return ""
        return str(v)

    # ✅ 防御：analysis 和 knowledge_point 也可能被 LLM 返回非字符串类型
    @field_validator("analysis", "knowledge_point", mode="before")
    @classmethod
    def coerce_str_fields(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v)


class QuizGenerationOutput(BaseModel):
    """出题输出"""
    questions: list[QuizQuestionSchema] = Field(
        description="题目列表"
    )


# ============================================================
# 评分
# ============================================================

class GradingResult(BaseModel):
    """单题评分"""
    score: float = Field(ge=0, le=10, description="得分")
    max_score: float = Field(default=10, description="满分")
    is_correct: bool = Field(description="是否正确")
    feedback: str = Field(description="评分反馈")
    key_points_hit: list[str] = Field(
        default_factory=list, description="命中要点"
    )
    key_points_missed: list[str] = Field(
        default_factory=list, description="遗漏要点"
    )

    # ✅ 防御：feedback 可能被 LLM 返回非字符串
    @field_validator("feedback", mode="before")
    @classmethod
    def coerce_feedback_to_str(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v)


class BatchGradingResult(BaseModel):
    """批量评分"""
    results: list[GradingResult]
    total_score: float
    total_max_score: float
    accuracy_rate: float = Field(ge=0, le=1)
    summary: str


# ============================================================
# 反思
# ============================================================

class ReflectionOutput(BaseModel):
    """反思结构化输出"""
    is_satisfactory: bool = Field(
        description="结果是否满意"
    )
    issues: list[str] = Field(
        default_factory=list, description="问题"
    )
    suggestions: list[str] = Field(
        default_factory=list, description="建议"
    )


# ============================================================
# 对话
# ============================================================

class ConversationTurn(BaseModel):
    """单轮对话"""
    role: Literal["user", "assistant", "system"]
    content: str
    metadata: Optional[dict] = None
