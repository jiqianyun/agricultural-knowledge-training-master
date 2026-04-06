# planner.py - 规划器
"""
TextProcessing Agent 规划器
负责分析输入数据并生成执行计划

修改说明:
- 使用 quick_statistics 采样分析，避免重复加载完整数据
- 新增内部去重步骤 (remove_internal_duplicates)
- 共享 DataLoaderTool 实例
"""
import json
import uuid
from datetime import datetime
from typing import Optional, Dict, Any
from pathlib import Path
from loguru import logger

from settings import settings
from schemas import ExecutionPlan, ExecutionStep, DataStatistics, StepStatus
from tools import DataLoaderTool


class Planner:
    """
    规划器
    分析输入数据的规模和特征，制定清洗和处理的执行计划
    """

    # 默认处理步骤（新增内部去重）
    DEFAULT_STEPS = [
        ("load_data", "data_loader", "加载 JSONL 数据"),
        ("normalize", "text_normalize", "文本规范化"),
        ("remove_noise", "noise_removal", "去除噪声"),
        ("remove_internal_duplicates", "internal_dedup", "移除内部重复段落"),  # 新增
        ("filter_quality", "content_filter", "内容质量过滤"),
        ("deduplicate", "deduplication", "文章去重"),
        ("extract_refs", "reference_extractor", "提取参考文献"),
        ("segment", "text_segmentation", "文本分段"),
        ("tag", "tagging", "自动打标签"),
        ("chunk", "chunking", "智能分块"),
        ("embed", "embedding", "文本向量化"),
        ("store", "milvus_store", "存入向量库"),
    ]

    def __init__(self, use_llm: bool = None):
        """
        初始化规划器

        Args:
            use_llm: 是否使用 LLM 辅助规划
        """
        self.use_llm = use_llm if use_llm is not None else settings.enable_llm_planning
        self.data_loader = DataLoaderTool()  # 创建共享实例

    def create_plan(self, input_path: Path) -> ExecutionPlan:
        """
        创建执行计划

        Args:
            input_path: 输入文件/目录路径

        Returns:
            执行计划
        """
        logger.info("开始创建执行计划...")

        # 1. 使用快速采样统计（不完整加载数据）
        data_stats = self.data_loader.quick_statistics(input_path, sample_size=50)

        logger.info(f"数据统计: 共 {data_stats.total_count} 篇文章（采样分析）")
        logger.info(f"  平均字数: {data_stats.avg_word_count:.0f}")
        logger.info(f"  来源域名: {data_stats.domains}")

        # 2. 根据数据特征调整参数
        parameters = self._determine_parameters(data_stats)

        # 3. 生成执行步骤
        steps = self._generate_steps(data_stats, parameters)

        # 4. 估算处理时间
        estimated_time = self._estimate_time(data_stats)

        # 5. 创建计划
        plan = ExecutionPlan(
            plan_id=str(uuid.uuid4())[:8],
            steps=steps,
            parameters=parameters,
            estimated_time=estimated_time,
            data_stats=data_stats.model_dump()
        )

        logger.info(f"执行计划创建完成: {len(steps)} 个步骤")
        logger.info(f"预估处理时间: {estimated_time:.1f} 秒")

        return plan

    def get_data_loader(self) -> DataLoaderTool:
        """
        获取共享的 DataLoaderTool 实例
        用于传递给 Executor 复用
        
        Returns:
            DataLoaderTool 实例
        """
        return self.data_loader

    def _determine_parameters(self, stats: DataStatistics) -> Dict[str, Any]:
        """根据数据特征确定参数"""
        params = {
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "min_content_length": settings.min_content_length,
            "similarity_threshold": settings.similarity_threshold,
        }

        # 根据平均字数调整分块大小
        if stats.avg_word_count > 3000:
            params["chunk_size"] = 768
            params["chunk_overlap"] = 100
        elif stats.avg_word_count < 500:
            params["chunk_size"] = 256
            params["chunk_overlap"] = 30

        # 如果文章数量多，提高去重阈值以加快速度
        if stats.total_count > 1000:
            params["similarity_threshold"] = 0.9

        return params

    def _generate_steps(self, stats: DataStatistics, params: Dict) -> list[ExecutionStep]:
        """生成执行步骤"""
        steps = []

        for name, tool, description in self.DEFAULT_STEPS:
            step = ExecutionStep(
                name=name,
                tool=tool,
                description=description,
                parameters=params.copy(),
                status=StepStatus.PENDING
            )
            steps.append(step)

        return steps

    def _estimate_time(self, stats: DataStatistics) -> float:
        """估算处理时间（秒）"""
        base_time = 5  # 基础时间
        per_article = 0.5  # 每篇文章处理时间
        embedding_time = 0.1  # 每篇文章向量化时间（本地模型）

        if settings.embedding_type == "api":
            embedding_time = 0.3  # API 调用较慢

        total = base_time + stats.total_count * (per_article + embedding_time)
        return total

    def adjust_strategy(self, step_name: str, suggestion: str) -> Dict[str, Any]:
        """
        根据反思结果调整策略

        Args:
            step_name: 步骤名称
            suggestion: 改进建议

        Returns:
            调整后的参数
        """
        logger.info(f"调整策略 [{step_name}]: {suggestion}")

        adjusted_params = {}

        # 根据建议调整参数
        if "降低阈值" in suggestion or "lower threshold" in suggestion.lower():
            adjusted_params["similarity_threshold"] = settings.similarity_threshold - 0.1

        if "增大分块" in suggestion or "larger chunk" in suggestion.lower():
            adjusted_params["chunk_size"] = settings.chunk_size + 256

        if "减小分块" in suggestion or "smaller chunk" in suggestion.lower():
            adjusted_params["chunk_size"] = max(128, settings.chunk_size - 128)

        return adjusted_params

    def _llm_planning(self, stats: DataStatistics) -> Optional[Dict]:
        """使用 LLM 辅助规划（可选）"""
        if not self.use_llm or not settings.llm_api_key:
            return None

        try:
            from openai import OpenAI
            from prompts import PLANNER_SYSTEM_PROMPT, PLANNER_USER_PROMPT

            client = OpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url
            )

            response = client.chat.completions.create(
                model=settings.llm_model_name,
                messages=[
                    {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                    {"role": "user", "content": PLANNER_USER_PROMPT.format(
                        total_count=stats.total_count,
                        avg_word_count=stats.avg_word_count,
                        min_word_count=stats.min_word_count,
                        max_word_count=stats.max_word_count,
                        domains=stats.domains,
                        domain_counts=stats.domain_counts
                    )}
                ],
                temperature=0.3,
                max_tokens=1024
            )

            result = response.choices[0].message.content.strip()
            return json.loads(result)

        except Exception as e:
            logger.warning(f"LLM 规划失败: {e}")
            return None
