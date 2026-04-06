"""
KGBuilding_agent 工具模块（LangGraph 重构版 — 全异步）

变更摘要（v3 — 向量消歧升级）：
- [核心] EntityResolver 从 Levenshtein 编辑距离升级为「向量检索 + LLM 语义判别」混合模式
  - Step 0: LRU 内存缓存快查
  - Step 1: Milvus 向量 Top-1 召回
  - Step 2: 阈值分流（>= high → 直接合并 / < low → 新实体 / 中间 → LLM）
  - Step 3: LLM 语义粒度判别（SYNONYM / HIERARCHY / DISTINCT）
- [新增] _get_embedding(): 异步获取文本向量
- [新增] _insert_entity(): 将新实体写入 Milvus（边建图边入库，解决冷启动）
- [新增] _llm_semantic_judge(): LLM 判断两个实体的语义关系
- [保留] 其余工具类（ChunkLoader / SchemaQuerier / Extractor / Validator / Writer）不变
- [保留] v2 全部修复（P0~P3）
"""

import json
import re
import time
from collections import OrderedDict
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional, Set, Tuple, Literal
from loguru import logger

# Neo4j 异步驱动
from neo4j import AsyncGraphDatabase, AsyncDriver

# OpenAI 异步客户端
from openai import AsyncOpenAI

# Milvus
from pymilvus import (
    connections,
    utility,
    Collection,
    CollectionSchema,
    FieldSchema,
    DataType,
)

# 数据模型
from schemas import (
    ChunkData,
    Node,
    Relationship,
    KGExtraction,
    GraphSchema,
    ValidationResult,
    ResolvedNodes,
    EntityMerge,
    WriteResult,
    ProcessingProgress,
    LLMExtractionResponse,
)

# Prompt 模板
from prompts import (
    SYSTEM_PROMPT,
    build_extraction_prompt,
    build_entity_resolution_prompt,
    COMMON_ENTITY_LABELS,
    COMMON_RELATION_TYPES,
)

# 配置
from settings import Settings, get_settings


# ============================================================
# 模块级预编译正则（P2 修复：消除 _write_transaction 内重复编译）
# ============================================================

LABEL_PATTERN = re.compile(r'^[A-Z][a-zA-Z0-9]*$')
"""PascalCase 实体标签正则，例如 Crop、Disease、Pesticide"""

RELATION_PATTERN = re.compile(r'^[A-Z][A-Z0-9_]*$')
"""全大写下划线关系类型正则，例如 TREATS、APPLIED_TO"""


def sanitize_label(label: str) -> str:
    """
    校验并返回合法的 Cypher 标签字符串。

    Raises:
        ValueError: 如果标签不符合 PascalCase 格式
    """
    if not LABEL_PATTERN.match(label):
        raise ValueError(f"标签格式不合规（可能存在注入风险）: {label}")
    return label


def sanitize_relation_type(rel_type: str) -> str:
    """
    校验并返回合法的 Cypher 关系类型字符串。

    Raises:
        ValueError: 如果关系类型不符合全大写下划线格式
    """
    if not RELATION_PATTERN.match(rel_type):
        raise ValueError(f"关系类型格式不合规（可能存在注入风险）: {rel_type}")
    return rel_type


# ============================================================
# 工具基类
# ============================================================

class BaseTool:
    def __init__(self, settings: Settings = None):
        self.settings = settings or get_settings()
        self.logger = logger.bind(tool=self.__class__.__name__)


# ============================================================
# Tool 1: ChunkLoader（同步——仅启动时调用一次）
# ============================================================

class ChunkLoader(BaseTool):
    """
    从 JSONL 文件加载 Chunk 数据，支持断点续传和 article_id 过滤。
    """

    def __init__(self, settings: Settings = None):
        super().__init__(settings)
        self.progress_file = (
            self.settings.get_absolute_path(self.settings.paths.output)
            / self.settings.processing.progress_file
        )

    def load_progress(self) -> ProcessingProgress:
        if self.progress_file.exists():
            try:
                with open(self.progress_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                progress = ProcessingProgress(**data)
                self.logger.info(f"加载进度文件，已处理 {len(progress.processed_chunks)} 个 chunk")
                return progress
            except Exception as e:
                self.logger.warning(f"加载进度文件失败: {e}，将重新开始")
        return ProcessingProgress()

    def save_progress(self, progress: ProcessingProgress) -> None:
        self.progress_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress.model_dump(), f, ensure_ascii=False, indent=2)
        self.logger.debug(f"保存进度文件: {self.progress_file}")

    def load_chunks(
        self,
        jsonl_path: str,
        article_ids: List[str] = None,
        resume: bool = True,
    ) -> Tuple[List[ChunkData], ProcessingProgress]:
        path = Path(jsonl_path)
        if not path.is_absolute():
            path = self.settings.get_absolute_path(jsonl_path)
        if not path.exists():
            raise FileNotFoundError(f"JSONL 文件不存在: {path}")

        progress = self.load_progress() if resume else ProcessingProgress()
        processed_ids = set(progress.processed_chunks)

        chunks: List[ChunkData] = []
        skipped_count = 0
        invalid_count = 0

        with open(path, 'r', encoding='utf-8') as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    chunk = ChunkData(**data)

                    if chunk.chunk_id in processed_ids:
                        skipped_count += 1
                        continue
                    if self.settings.processing.skip_invalid_chunks and not chunk.is_valid:
                        invalid_count += 1
                        continue
                    if article_ids and chunk.article_id not in article_ids:
                        continue

                    chunks.append(chunk)
                except Exception as e:
                    self.logger.warning(f"解析第 {line_num} 行失败: {e}")

        self.logger.info(
            f"加载完成: {len(chunks)} 个待处理, "
            f"跳过 {skipped_count} 个已处理, {invalid_count} 个无效"
        )
        return chunks, progress


