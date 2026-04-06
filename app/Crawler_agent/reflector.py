"""
🔮 反思器 - reflector.py (v3 — 垃圾时间滑动窗口版)

修改内容 (v3):
1. ⭐ 新增滑动窗口产出率监控：连续 N 轮(默认3) 有抓取但无保存 → 强制 replan
2. ⭐ _check_should_replan 增加"垃圾时间"检测逻辑
3. ⭐ 将 should_replan 同步到 state.replan_requested（保持不变）
"""
import json
from collections import deque
from typing import Optional

from langchain_openai import ChatOpenAI
from loguru import logger

from settings import settings
from schemas import AgentState, Plan, ExecutionReport, Reflection
from prompts import REFLECTOR_SYSTEM, REFLECTOR_USER

# ⭐ 反思触发重规划的阈值
REPLAN_FAILURE_THRESHOLD = 5

# ⭐ 垃圾时间滑动窗口大小：连续 N 轮有抓取但无保存 → 强制 replan
GARBAGE_TIME_WINDOW_SIZE = 3


class Reflector:
    """
    反思器 (v3 — 垃圾时间滑动窗口版)

    增强：
    1. 滑动窗口产出率监控（替代简单计数器）
    2. 连续失败检测 → should_replan
    3. 搜索词效果差检测 → 建议更换策略
    4. 将反思结论同步回 state
    """

    def __init__(self):
        self.llm = ChatOpenAI(
            api_key=settings.llm.api_key,
            base_url=settings.llm.base_url,
            model=settings.llm.model_name,
            temperature=settings.llm.temperature_reflection,
            max_tokens=settings.llm.max_tokens,
        )

        self.stats = {
            "reflections": 0,
            "replans_triggered": 0,
        }

        # ⭐ 滑动窗口：记录最近 N 轮的 (pages_fetched, pages_saved) 元组
        self._yield_window: deque = deque(maxlen=GARBAGE_TIME_WINDOW_SIZE)

        logger.info("🔮 Reflector 初始化完成（垃圾时间滑动窗口模式）")

    def _parse_json(self, text: str) -> Optional[dict]:
        """解析 JSON"""
        import re
        try:
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                return json.loads(match.group())
        except:
            pass
        return None

    def _format_details(self, report: ExecutionReport) -> str:
        """格式化详细结果"""
        lines = []
        for i, r in enumerate(report.action_results, 1):
            status = "✅" if r.get("success") else "❌"
            lines.append(f"{i}. {status} {r.get('tool')}")
            if r.get("result"):
                result_str = json.dumps(r['result'], ensure_ascii=False)
                lines.append(f"   结果: {result_str[:100]}")
            if r.get("error"):
                lines.append(f"   错误: {r['error']}")
        return "\n".join(lines)

    def _is_garbage_time(self) -> tuple[bool, str]:
        """
        ⭐ 滑动窗口垃圾时间检测

        检查最近 GARBAGE_TIME_WINDOW_SIZE 轮是否全部满足：
        - pages_fetched > 0（有抓取动作）
        - pages_saved == 0（但无有效收录）

        如果是，说明搜索方向已偏，进入"垃圾时间"。

        Returns:
            (is_garbage_time, reason_str)
        """
        if len(self._yield_window) < GARBAGE_TIME_WINDOW_SIZE:
            return False, ""

        # 检查窗口内是否全部为"有抓取无保存"
        all_zero_yield = all(
            fetched > 0 and saved == 0
            for fetched, saved in self._yield_window
        )

        if all_zero_yield:
            total_fetched = sum(f for f, _ in self._yield_window)
            reason = (
                f"连续 {GARBAGE_TIME_WINDOW_SIZE} 轮抓取无保存"
                f"（累计抓取 {total_fetched} 页，保存 0 篇），"
                f"判定为垃圾时间，强制补给新方向"
            )
            return True, reason

        return False, ""

    def _check_should_replan(
        self,
        report: ExecutionReport,
        state: AgentState
    ) -> tuple[bool, list]:
        """
        ⭐ 检查是否应该触发重规划（v3：加入垃圾时间滑动窗口）

        Returns:
            (should_replan, reasons)
        """
        reasons = []

        # ---- 条件 1：连续失败超过阈值 ----
        if state.consecutive_failures >= REPLAN_FAILURE_THRESHOLD:
            reasons.append(f"连续失败 {state.consecutive_failures} 次，当前搜索策略可能已失效")

        # ---- 条件 2：垃圾时间滑动窗口检测 ----
        # 先将本轮数据推入窗口
        self._yield_window.append((report.pages_fetched, report.pages_saved))

        is_garbage, garbage_reason = self._is_garbage_time()
        if is_garbage:
            reasons.append(garbage_reason)
            # 检测到垃圾时间后清空窗口，避免下一轮立即再次触发
            self._yield_window.clear()

        # ---- 条件 3：本轮全部失败（成功率为 0）----
        if report.total_actions > 0 and report.success_count == 0:
            reasons.append("本轮所有行动全部失败，需要更换搜索方向")

        # ---- 条件 4：重复率极高 ----
        if report.pages_duplicate > 0 and report.pages_fetched > 0:
            dup_rate = report.pages_duplicate / report.pages_fetched
            if dup_rate > 0.8:
                reasons.append(f"重复率极高({dup_rate:.0%})，当前搜索方向的内容已被充分覆盖")

        should_replan = len(reasons) > 0

        if should_replan:
            logger.warning(f"🔮 重规划检测命中 ({len(reasons)} 条原因):")
            for r in reasons:
                logger.warning(f"   ⚠️ {r}")

        return should_replan, reasons

    def _build_fallback_reflection(
        self,
        plan: Plan,
        report: ExecutionReport,
        state: AgentState
    ) -> Reflection:
        """构建降级反思（⭐ 包含垃圾时间检测）"""
        success_rate = report.success_count / max(1, report.total_actions)
        overall_success = success_rate >= 0.5 and report.pages_saved > 0

        lessons = []
        adjustments = []

        if report.pages_saved > 0:
            lessons.append(f"成功保存 {report.pages_saved} 篇文章")
        if report.failure_count > 0:
            lessons.append(f"{report.failure_count} 个行动失败")
        if report.pages_duplicate > 0:
            lessons.append(f"跳过 {report.pages_duplicate} 个重复内容")
            adjustments.append("存在重复内容，建议使用新搜索词")

        # ⭐ 检查是否需要重规划（含垃圾时间检测）
        should_replan, replan_reasons = self._check_should_replan(report, state)
        if should_replan:
            for reason in replan_reasons:
                adjustments.append(reason)
            adjustments.append("建议生成新的核心关键词，从不同角度搜索")

        # 检查待处理 URL 数量
        pending_count = len(state.pending_urls)
        if pending_count < 5:
            adjustments.append("待处理 URL 不足，需要增加搜索")

        if len(state.search_queries_pending) == 0 and pending_count == 0:
            adjustments.append("搜索词和 URL 都已用完，需要补充搜索")
            should_replan = True

        return Reflection(
            plan_id=plan.plan_id,
            overall_success=overall_success,
            success_rate=success_rate,
            lessons_learned=lessons,
            strategy_adjustments=adjustments,
            should_replan=should_replan,
            task_completed=state.is_completed(),
            summary=(
                f"成功率 {success_rate:.0%}, 保存 {report.pages_saved} 篇, "
                f"重复 {report.pages_duplicate} 篇"
                + (f" [⚠️ 触发重规划]" if should_replan else "")
            )
        )

    async def reflect(
        self,
        plan: Plan,
        report: ExecutionReport,
        state: AgentState
    ) -> Reflection:
        """
        进行反思分析（⭐ v3：垃圾时间滑动窗口）

        增强：
        1. 滑动窗口检测连续低产出 → should_replan
        2. 连续失败检测 → should_replan
        3. 将 should_replan 同步到 state.replan_requested
        """
        self.stats["reflections"] += 1

        remaining = state.target_count - state.current_count

        details = self._format_details(report)
        if report.pages_duplicate > 0:
            details += f"\n\n注意: 本轮跳过 {report.pages_duplicate} 个重复内容"

        user_content = REFLECTOR_USER.format(
            plan_goal=plan.goal,
            plan_reasoning=plan.reasoning,
            total_actions=report.total_actions,
            success_count=report.success_count,
            failure_count=report.failure_count,
            pages_fetched=report.pages_fetched,
            pages_saved=report.pages_saved,
            duration=f"{report.total_duration:.1f}",
            details=details,
            target_count=state.target_count,
            current_count=state.current_count,
            remaining=remaining,
            pending_count=len(state.pending_urls),
            consecutive_failures=state.consecutive_failures
        )

        messages = [
            {"role": "system", "content": REFLECTOR_SYSTEM},
            {"role": "user", "content": user_content}
        ]

        try:
            logger.info("🔮 正在反思...")
            response = await self.llm.ainvoke(messages)
            data = self._parse_json(response.content)

            if data:
                # ⭐ 先检查规则驱动的重规划条件（含垃圾时间窗口）
                rule_replan, rule_reasons = self._check_should_replan(report, state)

                # LLM 判断和规则判断取并集
                llm_replan = data.get("should_replan", False)
                final_replan = llm_replan or rule_replan

                # 合并调整建议
                adjustments = data.get("strategy_adjustments", [])
                if rule_replan:
                    for reason in rule_reasons:
                        if reason not in adjustments:
                            adjustments.append(reason)
                    if "当前搜索策略失效，建议生成新的核心关键词" not in adjustments:
                        adjustments.append("当前搜索策略失效，建议生成新的核心关键词")

                reflection = Reflection(
                    plan_id=plan.plan_id,
                    overall_success=data.get("overall_success", False),
                    success_rate=float(data.get("success_rate", 0)),
                    lessons_learned=data.get("lessons_learned", []),
                    strategy_adjustments=adjustments,
                    should_replan=final_replan,
                    task_completed=data.get("task_completed", False) or state.is_completed(),
                    summary=(
                        data.get("summary", "")
                        + (f" [⚠️ 触发重规划]" if final_replan else "")
                    )
                )

                # ⭐ 同步到 state
                if final_replan:
                    state.replan_requested = True
                    self.stats["replans_triggered"] += 1
                    logger.warning(f"🔮 反思结论: 需要重规划!")
                    for adj in adjustments:
                        logger.warning(f"   💡 {adj[:80]}")

                # 如果本轮有保存，重置滑动窗口（说明当前方向还有效）
                if report.pages_saved > 0:
                    self._yield_window.clear()

                # 添加到记忆
                state.memory.add(reflection)

                # 打印反思结果
                logger.info(f"🔮 反思结果: {reflection.summary}")
                logger.info(f"   成功率: {reflection.success_rate:.0%}")
                logger.info(f"   整体成功: {'是' if reflection.overall_success else '否'}")
                logger.info(f"   需要重规划: {'是' if reflection.should_replan else '否'}")
                logger.info(f"   产出监控窗口: {list(self._yield_window)}")

                if reflection.lessons_learned:
                    logger.info("   📝 教训:")
                    for lesson in reflection.lessons_learned[:3]:
                        logger.info(f"      - {lesson[:60]}")

                if reflection.strategy_adjustments:
                    logger.info("   💡 调整建议:")
                    for adj in reflection.strategy_adjustments[:3]:
                        logger.info(f"      - {adj[:60]}")

                return reflection

        except Exception as e:
            logger.error(f"反思失败: {e}")

        # 降级反思（也包含垃圾时间检测）
        reflection = self._build_fallback_reflection(plan, report, state)

        # ⭐ 同步到 state
        if reflection.should_replan:
            state.replan_requested = True
            self.stats["replans_triggered"] += 1
            logger.warning(f"🔮 降级反思: 触发重规划!")

        state.memory.add(reflection)
        logger.info(f"🔮 降级反思: {reflection.summary}")

        return reflection

    def quick_check(self, state: AgentState) -> dict:
        """
        快速检查（不调用 LLM）

        ⭐ 动态模式下不因"资源耗尽"停止，而是等待 Planner 补给
        """
        if state.is_completed():
            logger.info("🎉 快速检查: 任务完成!")
            return {"continue": False, "reason": "任务完成"}

        if state.is_safety_limit_reached():
            logger.warning(f"⚠️ 快速检查: 达到安全熔断值 {state.max_iterations}")
            return {"continue": False, "reason": "达到安全熔断值"}

        # 连续失败处理：不停止，标记需要重规划
        if state.consecutive_failures >= settings.agent.max_consecutive_failures:
            logger.warning(f"⚠️ 快速检查: 连续失败 {state.consecutive_failures} 次，触发重规划")
            state.replan_requested = True
            return {"continue": True, "reason": "连续失败过多，已触发重规划"}

        # 资源耗尽：不停止，标记需要补给
        if state.is_resources_exhausted():
            logger.warning("⚠️ 快速检查: 资源耗尽，将触发搜索词补给")
            return {"continue": True, "reason": "资源耗尽，等待动态补给"}

        # 重复率检查
        if state.total_evaluated > 10:
            duplicate_rate = state.total_duplicate / state.total_evaluated
            if duplicate_rate > 0.5:
                logger.warning(f"⚠️ 快速检查: 重复率过高 ({duplicate_rate:.0%})，触发重规划")
                state.replan_requested = True
                return {"continue": True, "reason": "重复率过高，已触发重规划"}

        return {"continue": True, "reason": "正常"}

    def get_stats(self) -> dict:
        return self.stats.copy()
