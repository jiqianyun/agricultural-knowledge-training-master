"""
LangGraph 状态图定义 — RAG Agent 核心流转逻辑（工业级重构版）
=============================================================
重构要点：
  1. 持久化升级：默认 MemorySaver，可通过配置切换到 PostgreSQL 持久化
     使用工厂函数 _create_checkpointer() 延迟决策
  2. 所有 LLM 调用节点增加异常捕获，错误写入 state.error 而非直接崩溃
  3. 消除循环依赖：模块加载完成后，主动调用 agent_bridge.register_agent()
     注册 run_qa / run_quiz / run_grading，不再需要延迟导入
  4. build 函数提取为独立可测试单元

Plan → Execute → Generate → Reflect → (End | Retry)
"""

import logging
import inspect
from langgraph.graph import StateGraph, END, START
from langgraph.checkpoint.memory import MemorySaver

from .state import AgentState
from .nodes import (
    planner_node,
    executor_node,
    generator_node,
    reflector_node,
    quiz_grader_node,
)

logger = logging.getLogger(__name__)


# ============================================================
# Checkpointer 工厂
# ============================================================

def _create_checkpointer():
    """
    创建检查点持久化后端。

    生产环境建议使用 PostgreSQL 持久化：
        pip install langgraph-checkpoint-postgres

    配置示例 (.env):
        LANGGRAPH_CHECKPOINTER=postgres
    """
    import os
    backend = os.getenv("LANGGRAPH_CHECKPOINTER", "memory")

    if backend == "postgres":
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from backend.config import settings
            logger.info("✅ 使用 PostgreSQL 检查点持久化")
            return AsyncPostgresSaver.from_conn_string(settings.pg_dsn)
        except ImportError:
            logger.warning(
                "⚠️ langgraph-checkpoint-postgres 未安装，回退到内存模式。"
                "安装命令: pip install langgraph-checkpoint-postgres"
            )
        except Exception as e:
            logger.warning(f"⚠️ PostgreSQL checkpointer 初始化失败: {e}，回退到内存模式")

    logger.info("📦 使用内存检查点（MemorySaver），重启后状态丢失")
    return MemorySaver()


# ============================================================
# 条件路由函数
# ============================================================

def route_after_plan(state: AgentState) -> str:
    """Planner 之后：grading → 直接评分，其它 → 进入 Executor"""
    if state.get("mode") == "grading":
        logger.info("🔀 grading → grader")
        return "grader"
    return "executor"


def route_after_execute(state: AgentState) -> str:
    """Executor 之后：还有待执行步骤 → 循环，全部完成 → Generator"""
    plan = state.get("plan", [])
    pending = [
        s for s in plan
        if s.action in ("fetch_profile", "search_vector", "search_graph")
        and s.status == "pending"
    ]
    if pending:
        logger.info(f"🔀 {len(pending)} steps pending → executor")
        return "executor"
    logger.info("🔀 all done → generator")
    return "generator"


def route_after_reflect(state: AgentState) -> str:
    """Reflector 之后：满意→END，不满意&可重试→Generator，超限→END"""
    ref = state.get("reflection")
    if ref is None or ref.is_satisfactory:
        logger.info("🔀 ✅ → END")
        return END
    if ref.retry_count >= ref.max_retries:
        logger.warning("🔀 ⚠️ max retries → END")
        return END
    logger.info(f"🔀 🔄 retry {ref.retry_count}/{ref.max_retries} → generator")
    return "generator"


# ============================================================
# 安全包装节点（捕获 LLM 异常）
# ============================================================

def _safe_node(node_func, node_name: str):
    """
    包装节点函数，捕获 LLM 调用异常并写入 state.error，
    避免整个图执行崩溃。
    """
    async def wrapper(state: AgentState) -> AgentState:
        try:
            # 兼容同步/异步两类节点，避免对同步返回值执行 await 导致静默失败
            result = node_func(state)
            if inspect.isawaitable(result):
                result = await result
            return result
        except Exception as e:
            logger.error(f"[{node_name}] 节点执行异常: {e}", exc_info=True)
            # 将错误信息写入 state，由后续节点或调用方处理
            return {**state, "error": f"[{node_name}] {type(e).__name__}: {e}"}

    wrapper.__name__ = node_name
    return wrapper


# ============================================================
# 构建状态图
# ============================================================