# ============================================================
# Tool 2: SchemaQuerier（异步）
# ============================================================

class SchemaQuerier(BaseTool):
    """异步查询 Neo4j 中的图谱 Schema。"""

    def __init__(self, driver: AsyncDriver, settings: Settings = None):
        super().__init__(settings)
        self.driver = driver

    async def get_graph_schema(self) -> GraphSchema:
        labels: List[str] = []
        relation_types: List[str] = []
        label_counts: Dict[str, int] = {}

        try:
            async with self.driver.session(
                database=self.settings.neo4j.database
            ) as session:
                result = await session.run(
                    "CALL db.labels() YIELD label RETURN label"
                )
                records = await result.data()
                labels = [r["label"] for r in records]

                result = await session.run(
                    "CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType"
                )
                records = await result.data()
                relation_types = [r["relationshipType"] for r in records]

                if labels:
                    result = await session.run("""
                        MATCH (n)
                        WITH labels(n) as lbls
                        UNWIND lbls as lbl
                        RETURN lbl as label, count(*) as count
                    """)
                    records = await result.data()
                    for r in records:
                        label_counts[r["label"]] = r["count"]

            schema = GraphSchema(
                labels=labels,
                relation_types=relation_types,
                label_counts=label_counts,
            )
            self.logger.info(
                f"获取 Schema: {len(labels)} 个标签, {len(relation_types)} 个关系类型"
            )
            return schema

        except Exception as e:
            self.logger.error(f"查询 Schema 失败: {e}")
            return GraphSchema()


# ============================================================
# Tool 3: EntityRelationExtractor（异步 LLM 调用）
# ============================================================

class EntityRelationExtractor(BaseTool):
    """使用 AsyncOpenAI 调用 LLM 进行实体/关系抽取。"""

    def __init__(self, llm_client: AsyncOpenAI, settings: Settings = None):
        super().__init__(settings)
        self.client = llm_client

    async def extract_entities_relations(
        self,
        text: str,
        existing_schema: GraphSchema,
        source_title: str = "",
        tags: List[str] = None,
        chunk_id: str = "",
        previous_issues: List[str] = None,
    ) -> KGExtraction:
        if tags is None:
            tags = []

        schema_context = existing_schema.to_prompt_context()

        prompt = build_extraction_prompt(
            text=text,
            schema_context=schema_context,
            source_title=source_title,
            tags=tags,
            few_shot_count=self.settings.extraction.few_shot_count,
            previous_issues=previous_issues,
        )

        try:
            response = await self.client.chat.completions.create(
                model=self.settings.llm.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=self.settings.llm.temperature,
                max_tokens=self.settings.llm.max_tokens,
                response_format=(
                    {"type": "json_object"} if self.settings.llm.json_mode else None
                ),
            )

            content = response.choices[0].message.content
            self.logger.debug(f"LLM 原始响应: {content[:500]}...")

            extraction = self._parse_llm_response(content, chunk_id)
            self.logger.info(
                f"抽取完成: {extraction.node_count} 个实体, "
                f"{extraction.relationship_count} 个关系"
            )
            return extraction

        except Exception as e:
            self.logger.error(f"LLM 调用失败: {e}")
            return KGExtraction(chunk_id=chunk_id)

    def _parse_llm_response(self, content: str, chunk_id: str = "") -> KGExtraction:
        json_match = re.search(r'```json\s*([\s\S]*?)\s*```', content)
        json_str = json_match.group(1) if json_match else content

        try:
            data = json.loads(json_str)
            entities = data.get('entities', data.get('nodes', []))
            relationships = data.get('relationships', data.get('relations', []))

            response = LLMExtractionResponse(
                entities=entities,
                relationships=relationships,
            )
            return response.to_kg_extraction(chunk_id)

        except json.JSONDecodeError as e:
            self.logger.error(f"JSON 解析失败: {e}")
            self.logger.debug(f"原始内容: {json_str[:500]}")
            return KGExtraction(chunk_id=chunk_id)


# ============================================================
# Tool 4: ExtractionValidator（纯计算，无 IO）
# ============================================================

# P3 修复：存活率阈值——当清洗后存活的节点占比低于此值时判定为无效，触发重试
_DEFAULT_SURVIVAL_RATE_THRESHOLD = 0.3


