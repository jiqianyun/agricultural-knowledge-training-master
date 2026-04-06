"""
KGBuilding_agent 核心模块（LangGraph 重构版）

架构：使用 langgraph.graph.StateGraph 构建 ReAct 工作流。

图结构：
    START → plan_node → extract_node ──┐
                ▲                       │
                │               ┌───────▼───────┐
                │               │  validate_node │
                │               └───┬───┬───┬───┘
                │                   │   │   │
                │   (invalid &      │   │   │ (invalid &
                │    retries left)  │   │   │  retries exhausted)
                │  ┌────────────────┘   │   └──────────► END (abort)
                │  │                    │
                │  ▼                    │ (valid)
                │  extract_node         │
                │  (+ 自我修正)         ▼
                │               resolve_node → write_node → END
                └───────────────────────┘

变更摘要（v2 — 审查修复）：
- [P1] validate 后新增 "abort" 路径：重试耗尽时直接 END，不写入脏数据
- [P2] Schema 缓存添加线程安全注释
- [P6] Orchestrator 处理 abort 后无 write_result 的情况（标记为 failed）
"""

import time
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List, Literal

from loguru import logger

# LangGraph
from langgraph.graph import StateGraph, START, END

# 异步驱动
from neo4j import AsyncGraphDatabase, AsyncDriver
from openai import AsyncOpenAI

# 数据模型
from schemas import (
    AgentState,
    ChunkData,
    KGExtraction,
    GraphSchema,
    ValidationResult,
    WriteResult,
    ProcessingProgress,
)

# 异步工具
from tools import (
    ToolManager,
    ChunkLoader,
    SchemaQuerier,
    EntityRelationExtractor,
    ExtractionValidator,
    EntityResolver,
    Neo4jWriter,
)

# 配置
from settings import Settings, get_settings


# ============================================================
# LangGraph 节点函数（每个节点接收并返回 AgentState 的部分键）
# ============================================================

