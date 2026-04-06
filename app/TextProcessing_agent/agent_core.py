# agent_core.py - ReAct Agent 核心循环
"""
TextProcessing Agent 核心模块
实现 ReAct (Reasoning + Acting) Agent 循环

修改说明:
- 复用 Planner 的 DataLoaderTool，避免重复加载
- 修复重试逻辑：达到最大重试时标记警告而非静默通过
- 更新统计信息以包含新增的内部去重和无效分块统计
- 新增断点续传（Checkpoint）：步骤执行成功后保存快照，
  重启后自动跳过已完成的步骤，全部完成后清理检查点
"""
import time
from pathlib import Path
from typing import Optional
from datetime import datetime
from loguru import logger

from settings import settings
from schemas import ProcessingResult, ExecutionPlan, StepStatus
from planner import Planner
from executor import Executor
from reflector import Reflector


class TextProcessingAgent:
    """
    文本预处理 ReAct Agent
    协调 Planner、Executor、Reflector 完成文本处理任务
    """

    def __init__(
            self,
            input_path: Optional[Path] = None,
            output_path: Optional[Path] = None,
            max_retries: int = None
    ):
        """
        初始化 Agent

        Args:
            input_path: 输入文件/目录路径
            output_path: 输出目录路径
            max_retries: 每个步骤的最大重试次数
        """
        self.input_path = Path(input_path or settings.input_path)
        self.output_path = Path(output_path or settings.output_path)
        self.max_retries = max_retries or settings.max_retries

        # 初始化 Planner
        self.planner = Planner()

        # 初始化 Executor，复用 Planner 的 DataLoaderTool
        self.executor = Executor(data_loader=self.planner.get_data_loader())

        # 初始化 Reflector
        self.reflector = Reflector()

        # Agent 状态
        self.plan: Optional[ExecutionPlan] = None
        self.current_step_index = 0
        self.start_time = None

        # 记录警告的步骤
        self.warned_steps = []

        logger.info("=" * 60)
        logger.info("TextProcessing Agent 初始化完成")
        logger.info(f"  输入路径: {self.input_path}")
        logger.info(f"  输出路径: {self.output_path}")
        logger.info(f"  最大重试: {self.max_retries}")
        logger.info("=" * 60)

    def run(self) -> ProcessingResult:
        """
        执行 Agent 主循环

        Returns:
            处理结果
        """
        self.start_time = time.time()

        logger.info("")
        logger.info("▶ 开始执行 TextProcessing Agent")
        logger.info("")

        try:
            # 1. Planner 阶段：创建执行计划
            logger.info("━" * 50)
            logger.info("📋 [PLANNER] 分析数据并创建执行计划")
            logger.info("━" * 50)

            self.plan = self.planner.create_plan(self.input_path)

            # 更新输入路径参数
            for step in self.plan.steps:
                step.parameters['input_path'] = str(self.input_path)

            # 2. 执行循环：依次执行每个步骤
            logger.info("")
            logger.info("━" * 50)
            logger.info("⚙️  [EXECUTOR] 开始执行处理步骤")
            logger.info("━" * 50)

            for idx, step in enumerate(self.plan.steps):
                self.current_step_index = idx

                logger.info("")
                logger.info(f"┌─ Step {idx + 1}/{len(self.plan.steps)}: {step.name}")
                logger.info(f"│  工具: {step.tool}")
                logger.info(f"│  描述: {step.description}")

                # 断点续传：检查是否存在该步骤的检查点
                if self.executor.has_checkpoint(step.name):
                    loaded = self.executor.load_checkpoint(step.name)
                    if loaded:
                        step.status = StepStatus.COMPLETED
                        logger.info(f"│  ⏩ 已从检查点恢复，跳过执行")
                        logger.info(f"└─ ✓ 完成（检查点恢复）")
                        continue

                # 正常执行步骤（带重试）
                success = self._execute_with_retry(step)

                if not success:
                    logger.error(f"└─ ✗ 步骤 {step.name} 最终失败，跳过后续步骤")
                    break

                # 步骤成功后，立即保存检查点
                self.executor.save_checkpoint(step.name)

                logger.info(f"└─ ✓ 完成")

            # 3. 保存处理结果
            logger.info("")
            logger.info("━" * 50)
            logger.info("💾 [SAVE] 保存处理结果")
            logger.info("━" * 50)

            self.executor.save_processed_data(self.output_path)

            # 4. 生成报告
            logger.info("")
            logger.info("━" * 50)
            logger.info("📊 [REPORT] 生成处理报告")
            logger.info("━" * 50)

            result = self.reflector.generate_report(self.executor.get_stats())
            result.processing_time = time.time() - self.start_time

            # 添加警告步骤信息
            for step_name in self.warned_steps:
                result.warnings.append(f"步骤 [{step_name}] 达到最大重试次数后继续执行")

            # 保存报告
            self._save_report(result)

            # 全部步骤成功完成，清理检查点
            self.executor.clear_checkpoints()

            logger.info("")
            logger.info("▶ TextProcessing Agent 执行完成")
            logger.info("")

            return result

        except Exception as e:
            logger.exception(f"Agent 执行出错: {e}")
            raise

    def _execute_with_retry(self, step) -> bool:
        """
        执行步骤（带重试机制）

        Args:
            step: 执行步骤

        Returns:
            是否成功
        """
        for attempt in range(self.max_retries + 1):
            try:
                # 执行步骤
                self.executor.execute_step(step, self.plan)

                # 反思评估
                reflection = self.reflector.evaluate(step)

                if reflection.passed:
                    return True

                # 如果未通过但还有重试机会
                if attempt < self.max_retries:
                    logger.warning(f"│  ⚠ 尝试 {attempt + 1} 未通过: {reflection.issue}")
                    logger.info(f"│  → 建议: {reflection.suggestion}")

                    # 调整参数重试
                    adjusted_params = self.planner.adjust_strategy(
                        step.name,
                        reflection.suggestion
                    )
                    step.parameters.update(adjusted_params)
                    step.status = StepStatus.PENDING

                    logger.info(f"│  → 使用调整后的参数重试...")
                else:
                    # 修复：达到最大重试时，记录警告但继续执行
                    logger.warning(f"│  ⚠ 达到最大重试次数")
                    logger.warning(f"│  问题: {reflection.issue}")
                    logger.warning(f"│  将继续执行后续步骤，但请注意数据质量")
                    self.warned_steps.append(step.name)
                    return True  # 继续执行

            except Exception as e:
                if attempt < self.max_retries:
                    logger.warning(f"│  ⚠ 执行出错 (尝试 {attempt + 1}): {e}")
                    logger.info(f"│  → 重试...")
                else:
                    logger.error(f"│  ✗ 执行失败: {e}")
                    step.status = StepStatus.FAILED
                    step.error = str(e)
                    return False

        return True

    def _save_report(self, result: ProcessingResult):
        """保存处理报告"""
        import json

        report_file = self.output_path / f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

        report_data = {
            'summary': result.model_dump(),
            'plan': self.plan.model_dump() if self.plan else None,
            'step_results': [r.model_dump() for r in self.reflector.get_step_results()],
            'warned_steps': self.warned_steps,
            'generated_at': datetime.now().isoformat()
        }

        with open(report_file, 'w', encoding='utf-8') as f:
            json.dump(report_data, f, ensure_ascii=False, indent=2, default=str)

        logger.info(f"处理报告已保存到: {report_file}")

    def get_status(self) -> dict:
        """获取当前状态"""
        return {
            'current_step': self.current_step_index,
            'total_steps': len(self.plan.steps) if self.plan else 0,
            'elapsed_time': time.time() - self.start_time if self.start_time else 0,
            'warned_steps': self.warned_steps,
        }
