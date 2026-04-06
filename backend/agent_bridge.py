"""
Agent 调用桥接层（工业级重构版）
=================================
重构要点：
  1. 彻底消除循环依赖：采用 注册模式 替代延迟导入补丁
     - 定义 AgentProtocol 协议类，约束 Agent 接口规范
     - graph.py 启动时调用 register_agent() 主动注册实例
     - 本模块不再 import graph.py 的任何内容
  2. 精细化超时：QA / Quiz / Grading 各用独立超时配置
  3. Agent 调用增加 LLM 异常的细化捕获（网络 / 限流 / 模型错误）
  4. 新增 call_grading_agent 支持语义评分
"""
import uuid
import asyncio
import logging
import traceback
import importlib
from typing import Optional, Callable, Awaitable, Any

from backend.config import settings

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════
#  自定义异常
# ═══════════════════════════════════════════════════════════

class AgentError(Exception):
    """Agent 内部逻辑错误"""
    pass


class AgentTimeoutError(AgentError):
    """Agent 调用超时"""
    pass


class AgentNotRegisteredError(AgentError):
    """Agent 未注册"""
    pass


# ═══════════════════════════════════════════════════════════
#  Agent 注册表——消除循环依赖的核心机制
# ═══════════════════════════════════════════════════════════

# Agent 函数签名类型
QAFunc = Callable[..., Awaitable[str]]
QuizFunc = Callable[..., Awaitable]
GradingFunc = Callable[..., Awaitable]

_registry: dict[str, Callable] = {}
_auto_register_attempted: bool = False
_auto_register_error: str = ""


def register_agent(name: str, func: Callable) -> None:
    """
    由 graph.py 在模块加载时调用，将 Agent 入口函数注册到桥接层。
    示例：
        register_agent("qa", run_qa)
        register_agent("quiz", run_quiz)
        register_agent("grading", run_grading)
    """
    _registry[name] = func
    logger.info(f"[Agent Bridge] 已注册 Agent: {name}")


def _try_auto_register_agents() -> None:
    """
    当注册表为空或缺少目标 Agent 时，自动尝试导入 graph 模块触发注册。
    该流程仅执行一次，避免重复导入开销和日志噪音。
    """
    global _auto_register_attempted, _auto_register_error
    if _auto_register_attempted:
        return

    _auto_register_attempted = True
    try:
        importlib.import_module("app.RAG_agent.graph")
        logger.info("[Agent Bridge] 已自动导入 app.RAG_agent.graph 触发 Agent 注册")
    except Exception as e:
        _auto_register_error = f"{type(e).__name__}: {e}"
        logger.error(f"[Agent Bridge] 自动注册 Agent 失败: {_auto_register_error}")
        logger.error(traceback.format_exc())


def _get_agent(name: str) -> Callable:
    """获取已注册的 Agent 函数，未注册则抛异常"""
    func = _registry.get(name)
    if func is None:
        _try_auto_register_agents()
        func = _registry.get(name)

    if func is None:
        extra = f" 自动注册错误: {_auto_register_error}" if _auto_register_error else ""
        raise AgentNotRegisteredError(
            f"Agent '{name}' 尚未注册。请确保 graph.py 已正确调用 "
            f"register_agent('{name}', ...) 并且模块已加载。{extra}"
        )
    return func


# ═══════════════════════════════════════════════════════════
#  通用 Agent 调用包装器
# ═══════════════════════════════════════════════════════════

async def _call_with_timeout(
    coro,
    timeout: int,
    label: str,
) -> Any:
    """
    带超时和异常细化的通用 Agent 调用包装。
    捕获并转换：TimeoutError → AgentTimeoutError
                 其他异常   → AgentError
    """
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except asyncio.TimeoutError:
        logger.error(f"[Agent Bridge] {label} 超时（>{timeout}s）")
        raise AgentTimeoutError(
            f"{label}响应超时（已等待 {timeout} 秒），请稍后重试"
        )
    except AgentError:
        raise  # 已是自定义异常，直接透传
    except Exception as e:
        logger.error(f"[Agent Bridge] {label} 调用失败: {e}")
        logger.error(traceback.format_exc())
        # 细化 LLM 相关异常
        err_name = type(e).__name__
        if "RateLimit" in err_name or "429" in str(e):
            raise AgentError(f"{label}：LLM 请求限流，请稍后重试")
        if "AuthenticationError" in err_name:
            raise AgentError(f"{label}：LLM API Key 无效，请联系管理员")
        raise AgentError(f"{label}内部错误: {err_name}: {e}")


# ═══════════════════════════════════════════════════════════
#  问答 Agent 调用
# ═══════════════════════════════════════════════════════════

