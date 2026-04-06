"""
KGBuilding_agent 数据模型定义（LangGraph 重构版）

变更摘要：
- 新增 LangGraph 专用的 TypedDict AgentState，使用 operator.add 保留错误历史
- 保留原有 Pydantic 模型用于数据校验和序列化
- 采用开放式本体设计，实体/关系类型均为 str
"""

import operator
from datetime import datetime
from typing import Dict, List, Any, Optional, Annotated, TypedDict
from pydantic import BaseModel, Field, field_validator


# ============================================================
# LangGraph 状态定义（TypedDict）
# ============================================================

class AgentState(TypedDict, total=False):
    """
    LangGraph StateGraph 状态定义。

    使用 TypedDict 而非 Pydantic，以兼容 LangGraph 的 reducer 语义。
    - `errors` 使用 Annotated[list, operator.add] 实现追加式归约，
      保证多次节点写入的错误信息不会丢失。
    """

    # ---- 输入 ----
    chunk: "ChunkData"                          # 当前待处理的文本分块

    # ---- Plan 阶段产出 ----
    schema: "GraphSchema"                       # Neo4j 中已有的图谱 Schema

    # ---- Act 阶段产出 ----
    extraction: Optional["KGExtraction"]        # LLM 抽取的实体/关系

    # ---- Reflect 阶段产出 ----
    validation_result: Optional["ValidationResult"]  # 校验器输出
    resolved_extraction: Optional["KGExtraction"]    # 消歧 + 清洗后的最终抽取结果

    # ---- Write 阶段产出 ----
    write_result: Optional["WriteResult"]       # Neo4j 写入结果

    # ---- 流程控制 ----
    retry_count: int                            # 当前重试次数（validate→extract 循环）
    max_retries: int                            # 最大重试次数
    errors: Annotated[list, operator.add]       # 追加式错误列表，跨节点累积

    # ---- 自我修正上下文 ----
    last_validation_issues: List[str]           # 上一轮校验失败的具体问题，注入 extract prompt


# ============================================================
# 输入数据模型（来自 TextProcessing_agent 的 JSONL）
# ============================================================

class ChunkData(BaseModel):
    """
    文本分块数据模型
    对应 TextProcessing_agent 输出的 JSONL 中的一行
    """
    chunk_id: str = Field(..., description="分块唯一标识符，格式如 article_0000_chunk_002")
    article_id: str = Field(..., description="所属文章的标识符")
    title: str = Field(..., description="文章标题")
    url: str = Field(default="", description="原始文章 URL")
    domain: str = Field(default="", description="来源域名")
    tags: List[str] = Field(default_factory=list, description="文章标签列表")
    text: str = Field(..., description="分块文本内容")
    chunk_index: int = Field(..., description="分块在文章中的索引（从 0 开始）")
    total_chunks: int = Field(..., description="文章的总分块数")
    word_count: int = Field(default=0, description="分块字数")
    is_valid: bool = Field(default=True, description="分块是否有效")
    created_at: Optional[str] = Field(default=None, description="创建时间")

    @field_validator('chunk_id', 'article_id', 'text')
    @classmethod
    def not_empty(cls, v: str, info) -> str:
        if not v or not v.strip():
            raise ValueError(f"{info.field_name} 不能为空")
        return v.strip()


# ============================================================
# 知识图谱抽取模型
# ============================================================

