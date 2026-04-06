"""
农业知识智能问答 API（工业级重构版）
=====================================
重构要点：
  1. 修复 get_threads 中 min(content) 的 BUG：
     改为子查询获取每个 thread 下按时间排序的第一条用户消息
  2. 聊天记录保存增加重试机制（最多 2 次），避免偶发数据库波动导致记录丢失
  3. 提取 _verify_farmer 为可复用依赖
  4. 细化异常分级：AgentTimeoutError → 504, AgentError → 502
"""
import uuid
import logging
import traceback
from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, asc

from backend.database import get_db
from backend.models import FarmerBasic, ChatHistory
from backend.schemas import ChatRequest, ChatResponse, ChatHistoryItem
from backend.agent_bridge import call_qa_agent, AgentTimeoutError, AgentError
from backend.security import get_current_user

router = APIRouter(prefix="/api/chat", tags=["智能问答"])
logger = logging.getLogger(__name__)

# ── 保存聊天记录的最大重试次数 ───────────────
_SAVE_MAX_RETRIES = 2


# ─── 公共依赖：校验农户是否存在 ───────────────────────────

async def _verify_farmer(farmer_id: str, db: AsyncSession) -> None:
    """检查 farmer_id 是否存在，不存在则抛 404"""
    basic = await db.get(FarmerBasic, farmer_id)
    if not basic or basic.is_deleted:
        raise HTTPException(
            status_code=404,
            detail=f"农户 '{farmer_id}' 不存在，请先创建农户档案",
        )


# ─── 保存聊天记录（带重试）────────────────────────────────

async def _save_chat_records(
    db: AsyncSession,
    farmer_id: str,
    thread_id: str,
    question: str,
    answer: str,
    meta: Optional[dict] = None,
) -> bool:
    """
    保存用户问题和 AI 回答到聊天记录表。
    失败时自动重试，最终失败返回 False（不影响主流程）。
    """
    for attempt in range(1, _SAVE_MAX_RETRIES + 1):
        try:
            db.add(ChatHistory(
                farmer_id=farmer_id,
                thread_id=thread_id,
                role="user",
                content=question,
            ))
            db.add(ChatHistory(
                farmer_id=farmer_id,
                thread_id=thread_id,
                role="assistant",
                content=answer,
                meta_info=meta,
            ))
            await db.commit()
            return True
        except Exception as e:
            logger.warning(
                f"[Chat] 保存聊天记录失败 (尝试 {attempt}/{_SAVE_MAX_RETRIES}): {e}"
            )
            try:
                await db.rollback()
            except Exception:
                pass
    return False


# ─── 发送问题 ─────────────────────────────────────────────

@router.post("/ask", response_model=ChatResponse)
async def ask_question(
    req: ChatRequest,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """发送问题，调用 Agent 获取回答"""

    # 普通用户固定使用本人 farmer_id，管理员可指定
    farmer_id = req.farmer_id if current_user.role == "admin" and req.farmer_id else current_user.farmer_id

    # ── 0. 预校验：农户必须存在 ──
    await _verify_farmer(farmer_id, db)

    thread_id = req.thread_id or str(uuid.uuid4())

    # ── 1. 调用 Agent ──
    try:
        result = await call_qa_agent(
            question=req.question,
            farmer_id=farmer_id,
            thread_id=thread_id,
        )
    except AgentTimeoutError as e:
        logger.error(f"[Chat] Agent 超时: {e}")
        raise HTTPException(status_code=504, detail=str(e))
    except AgentError as e:
        logger.error(f"[Chat] Agent 错误: {e}")
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        logger.error(f"[Chat] 未预期异常: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=500,
            detail=f"服务器内部错误: {type(e).__name__}",
        )

    # ── 2. 保存聊天记录（带重试，非关键路径）──
    saved = await _save_chat_records(
        db=db,
        farmer_id=farmer_id,
        thread_id=thread_id,
        question=req.question,
        answer=result["answer"],
        meta={
            "vector_results": result.get("vector_results"),
            "graph_results": result.get("graph_results"),
        },
    )
    if not saved:
        logger.error("[Chat] 聊天记录最终保存失败，但不影响回答返回")

    # ── 3. 返回结果 ──
    return ChatResponse(
        answer=result["answer"],
        thread_id=thread_id,
        vector_results=result.get("vector_results"),
        graph_results=result.get("graph_results"),
        merged_context=result.get("merged_context"),
    )


# ─── 获取聊天历史 ─────────────────────────────────────────

@router.get("/history", response_model=list[ChatHistoryItem])
async def get_chat_history(
    farmer_id: Optional[str] = None,
    thread_id: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取指定农户/会话的聊天历史"""
    resolved_farmer_id = farmer_id if current_user.role == "admin" and farmer_id else current_user.farmer_id

    query = (
        select(ChatHistory)
        .where(ChatHistory.farmer_id == resolved_farmer_id)
        .order_by(ChatHistory.created_at.asc())
        .limit(limit)
    )
    if thread_id:
        query = query.where(ChatHistory.thread_id == thread_id)

    result = await db.execute(query)
    messages = result.scalars().all()

    return [
        ChatHistoryItem(
            role=m.role,
            content=m.content,
            created_at=m.created_at,
        )
        for m in messages
    ]


# ─── 获取会话列表（已修复 first_message 逻辑）────────────

@router.get("/threads", response_model=list[dict])
async def get_threads(
    farmer_id: Optional[str] = None,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    resolved_farmer_id = farmer_id if current_user.role == "admin" and farmer_id else current_user.farmer_id

    """
    获取指定农户的所有会话列表。

    修复说明：
    原实现使用 func.min(ChatHistory.content) 获取"第一条消息"，
    但 min() 按字典序排列，会返回字母/Unicode 序最小的内容，而非时间最早的消息。

    正确做法：使用 DISTINCT ON（PostgreSQL）或关联子查询，
    取每个 thread_id 下 created_at 最小的那条记录的 content。
    """
    # 备选实现（更简洁，适用于 PostgreSQL DISTINCT ON）
    # 如果上面的 JOIN 方案过于复杂，可用以下两步查询替代：
    # Step 1: 获取每个 thread 的统计信息
    stats_result = await db.execute(
        select(
            ChatHistory.thread_id,
            func.max(ChatHistory.created_at).label("last_time"),
            func.count(ChatHistory.id).label("msg_count"),
        )
        .where(
            ChatHistory.farmer_id == resolved_farmer_id,
            ChatHistory.role == "user",
        )
        .group_by(ChatHistory.thread_id)
        .order_by(desc("last_time"))
    )
    thread_stats = stats_result.all()

    # Step 2: 为每个 thread 查询第一条消息
    threads = []
    for row in thread_stats:
        first_msg_result = await db.execute(
            select(ChatHistory.content)
            .where(
                ChatHistory.farmer_id == resolved_farmer_id,
                ChatHistory.thread_id == row.thread_id,
                ChatHistory.role == "user",
            )
            .order_by(asc(ChatHistory.created_at))
            .limit(1)
        )
        first_content = first_msg_result.scalar_one_or_none() or ""

        threads.append({
            "thread_id": row.thread_id,
            "first_message": (
                (first_content[:30] + "...") if len(first_content) > 30 else first_content
            ),
            "last_time": row.last_time.isoformat() if row.last_time else None,
            "msg_count": row.msg_count,
        })

    return threads


# ─── 新建会话 ─────────────────────────────────────────────

@router.post("/new_thread", response_model=dict)
async def new_thread():
    """生成新的会话 ID"""
    return {"thread_id": str(uuid.uuid4())}