class ExtractionValidator(BaseTool):
    """
    校验和清洗抽取结果（纯 CPU，不涉及 IO）。

    P3 改进：is_valid 不再仅判断「存活节点 > 0」，
    而是同时要求存活率 >= survival_rate_threshold（默认 0.3）。
    """

    def __init__(self, settings: Settings = None):
        super().__init__(settings)
        self.label_mapping = settings.label_mapping if settings else {}
        self.relation_mapping = settings.relation_mapping if settings else {}
        self.survival_rate_threshold = _DEFAULT_SURVIVAL_RATE_THRESHOLD

    def validate_extraction(self, extraction: KGExtraction) -> ValidationResult:
        issues: List[str] = []
        nodes_removed = 0
        rels_removed = 0
        labels_mapped = 0
        original_node_count = len(extraction.nodes)

        # ---- 清洗节点 ----
        valid_nodes: List[Node] = []
        node_names: set = set()

        for node in extraction.nodes:
            if not node.name or node.name.isdigit():
                issues.append(f"跳过无效实体名: '{node.name}'")
                nodes_removed += 1
                continue

            if len(node.name) > 50:
                issues.append(f"实体名过长: '{node.name[:20]}...'")
                node.name = node.name[:50]

            original_label = node.label
            node.label = self._normalize_label(node.label)
            if node.label != original_label:
                labels_mapped += 1
                issues.append(f"标签映射: '{original_label}' → '{node.label}'")

            if not LABEL_PATTERN.match(node.label):
                issues.append(f"标签格式不合规: '{node.label}'，跳过该实体")
                nodes_removed += 1
                continue

            if node.name in node_names:
                issues.append(f"跳过重复实体: '{node.name}'")
                nodes_removed += 1
                continue

            node_names.add(node.name)
            valid_nodes.append(node)

        # ---- 清洗关系 ----
        valid_relationships: List[Relationship] = []
        seen_triples: set = set()

        for rel in extraction.relationships:
            if rel.source not in node_names:
                issues.append(f"关系 source 不存在: '{rel.source}'")
                rels_removed += 1
                continue
            if rel.target not in node_names:
                issues.append(f"关系 target 不存在: '{rel.target}'")
                rels_removed += 1
                continue

            original_type = rel.type
            rel.type = self._normalize_relation_type(rel.type)
            if rel.type != original_type:
                issues.append(f"关系类型映射: '{original_type}' → '{rel.type}'")

            if not RELATION_PATTERN.match(rel.type):
                issues.append(f"关系类型格式不合规: '{rel.type}'，跳过该关系")
                rels_removed += 1
                continue

            triple = (rel.source, rel.type, rel.target)
            if triple in seen_triples:
                issues.append(f"跳过重复关系: {triple}")
                rels_removed += 1
                continue

            seen_triples.add(triple)
            valid_relationships.append(rel)

        cleaned_data = KGExtraction(
            nodes=valid_nodes,
            relationships=valid_relationships,
            chunk_id=extraction.chunk_id,
            extraction_time=extraction.extraction_time,
        )

        # P3 修复：存活率判定
        survived_count = len(valid_nodes)
        if original_node_count > 0:
            survival_rate = survived_count / original_node_count
        else:
            survival_rate = 0.0

        is_valid = (
            survived_count > 0
            and survival_rate >= self.survival_rate_threshold
        )

        if survived_count > 0 and not is_valid:
            issues.append(
                f"存活率过低: {survived_count}/{original_node_count} "
                f"= {survival_rate:.0%} < 阈值 {self.survival_rate_threshold:.0%}"
            )

        result = ValidationResult(
            is_valid=is_valid,
            cleaned_data=cleaned_data,
            issues=issues,
            nodes_removed=nodes_removed,
            relationships_removed=rels_removed,
            labels_mapped=labels_mapped,
        )
        self.logger.info(
            f"校验完成: {survived_count}/{original_node_count} 节点存活 "
            f"(存活率 {survival_rate:.0%}), {len(valid_relationships)} 关系, "
            f"移除 {nodes_removed} 节点, {rels_removed} 关系, "
            f"{'通过' if is_valid else '未通过'}"
        )
        return result

    # ---- 内部工具方法 ----

    def _normalize_label(self, label: str) -> str:
        if label in self.label_mapping:
            return self.label_mapping[label]
        if LABEL_PATTERN.match(label):
            return label
        words = re.split(r'[\s_-]+', label)
        pascal_case = ''.join(word.capitalize() for word in words if word)
        if not pascal_case or not LABEL_PATTERN.match(pascal_case):
            return "Entity"
        return pascal_case

    def _normalize_relation_type(self, rel_type: str) -> str:
        if rel_type in self.relation_mapping:
            return self.relation_mapping[rel_type]
        if RELATION_PATTERN.match(rel_type):
            return rel_type
        normalized = re.sub(r'[\s-]+', '_', rel_type).upper()
        normalized = re.sub(r'_+', '_', normalized).strip('_')
        if not normalized or not RELATION_PATTERN.match(normalized):
            return "RELATED_TO"
        return normalized


# ============================================================
# LRU 缓存（EntityResolver 使用）
# ============================================================

class _LRUCache:
    """
    简单的 LRU 缓存，基于 OrderedDict。
    """

    def __init__(self, maxsize: int = 1000):
        self._data: OrderedDict = OrderedDict()
        self._maxsize = maxsize

    def get(self, key, default=None):
        if key in self._data:
            self._data.move_to_end(key)
            return self._data[key]
        return default

    def put(self, key, value):
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        while len(self._data) > self._maxsize:
            self._data.popitem(last=False)

    def __contains__(self, key):
        return key in self._data

    def clear(self):
        self._data.clear()


# ============================================================
# LLM 语义判别 Prompt（EntityResolver 专用）
# ============================================================

_SEMANTIC_JUDGE_SYSTEM_PROMPT = """你是一个农业知识图谱的实体消歧专家。
你的任务是判断两个实体之间的语义关系，以决定是否应该将它们合并为同一个节点。
请严格按照 JSON 格式输出结果。"""