def _make_nodes(
    schema_querier: SchemaQuerier,
    extractor: EntityRelationExtractor,
    validator: ExtractionValidator,
    resolver: EntityResolver,
    writer: Neo4jWriter,
    settings: Settings,
):
    """
    工厂函数：基于注入的工具实例构造各 LangGraph 节点。

    返回一组闭包函数，每个函数签名为 async (state: AgentState) -> dict，
    返回值会被 LangGraph 合并回 AgentState。
    """

    # Schema 缓存（跨 chunk 复用，由 write 节点清空）
    # ⚠️ 注意：此缓存基于闭包可变字典，非线程安全，仅适用于串行处理。
    # 若将来改为并发处理多个 chunk，需要替换为 asyncio.Lock + dict 或其他方案。
    _schema_cache: Dict[str, Any] = {"schema": None, "ts": 0.0}
    _schema_ttl = 60.0  # 秒

    # ----------------------------------------------------------------
    # plan_node：获取 Neo4j 中已有的 Schema
    # ----------------------------------------------------------------
    async def plan_node(state: AgentState) -> dict:
        logger.debug("[PLAN] 获取图谱 Schema...")

        now = time.time()
        if (
            _schema_cache["schema"] is not None
            and now - _schema_cache["ts"] < _schema_ttl
        ):
            schema = _schema_cache["schema"]
        else:
            schema = await schema_querier.get_graph_schema()
            _schema_cache["schema"] = schema
            _schema_cache["ts"] = now

        logger.debug(
            f"[PLAN] Schema: {len(schema.labels)} 标签, "
            f"{len(schema.relation_types)} 关系类型"
        )
        return {"schema": schema}

    # ----------------------------------------------------------------
    # extract_node：调用 LLM 抽取实体/关系
    # 若 state 中存在 last_validation_issues，则注入自我修正上下文
    # ----------------------------------------------------------------
    async def extract_node(state: AgentState) -> dict:
        chunk: ChunkData = state["chunk"]
        schema: GraphSchema = state["schema"]
        retry = state.get("retry_count", 0)
        previous_issues = state.get("last_validation_issues", [])

        logger.debug(f"[ACT] 第 {retry + 1} 次抽取 (chunk={chunk.chunk_id})...")

        extraction = await extractor.extract_entities_relations(
            text=chunk.text,
            existing_schema=schema,
            source_title=chunk.title,
            tags=chunk.tags,
            chunk_id=chunk.chunk_id,
            previous_issues=previous_issues if retry > 0 else None,
        )

        logger.debug(
            f"[ACT] 抽取结果: {extraction.node_count} 实体, "
            f"{extraction.relationship_count} 关系"
        )

        return {"extraction": extraction}

    # ----------------------------------------------------------------
    # validate_node：校验 + 清洗
    # ----------------------------------------------------------------
    async def validate_node(state: AgentState) -> dict:
        extraction: KGExtraction = state["extraction"]

        logger.debug("[REFLECT] 校验抽取结果...")
        validation = validator.validate_extraction(extraction)

        updates: dict = {"validation_result": validation}

        if not validation.is_valid:
            updates["retry_count"] = state.get("retry_count", 0) + 1
            updates["last_validation_issues"] = validation.issues
            updates["errors"] = [
                f"校验失败 (retry {updates['retry_count']}): "
                + "; ".join(validation.issues[:3])
            ]
            logger.warning(f"[REFLECT] 校验不通过，问题: {validation.issues[:3]}")
        else:
            # 校验通过，清空修正上下文
            updates["last_validation_issues"] = []

        return updates

    # ----------------------------------------------------------------
    # resolve_node：实体消歧（子图软合并）
    # ----------------------------------------------------------------
    async def resolve_node(state: AgentState) -> dict:
        validation: ValidationResult = state["validation_result"]
        cleaned: KGExtraction = validation.cleaned_data

        if not settings.entity_resolution.enabled or cleaned is None:
            return {"resolved_extraction": cleaned}

        logger.debug("[REFLECT] 执行实体消歧...")
        resolved = await resolver.resolve_entities(cleaned.nodes)

        # 构建名称映射，更新关系中的 source/target
        name_mapping: Dict[str, str] = {}
        for merge in resolved.merges:
            name_mapping[merge.original_name] = merge.merged_to

        if name_mapping:
            for rel in cleaned.relationships:
                if rel.source in name_mapping:
                    rel.source = name_mapping[rel.source]
                if rel.target in name_mapping:
                    rel.target = name_mapping[rel.target]

        # 替换节点列表
        cleaned.nodes = resolved.nodes

        if resolved.merge_count > 0:
            logger.info(f"[REFLECT] 合并了 {resolved.merge_count} 个实体")

        return {"resolved_extraction": cleaned}

    # ----------------------------------------------------------------
    # write_node：写入 Neo4j
    # ----------------------------------------------------------------
    async def write_node(state: AgentState) -> dict:
        chunk: ChunkData = state["chunk"]
        extraction: KGExtraction = state["resolved_extraction"]

        logger.debug("[WRITE] 写入 Neo4j...")

        source_meta = {
            "chunk_id": chunk.chunk_id,
            "article_id": chunk.article_id,
            "title": chunk.title,
            "url": chunk.url,
        }

        result = await writer.write_to_neo4j(extraction, source_meta)

        # 清除 Schema 缓存（新数据已写入）
        _schema_cache["schema"] = None

        logger.info(
            f"[完成] Chunk {chunk.chunk_id}: "
            f"创建 {result.nodes_created} 节点, {result.rels_created} 关系"
        )

        return {"write_result": result}

    return plan_node, extract_node, validate_node, resolve_node, write_node


# ============================================================
# 条件边路由函数
# ============================================================

def _should_retry_or_continue(
    state: AgentState,
) -> Literal["extract", "resolve", "abort"]:
    """
    validate_node 之后的条件路由（P1 修复：新增 abort 路径）：

    - 校验未通过 且 重试次数未超限 → 重新进入 extract_node（自我修正）
    - 校验未通过 且 重试次数已耗尽 → abort（直接 END，不写入脏数据）
    - 校验通过 → 进入 resolve_node
    """
    validation: Optional[ValidationResult] = state.get("validation_result")
    retry_count = state.get("retry_count", 0)
    max_retries = state.get("max_retries", 3)

    if validation and not validation.is_valid:
        if retry_count < max_retries:
            logger.debug(f"[路由] 校验未通过，重试 ({retry_count}/{max_retries})")
            return "extract"
        else:
            logger.error(
                f"[路由] 校验未通过且重试已耗尽 ({retry_count}/{max_retries})，"
                f"放弃该 Chunk"
            )
            return "abort"

    return "resolve"


def _should_skip_empty(state: AgentState) -> Literal["validate", "end"]:
    """
    extract_node 之后判断是否有内容可校验。
    若抽取结果为空节点，直接跳到 END。
    """
    extraction: Optional[KGExtraction] = state.get("extraction")
    if extraction is None or extraction.node_count == 0:
        logger.warning("[路由] 未抽取到任何实体，跳过该 Chunk")
        return "end"
    return "validate"


# ============================================================
# 图构建函数
# ============================================================

