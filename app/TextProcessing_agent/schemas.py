# schemas.py - Pydantic 数据模型定义
"""
TextProcessing Agent 数据模型
定义整个处理流程中使用的数据结构

修改说明:
- 添加 ProcessedArticle.abstract/headings/sections 字段以利用分段结果
- 移除未使用的 original_content 字段
"""
from pydantic import BaseModel, Field
from typing import List, Dict, Optional, Any
from datetime import datetime
from enum import Enum


class StepStatus(str, Enum):
    """步骤执行状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class RawArticle(BaseModel):
    """爬虫输出的原始文章"""
    url: str
    title: str
    content: str
    word_count: int
    overall_score: float
    domain: str
    saved_at: datetime

    class Config:
        extra = "ignore"


class ProcessedArticle(BaseModel):
    """清洗后的文章"""
    id: str
    url: str
    title: str
    content: str  # 清洗后的内容
    domain: str
    tags: List[str] = Field(default_factory=list)
    references: List[str] = Field(default_factory=list)
    # 新增：分段结构信息
    abstract: Optional[str] = None
    headings: List[str] = Field(default_factory=list)
    sections: List[Dict[str, Any]] = Field(default_factory=list)
    # 统计信息
    word_count: int
    original_word_count: int
    quality_score: float
    noise_removed_count: int = 0
    internal_duplicates_removed: int = 0  # 新增：内部重复段落移除数
    processed_at: datetime = Field(default_factory=datetime.now)

    @property
    def compression_ratio(self) -> float:
        """计算压缩比（清洗后/原始）"""
        if self.original_word_count == 0:
            return 0
        return self.word_count / self.original_word_count


class TextChunk(BaseModel):
    """文本块"""
    chunk_id: str
    article_id: str
    title: str
    url: str
    domain: str
    tags: List[str] = Field(default_factory=list)
    text: str
    chunk_index: int
    total_chunks: int
    word_count: int
    # 新增：分块质量指标
    is_valid: bool = True  # 是否为有效分块
    created_at: datetime = Field(default_factory=datetime.now)


class EmbeddedChunk(TextChunk):
    """带向量的文本块"""
    embedding: List[float] = Field(default_factory=list)


class ProcessingResult(BaseModel):
    """处理结果统计"""
    input_count: int = 0
    processed_count: int = 0
    filtered_count: int = 0
    duplicates_removed: int = 0
    internal_duplicates_removed: int = 0  # 新增：内部重复段落
    invalid_chunks_filtered: int = 0  # 新增：无效分块过滤数
    chunks_created: int = 0
    vectors_stored: int = 0
    processing_time: float = 0.0
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)

    def to_report(self) -> str:
        """生成文本报告"""
        return f"""
========== 处理报告 ==========
输入文章数: {self.input_count}
处理成功数: {self.processed_count}
过滤文章数: {self.filtered_count}
去重数量: {self.duplicates_removed}
内部重复移除: {self.internal_duplicates_removed}
生成块数: {self.chunks_created}
无效块过滤: {self.invalid_chunks_filtered}
入库向量数: {self.vectors_stored}
处理耗时: {self.processing_time:.2f} 秒
错误数: {len(self.errors)}
警告数: {len(self.warnings)}
==============================
"""


class ExecutionStep(BaseModel):
    """执行步骤"""
    name: str
    tool: str
    description: str
    parameters: Dict[str, Any] = Field(default_factory=dict)
    status: StepStatus = StepStatus.PENDING
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    duration: float = 0.0


class ExecutionPlan(BaseModel):
    """执行计划"""
    plan_id: str
    created_at: datetime = Field(default_factory=datetime.now)
    steps: List[ExecutionStep] = Field(default_factory=list)
    parameters: Dict[str, Any] = Field(default_factory=dict)
    estimated_time: float = 0.0
    data_stats: Dict[str, Any] = Field(default_factory=dict)

    def get_step_names(self) -> List[str]:
        """获取步骤名称列表"""
        return [step.name for step in self.steps]


class ReflectionResult(BaseModel):
    """反思评估结果"""
    step_name: str
    passed: bool
    score: float = 0.0
    issue: Optional[str] = None
    suggestion: Optional[str] = None
    metrics: Dict[str, Any] = Field(default_factory=dict)


class DataStatistics(BaseModel):
    """数据统计信息"""
    total_count: int = 0
    total_words: int = 0
    avg_word_count: float = 0.0
    min_word_count: int = 0
    max_word_count: int = 0
    domains: List[str] = Field(default_factory=list)
    domain_counts: Dict[str, int] = Field(default_factory=dict)
