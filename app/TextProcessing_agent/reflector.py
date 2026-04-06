# reflector.py - 反思器
"""
TextProcessing Agent 反思器
负责评估执行结果质量，必要时建议调整策略

修改说明:
- 添加 remove_internal_duplicates 步骤的质量检查规则
- 更新 generate_report 以包含新的统计信息
"""
import json
from typing import Dict, Any, List, Optional
from datetime import datetime
from loguru import logger

from settings import settings
from schemas import (
    ExecutionStep, StepStatus, ReflectionResult, ProcessingResult
)


class Reflector:
    """
    反思器
    对每步执行结果进行质量评估，检查清洗效果
    """

    # 每个步骤的质量检查规则
    QUALITY_RULES = {
        'load_data': {
            'min_count': 1,
            'check': lambda r: r.get('loaded_count', 0) >= 1,
            'message': '至少需要加载1篇文章'
        },
        'normalize': {
            'check': lambda r: r.get('normalized_count', 0) > 0,
            'message': '规范化数量不能为0'
        },
        'remove_noise': {
            'check': lambda r: True,  # 噪声去除总是通过
            'message': ''
        },
        'remove_internal_duplicates': {  # 新增
            'check': lambda r: True,  # 内部去重总是通过（即使没移除也OK）
            'message': ''
        },
        'filter_quality': {
            'min_pass_rate': 0.1,
            'check': lambda r: (
                    r.get('passed_count', 0) / max(r.get('passed_count', 0) + r.get('filtered_count', 0), 1) >= 0.1
            ),
            'message': '通过率过低，可能需要调整过滤参数'
        },
        'deduplicate': {
            'max_dup_rate': 0.9,
            'check': lambda r: (
                    r.get('duplicate_count', 0) / max(r.get('unique_count', 0) + r.get('duplicate_count', 0), 1) < 0.9
            ),
            'message': '重复率过高，可能需要检查数据源'
        },
        'extract_refs': {
            'check': lambda r: True,
            'message': ''
        },
        'segment': {
            'check': lambda r: True,
            'message': ''
        },
        'tag': {
            'check': lambda r: True,
            'message': ''
        },
        'chunk': {
            'min_chunks': 1,
            'check': lambda r: r.get('chunks_created', 0) >= 1,
            'message': '至少需要创建1个分块'
        },
        'embed': {
            'check': lambda r: r.get('chunks_embedded', 0) > 0,
            'message': '向量化数量不能为0'
        },
        'store': {
            'check': lambda r: r.get('vectors_stored', 0) > 0,
            'message': '入库数量不能为0'
        },
    }

    def __init__(self, use_llm: bool = False):
        """
        初始化反思器

        Args:
            use_llm: 是否使用 LLM 辅助评估
        """
        self.use_llm = use_llm
        self.step_results: List[ReflectionResult] = []
        self.execution_log: List[Dict] = []

    def evaluate(self, step: ExecutionStep) -> ReflectionResult:
        """
        评估步骤执行结果

        Args:
            step: 执行步骤（包含执行结果）

        Returns:
            评估结果
        """
        result = step.result or {}
        rule = self.QUALITY_RULES.get(step.name, {})

        # 基础检查：步骤是否成功完成
        if step.status != StepStatus.COMPLETED:
            reflection = ReflectionResult(
                step_name=step.name,
                passed=False,
                score=0.0,
                issue=f"步骤执行失败: {step.error}",
                suggestion="检查错误日志并修复问题后重试"
            )
            self.step_results.append(reflection)
            return reflection

        # 规则检查
        check_func = rule.get('check', lambda r: True)
        passed = check_func(result)

        # 计算质量分数
        score = self._calculate_score(step.name, result)

        # 生成评估结果
        if passed:
            reflection = ReflectionResult(
                step_name=step.name,
                passed=True,
                score=score,
                metrics=result
            )
        else:
            reflection = ReflectionResult(
                step_name=step.name,
                passed=False,
                score=score,
                issue=rule.get('message', '质量检查未通过'),
                suggestion=self._generate_suggestion(step.name, result),
                metrics=result
            )

        self.step_results.append(reflection)
        self._log_evaluation(step, reflection)

        return reflection

    def _calculate_score(self, step_name: str, result: Dict) -> float:
        """计算步骤质量分数"""
        scores = {
            'load_data': min(result.get('loaded_count', 0) / 100, 1.0),
            'normalize': 1.0,
            'remove_noise': min(0.5 + result.get('noise_removed', 0) / 100, 1.0),
            'remove_internal_duplicates': min(0.5 + result.get('internal_duplicates_removed', 0) / 50, 1.0),
            'filter_quality': result.get('passed_count', 0) / max(
                result.get('passed_count', 0) + result.get('filtered_count', 0), 1
            ),
            'deduplicate': 1 - result.get('duplicate_count', 0) / max(
                result.get('unique_count', 0) + result.get('duplicate_count', 0), 1
            ),
            'extract_refs': 1.0,
            'segment': 1.0,
            'tag': min(len(result.get('tag_distribution', {})) / 10, 1.0),
            'chunk': min(result.get('chunks_created', 0) / 100, 1.0),
            'embed': 1.0 if result.get('chunks_embedded', 0) > 0 else 0.0,
            'store': 1.0 if result.get('vectors_stored', 0) > 0 else 0.0,
        }
        return scores.get(step_name, 0.5)

    def _generate_suggestion(self, step_name: str, result: Dict) -> str:
        """生成改进建议"""
        suggestions = {
            'load_data': "检查输入路径是否正确，JSONL 文件格式是否有效",
            'filter_quality': "考虑降低最小内容长度阈值或调整质量评估规则",
            'deduplicate': "检查是否有大量重复数据，考虑降低相似度阈值",
            'chunk': "检查文章内容是否过短，调整分块参数",
            'embed': "检查 Embedding 模型配置，确保模型已正确加载",
            'store': "检查 Milvus 连接配置，确保数据库服务正常",
        }
        return suggestions.get(step_name, "检查执行日志获取更多信息")

    def _log_evaluation(self, step: ExecutionStep, reflection: ReflectionResult):
        """记录评估日志"""
        log_entry = {
            'timestamp': datetime.now().isoformat(),
            'step_name': step.name,
            'duration': step.duration,
            'passed': reflection.passed,
            'score': reflection.score,
            'issue': reflection.issue,
        }
        self.execution_log.append(log_entry)

        status = "✓" if reflection.passed else "✗"
        logger.info(f"[Reflector] {status} {step.name} (score={reflection.score:.2f})")

        if not reflection.passed:
            logger.warning(f"  问题: {reflection.issue}")
            logger.info(f"  建议: {reflection.suggestion}")

    def generate_report(self, executor_stats: Dict = None) -> ProcessingResult:
        """
        生成最终处理报告

        Args:
            executor_stats: 执行器统计信息

        Returns:
            处理结果
        """
        stats = executor_stats or {}

        # 汇总错误和警告
        errors = []
        warnings = []

        for reflection in self.step_results:
            if not reflection.passed:
                if reflection.score < 0.3:
                    errors.append(f"[{reflection.step_name}] {reflection.issue}")
                else:
                    warnings.append(f"[{reflection.step_name}] {reflection.issue}")

        # 计算总处理时间
        total_time = sum(log.get('duration', 0) for log in self.execution_log if 'duration' in log)

        result = ProcessingResult(
            input_count=stats.get('loaded', 0),
            processed_count=stats.get('loaded', 0) - stats.get('filtered_out', 0) - stats.get('duplicates', 0),
            filtered_count=stats.get('filtered_out', 0),
            duplicates_removed=stats.get('duplicates', 0),
            internal_duplicates_removed=stats.get('internal_duplicates_removed', 0),  # 新增
            invalid_chunks_filtered=stats.get('invalid_chunks_filtered', 0),  # 新增
            chunks_created=stats.get('chunks_created', 0),
            vectors_stored=stats.get('vectors_stored', 0),
            processing_time=total_time,
            errors=errors,
            warnings=warnings
        )

        # 输出报告
        logger.info(result.to_report())

        return result

    def get_step_results(self) -> List[ReflectionResult]:
        """获取所有步骤的评估结果"""
        return self.step_results.copy()

    def reset(self):
        """重置反思器状态"""
        self.step_results.clear()
        self.execution_log.clear()