def build_kg_graph(
    schema_querier: SchemaQuerier,
    extractor: EntityRelationExtractor,
    validator: ExtractionValidator,
    resolver: EntityResolver,
    writer: Neo4jWriter,
    settings: Settings,
) -> StateGraph:
    """
    构建 LangGraph StateGraph。

    返回已编译的 CompiledGraph，可直接 await graph.ainvoke(state)。
    """

    plan_node, extract_node, validate_node, resolve_node, write_node = _make_nodes(
        schema_querier, extractor, validator, resolver, writer, settings
    )

    # ---- 构建图 ----
    graph = StateGraph(AgentState)

    # 添加节点
    graph.add_node("plan", plan_node)
    graph.add_node("extract", extract_node)
    graph.add_node("validate", validate_node)
    graph.add_node("resolve", resolve_node)
    graph.add_node("write", write_node)

    # 添加边
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "extract")

    # extract → validate（若有实体）或 END（若为空）
    graph.add_conditional_edges(
        "extract",
        _should_skip_empty,
        {"validate": "validate", "end": END},
    )

    # P1 修复：validate → extract（重试）或 resolve（通过）或 END（abort）
    graph.add_conditional_edges(
        "validate",
        _should_retry_or_continue,
        {"extract": "extract", "resolve": "resolve", "abort": END},
    )

    graph.add_edge("resolve", "write")
    graph.add_edge("write", END)

    return graph.compile()


# ============================================================
# 编排器（管理多 Chunk 的批量执行）
# ============================================================

