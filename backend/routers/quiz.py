"""
农业知识题目训练 API（工业级重构版）
=====================================
重构要点：
  1. 新增 /grade_semantic 接口：调用 graph.py 的 run_grading 进行 AI 语义评分
     废弃旧的字符串匹配方式用于简答题批改
  2. /grade 接口保留用于客观题（选择/判断/填空），仍采用精确匹配
  3. 题目持久化失败时记录详细错误，便于排查
  4. 新增 /sync-profile 接口用于训练数据画像同步
  5. 批量批改增加事务安全保护
"""
import uuid
import logging
import traceback

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from backend.database import get_db
from backend.models import FarmerBasic, QuizQuestion
from backend.schemas import (
    QuizRequest, QuizResponse, QuestionItem,
    AnswerSubmit, GradeResult,
    BatchAnswerSubmit, BatchGradeResult,
    SemanticGradeRequest, SemanticGradeResult,
    SyncProfileRequest,
    WrongQuestionItem, WrongQuestionListResponse,
)
from backend.agent_bridge import (
    call_quiz_agent, call_grading_agent,
    AgentTimeoutError, AgentError,
)
from backend.security import get_current_user

router = APIRouter(prefix="/api/quiz", tags=["题目训练"])
logger = logging.getLogger(__name__)


# ─── 公共：从数据库查找题目 ──────────────────────────────

async def _get_question(
    db: AsyncSession,
    session_id: str,
    question_index: int,
) -> QuizQuestion:
    """根据 session_id + question_index 查找题目，不存在则抛 404"""
    result = await db.execute(
        select(QuizQuestion).where(
            QuizQuestion.session_id == session_id,
            QuizQuestion.question_index == question_index,
        )
    )
    question = result.scalar_one_or_none()
    if not question:
        raise HTTPException(
            status_code=404,
            detail=(
                f"题目不存在：session_id='{session_id}', "
                f"question_index={question_index}"
            ),
        )
    return question


# ─── 生成题目 ─────────────────────────────────────────────

