"""
🤖 Agent 核心控制器 - agent_core.py (v3.1 — 新增 SSE 事件推送支持)

在 v3 基础上新增：
1. ⭐ __init__ 接受可选的 event_queue: asyncio.Queue 参数
2. ⭐ _emit(event_type, data) 辅助方法：向队列推送事件
3. ⭐ run() 主循环中在关键节点调用 _emit()，零侵入不影响 CLI 模式
4. ⭐ 其余逻辑 100% 保持不变
"""
import asyncio
import json
from datetime import datetime
from typing import List, Dict, Optional
from pathlib import Path

from loguru import logger

from settings import settings
from schemas import AgentState, Plan, SAFETY_MAX_ITERATIONS
from planner import Planner
from executor import Executor
from reflector import Reflector
from storage import CrawlerStorage, resume_task, list_all_tasks


class CrawlerAgent:
    """
    智能爬虫 Agent (v3.1 — SSE 事件推送)

    新增 event_queue 参数：
    - 如果传入了 asyncio.Queue，Agent 运行过程中的关键事件会被推入队列
    - 如果为 None（默认），行为与 v3 完全一致，不受影响
    """

    def __init__(
        self,
        topic: str = None,
        keywords: Optional[List[str]] = None,
        target_count: int = 50,
        output_dir: Optional[Path] = None,
        task_id: str = None,
        resume: bool = False,
        event_queue: Optional[asyncio.Queue] = None,  # ⭐ 新增
    ):
        # ⭐ 事件队列（供 SSE 推送）
        self._event_queue = event_queue

        self.output_dir = output_dir or settings.storage.output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.storage = CrawlerStorage(
            db_path=settings.storage.db_file,
            task_id=task_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        )

        if resume and task_id:
            self.state = self._resume_state(task_id)
            if not self.state:
                raise ValueError(f"任务 {task_id} 不存在或无法恢复")
        else:
            self.state = AgentState(
                topic=topic,
                keywords=keywords or [],
                target_count=target_count,
                max_iterations=SAFETY_MAX_ITERATIONS,
                task_id=self.storage.task_id
            )
            self.state.set_storage(self.storage)
            self.storage.create_task(topic, keywords or [], target_count)

        # 组件
        self.planner = Planner()
        self.executor: Optional[Executor] = None
        self.reflector = Reflector()

        self._log_init_info()

    # =========================================================================
    # ⭐ 事件推送（SSE 专用）
    # =========================================================================

    async def _emit(self, event_type: str, data: dict):
        """
        向 event_queue 推送一个事件。

        如果没有 event_queue（CLI 模式），此方法为空操作。
        如果队列满了，丢弃最旧的事件避免阻塞 Agent 主循环。
        """
        if self._event_queue is None:
            return
        event = {
            "event": event_type,
            "data": data,
            "timestamp": datetime.now().isoformat(),
        }
        try:
            self._event_queue.put_nowait(event)
        except asyncio.QueueFull:
            # 队列满时丢弃最旧的事件
            try:
                self._event_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self._event_queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

    async def _emit_progress(self):
        """推送当前进度快照"""
        progress = self.state.get_progress_summary()
        await self._emit("progress", {
            "saved": progress["saved"],
            "target": progress["target"],
            "progress_pct": progress["progress_pct"],
            "iteration": self.state.iteration,
            "pending_urls": progress["pending"],
            "pending_queries": progress["queries_pending"],
            "elapsed_seconds": progress["elapsed_seconds"],
        })

    # =========================================================================
    # 以下方法与 v3 完全一致（除了 run() 中插入 _emit 调用）
    # =========================================================================

    def _resume_state(self, task_id: str) -> Optional[AgentState]:
        """恢复状态"""
        logger.info(f"🔄 尝试恢复任务: {task_id}")

        self.storage.reset_fetching_to_pending()

        snapshot = self.storage.load_state_snapshot()
        if snapshot:
            state = AgentState.from_state_dict(snapshot, self.storage)

            articles = self.storage.get_saved_articles()
            state.current_count = len(articles)
            state.search_queries_pending = self.storage.get_pending_queries()

            state.max_iterations = SAFETY_MAX_ITERATIONS

            logger.success(f"✅ 恢复成功:")
            logger.info(f"   主题: {state.topic}")
            logger.info(f"   进度: {state.current_count}/{state.target_count}")
            logger.info(f"   迭代: {state.iteration}")
            logger.info(f"   待处理搜索词: {len(state.search_queries_pending)} 个")
            logger.info(f"   无效搜索词: {len(state.bad_queries)} 个")
            logger.info(f"   当前搜索词: {state.current_search_query or '无'}")

            return state

        task = self.storage.get_task(task_id)
        if task:
            keywords = json.loads(task.get('keywords', '[]')) if task.get('keywords') else []
            state = AgentState(
                topic=task['topic'],
                keywords=keywords,
                target_count=task['target_count'],
                task_id=task_id,
                max_iterations=SAFETY_MAX_ITERATIONS
            )
            state.set_storage(self.storage)

            articles = self.storage.get_saved_articles()
            state.current_count = len(articles)
            state.iteration = task.get('iteration', 0)
            state.search_queries_pending = self.storage.get_pending_queries()

            logger.success(f"✅ 从任务记录恢复:")
            logger.info(f"   主题: {state.topic}")
            logger.info(f"   进度: {state.current_count}/{state.target_count}")
            logger.info(f"   待处理搜索词: {len(state.search_queries_pending)} 个")

            return state

        return None

    def _log_init_info(self):
        """打印初始化信息"""
        def mask_api_key(key: str) -> str:
            if not key or len(key) < 8:
                return "***"
            return f"{key[:4]}****{key[-4:]}"

        logger.info("=" * 60)
        logger.info("🤖 智能爬虫 Agent 初始化（v3.1 SSE 支持）")
        logger.info("=" * 60)
        logger.info(f"   任务ID: {self.state.task_id}")
        logger.info(f"   主题: {self.state.topic}")
        logger.info(f"   关键词: {self.state.keywords}")
        logger.info(f"   目标: {self.state.target_count} 篇")
        logger.info(f"   ⭐ 安全熔断值: {SAFETY_MAX_ITERATIONS} 次迭代")
        logger.info(f"   ⭐ 事件队列: {'已启用 (SSE模式)' if self._event_queue else '未启用 (CLI模式)'}")
        logger.info("=" * 60)

    async def _initialize(self) -> List[str]:
        """初始化（⭐ v3: 单词启动，不调用 LLM）"""
        logger.info("📦 初始化中...")

        self.executor = Executor(self.state)
        await self.executor.start()

        if self.state.search_queries_pending:
            logger.info(f"🔑 已有 {len(self.state.search_queries_pending)} 个待用搜索词（恢复模式）")
            return self.state.search_queries_pending

        initial_query = self.state.topic
        queries = [initial_query]

        logger.info(f"🔑 单词启动: 使用主题 '{initial_query}' 作为唯一初始搜索词")
        self.state.add_search_queries(queries)

        return queries

    def _should_reflect(self, report=None) -> bool:
        if self.state.iteration > 0 and self.state.iteration % settings.agent.reflect_every_n == 0:
            return True
        if self.state.consecutive_failures >= 3:
            return True
        if report and report.pages_fetched > 0 and report.pages_saved == 0:
            return True
        return False

    def _is_done(self) -> bool:
        if self.state.is_completed():
            return True
        if self.state.is_safety_limit_reached():
            logger.warning(f"⚠️ 达到安全熔断值 {SAFETY_MAX_ITERATIONS}，强制停止")
            return True
        return False

    def _save_checkpoint(self):
        state_dict = self.state.get_state_dict()
        self.storage.save_state_snapshot(state_dict)
        self.storage.update_task_progress(self.state.current_count, self.state.iteration)
        logger.debug(f"💾 检查点已保存 (迭代 {self.state.iteration})")

    def _log_iteration_summary(self):
        if settings.log.log_state_summary:
            progress = self.state.get_progress_summary()
            logger.info(f"   📊 进度: {progress['saved']}/{progress['target']} ({progress['progress_pct']}%)")
            logger.info(f"   📊 URL: 待处理={progress['pending']}, 抓取中={progress.get('fetching', 0)}, 已访问={progress['visited']}")
            logger.info(f"   📊 搜索词: 已用={progress['queries_used']}, 待用={progress['queries_pending']}, 无效={progress.get('bad_queries', 0)}")
            if progress.get('current_query'):
                logger.info(f"   📊 当前搜索词: {progress['current_query']}")
            logger.info(f"   📊 连续失败: {progress.get('consecutive_failures', 0)}, 重规划请求: {'是' if progress.get('replan_requested') else '否'}")

            if self.storage:
                pending_depth = self.storage.get_depth_distribution(status='pending')
                if pending_depth:
                    depth_str = ", ".join([f"depth_{d}={c}" for d, c in sorted(pending_depth.items())])
                    logger.info(f"   📊 待处理URL深度分布: {depth_str}")

                priority_dist = self.storage.get_priority_distribution()
                if priority_dist:
                    logger.info(f"   📊 待处理URL优先级分布: 🔴高={priority_dist.get('high', 0)}, 🟡中={priority_dist.get('medium', 0)}, ⚪低={priority_dist.get('low', 0)}")

    async def run(self) -> List[Dict]:
        """
        运行 Agent（⭐ v3.1：在关键节点推送 SSE 事件）
        """
        try:
            # ⭐ 初始化
            queries = await self._initialize()
            await self._emit("init", {
                "message": f"初始化完成，主题: {self.state.topic}",
                "topic": self.state.topic,
                "target_count": self.state.target_count,
            })

            # 创建初始计划
            plan = await self.planner.create_initial_plan(self.state, queries)
            await self._emit("plan", {
                "message": f"初始计划: {plan.goal}",
                "plan_goal": plan.goal,
                "plan_reasoning": plan.reasoning,
            })

            # 主循环: Plan -> Act -> Reflect (目标导向)
            while not self._is_done():
                self.state.iteration += 1

                logger.info(f"\n{'='*60}")
                logger.info(f"🔄 迭代 #{self.state.iteration} | 已保存: {self.state.current_count}/{self.state.target_count} | 安全熔断: {SAFETY_MAX_ITERATIONS}")
                logger.info(f"{'='*60}")

                self._log_iteration_summary()

                # ⭐ 推送迭代开始事件
                await self._emit("iteration", {
                    "message": f"开始迭代 #{self.state.iteration}",
                    "iteration": self.state.iteration,
                    "plan_goal": plan.goal,
                })

                # ==== ACT: 执行计划 ====
                await self._emit("executing", {
                    "message": f"正在执行: {plan.goal}",
                    "actions": [
                        {"tool": a.tool, "args": a.args}
                        for a in plan.actions
                    ],
                })

                report = await self.executor.execute_plan(plan)

                # ⭐ 推送执行结果
                await self._emit("executed", {
                    "message": f"执行完成: 保存 {report.pages_saved} 篇, 抓取 {report.pages_fetched} 页",
                    "pages_fetched": report.pages_fetched,
                    "pages_saved": report.pages_saved,
                    "pages_duplicate": report.pages_duplicate,
                    "success_count": report.success_count,
                    "failure_count": report.failure_count,
                    "duration": round(report.total_duration, 1),
                })

                # ==== 推送进度 ====
                await self._emit_progress()

                # ==== 保存检查点 ====
                self._save_checkpoint()

                # ==== REFLECT: 反思（条件增强）====
                if self._should_reflect(report):
                    await self._emit("reflecting", {
                        "message": "正在进行反思分析...",
                    })

                    reflection = await self.reflector.reflect(plan, report, self.state)

                    # ⭐ 推送反思结果
                    await self._emit("reflected", {
                        "message": reflection.summary,
                        "overall_success": reflection.overall_success,
                        "should_replan": reflection.should_replan,
                        "lessons": reflection.lessons_learned[:3],
                        "adjustments": reflection.strategy_adjustments[:3],
                    })

                    if reflection.task_completed:
                        logger.success("🎉 任务完成!")
                        break

                    if reflection.should_replan:
                        logger.warning("🔄 反思触发重规划，下一轮将生成新搜索词")
                        await self._emit("replan", {
                            "message": "反思触发重规划，将生成新的搜索策略",
                        })
                else:
                    check = self.reflector.quick_check(self.state)
                    if not check["continue"]:
                        logger.info(f"⏹️ 停止原因: {check['reason']}")
                        break

                # ==== PLAN: 制定下一步计划 ====
                plan = await self.planner.create_plan(self.state)

                # ⭐ 推送新计划
                await self._emit("plan", {
                    "message": f"新计划: {plan.goal}",
                    "plan_goal": plan.goal,
                    "plan_reasoning": plan.reasoning,
                })

                await asyncio.sleep(0.3)

            # 标记任务完成
            if self.state.is_completed():
                self.storage.mark_task_completed()

            return self._get_results()

        except KeyboardInterrupt:
            logger.warning("⚠️ 用户中断，保存检查点...")
            self._save_checkpoint()
            return self._get_results()

        except asyncio.CancelledError:
            # ⭐ 被 server.py 取消时，优雅退出
            logger.warning("⚠️ 任务被取消，保存检查点...")
            self._save_checkpoint()
            raise  # 重新抛出，让 _run_agent_task 捕获

        except Exception as e:
            logger.error(f"❌ 运行出错: {e}")
            import traceback
            traceback.print_exc()
            self._save_checkpoint()
            await self._emit("error", {"message": f"运行出错: {e}"})
            return self._get_results()

        finally:
            await self._cleanup()

    def _get_results(self) -> List[Dict]:
        return [
            {"url": a["url"], "title": a["title"], "score": a.get("score", 0)}
            for a in self.state.saved_articles
        ]

    async def _cleanup(self):
        if self.executor:
            await self.executor.stop()

        self._log_final_stats()
        self._save_report()

        if settings.storage.export_on_complete:
            export_path = self.output_dir / f"articles_{self.state.task_id}.jsonl"
            self.storage.export_articles(export_path, include_content=True)

    def _log_final_stats(self):
        progress = self.state.get_progress_summary()

        logger.info("\n" + "=" * 60)
        logger.info("📊 最终统计")
        logger.info("=" * 60)
        logger.info(f"  🆔 任务ID: {self.state.task_id}")
        logger.info(f"  ⏱️ 耗时: {progress['elapsed_seconds']:.1f}s")
        logger.info(f"  🔄 迭代: {self.state.iteration} (安全上限: {SAFETY_MAX_ITERATIONS})")
        logger.info(f"  📚 保存: {progress['saved']}/{progress['target']} ({progress['progress_pct']}%)")
        logger.info(f"  🌐 访问: {progress['visited']}")
        logger.info(f"  ❌ 失败: {progress['failed']}")
        logger.info(f"  🔁 重复: {progress['duplicate']}")
        logger.info(f"  📝 评估: {progress['evaluated']}")
        logger.info(f"  🚫 拒绝: {progress['rejected']}")
        logger.info(f"  🔍 搜索词: 已用={progress['queries_used']}, 待用={progress['queries_pending']}, 无效={len(self.state.bad_queries)}")
        logger.info(f"  🚀 速度: {progress['pages_per_minute']:.1f} 页/分钟")

        if self.state.bad_queries:
            logger.info("-" * 60)
            logger.info("❌ 无效搜索词:")
            for q in self.state.bad_queries:
                logger.info(f"  - {q}")

        if self.state.query_effectiveness:
            logger.info("-" * 60)
            logger.info("📈 搜索词效果:")
            for q, count in sorted(self.state.query_effectiveness.items(), key=lambda x: -x[1]):
                logger.info(f"  {q}: {count} 篇")

        if self.storage:
            eval_stats = self.storage.get_evaluation_stats()
            if eval_stats.get('total_evaluated', 0) > 0:
                logger.info("-" * 60)
                logger.info("📈 评估统计:")
                logger.info(f"  评估总数: {eval_stats.get('total_evaluated', 0)}")
                logger.info(f"  通过数: {eval_stats.get('total_saved', 0)}")
                logger.info(f"  拒绝数: {eval_stats.get('total_rejected', 0)}")
                logger.info(f"  通过率: {eval_stats.get('pass_rate', 0):.1f}%")
                logger.info(f"  平均相关性: {eval_stats.get('avg_relevance', 0):.3f}")
                logger.info(f"  平均质量: {eval_stats.get('avg_quality', 0):.3f}")
                logger.info(f"  平均综合分: {eval_stats.get('avg_overall', 0):.3f}")

            saved_depth_dist = self.storage.get_saved_articles_depth_distribution()
            if saved_depth_dist:
                logger.info("-" * 60)
                logger.info("📏 深度分布 (已保存):")
                for depth, count in sorted(saved_depth_dist.items()):
                    logger.info(f"  depth={depth}: {count} 篇")

            domain_dist = self.storage.get_saved_articles_domain_distribution()
            if domain_dist:
                logger.info("-" * 60)
                logger.info("🌐 域名分布 (已保存):")
                for domain, count in list(domain_dist.items())[:10]:
                    logger.info(f"  {domain}: {count} 篇")
                if len(domain_dist) > 10:
                    logger.info(f"  ... 还有 {len(domain_dist) - 10} 个域名")

        if self.state.memory.reflections:
            logger.info("-" * 60)
            logger.info("📝 关键经验:")
            for lesson in self.state.memory.get_lessons(3):
                logger.info(f"  - {lesson[:60]}")

        logger.info("=" * 60)

        if settings.log.log_all_search_queries and self.state.search_queries_used:
            logger.info("\n📋 已使用的搜索词:")
            for i, q in enumerate(self.state.search_queries_used, 1):
                effectiveness = self.state.query_effectiveness.get(q, 0)
                badge = "✅" if effectiveness > 0 else "❌"
                logger.info(f"   {i:2d}. {badge} {q} ({effectiveness}篇)")

    def _save_report(self):
        report_file = self.output_dir / f"report_{self.state.task_id}.json"

        full_stats = self.storage.get_full_stats()

        report = {
            "task_id": self.state.task_id,
            "topic": self.state.topic,
            "keywords": self.state.keywords,
            "target": self.state.target_count,
            "saved": self.state.current_count,
            "iterations": self.state.iteration,
            "safety_limit": SAFETY_MAX_ITERATIONS,
            "stats": full_stats,
            "start_time": self.state.start_time,
            "end_time": datetime.now().isoformat(),
            "articles": [
                {"url": a["url"], "title": a["title"], "score": a.get("score", 0)}
                for a in self.state.saved_articles
            ],
            "search_queries_used": self.state.search_queries_used,
            "search_queries_pending": self.state.search_queries_pending,
            "bad_queries": self.state.bad_queries,
            "query_effectiveness": self.state.query_effectiveness,
            "lessons": self.state.memory.get_lessons(10)
        }

        with open(report_file, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

        logger.info(f"📄 报告: {report_file}")

    def get_results(self) -> List[Dict]:
        return self._get_results()


# ==============================================================================
# 便捷函数（保持不变）
# ==============================================================================

async def run_crawler(
    topic: str,
    keywords: Optional[List[str]] = None,
    target_count: int = 50,
    output_dir: Optional[Path] = None,
    task_id: str = None,
    resume: bool = False
) -> List[Dict]:
    agent = CrawlerAgent(
        topic=topic,
        keywords=keywords,
        target_count=target_count,
        output_dir=output_dir,
        task_id=task_id,
        resume=resume
    )
    return await agent.run()


def list_tasks() -> List[Dict]:
    tasks = list_all_tasks(settings.storage.db_file)

    if not tasks:
        logger.info("没有找到任何任务")
        return []

    logger.info(f"\n📋 任务列表 (共 {len(tasks)} 个):")
    logger.info("=" * 80)
    logger.info(f"{'任务ID':<20} {'主题':<15} {'进度':<12} {'状态':<10} {'创建时间':<20}")
    logger.info("-" * 80)

    for t in tasks:
        task_id = t.get('task_id', 'N/A')
        topic = t.get('topic', 'N/A')[:12]
        progress = f"{t.get('current_count', 0)}/{t.get('target_count', 0)}"
        status = t.get('status', 'unknown')
        created = t.get('created_at', 'N/A')[:19]

        logger.info(f"{task_id:<20} {topic:<15} {progress:<12} {status:<10} {created:<20}")

    logger.info("=" * 80)
    return tasks


# ==============================================================================
# 命令行入口（保持不变）
# ==============================================================================

async def main():
    import argparse

    parser = argparse.ArgumentParser(description="🤖 智能爬虫 Agent (v3.1)")
    parser.add_argument("--topic", type=str, default="苹果", help="爬取主题")
    parser.add_argument("--keywords", type=str, nargs="*", default=["种植技术", "病害防治"], help="关键词")
    parser.add_argument("--target", type=int, default=10, help="目标数量")
    parser.add_argument("--output", type=str, default=None, help="输出目录")
    parser.add_argument("--resume", action="store_true", help="恢复任务")
    parser.add_argument("--task-id", type=str, default=None, help="任务ID（恢复时使用）")
    parser.add_argument("--list-tasks", action="store_true", help="列出所有任务")

    args = parser.parse_args()

    if args.list_tasks:
        list_tasks()
        return

    if args.resume:
        if not args.task_id:
            logger.error("恢复任务需要指定 --task-id")
            return

        results = await run_crawler(
            topic=None,
            task_id=args.task_id,
            resume=True
        )
    else:
        results = await run_crawler(
            topic=args.topic,
            keywords=args.keywords,
            target_count=args.target,
            output_dir=Path(args.output) if args.output else None
        )

    logger.success(f"\n✅ 完成! 共收集 {len(results)} 篇文章")

    if results:
        logger.info("\n📚 收集的文章:")
        for i, r in enumerate(results[:10], 1):
            logger.info(f"   {i}. {r['title'][:40]}... (评分: {r.get('score', 0):.2f})")


if __name__ == "__main__":
    logger.remove()
    logger.add(
        lambda msg: print(msg, end=""),
        format=settings.log.console_format,
        level=settings.log.console_level
    )
    logger.add(
        settings.storage.logs_dir / "agent_{time}.log",
        rotation="10 MB",
        level=settings.log.file_level,
        format=settings.log.file_format
    )

    asyncio.run(main())