class KGBuildingOrchestrator:
    """
    知识图谱构建编排器。

    职责：
    - 初始化 ToolManager + LangGraph
    - 加载 Chunk 数据
    - 逐个 Chunk 调用 compiled_graph.ainvoke()
    - 管理进度 & 输出报告
    """

    def __init__(self, settings: Settings = None):
        self.settings = settings or get_settings()
        self.logger = logger.bind(module="Orchestrator")

        self.tool_manager: Optional[ToolManager] = None
        self.compiled_graph = None
        self.chunk_loader: Optional[ChunkLoader] = None
        self.progress: Optional[ProcessingProgress] = None

        self.stats = {
            "total_chunks_processed": 0,
            "total_nodes_created": 0,
            "total_rels_created": 0,
            "total_errors": 0,
            "start_time": None,
        }

    def initialize(self):
        """初始化工具管理器、编译 LangGraph。"""
        self.logger.info("初始化 KG 构建编排器...")

        self.settings.ensure_directories()

        self.tool_manager = ToolManager(self.settings)
        self.tool_manager.initialize()

        self.chunk_loader = self.tool_manager.chunk_loader

        # 编译 LangGraph
        self.compiled_graph = build_kg_graph(
            schema_querier=self.tool_manager.schema_querier,
            extractor=self.tool_manager.extractor,
            validator=self.tool_manager.validator,
            resolver=self.tool_manager.resolver,
            writer=self.tool_manager.writer,
            settings=self.settings,
        )

        self.logger.info("编排器初始化完成（LangGraph 已编译）")

    async def run(
        self,
        input_path: str,
        article_ids: List[str] = None,
        resume: bool = True,
    ) -> Dict[str, Any]:
        """异步运行知识图谱构建流程。"""

        self.logger.info(f"开始 KG 构建流程，输入: {input_path}")

        report = {
            "start_time": datetime.now().isoformat(),
            "input_path": input_path,
            "resume": resume,
            "total_chunks": 0,
            "processed_chunks": 0,
            "successful_chunks": 0,
            "failed_chunks": 0,
            "skipped_chunks": 0,
            "aborted_chunks": 0,
            "total_nodes_created": 0,
            "total_rels_created": 0,
            "errors": [],
            "end_time": None,
            "duration_seconds": 0,
        }

        start_time = time.time()

        try:
            chunks, self.progress = self.chunk_loader.load_chunks(
                input_path, article_ids, resume
            )
            report["total_chunks"] = len(chunks)

            if not chunks:
                self.logger.info("没有需要处理的 Chunk")
                return report

            self.logger.info(f"待处理 {len(chunks)} 个 Chunks")

            for i, chunk in enumerate(chunks):
                self.logger.info(
                    f"[{i + 1}/{len(chunks)}] 处理 {chunk.chunk_id}..."
                )

                # 构造初始 AgentState
                initial_state: AgentState = {
                    "chunk": chunk,
                    "retry_count": 0,
                    "max_retries": self.settings.extraction.max_retries,
                    "errors": [],
                    "last_validation_issues": [],
                }

                try:
                    final_state = await self.compiled_graph.ainvoke(initial_state)

                    write_result: Optional[WriteResult] = final_state.get(
                        "write_result"
                    )

                    report["processed_chunks"] += 1

                    if write_result and write_result.success:
                        # 正常写入成功
                        report["successful_chunks"] += 1
                        report["total_nodes_created"] += write_result.nodes_created
                        report["total_rels_created"] += write_result.rels_created
                        self.progress.mark_processed(
                            chunk.chunk_id,
                            write_result.nodes_created,
                            write_result.rels_created,
                        )
                    elif write_result is None:
                        # P1 修复：走了 abort 路径或 empty 路径，没有 write_result
                        # 区分 empty（无实体，属于跳过）和 abort（校验耗尽，属于失败）
                        extraction = final_state.get("extraction")
                        if extraction is None or extraction.node_count == 0:
                            # empty path: 未抽取到任何实体，不算失败
                            report["skipped_chunks"] += 1
                            self.progress.mark_processed(chunk.chunk_id, 0, 0)
                        else:
                            # abort path: 校验耗尽
                            report["aborted_chunks"] += 1
                            report["failed_chunks"] += 1
                            errors_in_state = final_state.get("errors", [])
                            report["errors"].append(
                                {
                                    "chunk_id": chunk.chunk_id,
                                    "errors": errors_in_state
                                    or ["校验重试耗尽，放弃写入"],
                                }
                            )
                            self.progress.mark_failed(chunk.chunk_id)
                    else:
                        # write_result 存在但 success=False
                        report["failed_chunks"] += 1
                        all_errors = (
                            final_state.get("errors", []) + write_result.errors
                        )
                        report["errors"].append(
                            {"chunk_id": chunk.chunk_id, "errors": all_errors}
                        )
                        self.progress.mark_failed(chunk.chunk_id)

                except Exception as e:
                    self.logger.error(f"处理 Chunk {chunk.chunk_id} 异常: {e}")
                    report["failed_chunks"] += 1
                    report["processed_chunks"] += 1
                    report["errors"].append(
                        {"chunk_id": chunk.chunk_id, "errors": [str(e)]}
                    )
                    self.progress.mark_failed(chunk.chunk_id)

                # 定期保存进度
                if (i + 1) % self.settings.processing.batch_size == 0:
                    self.chunk_loader.save_progress(self.progress)

            self.chunk_loader.save_progress(self.progress)

        except Exception as e:
            self.logger.error(f"运行过程中发生异常: {e}")
            report["errors"].append({"error": str(e)})

        finally:
            report["end_time"] = datetime.now().isoformat()
            report["duration_seconds"] = time.time() - start_time

        self._print_report(report)

        if self.settings.processing.save_results:
            self._save_report(report)

        return report

    # ---- 报告输出 ----

    def _print_report(self, report: Dict[str, Any]):
        self.logger.info("=" * 50)
        self.logger.info("KG 构建完成，处理报告：")
        self.logger.info(f"  总 Chunk 数: {report['total_chunks']}")
        self.logger.info(f"  已处理: {report['processed_chunks']}")
        self.logger.info(f"  成功: {report['successful_chunks']}")
        self.logger.info(f"  跳过(空): {report['skipped_chunks']}")
        self.logger.info(f"  放弃(校验耗尽): {report['aborted_chunks']}")
        self.logger.info(f"  失败: {report['failed_chunks']}")
        self.logger.info(f"  创建节点: {report['total_nodes_created']}")
        self.logger.info(f"  创建关系: {report['total_rels_created']}")
        self.logger.info(f"  耗时: {report['duration_seconds']:.2f} 秒")
        self.logger.info("=" * 50)

    def _save_report(self, report: Dict[str, Any]):
        output_dir = self.settings.get_absolute_path(self.settings.paths.output)
        report_file = (
            output_dir / f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        self.logger.info(f"报告已保存: {report_file}")

    async def close(self):
        if self.tool_manager:
            await self.tool_manager.close()
        self.logger.info("编排器已关闭")

    async def __aenter__(self):
        self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()


# ============================================================
# 便捷函数
# ============================================================

async def build_knowledge_graph(
    input_path: str,
    article_ids: List[str] = None,
    resume: bool = True,
    settings: Settings = None,
) -> Dict[str, Any]:
    """
    构建知识图谱的异步便捷函数。

    用法::

        import asyncio
        report = asyncio.run(build_knowledge_graph("data/chunks.jsonl"))
    """
    if settings is None:
        settings = get_settings()

    async with KGBuildingOrchestrator(settings) as orchestrator:
        return await orchestrator.run(input_path, article_ids, resume)


# 导出
__all__ = [
    "build_kg_graph",
    "KGBuildingOrchestrator",
    "build_knowledge_graph",
]
