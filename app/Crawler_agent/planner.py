"""
🧠 规划器 - planner.py (v3 — 六级优先级重构版)

修改内容 (v3):
1. ⭐ _determine_action 重写为严格六级优先级决策
   P0: 止损/变轨 → 清空 Pending URLs + supplement_queries
   P1: 抓取高优先级 URLs
   P2: 抓取中优先级 URLs（吃干抹净，不跳过）
   P3: 资源补给（H+M < 3 且无搜索词 → supplement_queries）
   P4: 消费现有搜索词 → search_web
   P5: 兜底抓取低优先级 URLs
2. ⭐ 止损时清空所有 Pending URLs，彻底切断旧路径
3. ⭐ 移除旧版"当前搜索词高优先级"逻辑，统一按全局优先级调度
"""
import uuid
from typing import List

from loguru import logger

from settings import settings
from schemas import AgentState, Plan, Action

# ⭐ 止损阈值：连续失败超过此值触发重规划
REPLAN_FAILURE_THRESHOLD = 5

# ⭐ 补给阈值：高+中优先级 URL 总数低于此值时，且无搜索词，触发补给
RESUPPLY_HM_THRESHOLD = 3


class Planner:
    """
    规划器 (v3 — 六级优先级重构版)

    决策优先级（严格从上到下）：
    P0. 止损/变轨：连续失败或 Reflector 要求重规划 → 清空 Pending + 生成新词
    P1. 抓取高优先级 URLs
    P2. 抓取中优先级 URLs（确保吃干抹净）
    P3. 资源补给：H+M < 3 且无搜索词 → LLM 生成新词
    P4. 消费现有搜索词 → search_web
    P5. 兜底：抓取低优先级 URLs
    """

    def __init__(self):
        self.stats = {"plans_created": 0}
        logger.info("🧠 Planner 初始化完成（六级优先级模式）")

    def _get_priority_distribution(self, state: AgentState) -> dict:
        """获取优先级分布"""
        if state._storage:
            return state._storage.get_priority_distribution()
        return {"high": 0, "medium": 0, "low": 0}

    def _get_total_pending_count(self, state: AgentState) -> int:
        """获取总待处理 URL 数量"""
        if state._storage:
            url_stats = state._storage.get_url_stats()
            return url_stats.get("pending", 0) + url_stats.get("retry", 0)
        return len(state.pending_urls)

    def _clear_all_pending_urls(self, state: AgentState):
        """
        ⭐ 清空所有 Pending URLs

        止损/变轨时调用，防止 Replan 后 Agent 还回头爬
        那些在"垃圾时间"中产生的低质量 URL。
        """
        if state._storage:
            # 通过 Storage 将所有 pending 状态的 URL 标记为 skipped
            try:
                state._storage.skip_all_pending_urls()
                logger.info("   🗑️ 已通过 Storage 清空所有 Pending URLs")
            except AttributeError:
                # 如果 Storage 没有该方法，通过状态清空
                state.pending_urls.clear()
                logger.info("   🗑️ 已通过 State 清空所有 Pending URLs")
        else:
            state.pending_urls.clear()
            logger.info("   🗑️ 已清空 State 中的 Pending URLs")

    def _log_planning_context(self, state: AgentState, dist: dict):
        """打印规划上下文"""
        high = dist.get("high", 0)
        medium = dist.get("medium", 0)
        low = dist.get("low", 0)
        total_pending = self._get_total_pending_count(state)

        logger.info("=" * 60)
        logger.info("📋 规划上下文（六级优先级）")
        logger.info("=" * 60)
        logger.info(f"   进度: {state.current_count}/{state.target_count}")
        logger.info(f"   连续失败: {state.consecutive_failures} 次 (阈值: {REPLAN_FAILURE_THRESHOLD})")
        logger.info(f"   Reflector 要求重规划: {'是' if state.replan_requested else '否'}")
        logger.info(f"   待用搜索词: {len(state.search_queries_pending)} 个")
        logger.info(f"   待处理URL总计: {total_pending} 个")
        logger.info(f"   优先级分布: 🔴高={high}, 🟡中={medium}, ⚪低={low}")
        logger.info(f"   无效搜索词: {len(state.bad_queries)} 个")
        if state.total_child_links_added > 0:
            logger.info(f"   🔗 累计添加子链接: {state.total_child_links_added}")
        logger.info("=" * 60)

    def _determine_action(self, state: AgentState) -> Plan:
        """
        ⭐ 六级优先级决策（严格从上到下，命中即返回）

        P0: 止损/变轨 — 连续失败或 Reflector 要求重规划
        P1: 抓取高优先级 URLs
        P2: 抓取中优先级 URLs
        P3: 资源补给 — H+M 即将耗尽且无搜索词
        P4: 消费现有搜索词
        P5: 兜底抓取低优先级 URLs
        """
        dist = self._get_priority_distribution(state)
        high = dist.get("high", 0)
        medium = dist.get("medium", 0)
        low = dist.get("low", 0)
        pending_queries = len(state.search_queries_pending)

        # 打印上下文
        self._log_planning_context(state, dist)

        # ==================================================================
        # P0: 止损/变轨
        # ------------------------------------------------------------------
        # 条件: 连续失败超过阈值 OR Reflector 要求重规划
        # 动作: 1) 清空所有 Pending URLs（切断旧路径）
        #        2) 标记当前搜索词为无效
        #        3) 生成全新搜索词（supplement_queries）
        # ==================================================================
        needs_replan = (
            state.consecutive_failures >= REPLAN_FAILURE_THRESHOLD
            or state.replan_requested
        )

        if needs_replan:
            reason_parts = []
            if state.consecutive_failures >= REPLAN_FAILURE_THRESHOLD:
                reason_parts.append(f"连续失败 {state.consecutive_failures} 次")
            if state.replan_requested:
                reason_parts.append("Reflector 建议重规划")
            reason = "、".join(reason_parts)

            logger.warning(f"🛑 [P0] 止损/变轨触发: {reason}")

            # ⭐ 如果当前搜索词效果差，标记为无效
            if state.current_search_query:
                effectiveness = state.query_effectiveness.get(state.current_search_query, 0)
                if effectiveness == 0:
                    state.mark_query_as_bad(state.current_search_query)
                    logger.info(f"   ⚠️ 搜索词 '{state.current_search_query}' 标记为无效（保存数=0）")

            # ⭐ 核心: 清空所有 Pending URLs，彻底切断旧路径
            self._clear_all_pending_urls(state)

            # 重置状态
            state.consecutive_failures = 0
            state.replan_requested = False
            state.current_search_query = None

            return Plan(
                plan_id=str(uuid.uuid4())[:8],
                goal="[P0] 止损变轨：清空旧 URL + 生成全新搜索词",
                reasoning=f"触发原因: {reason}。已清空所有 Pending URLs，通过 LLM 生成全新搜索词突破瓶颈。",
                actions=[
                    Action(
                        tool="supplement_queries",
                        args={},
                        expected_outcome="生成 3-5 个全新搜索词，开辟新的搜索方向"
                    )
                ]
            )

        # ==================================================================
        # P1: 抓取高优先级 URLs
        # ------------------------------------------------------------------
        # 条件: 存在高优先级（>=80）的 Pending URLs
        # 动作: fetch_by_priority("high")
        # 说明: 官方/学术源，命中率最高，最优先处理
        # ==================================================================
        if high > 0:
            logger.info(f"📍 [P1] 决策: 抓取 {high} 个高优先级 URLs")
            return Plan(
                plan_id=str(uuid.uuid4())[:8],
                goal=f"[P1] 抓取高优先级 URLs ({high} 个)",
                reasoning=f"存在 {high} 个高优先级 URL（官方/学术源），优先处理",
                actions=[
                    Action(
                        tool="fetch_by_priority",
                        args={"priority_level": "high"},
                        expected_outcome=f"抓取 {min(high, settings.agent.batch_size)} 个高优先级 URL"
                    )
                ]
            )

        # ==================================================================
        # P2: 抓取中优先级 URLs
        # ------------------------------------------------------------------
        # 条件: 高优先级已清空，存在中优先级（50-79）的 Pending URLs
        # 动作: fetch_by_priority("medium")
        # 说明: 确保"吃干抹净"，不跳过中优先级直接去搜新词
        # ==================================================================
        if medium > 0:
            logger.info(f"📍 [P2] 决策: 抓取 {medium} 个中优先级 URLs")
            return Plan(
                plan_id=str(uuid.uuid4())[:8],
                goal=f"[P2] 抓取中优先级 URLs ({medium} 个)",
                reasoning=f"高优先级已处理完毕，{medium} 个中优先级 URL 待处理（可信/普通源），确保吃干抹净",
                actions=[
                    Action(
                        tool="fetch_by_priority",
                        args={"priority_level": "medium"},
                        expected_outcome=f"抓取 {min(medium, settings.agent.batch_size)} 个中优先级 URL"
                    )
                ]
            )

        # ==================================================================
        # P3: 资源补给
        # ------------------------------------------------------------------
        # 条件: (高+中 < RESUPPLY_HM_THRESHOLD) AND (待用搜索词 == 0)
        # 动作: supplement_queries（通过 LLM 生成新词）
        # 说明: 高中质量资源即将/已经耗尽，且没有储备搜索词，
        #        必须先补给，否则只能去爬低优先级
        # ==================================================================
        hm_total = high + medium  # 此处 high 已为 0，但保持通用写法
        if hm_total < RESUPPLY_HM_THRESHOLD and pending_queries == 0:
            logger.warning(f"🔋 [P3] 资源补给: 高+中={hm_total}, 待用搜索词=0")
            return Plan(
                plan_id=str(uuid.uuid4())[:8],
                goal="[P3] 资源补给：LLM 生成新搜索词",
                reasoning=f"高+中优先级 URL 仅 {hm_total} 个（< {RESUPPLY_HM_THRESHOLD}），搜索词已耗尽，需要补充新词。",
                actions=[
                    Action(
                        tool="supplement_queries",
                        args={},
                        expected_outcome="生成 3-5 个新搜索词补充弹药"
                    )
                ]
            )

        # ==================================================================
        # P4: 消费现有搜索词
        # ------------------------------------------------------------------
        # 条件: 待用搜索词 > 0（高中资源耗尽，但队列里还有词）
        # 动作: search_web（搜索下一个词，收集新 URL）
        # ==================================================================
        if pending_queries > 0:
            next_query = state.search_queries_pending[0]
            logger.info(f"📍 [P4] 决策: 搜索 '{next_query}' (还剩 {pending_queries} 个)")
            return Plan(
                plan_id=str(uuid.uuid4())[:8],
                goal=f"[P4] 搜索 '{next_query}'",
                reasoning=f"高中优先级 URL 已处理完，消费下一个搜索词",
                actions=[
                    Action(
                        tool="search_web",
                        args={"query": next_query, "engine": "all"},
                        expected_outcome=f"收集新 URL (还有 {pending_queries - 1} 个搜索词)"
                    )
                ]
            )

        # ==================================================================
        # P5: 兜底 — 抓取低优先级 URLs
        # ------------------------------------------------------------------
        # 条件: 低优先级 URLs > 0（H/M 没了，搜索词没了，补给也没触发）
        # 动作: fetch_by_priority("low")
        # 说明: 只有所有高质量资源和搜索词都耗尽时，才爬低优先级
        # ==================================================================
        if low > 0:
            logger.info(f"📍 [P5] 兜底: 抓取 {low} 个低优先级 URLs")
            return Plan(
                plan_id=str(uuid.uuid4())[:8],
                goal=f"[P5] 兜底抓取低优先级 URLs ({low} 个)",
                reasoning=f"所有高中优先级 URL 和搜索词均已耗尽，处理 {low} 个低优先级 URL 作为兜底",
                actions=[
                    Action(
                        tool="fetch_by_priority",
                        args={"priority_level": "low"},
                        expected_outcome=f"抓取 {min(low, settings.agent.batch_size)} 个低优先级 URL"
                    )
                ]
            )

        # ==================================================================
        # 兜底中的兜底：全部资源耗尽，强制补给
        # ==================================================================
        logger.warning(f"📍 [兜底] 所有资源彻底耗尽，强制补给搜索词")
        return Plan(
            plan_id=str(uuid.uuid4())[:8],
            goal="[兜底] 全部资源耗尽：强制补给搜索词",
            reasoning="所有 URL 和搜索词均已处理完，强制通过 LLM 生成新的搜索词。",
            actions=[
                Action(
                    tool="supplement_queries",
                    args={},
                    expected_outcome="生成新的搜索词"
                )
            ]
        )

    async def create_plan(self, state: AgentState) -> Plan:
        """
        创建行动计划

        ⭐ 纯状态驱动决策，不调用 LLM（仅 supplement_queries 时由 Executor 调用）
        """
        self.stats["plans_created"] += 1

        plan = self._determine_action(state)

        logger.info(f"✅ 规划完成: {plan.goal}")
        logger.info(f"   理由: {plan.reasoning}")
        for i, a in enumerate(plan.actions, 1):
            if a.tool == "search_web":
                logger.info(f"   [{i}] 🔍 {a.tool}: query='{a.args.get('query', 'N/A')}'")
            elif a.tool == "fetch_by_priority":
                level = a.args.get('priority_level', 'high')
                emoji = "🔴" if level == "high" else "🟡" if level == "medium" else "⚪"
                logger.info(f"   [{i}] {emoji} {a.tool}: priority='{level}'")
            elif a.tool == "supplement_queries":
                logger.info(f"   [{i}] 🔑 {a.tool}: 动态生成新搜索词")
            else:
                logger.info(f"   [{i}] {a.tool}")

        return plan

    async def create_initial_plan(self, state: AgentState, queries: List[str]) -> Plan:
        """
        创建初始计划

        ⭐ v3: queries 通常只有 1 个（即用户主题本身），快速启动
        """
        state.add_search_queries(queries)

        logger.info("=" * 60)
        logger.info(f"📋 初始搜索词列表 (共 {len(queries)} 个)")
        logger.info("=" * 60)
        for i, q in enumerate(queries, 1):
            logger.info(f"   {i:2d}. {q}")
        logger.info("=" * 60)
        logger.info("📍 执行策略（六级优先级版）：")
        logger.info("   P0️⃣  止损/变轨 → 清空旧 URL + 补充新词")
        logger.info("   P1️⃣  抓取高优先级 URLs")
        logger.info("   P2️⃣  抓取中优先级 URLs（吃干抹净）")
        logger.info("   P3️⃣  资源补给 → LLM 生成新词")
        logger.info("   P4️⃣  消费现有搜索词 → search_web")
        logger.info("   P5️⃣  兜底抓取低优先级 URLs")
        logger.info("=" * 60)
        logger.info("🔗 深度爬取策略：")
        logger.info("   🔴 高优先级(>=80): 最大深度 5 层")
        logger.info("   🟡 中优先级(50-79): 最大深度 2 层")
        logger.info("   ⚪ 低优先级(<50): 不深度爬取")
        logger.info("=" * 60)

        first_query = queries[0] if queries else state.topic

        logger.info(f"🚀 创建初始计划: 搜索 '{first_query}'")

        return Plan(
            plan_id=str(uuid.uuid4())[:8],
            goal=f"搜索 '{first_query}'",
            reasoning=f"单词启动，首先搜索主题本身，共 {len(queries)} 个初始搜索词",
            actions=[
                Action(
                    tool="search_web",
                    args={"query": first_query, "engine": "all"},
                    expected_outcome=f"收集 URL (还有 {len(queries) - 1} 个搜索词)"
                )
            ]
        )

    def get_stats(self) -> dict:
        return self.stats.copy()