class Node(BaseModel):
    """
    知识图谱节点（实体）
    """
    name: str = Field(..., description="实体名称，应简洁、去修饰词")
    label: str = Field(..., description="实体类型标签，PascalCase 英文")
    properties: Dict[str, Any] = Field(default_factory=dict, description="实体属性")
    source_chunk_id: str = Field(default="", description="来源分块 ID")

    @field_validator('name')
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("实体名称不能为空")
        v = v.strip()
        if len(v) > 100:
            raise ValueError("实体名称不能超过 100 个字符")
        return v

    @field_validator('label')
    @classmethod
    def validate_label(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("实体标签不能为空")
        return v.strip()

    def __hash__(self):
        return hash((self.name, self.label))

    def __eq__(self, other):
        if isinstance(other, Node):
            return self.name == other.name and self.label == other.label
        return False


class Relationship(BaseModel):
    """
    知识图谱关系（三元组）
    """
    source: str = Field(..., description="源实体名称")
    target: str = Field(..., description="目标实体名称")
    type: str = Field(..., description="关系类型，全大写下划线命名")
    properties: Dict[str, Any] = Field(default_factory=dict, description="关系属性")
    source_chunk_id: str = Field(default="", description="来源分块 ID")

    @field_validator('source', 'target')
    @classmethod
    def not_empty(cls, v: str, info) -> str:
        if not v or not v.strip():
            raise ValueError(f"{info.field_name} 不能为空")
        return v.strip()

    @field_validator('type')
    @classmethod
    def validate_type(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("关系类型不能为空")
        return v.strip()

    def __hash__(self):
        return hash((self.source, self.target, self.type))

    def __eq__(self, other):
        if isinstance(other, Relationship):
            return (
                self.source == other.source
                and self.target == other.target
                and self.type == other.type
            )
        return False

    def to_tuple(self) -> tuple:
        return (self.source, self.type, self.target)


class KGExtraction(BaseModel):
    """
    知识图谱抽取结果
    """
    nodes: List[Node] = Field(default_factory=list)
    relationships: List[Relationship] = Field(default_factory=list)
    chunk_id: str = Field(default="")
    extraction_time: Optional[str] = Field(default=None)

    def get_node_names(self) -> set:
        return {node.name for node in self.nodes}

    def get_node_by_name(self, name: str) -> Optional[Node]:
        for node in self.nodes:
            if node.name == name:
                return node
        return None

    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def relationship_count(self) -> int:
        return len(self.relationships)

    def summary(self) -> str:
        labels = set(n.label for n in self.nodes)
        rel_types = set(r.type for r in self.relationships)
        return (
            f"抽取结果: {self.node_count} 个实体, {self.relationship_count} 个关系 | "
            f"实体类型: {labels} | 关系类型: {rel_types}"
        )


# ============================================================
# 图谱 Schema 模型
# ============================================================

class GraphSchema(BaseModel):
    """
    知识图谱 Schema（本体结构）
    """
    labels: List[str] = Field(default_factory=list)
    relation_types: List[str] = Field(default_factory=list)
    label_counts: Dict[str, int] = Field(default_factory=dict)

    def is_empty(self) -> bool:
        return len(self.labels) == 0 and len(self.relation_types) == 0

    def has_label(self, label: str) -> bool:
        return label in self.labels

    def has_relation_type(self, rel_type: str) -> bool:
        return rel_type in self.relation_types

    def to_prompt_context(self) -> str:
        if self.is_empty():
            return "当前数据库中没有已存在的标签，你可以创建新的标签。"

        lines = ["当前数据库中已有的标签和关系类型："]
        if self.labels:
            sorted_labels = sorted(
                self.labels,
                key=lambda x: self.label_counts.get(x, 0),
                reverse=True,
            )
            label_info = [
                f"{l}({self.label_counts.get(l, 0)})" for l in sorted_labels[:20]
            ]
            lines.append(f"- 实体标签: {', '.join(label_info)}")
        if self.relation_types:
            lines.append(f"- 关系类型: {', '.join(self.relation_types[:20])}")
        lines.append("请优先使用以上已有的标签和关系类型，保持图谱一致性。")
        return "\n".join(lines)


# ============================================================
# 校验结果模型
# ============================================================

class ValidationResult(BaseModel):
    is_valid: bool = Field(..., description="校验是否通过")
    cleaned_data: Optional[KGExtraction] = Field(default=None)
    issues: List[str] = Field(default_factory=list)
    nodes_removed: int = Field(default=0)
    relationships_removed: int = Field(default=0)
    labels_mapped: int = Field(default=0)


# ============================================================
# 实体消歧结果模型
# ============================================================

class EntityMerge(BaseModel):
    original_name: str = Field(...)
    merged_to: str = Field(...)
    similarity: float = Field(...)
    reason: str = Field(default="")


class ResolvedNodes(BaseModel):
    nodes: List[Node] = Field(default_factory=list)
    merge_log: List[str] = Field(default_factory=list)
    merges: List[EntityMerge] = Field(default_factory=list)

    @property
    def merge_count(self) -> int:
        return len(self.merges)


# ============================================================
# 写入结果模型
# ============================================================

class WriteResult(BaseModel):
    success: bool = Field(default=True)
    nodes_created: int = Field(default=0)
    nodes_updated: int = Field(default=0)
    rels_created: int = Field(default=0)
    rels_updated: int = Field(default=0)
    source_created: bool = Field(default=False)
    errors: List[str] = Field(default_factory=list)
    chunk_id: str = Field(default="")
    execution_time: float = Field(default=0.0)

    def summary(self) -> str:
        if self.success:
            return (
                f"写入成功: 创建 {self.nodes_created} 节点, "
                f"更新 {self.nodes_updated} 节点, "
                f"创建 {self.rels_created} 关系"
            )
        return f"写入失败: {'; '.join(self.errors)}"


# ============================================================
# 处理进度模型
# ============================================================

class ProcessingProgress(BaseModel):
    processed_chunks: List[str] = Field(default_factory=list)
    failed_chunks: List[str] = Field(default_factory=list)
    last_updated: str = Field(
        default_factory=lambda: datetime.now().isoformat(),
    )
    total_nodes_created: int = Field(default=0)
    total_rels_created: int = Field(default=0)

    def is_processed(self, chunk_id: str) -> bool:
        return chunk_id in self.processed_chunks

    def mark_processed(self, chunk_id: str, nodes: int = 0, rels: int = 0):
        if chunk_id not in self.processed_chunks:
            self.processed_chunks.append(chunk_id)
        self.total_nodes_created += nodes
        self.total_rels_created += rels
        self.last_updated = datetime.now().isoformat()

    def mark_failed(self, chunk_id: str):
        if chunk_id not in self.failed_chunks:
            self.failed_chunks.append(chunk_id)
        self.last_updated = datetime.now().isoformat()


# ============================================================
# LLM 响应解析模型
# ============================================================

class LLMExtractionResponse(BaseModel):
    entities: List[Dict[str, Any]] = Field(default_factory=list)
    relationships: List[Dict[str, Any]] = Field(default_factory=list)

    def to_kg_extraction(self, chunk_id: str = "") -> KGExtraction:
        nodes = []
        for entity in self.entities:
            try:
                node = Node(
                    name=entity.get('name', ''),
                    label=entity.get('label', 'Unknown'),
                    properties=entity.get('properties', {}),
                    source_chunk_id=chunk_id,
                )
                nodes.append(node)
            except Exception:
                continue

        relationships = []
        for rel in self.relationships:
            try:
                relationship = Relationship(
                    source=rel.get('source', ''),
                    target=rel.get('target', ''),
                    type=rel.get('type', 'RELATED_TO'),
                    properties=rel.get('properties', {}),
                    source_chunk_id=chunk_id,
                )
                relationships.append(relationship)
            except Exception:
                continue

        return KGExtraction(
            nodes=nodes,
            relationships=relationships,
            chunk_id=chunk_id,
            extraction_time=datetime.now().isoformat(),
        )


# 导出
__all__ = [
    # LangGraph 状态
    'AgentState',
    # Pydantic 模型
    'ChunkData',
    'Node',
    'Relationship',
    'KGExtraction',
    'GraphSchema',
    'ValidationResult',
    'EntityMerge',
    'ResolvedNodes',
    'WriteResult',
    'ProcessingProgress',
    'LLMExtractionResponse',
]