def build_rag_agent_graph():
    """
    构建并编译 RAG Agent 状态图。

    流转拓扑：

        START
          │
          ▼
      ┌─────────┐
      │ Planner │
      └────┬────┘
           │
      ┌────┴────────────────┐
      │                     │
      ▼                     ▼
    [Executor] ◄─┐      [Grader] ──▶ END
      │          │
      ├─ pending─┘
      │
      ▼
    [Generator] ◄──┐
      │            │
      ▼            │
    [Reflector]    │
      │            │
      ├─ retry ────┘
      │
      ▼
     END
    """
    wf = StateGraph(AgentState)

    # ── 添加节点（包裹安全层）──
    wf.add_node("planner",   _safe_node(planner_node, "planner"))
    wf.add_node("executor",  _safe_node(executor_node, "executor"))
    wf.add_node("generator", _safe_node(generator_node, "generator"))
    wf.add_node("reflector", _safe_node(reflector_node, "reflector"))
    wf.add_node("grader",    _safe_node(quiz_grader_node, "grader"))

    # ── 边 ──
    wf.add_edge(START, "planner")

    wf.add_conditional_edges("planner", route_after_plan, {
        "executor": "executor",
        "grader":   "grader",
    })

    wf.add_conditional_edges("executor", route_after_execute, {
        "executor":  "executor",
        "generator": "generator",
    })

    wf.add_edge("generator", "reflector")

    wf.add_conditional_edges("reflector", route_after_reflect, {
        "generator": "generator",
        END:         END,
    })

    wf.add_edge("grader", END)

    # ── 编译 ──
    checkpointer = _create_checkpointer()
    graph = wf.compile(checkpointer=checkpointer)
    logger.info("✅ RAG Agent graph compiled")
    return graph


# ============================================================
# 全局实例 & 便捷接口
# ============================================================

rag_agent = build_rag_agent_graph()


async def run_qa(
    question: str,
    farmer_id: str = "default",
    thread_id: str = "default",
) -> str:
    """问答模式入口"""
    from langchain_core.messages import HumanMessage

    result = await rag_agent.ainvoke(
        {
            "messages": [HumanMessage(content=question)],
            "farmer_id": farmer_id,
            "mode": "qa",
            "plan": [], "current_step": 0,
            "query": "", "extracted_keywords": [],
            "vector_results": [],
            "graph_results": [], "merged_context": "",
            "user_profile": None, "answer": "",
            "quiz_data": None, "reflection": None,
            "error": None,
        },
        {"configurable": {"thread_id": thread_id}},
    )

    # 检查是否有节点执行错误
    if result.get("error"):
        logger.warning(f"[run_qa] Agent 返回含错误: {result['error']}")

    answer = (result.get("answer") or "").strip()
    if not answer:
        logger.warning("[run_qa] Agent 执行完成但 answer 为空，返回兜底提示")
        return "抱歉，AI 暂时没有生成有效回答，请稍后重试。"
    return answer


async def run_quiz(
    category: str,
    farmer_id: str = "default",
    thread_id: str = "default",
) -> dict:
    """出题模式入口"""
    from langchain_core.messages import HumanMessage
    from .state import QuizData

    result = await rag_agent.ainvoke(
        {
            "messages": [HumanMessage(content=f"请出几道关于{category}的题目")],
            "farmer_id": farmer_id,
            "mode": "quiz",
            "plan": [], "current_step": 0,
            "query": category,
            "extracted_keywords": [],
            "vector_results": [], "graph_results": [],
            "merged_context": "",
            "user_profile": None, "answer": "",
            "quiz_data": QuizData(category=category),
            "reflection": None, "error": None,
        },
        {"configurable": {"thread_id": thread_id}},
    )
    return result.get("quiz_data")


async def run_grading(
    quiz_data_dict: dict,
    user_answers: list[str],
    thread_id: str = "default",
) -> dict:
    """评分模式入口"""
    from langchain_core.messages import HumanMessage
    from .state import QuizData

    qd = QuizData(**quiz_data_dict)
    qd.user_answers = user_answers

    result = await rag_agent.ainvoke(
        {
            "messages": [HumanMessage(content="请对我的答案评分")],
            "farmer_id": "default",
            "mode": "grading",
            "plan": [], "current_step": 0,
            "query": "评分",
            "extracted_keywords": [],
            "vector_results": [], "graph_results": [],
            "merged_context": "",
            "user_profile": None, "answer": "",
            "quiz_data": qd,
            "reflection": None, "error": None,
        },
        {"configurable": {"thread_id": thread_id}},
    )
    return result.get("quiz_data")


# ============================================================
# 注册 Agent 到桥接层——消除循环依赖
# ============================================================

def _register_all():
    """将所有 Agent 入口函数注册到 agent_bridge"""
    try:
        from backend.agent_bridge import register_agent
        register_agent("qa", run_qa)
        register_agent("quiz", run_quiz)
        register_agent("grading", run_grading)
    except ImportError:
        logger.warning(
            "⚠️ 无法导入 agent_bridge.register_agent，"
            "Agent 桥接层可能不可用"
        )

_register_all()
