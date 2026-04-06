# executor.py - 执行器
"""
TextProcessing Agent 执行器
负责按照计划逐步执行各个处理工具

修改说明:
- 新增内部去重步骤 (remove_internal_duplicates)
- 利用分段结果存储到 ProcessedArticle
- 统计无效分块过滤数量
- 新增 pickle 检查点机制，支持步骤级断点续传
"""
import time
import pickle
from typing import Dict, Any, List, Optional
from pathlib import Path
from datetime import datetime
from loguru import logger

from settings import settings
from schemas import (
    RawArticle, ProcessedArticle, TextChunk, EmbeddedChunk,
    ExecutionPlan, ExecutionStep, StepStatus
)
from tools import (
    DataLoaderTool, TextNormalizeTool, NoiseRemovalTool,
    ContentQualityFilterTool, DeduplicationTool, ReferenceExtractorTool,
    TextSegmentationTool, TaggingTool, ChunkingTool,
    EmbeddingTool, MilvusStoreTool, InternalDeduplicationTool
)


class Executor:
    """
    执行器
    按照 Plan 逐步执行各清洗和处理工具
    """

    def __init__(self, data_loader: DataLoaderTool = None):
        """
        初始化执行器

        Args:
            data_loader: 可选的 DataLoaderTool 实例（用于复用）
        """
        # 初始化所有工具（复用传入的 data_loader）
        self.tools = {
            'data_loader': data_loader or DataLoaderTool(),
            'text_normalize': TextNormalizeTool(),
            'noise_removal': NoiseRemovalTool(
                rules_path=str(Path(settings.config_path) / "processing_rules.yaml")
            ),
            'content_filter': ContentQualityFilterTool(),
            'internal_dedup': InternalDeduplicationTool(),  # 新增：内部去重
            'deduplication': DeduplicationTool(),
            'reference_extractor': ReferenceExtractorTool(),
            'text_segmentation': TextSegmentationTool(),
            'tagging': TaggingTool(),
            'chunking': ChunkingTool(),
            'embedding': None,  # 延迟初始化
            'milvus_store': None,  # 延迟初始化
        }

        # 处理状态
        self.raw_articles: List[RawArticle] = []
        self.processed_articles: List[ProcessedArticle] = []
        self.chunks: List[TextChunk] = []
        self.embedded_chunks: List[EmbeddedChunk] = []

        # 统计信息
        self.stats = {
            'loaded': 0,
            'normalized': 0,
            'noise_removed': 0,
            'internal_duplicates_removed': 0,  # 新增
            'filtered_out': 0,
            'duplicates': 0,
            'chunks_created': 0,
            'invalid_chunks_filtered': 0,  # 新增
            'vectors_stored': 0,
        }

        # 检查点目录
        self.checkpoint_dir = Path(settings.output_path) / ".checkpoints"
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)

        logger.info("Executor 初始化完成")
        logger.info(f"  检查点目录: {self.checkpoint_dir}")

    def execute_step(
            self,
            step: ExecutionStep,
            plan: ExecutionPlan
    ) -> Dict[str, Any]:
        """
        执行单个步骤

        Args:
            step: 执行步骤
            plan: 执行计划

        Returns:
            执行结果
        """
        step.status = StepStatus.RUNNING
        start_time = time.time()

        try:
            result = self._dispatch_step(step.name, step.parameters)

            step.status = StepStatus.COMPLETED
            step.result = result
            step.duration = time.time() - start_time

            logger.info(f"步骤 [{step.name}] 完成，耗时 {step.duration:.2f}s")
            return result

        except Exception as e:
            step.status = StepStatus.FAILED
            step.error = str(e)
            step.duration = time.time() - start_time

            logger.error(f"步骤 [{step.name}] 失败: {e}")
            raise

    def _dispatch_step(self, step_name: str, params: Dict) -> Dict[str, Any]:
        """分发执行步骤"""
        dispatch_map = {
            'load_data': self._execute_load,
            'normalize': self._execute_normalize,
            'remove_noise': self._execute_noise_removal,
            'remove_internal_duplicates': self._execute_internal_dedup,  # 新增
            'filter_quality': self._execute_filter,
            'deduplicate': self._execute_deduplicate,
            'extract_refs': self._execute_extract_refs,
            'segment': self._execute_segment,
            'tag': self._execute_tag,
            'chunk': self._execute_chunk,
            'embed': self._execute_embed,
            'store': self._execute_store,
        }

        handler = dispatch_map.get(step_name)
        if not handler:
            raise ValueError(f"未知步骤: {step_name}")

        return handler(params)

    def _execute_load(self, params: Dict) -> Dict:
        """执行数据加载"""
        input_path = Path(params.get('input_path', settings.input_path))
        self.raw_articles = self.tools['data_loader'].load(input_path)
        self.stats['loaded'] = len(self.raw_articles)

        return {
            'loaded_count': len(self.raw_articles),
            'files': self.tools['data_loader'].loaded_files
        }

    def _execute_normalize(self, params: Dict) -> Dict:
        """执行文本规范化"""
        tool = self.tools['text_normalize']
        self.raw_articles = [tool.normalize_article(a) for a in self.raw_articles]
        self.stats['normalized'] = len(self.raw_articles)

        return {'normalized_count': len(self.raw_articles)}

    def _execute_noise_removal(self, params: Dict) -> Dict:
        """执行噪声去除"""
        tool = self.tools['noise_removal']
        total_removed = 0
        cleaned_articles = []

        for article in self.raw_articles:
            cleaned, removed = tool.remove_from_article(article)
            cleaned_articles.append(cleaned)
            total_removed += removed

        self.raw_articles = cleaned_articles
        self.stats['noise_removed'] = total_removed

        return {
            'articles_count': len(self.raw_articles),
            'noise_removed': total_removed
        }

    def _execute_internal_dedup(self, params: Dict) -> Dict:
        """执行内部去重（新增）- 移除文章内部重复段落"""
        tool = self.tools['internal_dedup']
        total_removed = 0
        cleaned_articles = []

        for article in self.raw_articles:
            cleaned_content, removed = tool.remove_internal_duplicates(article.content)

            # 创建新的 RawArticle
            cleaned_article = RawArticle(
                url=article.url,
                title=article.title,
                content=cleaned_content,
                word_count=len(cleaned_content),
                overall_score=article.overall_score,
                domain=article.domain,
                saved_at=article.saved_at
            )
            cleaned_articles.append(cleaned_article)
            total_removed += removed

        self.raw_articles = cleaned_articles
        self.stats['internal_duplicates_removed'] = total_removed

        return {
            'articles_count': len(self.raw_articles),
            'internal_duplicates_removed': total_removed
        }

    def _execute_filter(self, params: Dict) -> Dict:
        """执行质量过滤"""
        tool = self.tools['content_filter']
        filtered_articles = []
        filtered_out = []

        for i, article in enumerate(self.raw_articles):
            passed, reason, score = tool.filter(article)

            if passed:
                # 创建 ProcessedArticle
                processed = ProcessedArticle(
                    id=f"article_{i:04d}",
                    url=article.url,
                    title=article.title,
                    content=article.content,
                    domain=article.domain,
                    word_count=len(article.content),
                    original_word_count=article.word_count,
                    quality_score=score
                )
                filtered_articles.append(processed)
            else:
                filtered_out.append((article.title, reason))

        self.processed_articles = filtered_articles
        self.stats['filtered_out'] = len(filtered_out)

        return {
            'passed_count': len(filtered_articles),
            'filtered_count': len(filtered_out),
            'filtered_reasons': filtered_out[:10]  # 只返回前10个
        }

    def _execute_deduplicate(self, params: Dict) -> Dict:
        """执行去重"""
        tool = self.tools['deduplication']
        tool.threshold = params.get('similarity_threshold', settings.similarity_threshold)
        tool.reset()

        unique_articles = []
        duplicates = []

        for article in self.processed_articles:
            is_dup, dup_id, reason = tool.is_duplicate(
                article.id, article.title, article.content
            )

            if not is_dup:
                unique_articles.append(article)
            else:
                duplicates.append((article.title, dup_id, reason))

        self.processed_articles = unique_articles
        self.stats['duplicates'] = len(duplicates)

        return {
            'unique_count': len(unique_articles),
            'duplicate_count': len(duplicates),
            'duplicates': duplicates[:10]
        }

    def _execute_extract_refs(self, params: Dict) -> Dict:
        """执行参考文献提取"""
        tool = self.tools['reference_extractor']
        total_refs = 0

        for article in self.processed_articles:
            cleaned_content, refs = tool.extract(article.content)
            article.content = cleaned_content
            article.references = refs
            article.word_count = len(cleaned_content)
            total_refs += len(refs)

        return {
            'articles_count': len(self.processed_articles),
            'total_references': total_refs
        }

    def _execute_segment(self, params: Dict) -> Dict:
        """执行文本分段（改进：存储分段结果）"""
        tool = self.tools['text_segmentation']
        segment_stats = {'with_headings': 0, 'with_abstract': 0}

        for article in self.processed_articles:
            result = tool.segment(article.content)

            # 存储分段结果到 ProcessedArticle
            article.abstract = result.get('abstract')
            article.headings = [h['text'] for h in result.get('headings', [])]
            article.sections = result.get('sections', [])

            if result['headings']:
                segment_stats['with_headings'] += 1
            if result['abstract']:
                segment_stats['with_abstract'] += 1

        return {
            'articles_count': len(self.processed_articles),
            **segment_stats
        }

    def _execute_tag(self, params: Dict) -> Dict:
        """执行自动打标签"""
        tool = self.tools['tagging']
        tag_counts = {}

        for article in self.processed_articles:
            tags = tool.tag(article.content, article.title)
            article.tags = tags

            for tag in tags:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

        return {
            'articles_count': len(self.processed_articles),
            'tag_distribution': tag_counts
        }

    def _execute_chunk(self, params: Dict) -> Dict:
        """执行智能分块（改进：统计无效分块）"""
        tool = self.tools['chunking']
        tool.chunk_size = params.get('chunk_size', settings.chunk_size)
        tool.chunk_overlap = params.get('chunk_overlap', settings.chunk_overlap)

        all_chunks = []
        total_before_filter = 0

        for article in self.processed_articles:
            # ChunkingTool 内部会过滤无效分块
            chunks = tool.chunk(article)

            # 估算过滤前的分块数（用于统计）
            content_len = len(article.content)
            estimated_chunks = max(1, content_len // tool.chunk_size)
            total_before_filter += estimated_chunks

            all_chunks.extend(chunks)

        self.chunks = all_chunks
        self.stats['chunks_created'] = len(all_chunks)
        self.stats['invalid_chunks_filtered'] = max(0, total_before_filter - len(all_chunks))

        return {
            'articles_count': len(self.processed_articles),
            'chunks_created': len(all_chunks),
            'invalid_chunks_filtered': self.stats['invalid_chunks_filtered'],
            'avg_chunks_per_article': len(all_chunks) / max(len(self.processed_articles), 1)
        }

    def _execute_embed(self, params: Dict) -> Dict:
        """执行向量化"""
        # 延迟初始化 Embedding 工具
        if self.tools['embedding'] is None:
            self.tools['embedding'] = EmbeddingTool()

        tool = self.tools['embedding']
        self.embedded_chunks = tool.embed_chunks(self.chunks)

        return {
            'chunks_embedded': len(self.embedded_chunks),
            'embedding_dim': settings.embedding_dimension
        }

    def _execute_store(self, params: Dict) -> Dict:
        """执行向量入库"""
        # 延迟初始化 Milvus 工具
        if self.tools['milvus_store'] is None:
            self.tools['milvus_store'] = MilvusStoreTool()

        tool = self.tools['milvus_store']
        tool.connect()
        tool.create_collection()

        # 批量插入
        batch_size = 100
        total_inserted = 0

        for i in range(0, len(self.embedded_chunks), batch_size):
            batch = self.embedded_chunks[i:i + batch_size]
            inserted = tool.insert(batch)
            total_inserted += inserted

        self.stats['vectors_stored'] = total_inserted

        # 获取统计信息
        collection_stats = tool.get_collection_stats()

        return {
            'vectors_stored': total_inserted,
            'collection_stats': collection_stats
        }

    def get_stats(self) -> Dict:
        """获取执行统计"""
        return self.stats.copy()

    # ==================== 检查点（Checkpoint）方法 ====================

    def _get_checkpoint_path(self, step_name: str) -> Path:
        """获取指定步骤的检查点文件路径"""
        # 使用步骤名称作为文件名，避免特殊字符
        safe_name = step_name.replace("/", "_").replace("\\", "_")
        return self.checkpoint_dir / f"ckpt_{safe_name}.pkl"

    def save_checkpoint(self, step_name: str):
        """
        保存当前内存状态为检查点（pickle 序列化）

        Args:
            step_name: 步骤名称，用于标识检查点
        """
        ckpt_path = self._get_checkpoint_path(step_name)

        state = {
            'step_name': step_name,
            'raw_articles': self.raw_articles,
            'processed_articles': self.processed_articles,
            'chunks': self.chunks,
            'embedded_chunks': self.embedded_chunks,
            'stats': self.stats.copy(),
            'saved_at': datetime.now().isoformat(),
        }

        try:
            with open(ckpt_path, 'wb') as f:
                pickle.dump(state, f, protocol=pickle.HIGHEST_PROTOCOL)
            logger.info(f"  💾 检查点已保存: {ckpt_path.name} (step={step_name})")
        except Exception as e:
            logger.warning(f"  ⚠ 检查点保存失败 [{step_name}]: {e}")

    def load_checkpoint(self, step_name: str) -> bool:
        """
        从检查点恢复内存状态

        Args:
            step_name: 步骤名称

        Returns:
            True 如果成功恢复，False 如果检查点不存在或加载失败
        """
        ckpt_path = self._get_checkpoint_path(step_name)

        if not ckpt_path.exists():
            return False

        try:
            with open(ckpt_path, 'rb') as f:
                state = pickle.load(f)

            self.raw_articles = state['raw_articles']
            self.processed_articles = state['processed_articles']
            self.chunks = state['chunks']
            self.embedded_chunks = state['embedded_chunks']
            self.stats = state['stats']

            saved_at = state.get('saved_at', '未知时间')
            logger.info(f"  📂 检查点已恢复: {ckpt_path.name} (保存于 {saved_at})")
            return True

        except Exception as e:
            logger.warning(f"  ⚠ 检查点加载失败 [{step_name}]: {e}，将重新执行该步骤")
            return False

    def has_checkpoint(self, step_name: str) -> bool:
        """
        检查指定步骤是否存在检查点

        Args:
            step_name: 步骤名称

        Returns:
            True 如果检查点文件存在
        """
        return self._get_checkpoint_path(step_name).exists()

    def clear_checkpoints(self):
        """清除所有检查点文件"""
        if not self.checkpoint_dir.exists():
            return

        removed = 0
        for ckpt_file in self.checkpoint_dir.glob("ckpt_*.pkl"):
            try:
                ckpt_file.unlink()
                removed += 1
            except Exception as e:
                logger.warning(f"删除检查点失败 [{ckpt_file}]: {e}")

        logger.info(f"已清除 {removed} 个检查点文件")

    def save_processed_data(self, output_path: Path):
        """保存处理后的数据"""
        import json

        output_path = Path(output_path)
        output_path.mkdir(parents=True, exist_ok=True)

        # 保存处理后的文章
        articles_file = output_path / f"processed_articles_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        with open(articles_file, 'w', encoding='utf-8') as f:
            for article in self.processed_articles:
                f.write(article.model_dump_json() + '\n')

        logger.info(f"保存处理后文章到: {articles_file}")

        # 保存分块数据
        chunks_file = output_path / f"chunks_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        with open(chunks_file, 'w', encoding='utf-8') as f:
            for chunk in self.chunks:
                f.write(chunk.model_dump_json() + '\n')

        logger.info(f"保存分块数据到: {chunks_file}")