async def call_qa_agent(
    question: str,
    farmer_id: str,
    thread_id: Optional[str] = None,
) -> dict:
    """
    调用知识检索 Agent 进行问答。

    返回:
        {"answer": str, "thread_id": str, "vector_results": ..., ...}

    异常:
        AgentTimeoutError – 调用超时
        AgentError        – Agent 内部错误
    """
    run_qa = _get_agent("qa")

    if not thread_id:
        thread_id = str(uuid.uuid4())

    timeout = settings.AGENT_TIMEOUT_QA
    logger.info(
        f"[Agent Bridge] 调用 QA Agent: question='{question[:50]}...' "
        f"farmer_id={farmer_id} timeout={timeout}s"
    )

    answer = await _call_with_timeout(
        run_qa(question=question, farmer_id=farmer_id, thread_id=thread_id),
        timeout=timeout,
        label="AI 问答服务",
    )

    logger.info(
        f"[Agent Bridge] QA Agent 返回成功, "
        f"answer 长度={len(answer) if answer else 0}"
    )
    return {
        "answer": answer,
        "thread_id": thread_id,
        "vector_results": None,
        "graph_results": None,
        "merged_context": None,
    }


# ═══════════════════════════════════════════════════════════
#  题目生成 Agent 调用
# ═══════════════════════════════════════════════════════════

async def call_quiz_agent(
    category: str,
    farmer_id: str = "default",
    thread_id: str = "default",
    question_type: Optional[str] = None,
) -> dict:
    """
    调用知识生成 Agent 生成题目。

    返回:
        QuizData 字典结构 {"category": str, "questions": [...], "total_score": float}
    """
    run_quiz = _get_agent("quiz")

    timeout = settings.AGENT_TIMEOUT_QUIZ
    logger.info(
        f"[Agent Bridge] 调用 Quiz Agent: category='{category}' "
        f"farmer_id={farmer_id} timeout={timeout}s"
    )

    result = await _call_with_timeout(
        run_quiz(category=category, farmer_id=farmer_id, thread_id=thread_id),
        timeout=timeout,
        label="题目生成服务",
    )

    # 统一转为 dict
    if hasattr(result, "model_dump"):
        quiz_data = result.model_dump()
    elif hasattr(result, "dict"):
        quiz_data = result.dict()
    elif isinstance(result, dict):
        quiz_data = result
    else:
        quiz_data = {"category": category, "questions": [], "total_score": 0.0}
        logger.warning(f"[Agent Bridge] run_quiz 返回了意外类型: {type(result)}")

    # 题型过滤
    if question_type and quiz_data.get("questions"):
        quiz_data["questions"] = [
            q for q in quiz_data["questions"]
            if (q.get("type") if isinstance(q, dict) else getattr(q, "type", None))
            == question_type
        ]

    logger.info(
        f"[Agent Bridge] Quiz Agent 返回成功, "
        f"题目数={len(quiz_data.get('questions', []))}"
    )
    return quiz_data


# ═══════════════════════════════════════════════════════════
#  语义评分 Agent 调用（新增）
# ═══════════════════════════════════════════════════════════

async def call_grading_agent(
    question: str,
    reference_answer: str,
    user_answer: str,
    thread_id: str = "default",
) -> dict:
    """
    调用 Agent 对简答题进行语义评分。

    返回:
        {"score": float, "suggestion": str}
    """
    run_grading = _get_agent("grading")

    timeout = settings.AGENT_TIMEOUT_GRADING
    logger.info(
        f"[Agent Bridge] 调用 Grading Agent: "
        f"question='{question[:30]}...' timeout={timeout}s"
    )

    result = await _call_with_timeout(
        run_grading(
            quiz_data_dict={
                "category": "grading",
                "questions": [{
                    "stem": question,
                    "correct_answer": reference_answer,
                    "type": "short",
                }],
            },
            user_answers=[user_answer],
            thread_id=thread_id,
        ),
        timeout=timeout,
        label="AI 批改服务",
    )

    # 从 result 中提取评分信息
    if hasattr(result, "model_dump"):
        result = result.model_dump()
    elif not isinstance(result, dict):
        result = {}

    # 尝试从 quiz_data 结构中提取得分
    score = result.get("total_score", 0)
    suggestion = ""
    questions = result.get("questions", [])
    if questions:
        q = questions[0] if isinstance(questions[0], dict) else {}
        score = q.get("score", score)
        suggestion = q.get("feedback", q.get("analysis", ""))

    logger.info(f"[Agent Bridge] Grading Agent 返回成功, score={score}")
    return {
        "score": score,
        "suggestion": suggestion,
    }