@router.post("/generate", response_model=QuizResponse)
async def generate_quiz(
    req: QuizRequest,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """根据主题和农户画像实时生成题目，并持久化到数据库"""

    # 普通用户固定使用本人 farmer_id，管理员可指定
    farmer_id = req.farmer_id if current_user.role == "admin" and req.farmer_id else current_user.farmer_id

    # ── 0. 预校验：farmer_id 必须存在 ──
    if farmer_id:
        farmer = await db.get(FarmerBasic, farmer_id)
        if not farmer:
            raise HTTPException(
                status_code=404,
                detail=f"农户 '{farmer_id}' 不存在，请先创建农户档案",
            )

    # ── 1. 调用 Agent 生成题目 ──
    try:
        result = await call_quiz_agent(
            category=req.category,
            farmer_id=farmer_id,
            question_type=req.question_type,
        )
    except AgentTimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except AgentError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        logger.error(f"[Quiz] 生成题目失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=500,
            detail=f"生成题目失败: {type(e).__name__}",
        )

    # ── 2. 为本次出题生成 session_id 并持久化 ──
    session_id = str(uuid.uuid4())
    questions_raw = result.get("questions", [])

    try:
        for idx, q in enumerate(questions_raw):
            if hasattr(q, "model_dump"):
                q = q.model_dump()
            elif hasattr(q, "dict"):
                q = q.dict()

            db.add(QuizQuestion(
                farmer_id=farmer_id,
                session_id=session_id,
                question_index=idx,
                category=req.category,
                question_type=q.get("type", ""),
                stem=q.get("stem", ""),
                options=q.get("options"),
                correct_answer=q.get("correct_answer", ""),
                analysis=q.get("analysis"),
                difficulty=q.get("difficulty"),
                knowledge_point=q.get("knowledge_point"),
            ))
        await db.commit()
    except Exception as e:
        logger.error(f"[Quiz] 题目持久化失败: {e}")
        logger.error(traceback.format_exc())
        await db.rollback()
        raise HTTPException(
            status_code=500,
            detail="题目生成成功但保存失败，请重试",
        )

    # ── 3. 构造响应 ──
    question_items = []
    for q in questions_raw:
        if isinstance(q, dict):
            question_items.append(QuestionItem(**q))
        elif hasattr(q, "model_dump"):
            question_items.append(QuestionItem(**q.model_dump()))
        else:
            question_items.append(q)

    return QuizResponse(
        session_id=session_id,
        category=result.get("category", req.category),
        total_score=result.get("total_score", 0.0),
        questions=question_items,
    )


# ─── 客观题批改（精确匹配）────────────────────────────────

@router.post("/grade", response_model=GradeResult)
async def grade_answer(
    submit: AnswerSubmit,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    对客观题（选择/判断/填空）进行精确匹配批改。
    后端从 quiz_question 表中查询标准答案，不接受前端传入。
    """
    question = await _get_question(db, submit.session_id, submit.question_index)
    if current_user.role != "admin" and question.farmer_id != current_user.farmer_id:
        raise HTTPException(status_code=403, detail="无权限批改其他农户题目")

    user_answer = submit.user_answer.strip()
    is_correct = user_answer.upper() == question.correct_answer.strip().upper()

    # 记录用户作答
    question.user_answer = user_answer
    question.is_correct = is_correct
    question.is_graded = True

    try:
        await db.commit()
    except Exception as e:
        logger.error(f"[Quiz] 批改结果保存失败: {e}")
        await db.rollback()
        # 保存失败不影响返回批改结果

    return GradeResult(
        question_index=submit.question_index,
        is_correct=is_correct,
        correct_answer=question.correct_answer,
        user_answer=user_answer,
        analysis=question.analysis,
    )


# ─── AI 语义批改（简答题专用）────────────────────────────

@router.post("/grade_semantic", response_model=SemanticGradeResult)
async def grade_semantic(
    req: SemanticGradeRequest,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    对简答题进行 AI 语义评分。
    后端从数据库查询题干和标准答案，调用 Agent 语义评分。
    废弃旧的字符串匹配方式。
    """
    question = await _get_question(db, req.session_id, req.question_index)
    if current_user.role != "admin" and question.farmer_id != current_user.farmer_id:
        raise HTTPException(status_code=403, detail="无权限批改其他农户题目")

    # 调用 Agent 语义评分
    try:
        grading_result = await call_grading_agent(
            question=question.stem,
            reference_answer=question.correct_answer,
            user_answer=req.user_answer,
        )
    except AgentTimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except AgentError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        logger.error(f"[Quiz] AI 语义批改失败: {e}")
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=500,
            detail=f"AI 批改服务异常: {type(e).__name__}",
        )

    # 记录批改结果
    score = grading_result.get("score", 0)
    question.user_answer = req.user_answer
    question.is_correct = score >= 60  # 60 分以上视为基本正确
    question.is_graded = True

    try:
        await db.commit()
    except Exception as e:
        logger.warning(f"[Quiz] 语义批改结果保存失败: {e}")
        try:
            await db.rollback()
        except Exception:
            pass

    return SemanticGradeResult(
        question_index=req.question_index,
        score=score,
        suggestion=grading_result.get("suggestion", ""),
        reference_answer=question.correct_answer,
        user_answer=req.user_answer,
    )


# ─── 批量批改（客观题）────────────────────────────────────

@router.post("/grade_batch", response_model=BatchGradeResult)
async def grade_batch(
    batch: BatchAnswerSubmit,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """批量提交并批改整套客观题"""
    results = []

    for answer in batch.answers:
        result = await db.execute(
            select(QuizQuestion).where(
                QuizQuestion.session_id == batch.session_id,
                QuizQuestion.question_index == answer.question_index,
            )
        )
        question = result.scalar_one_or_none()

        if not question:
            logger.warning(
                f"[Quiz] 批改时未找到题目: session_id={batch.session_id}, "
                f"index={answer.question_index}"
            )
            continue

        if current_user.role != "admin" and question.farmer_id != current_user.farmer_id:
            raise HTTPException(status_code=403, detail="无权限批改其他农户题目")

        user_answer = answer.user_answer.strip()
        is_correct = user_answer.upper() == question.correct_answer.strip().upper()

        question.user_answer = user_answer
        question.is_correct = is_correct
        question.is_graded = True

        results.append(GradeResult(
            question_index=answer.question_index,
            is_correct=is_correct,
            correct_answer=question.correct_answer,
            user_answer=user_answer,
            analysis=question.analysis,
        ))

    # 事务安全提交
    try:
        await db.commit()
    except Exception as e:
        logger.error(f"[Quiz] 批量批改结果保存失败: {e}")
        await db.rollback()
        raise HTTPException(
            status_code=500,
            detail="批改结果保存失败，请重试",
        )

    return BatchGradeResult(
        session_id=batch.session_id,
        results=results,
        total_correct=sum(1 for r in results if r.is_correct),
        total_questions=len(results),
    )


# ─── 训练数据画像同步 ────────────────────────────────────

@router.post("/sync-profile", response_model=dict)
async def sync_training_profile(
    req: SyncProfileRequest,
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    训练完成后同步成绩到农户画像。
    由前端在提交答案后异步调用。
    """
    # 普通用户固定同步本人画像，管理员可指定
    farmer_id = req.farmer_id if current_user.role == "admin" and req.farmer_id else current_user.farmer_id

    # 校验农户存在性
    if farmer_id:
        farmer = await db.get(FarmerBasic, farmer_id)
        if not farmer:
            raise HTTPException(status_code=404, detail="农户不存在")

    # 统计本次训练结果
    total = len(req.results)
    correct = sum(1 for r in req.results if r.is_correct)
    wrong_topics = [
        r.knowledge_point for r in req.results
        if not r.is_correct and r.knowledge_point
    ]

    logger.info(
        f"[Quiz] 画像同步: farmer={farmer_id}, "
        f"正确率={correct}/{total}, 薄弱点={wrong_topics}"
    )

    # TODO: 将 wrong_topics 更新到 FarmerProfileResult.weaknesses
    # 此处预留画像更新逻辑，可根据实际业务需求实现

    return {
        "message": "同步成功",
        "farmer_id": farmer_id,
        "total": total,
        "correct": correct,
        "weak_topics": wrong_topics,
    }


@router.get("/wrong_questions", response_model=WrongQuestionListResponse)
async def list_wrong_questions(
    farmer_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: FarmerBasic = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查询错题集：普通用户仅本人；管理员可指定农户。"""
    target_farmer_id = farmer_id if (current_user.role == "admin" and farmer_id) else current_user.farmer_id

    base_filter = (
        QuizQuestion.farmer_id == target_farmer_id,
        QuizQuestion.is_graded.is_(True),
        QuizQuestion.is_correct.is_(False),
    )

    total = (
        await db.execute(
            select(func.count()).select_from(QuizQuestion).where(*base_filter)
        )
    ).scalar() or 0

    rows = (
        await db.execute(
            select(QuizQuestion)
            .where(*base_filter)
            .order_by(QuizQuestion.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return WrongQuestionListResponse(
        total=total,
        page=page,
        page_size=page_size,
        data=[WrongQuestionItem.model_validate(r) for r in rows],
    )

