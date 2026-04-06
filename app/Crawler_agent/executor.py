"""
⚡ 执行器 - executor.py (动态自适应版)

修改内容：
1. ⭐ 新增 supplement_queries 工具支持
2. ⭐ 保留 search_web 和 fetch_by_priority 两个核心工具
"""
import time
from typing import Dict, Any, List

from loguru import logger

from settings import settings
from schemas import AgentState, Plan, Action, ExecutionReport
from tools import ToolBox


class Executor:
    """
    执行器 (动态自适应版)

    支持的工具：
    1. search_web - 搜索网页
    2. fetch_by_priority - 按优先级抓取
    3. supplement_queries - ⭐ 动态补充搜索词
    """

    def __init__(self, state: AgentState):
        self.state = state
        self.toolbox = ToolBox(state)

        self.stats = {
            "plans_executed": 0,
            "actions_executed": 0,
            "actions_success": 0,
            "actions_failed": 0
        }
        logger.info("⚡ Executor 初始化完成（动态自适应版）")

    async def start(self):
        """启动执行器"""
        await self.toolbox.start()

    async def stop(self):
        """停止执行器"""
        await self.toolbox.stop()
        self._log_final_stats()

    async def _execute_action(self, action: Action) -> Dict[str, Any]:
        """
        执行单个行动

        支持三个工具：
        1. search_web - 搜索网页
        2. fetch_by_priority - 按优先级抓取
        3. supplement_queries - ⭐ 动态补充搜索词
        """
        start = time.time()

        try:
            if action.tool == "search_web":
                query = action.args.get("query", self.state.topic)
                engine = action.args.get("engine", "all")

                logger.info(f"      🔍 搜索: '{query}' (引擎: {engine})")

                response = await self.toolbox.search_web(query, engine)
                result = {
                    "query": query,
                    "found": len(response.results),
                    "error": response.error
                }

            elif action.tool == "fetch_by_priority":
                priority_level = action.args.get("priority_level", "high")
                limit = action.args.get("limit", settings.agent.batch_size)

                level_emoji = {
                    "high": "🔴",
                    "medium": "🟡",
                    "low": "⚪"
                }.get(priority_level, "📋")

                logger.info(f"      {level_emoji} 按优先级抓取: {priority_level} (最多 {limit} 个)")

                response = await self.toolbox.fetch_by_priority(priority_level, limit)
                result = response

            elif action.tool == "supplement_queries":
                # ⭐ 新增：动态补充搜索词
                logger.info(f"      🔑 动态补充搜索词...")

                new_queries = await self.toolbox.supplement_search_queries()

                if new_queries:
                    # ⭐ 紧急插队：to_front=True 确保新词被优先执行
                    added = self.state.add_search_queries(new_queries, to_front=True)
                    logger.info(f"      ✅ 补充了 {added} 个新搜索词（已插入队列最前面）")
                    result = {
                        "new_queries": new_queries,
                        "added": added,
                        "total_pending": len(self.state.search_queries_pending)
                    }
                else:
                    logger.warning(f"      ⚠️ 未能生成新搜索词")
                    result = {
                        "new_queries": [],
                        "added": 0,
                        "error": "未能生成新搜索词"
                    }

            else:
                logger.warning(f"      ⚠️ 未知工具: {action.tool}")
                result = {"error": f"未知工具: {action.tool}"}

            action.duration = time.time() - start
            action.result = result

            success = "error" not in result or result.get("error") is None
            return {"success": success, "result": result, "duration": action.duration, "tool": action.tool}

        except Exception as e:
            action.duration = time.time() - start
            action.error = str(e)
            logger.error(f"      ❌ 执行 {action.tool} 失败: {e}")
            return {"success": False, "error": str(e), "duration": action.duration, "tool": action.tool}

    async def execute_plan(self, plan: Plan) -> ExecutionReport:
        """执行整个计划"""
        self.stats["plans_executed"] += 1
        start_time = time.time()

        logger.info(f"▶️ 执行计划: {plan.goal}")
        logger.info(f"   理由: {plan.reasoning[:80]}...")
        logger.info(f"   行动数: {len(plan.actions)}")

        if settings.log.log_state_summary:
            progress = self.state.get_progress_summary()
            logger.debug(f"   当前状态: saved={progress['saved']}, pending={progress['pending']}, fetching={progress.get('fetching', 0)}")

        action_results = []
        success_count = 0
        failure_count = 0
        pages_fetched = 0
        pages_saved = 0
        pages_duplicate = 0
        child_links_added = 0

        for i, action in enumerate(plan.actions, 1):
            logger.info(f"   [{i}/{len(plan.actions)}] 工具: {action.tool}")
            if action.expected_outcome:
                logger.debug(f"      预期: {action.expected_outcome[:50]}...")

            result = await self._execute_action(action)
            action_results.append({
                "tool": action.tool,
                "args": action.args,
                **result
            })

            self.stats["actions_executed"] += 1

            if result.get("success"):
                success_count += 1
                self.stats["actions_success"] += 1
                logger.info(f"      ✅ 成功 ({result.get('duration', 0):.1f}s)")
            else:
                failure_count += 1
                self.stats["actions_failed"] += 1
                logger.warning(f"      ❌ 失败: {result.get('error', 'unknown')}")

            inner_result = result.get("result", {})
            if isinstance(inner_result, dict):
                pages_fetched += inner_result.get("fetched", 0)
                pages_saved += inner_result.get("saved", 0)
                pages_duplicate += inner_result.get("duplicate", 0)
                child_links_added += inner_result.get("child_links_added", 0)

            if self.state.is_completed():
                logger.success("🎉 已达到目标！")
                break

        total_duration = time.time() - start_time

        report = ExecutionReport(
            plan_id=plan.plan_id,
            total_actions=len(action_results),
            success_count=success_count,
            failure_count=failure_count,
            pages_fetched=pages_fetched,
            pages_saved=pages_saved,
            pages_duplicate=pages_duplicate,
            child_links_added=child_links_added,
            total_duration=total_duration,
            action_results=action_results
        )

        logger.info(f"✅ 计划执行完成:")
        logger.info(f"   成功: {success_count}/{len(action_results)}")
        logger.info(f"   抓取: {pages_fetched}, 保存: {pages_saved}, 重复: {pages_duplicate}")
        if child_links_added > 0:
            logger.info(f"   🔗 新增子链接: {child_links_added}")
        logger.info(f"   耗时: {total_duration:.1f}s")

        if settings.log.log_state_summary:
            progress = self.state.get_progress_summary()
            logger.info(f"   当前进度: {progress['saved']}/{progress['target']} ({progress['progress_pct']}%)")

        return report

    def _log_final_stats(self):
        """打印最终统计"""
        logger.debug(f"⚡ Executor 统计:")
        logger.debug(f"   执行计划: {self.stats['plans_executed']}")
        logger.debug(f"   执行行动: {self.stats['actions_executed']}")
        logger.debug(f"   成功: {self.stats['actions_success']}")
        logger.debug(f"   失败: {self.stats['actions_failed']}")

    def get_stats(self) -> Dict:
        stats = self.stats.copy()
        stats["toolbox"] = self.toolbox.get_stats()
        return stats