_SEMANTIC_JUDGE_USER_PROMPT = """请判断以下两个实体的语义关系。

## 实体 A（新抽取）
- 名称：{entity_a_name}
- 类型：{entity_a_label}

## 实体 B（已存在于知识图谱）
- 名称：{entity_b_name}
- 类型：{entity_b_label}

## 向量相似度
{similarity:.4f}

## 判断规则
请从以下三个选项中选择一个：

1. **SYNONYM**（同义词）：两个实体完全等价，指代同一事物 → 【允许合并】
2. **HIERARCHY**（层级/包含关系）：一个是另一个的上位概念或下位概念 → 【拒绝合并】
3. **DISTINCT**（独立实体）：两个实体是不同的事物 → 【拒绝合并】

## Few-Shot 示例
- "马铃薯"(Crop) vs "土豆"(Crop) → SYNONYM（完全等价的别名）
- "番茄"(Crop) vs "西红柿"(Crop) → SYNONYM
- "红富士苹果"(Variety) vs "苹果"(Crop) → HIERARCHY（红富士是苹果的一个品种，不能合并）
- "水稻"(Crop) vs "杂交水稻"(Variety) → HIERARCHY（杂交水稻是水稻的一类）
- "尿素"(Fertilizer) vs "复合肥"(Fertilizer) → DISTINCT（两种不同的肥料）
- "草地贪夜蛾"(Pest) vs "草地螟"(Pest) → DISTINCT（两种不同的害虫）
- "猪瘟"(Disease) vs "非洲猪瘟"(Disease) → HIERARCHY（非洲猪瘟是特定类型）
- "多菌灵"(Pesticide) vs "甲基硫菌灵"(Pesticide) → DISTINCT（两种不同的杀菌剂）

## 输出格式
请仅输出 JSON，不要输出其他内容：
```json
{{
  "relation": "SYNONYM 或 HIERARCHY 或 DISTINCT",
  "confidence": 0.0到1.0之间的置信度,
  "reason": "简短的判断理由"
}}
```"""


# ============================================================
# Tool 5: EntityResolver（v3 — 向量检索 + LLM 语义判别混合模式）
# ============================================================

class EntityResolver(BaseTool):
    """
    异步实体消歧器（v3：Vector-LLM 混合流水线）。

    流水线：
        LRU 缓存 → Milvus 向量 Top-1 召回 → 阈值分流 → LLM 语义判别

    阈值分流策略（以 IP / cosine similarity 为例）：
    - >= high_threshold (0.95)：向量极度相似，直接合并（节省 LLM Token）
    - <  low_threshold  (0.75)：差异大，直接判定为新实体
    - 中间区域 [0.75, 0.95)：交给 LLM 进行 SYNONYM / HIERARCHY / DISTINCT 三分类

    冷启动逻辑：
    - 每个判定为「新实体」的节点，立即插入 Milvus，
      使得后续同一 Batch 内的实体也能被召回。
    """

    def __init__(
        self,
        driver: AsyncDriver,
        llm_client: AsyncOpenAI,
        embedding_client: AsyncOpenAI,
        settings: Settings = None,
    ):
        super().__init__(settings)
        self.driver = driver
        self.llm_client = llm_client
        self.embedding_client = embedding_client

        cache_size = self.settings.entity_resolution.cache_size
        self._cache: _LRUCache = _LRUCache(maxsize=cache_size)

        # Milvus Collection（在 initialize_milvus 中赋值）
        self._collection: Optional[Collection] = None
        self._milvus_available: bool = False

    # ----------------------------------------------------------------
    # Milvus 初始化
    # ----------------------------------------------------------------

    def initialize_milvus(self) -> None:
        """
        连接 Milvus 并初始化 Collection。

        如果连接失败，标记为不可用并降级为「全部视为新实体」模式。
        """
        milvus_cfg = self.settings.milvus
        alias = "kg_resolver"

        try:
            connections.connect(
                alias=alias,
                host=milvus_cfg.host,
                port=milvus_cfg.port,
                timeout=milvus_cfg.timeout,
            )
            self.logger.info(
                f"Milvus 连接成功: {milvus_cfg.host}:{milvus_cfg.port}"
            )
        except Exception as e:
            self.logger.error(f"Milvus 连接失败: {e}，实体消歧将降级运行")
            self._milvus_available = False
            return

        collection_name = milvus_cfg.collection_name

        try:
            if utility.has_collection(collection_name, using=alias):
                self._collection = Collection(
                    name=collection_name, using=alias
                )
                self.logger.info(
                    f"加载已有 Collection: {collection_name}"
                )
            else:
                # 创建 Collection
                fields = [
                    FieldSchema(
                        name="id",
                        dtype=DataType.INT64,
                        is_primary=True,
                        auto_id=True,
                    ),
                    FieldSchema(
                        name="entity_name",
                        dtype=DataType.VARCHAR,
                        max_length=256,
                    ),
                    FieldSchema(
                        name="label",
                        dtype=DataType.VARCHAR,
                        max_length=128,
                    ),
                    FieldSchema(
                        name="vector",
                        dtype=DataType.FLOAT_VECTOR,
                        dim=milvus_cfg.embedding_dimension,
                    ),
                ]
                schema = CollectionSchema(
                    fields=fields,
                    description="KG entity vectors for entity resolution",
                )
                self._collection = Collection(
                    name=collection_name,
                    schema=schema,
                    using=alias,
                )
                self.logger.info(f"创建新 Collection: {collection_name}")

            # 创建或确认索引
            if not self._collection.has_index():
                index_params = {
                    "metric_type": milvus_cfg.metric_type,
                    "index_type": milvus_cfg.index_type,
                    "params": {"nlist": milvus_cfg.nlist},
                }
                self._collection.create_index(
                    field_name="vector",
                    index_params=index_params,
                )
                self.logger.info(
                    f"创建索引: {milvus_cfg.index_type}, "
                    f"metric={milvus_cfg.metric_type}"
                )

            # 加载到内存
            self._collection.load()
            self._milvus_available = True
            self.logger.info("Milvus Collection 已加载到内存")

        except Exception as e:
            self.logger.error(f"Milvus Collection 初始化失败: {e}")
            self._milvus_available = False

    # ----------------------------------------------------------------
    # Embedding 生成
    # ----------------------------------------------------------------

    async def _get_embedding(self, text: str) -> Optional[List[float]]:
        """
        使用 AsyncOpenAI 生成文本向量。

        Args:
            text: 实体名称（或 "名称 [标签]" 的组合文本）

        Returns:
            浮点向量列表，失败返回 None
        """
        try:
            emb_cfg = self.settings.embedding
            response = await self.embedding_client.embeddings.create(
                model=emb_cfg.model,
                input=text,
                dimensions=emb_cfg.dimension,
            )
            return response.data[0].embedding
        except Exception as e:
            self.logger.error(f"获取 Embedding 失败 (text='{text[:30]}'): {e}")
            return None

    # ----------------------------------------------------------------
    # Milvus 检索
    # ----------------------------------------------------------------

    def _search_milvus(
        self,
        vector: List[float],
        top_k: int = 1,
    ) -> List[Dict[str, Any]]:
        """
        在 Milvus 中搜索最相似的实体。

        Returns:
            命中列表，每项包含 entity_name, label, score
        """
        if not self._milvus_available or self._collection is None:
            return []

        milvus_cfg = self.settings.milvus
        try:
            results = self._collection.search(
                data=[vector],
                anns_field="vector",
                param={
                    "metric_type": milvus_cfg.metric_type,
                    "params": {"nprobe": milvus_cfg.nprobe},
                },
                limit=top_k,
                output_fields=["entity_name", "label"],
            )

            hits = []
            for hit in results[0]:
                hits.append({
                    "entity_name": hit.entity.get("entity_name"),
                    "label": hit.entity.get("label"),
                    "score": hit.score,
                })
            return hits

        except Exception as e:
            self.logger.error(f"Milvus 搜索失败: {e}")
            return []

    # ----------------------------------------------------------------
    # Milvus 插入
    # ----------------------------------------------------------------

    def _insert_entity(
        self,
        name: str,
        label: str,
        vector: List[float],
    ) -> bool:
        """
        将新实体写入 Milvus（边建图边入库，解决冷启动问题）。

        Returns:
            是否插入成功
        """
        if not self._milvus_available or self._collection is None:
            return False

        try:
            self._collection.insert([
                [name],      # entity_name
                [label],     # label
                [vector],    # vector
            ])
            # flush 确保后续搜索可见
            self._collection.flush()
            return True
        except Exception as e:
            self.logger.error(f"Milvus 插入失败 (entity='{name}'): {e}")
            return False

    # ----------------------------------------------------------------
    # LLM 语义判别
    # ----------------------------------------------------------------

    async def _llm_semantic_judge(
        self,
        entity_a_name: str,
        entity_a_label: str,
        entity_b_name: str,
        entity_b_label: str,
        similarity: float,
    ) -> Literal["SYNONYM", "HIERARCHY", "DISTINCT"]:
        """
        调用 LLM 判断两个实体的语义关系。

        Returns:
            "SYNONYM" | "HIERARCHY" | "DISTINCT"
            解析失败时保守返回 "DISTINCT"（不合并）
        """
        er_cfg = self.settings.entity_resolution

        prompt = _SEMANTIC_JUDGE_USER_PROMPT.format(
            entity_a_name=entity_a_name,
            entity_a_label=entity_a_label,
            entity_b_name=entity_b_name,
            entity_b_label=entity_b_label,
            similarity=similarity,
        )

        try:
            response = await self.llm_client.chat.completions.create(
                model=self.settings.llm.model,
                messages=[
                    {"role": "system", "content": _SEMANTIC_JUDGE_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=er_cfg.llm_temperature,
                max_tokens=er_cfg.llm_max_tokens,
                response_format=(
                    {"type": "json_object"}
                    if self.settings.llm.json_mode
                    else None
                ),
            )

            content = response.choices[0].message.content

            # 尝试解析 JSON
            json_match = re.search(r'```json\s*([\s\S]*?)\s*```', content)
            json_str = json_match.group(1) if json_match else content

            data = json.loads(json_str)
            relation = data.get("relation", "DISTINCT").upper().strip()

            if relation in ("SYNONYM", "HIERARCHY", "DISTINCT"):
                self.logger.debug(
                    f"LLM 判别: '{entity_a_name}' vs '{entity_b_name}' → "
                    f"{relation} (confidence={data.get('confidence', '?')}, "
                    f"reason={data.get('reason', '?')})"
                )
                return relation
            else:
                self.logger.warning(
                    f"LLM 返回未知关系类型: '{relation}'，保守判定为 DISTINCT"
                )
                return "DISTINCT"

        except json.JSONDecodeError as e:
            self.logger.error(
                f"LLM 语义判别 JSON 解析失败: {e}，保守判定为 DISTINCT"
            )
            return "DISTINCT"
        except Exception as e:
            self.logger.error(
                f"LLM 语义判别调用失败: {e}，保守判定为 DISTINCT"
            )
            return "DISTINCT"

    # ----------------------------------------------------------------
    # 核心消歧逻辑
    # ----------------------------------------------------------------

    async def resolve_entities(
        self,
        nodes: List[Node],
        similarity_threshold: float = None,  # 保留参数签名兼容，但不再使用
    ) -> ResolvedNodes:
        """
        向量 + LLM 混合实体消歧。

        对每个实体执行：
          Step 0: LRU 缓存快查
          Step 1: Embedding → Milvus Top-1 召回
          Step 2: 阈值分流
            Case A (>= high): 直接合并
            Case B (< low):   新实体 → 入库 Milvus
            Case C (中间):    LLM 三分类判别
          Step 3: SYNONYM → 合并；HIERARCHY/DISTINCT → 新实体 → 入库
        """
        if not self.settings.entity_resolution.enabled:
            return ResolvedNodes(nodes=nodes, merge_log=["实体消歧已禁用"])

        er_cfg = self.settings.entity_resolution
        high_threshold = er_cfg.high_threshold
        low_threshold = er_cfg.low_threshold

        resolved_nodes: List[Node] = []
        merge_log: List[str] = []
        merges: List[EntityMerge] = []

        for node in nodes:
            # ---- Step 0: 缓存检查 ----
            cache_key = (node.name, node.label)
            cached = self._cache.get(cache_key)
            if cached is not None:
                if cached != node.name:
                    merge_log.append(f"缓存命中: '{node.name}' → '{cached}'")
                    node.name = cached
                resolved_nodes.append(node)
                continue

            # ---- Step 1: 向量生成 ----
            # 组合 "实体名 [标签]" 提升语义区分度
            embed_text = f"{node.name} [{node.label}]"
            vector = await self._get_embedding(embed_text)

            if vector is None:
                # Embedding 失败，保守视为新实体
                self._cache.put(cache_key, node.name)
                resolved_nodes.append(node)
                merge_log.append(
                    f"Embedding 失败，跳过消歧: '{node.name}'"
                )
                continue

            # ---- Milvus 检索 ----
            if not self._milvus_available:
                # Milvus 不可用，降级为全部视为新实体
                self._cache.put(cache_key, node.name)
                resolved_nodes.append(node)
                continue

            hits = self._search_milvus(vector, top_k=1)

            if not hits:
                # Milvus 为空或无结果 → 新实体
                self._insert_entity(node.name, node.label, vector)
                self._cache.put(cache_key, node.name)
                resolved_nodes.append(node)
                merge_log.append(
                    f"Milvus 无候选，视为新实体: '{node.name}'"
                )
                continue

            best_hit = hits[0]
            score = best_hit["score"]
            candidate_name = best_hit["entity_name"]
            candidate_label = best_hit["label"]

            # ---- Step 2: 阈值分流 ----

            # Case A: 向量极度相似 → 直接合并
            if score >= high_threshold:
                merge_log.append(
                    f"向量高相似度合并: '{node.name}' → '{candidate_name}' "
                    f"(score={score:.4f} >= {high_threshold})"
                )
                merges.append(EntityMerge(
                    original_name=node.name,
                    merged_to=candidate_name,
                    similarity=score,
                    reason=f"向量相似度 {score:.4f} >= 高阈值 {high_threshold}",
                ))
                self._cache.put(cache_key, candidate_name)
                node.name = candidate_name
                resolved_nodes.append(node)
                continue

            # Case B: 向量差异大 → 新实体
            if score < low_threshold:
                self._insert_entity(node.name, node.label, vector)
                self._cache.put(cache_key, node.name)
                resolved_nodes.append(node)
                merge_log.append(
                    f"向量低相似度，判定为新实体: '{node.name}' "
                    f"(score={score:.4f} < {low_threshold})"
                )
                continue

            # ---- Case C: 模糊区域 → LLM 语义判别 (Step 3) ----
            relation = await self._llm_semantic_judge(
                entity_a_name=node.name,
                entity_a_label=node.label,
                entity_b_name=candidate_name,
                entity_b_label=candidate_label,
                similarity=score,
            )

            if relation == "SYNONYM":
                # 同义词 → 合并
                merge_log.append(
                    f"LLM 判定 SYNONYM: '{node.name}' → '{candidate_name}' "
                    f"(score={score:.4f})"
                )
                merges.append(EntityMerge(
                    original_name=node.name,
                    merged_to=candidate_name,
                    similarity=score,
                    reason=f"LLM 判定为同义词 (score={score:.4f})",
                ))
                self._cache.put(cache_key, candidate_name)
                node.name = candidate_name
            else:
                # HIERARCHY 或 DISTINCT → 新实体
                self._insert_entity(node.name, node.label, vector)
                self._cache.put(cache_key, node.name)
                merge_log.append(
                    f"LLM 判定 {relation}: '{node.name}' vs '{candidate_name}' "
                    f"(score={score:.4f})，保留为独立实体"
                )

            resolved_nodes.append(node)

        self.logger.info(
            f"实体消歧完成: 处理 {len(nodes)} 个实体, "
            f"合并 {len(merges)} 个, "
            f"Milvus {'可用' if self._milvus_available else '不可用(降级)'}"
        )
        return ResolvedNodes(
            nodes=resolved_nodes, merge_log=merge_log, merges=merges
        )

    # ----------------------------------------------------------------
    # 缓存管理
    # ----------------------------------------------------------------

    def clear_cache(self):
        """清除内存缓存。"""
        self._cache.clear()

    def close_milvus(self):
        """释放 Milvus 连接。"""
        try:
            if self._collection is not None:
                self._collection.release()
            connections.disconnect(alias="kg_resolver")
            self.logger.info("Milvus 连接已关闭")
        except Exception as e:
            self.logger.warning(f"关闭 Milvus 连接时出错: {e}")


# ============================================================
# Tool 6: Neo4jWriter（异步写入）
# ============================================================

class Neo4jWriter(BaseTool):
    """异步将抽取结果写入 Neo4j。"""

    def __init__(self, driver: AsyncDriver, settings: Settings = None):
        super().__init__(settings)
        self.driver = driver

    async def write_to_neo4j(
        self,
        extraction: KGExtraction,
        source_meta: Dict[str, Any],
    ) -> WriteResult:
        start_time = time.time()
        result = WriteResult(chunk_id=source_meta.get('chunk_id', ''))

        try:
            async with self.driver.session(
                database=self.settings.neo4j.database
            ) as session:
                result = await session.execute_write(
                    self._write_transaction, extraction, source_meta
                )
            result.success = True
        except Exception as e:
            self.logger.error(f"写入 Neo4j 失败: {e}")
            result.success = False
            result.errors.append(str(e))

        result.execution_time = time.time() - start_time
        self.logger.info(result.summary())
        return result

    @staticmethod
    async def _write_transaction(
        tx,
        extraction: KGExtraction,
        source_meta: Dict[str, Any],
    ) -> WriteResult:
        result = WriteResult(chunk_id=source_meta.get('chunk_id', ''))

        # P1 修复：构建 name -> label 映射，用于 MATCH 时附加标签约束
        name_to_label: Dict[str, str] = {}
        for node in extraction.nodes:
            name_to_label[node.name] = node.label

        # -----------------------------------------------------------
        # 1. Source 节点
        # P0 修复：ON CREATE 同时设置 updated_at，使 created_at = updated_at 成立
        # -----------------------------------------------------------
        q_source = """
        MERGE (s:Source {chunk_id: $chunk_id})
        ON CREATE SET
            s.url = $url,
            s.title = $title,
            s.article_id = $article_id,
            s.created_at = datetime(),
            s.updated_at = datetime()
        ON MATCH SET
            s.updated_at = datetime()
        RETURN s.created_at = s.updated_at as is_new
        """
        res = await tx.run(q_source, {
            'chunk_id': source_meta.get('chunk_id', ''),
            'url': source_meta.get('url', ''),
            'title': source_meta.get('title', ''),
            'article_id': source_meta.get('article_id', ''),
        })
        record = await res.single()
        result.source_created = record['is_new'] if record else False

        # -----------------------------------------------------------
        # 2. 实体节点
        # P0 修复：ON CREATE 同时设置 updated_at
        # P1 修复：MENTIONED_IN 的 MATCH 带标签约束
        # -----------------------------------------------------------
        for node in extraction.nodes:
            try:
                safe_label = sanitize_label(node.label)

                q_node = f"""
                MERGE (n:{safe_label} {{name: $name}})
                ON CREATE SET
                    n.created_at = datetime(),
                    n.updated_at = datetime(),
                    n += $properties
                ON MATCH SET
                    n.updated_at = datetime(),
                    n += $properties
                RETURN n.created_at = n.updated_at as is_new
                """
                res = await tx.run(q_node, {
                    'name': node.name,
                    'properties': node.properties,
                })
                rec = await res.single()
                if rec and rec['is_new']:
                    result.nodes_created += 1
                else:
                    result.nodes_updated += 1

                # MENTIONED_IN 溯源关系 —— 带标签约束
                q_mention = f"""
                MATCH (n:{safe_label} {{name: $entity_name}})
                MATCH (s:Source {{chunk_id: $chunk_id}})
                MERGE (n)-[:MENTIONED_IN]->(s)
                """
                await tx.run(q_mention, {
                    'entity_name': node.name,
                    'chunk_id': source_meta.get('chunk_id', ''),
                })
            except Exception as e:
                result.errors.append(f"创建节点 '{node.name}' 失败: {e}")

        # -----------------------------------------------------------
        # 3. 关系
        # P0 修复：ON CREATE 同时设置 updated_at
        # P1 修复：MATCH 时带标签约束（若能找到对应标签）
        # -----------------------------------------------------------
        for rel in extraction.relationships:
            try:
                safe_rel_type = sanitize_relation_type(rel.type)

                source_label = name_to_label.get(rel.source)
                target_label = name_to_label.get(rel.target)

                # 如果能找到标签就带上约束，否则退化为无标签 MATCH
                if source_label and LABEL_PATTERN.match(source_label):
                    source_match = f"(source:{source_label} {{name: $source_name}})"
                else:
                    source_match = "(source {name: $source_name})"

                if target_label and LABEL_PATTERN.match(target_label):
                    target_match = f"(target:{target_label} {{name: $target_name}})"
                else:
                    target_match = "(target {name: $target_name})"

                q_rel = f"""
                MATCH {source_match}
                MATCH {target_match}
                MERGE (source)-[r:{safe_rel_type}]->(target)
                ON CREATE SET
                    r.created_at = datetime(),
                    r.updated_at = datetime(),
                    r += $properties
                ON MATCH SET
                    r.updated_at = datetime(),
                    r += $properties
                RETURN r.created_at = r.updated_at as is_new
                """
                res = await tx.run(q_rel, {
                    'source_name': rel.source,
                    'target_name': rel.target,
                    'properties': rel.properties,
                })
                rec = await res.single()
                if rec and rec['is_new']:
                    result.rels_created += 1
                else:
                    result.rels_updated += 1
            except Exception as e:
                result.errors.append(f"创建关系 '{rel.source}->{rel.target}' 失败: {e}")

        return result


# ============================================================
# 工具管理器（异步生命周期）
# ============================================================

class ToolManager:
    """
    统一管理所有异步工具的生命周期。

    v3 变更：
    - 新增 Embedding AsyncOpenAI 客户端（可独立于 LLM 客户端）
    - EntityResolver 构造时传入 llm_client + embedding_client
    - initialize() 中调用 resolver.initialize_milvus()
    - close() 中调用 resolver.close_milvus()
    """

    def __init__(self, settings: Settings = None):
        self.settings = settings or get_settings()
        self.logger = logger.bind(module="ToolManager")

        self._driver: Optional[AsyncDriver] = None
        self._llm_client: Optional[AsyncOpenAI] = None
        self._embedding_client: Optional[AsyncOpenAI] = None
        self._chunk_loader: Optional[ChunkLoader] = None
        self._schema_querier: Optional[SchemaQuerier] = None
        self._extractor: Optional[EntityRelationExtractor] = None
        self._validator: Optional[ExtractionValidator] = None
        self._resolver: Optional[EntityResolver] = None
        self._writer: Optional[Neo4jWriter] = None

    def initialize(self):
        self.logger.info("初始化工具管理器（异步模式 v3）...")

        # ---- Neo4j ----
        self._driver = AsyncGraphDatabase.driver(
            self.settings.neo4j.uri,
            auth=(self.settings.neo4j.user, self.settings.neo4j.password),
            max_connection_pool_size=self.settings.neo4j.max_connection_pool_size,
        )
        self.logger.info("Neo4j AsyncDriver 初始化完成")

        # ---- LLM Client ----
        self._llm_client = AsyncOpenAI(
            api_key=self.settings.llm.api_key,
            base_url=self.settings.llm.base_url,
            timeout=self.settings.llm.timeout,
        )
        self.logger.info("AsyncOpenAI LLM 客户端初始化完成")

        # ---- Embedding Client ----
        # 如果 Embedding 配置了独立的 base_url / api_key，则使用独立客户端
        # 否则复用 LLM 客户端
        emb_cfg = self.settings.embedding
        if emb_cfg.base_url and emb_cfg.api_key:
            self._embedding_client = AsyncOpenAI(
                api_key=emb_cfg.api_key,
                base_url=emb_cfg.base_url,
                timeout=self.settings.llm.timeout,
            )
            self.logger.info(
                f"Embedding 独立客户端初始化完成 (base_url={emb_cfg.base_url})"
            )
        else:
            self._embedding_client = self._llm_client
            self.logger.info("Embedding 复用 LLM 客户端")

        # ---- 工具实例 ----
        self._chunk_loader = ChunkLoader(self.settings)
        self._schema_querier = SchemaQuerier(self._driver, self.settings)
        self._extractor = EntityRelationExtractor(self._llm_client, self.settings)
        self._validator = ExtractionValidator(self.settings)
        self._resolver = EntityResolver(
            driver=self._driver,
            llm_client=self._llm_client,
            embedding_client=self._embedding_client,
            settings=self.settings,
        )
        self._writer = Neo4jWriter(self._driver, self.settings)

        # ---- Milvus 初始化（EntityResolver 专用）----
        if self.settings.entity_resolution.enabled:
            self._resolver.initialize_milvus()

        self.logger.info("所有工具初始化完成")

    async def close(self):
        if self._resolver:
            self._resolver.close_milvus()
        if self._driver:
            await self._driver.close()
            self.logger.info("Neo4j AsyncDriver 已关闭")

    # ---- 属性访问器 ----

    @property
    def driver(self) -> AsyncDriver:
        if not self._driver:
            raise RuntimeError("工具管理器未初始化，请先调用 initialize()")
        return self._driver

    @property
    def llm_client(self) -> AsyncOpenAI:
        if not self._llm_client:
            raise RuntimeError("工具管理器未初始化")
        return self._llm_client

    @property
    def embedding_client(self) -> AsyncOpenAI:
        if not self._embedding_client:
            raise RuntimeError("工具管理器未初始化")
        return self._embedding_client

    @property
    def chunk_loader(self) -> ChunkLoader:
        if not self._chunk_loader:
            raise RuntimeError("工具管理器未初始化")
        return self._chunk_loader

    @property
    def schema_querier(self) -> SchemaQuerier:
        if not self._schema_querier:
            raise RuntimeError("工具管理器未初始化")
        return self._schema_querier

    @property
    def extractor(self) -> EntityRelationExtractor:
        if not self._extractor:
            raise RuntimeError("工具管理器未初始化")
        return self._extractor

    @property
    def validator(self) -> ExtractionValidator:
        if not self._validator:
            raise RuntimeError("工具管理器未初始化")
        return self._validator

    @property
    def resolver(self) -> EntityResolver:
        if not self._resolver:
            raise RuntimeError("工具管理器未初始化")
        return self._resolver

    @property
    def writer(self) -> Neo4jWriter:
        if not self._writer:
            raise RuntimeError("工具管理器未初始化")
        return self._writer

    async def __aenter__(self):
        self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()


# 导出
__all__ = [
    # 模块级工具
    'LABEL_PATTERN',
    'RELATION_PATTERN',
    'sanitize_label',
    'sanitize_relation_type',
    # 工具类
    'ChunkLoader',
    'SchemaQuerier',
    'EntityRelationExtractor',
    'ExtractionValidator',
    'EntityResolver',
    'Neo4jWriter',
    'ToolManager',
]
