"""
RAG Agent 节点实现 — LangGraph 状态机的核心逻辑

Plan-Execute-Reflect 模式的五个核心节点：
  1. PlannerNode   – 分析意图，生成执行计划
  2. ExecutorNode  – 执行工具调用（画像/向量/图谱）
  3. GeneratorNode – 生成回答或题目
  4. ReflectorNode – 质量反思与校验
  5. QuizGraderNode– 答题评分

✅ 修复说明：
  - 修复1: 图谱检索前使用 LLM 提取关键词，替代整句 CONTAINS 匹配
  - 修复2: graph_context 传入实际图谱检索结果，不再硬编码 "(已合并)"
  - 修复3: 重试时将 Reflector 的 suggestions 注入 Generator 的 prompt
"""

import os
import json
import logging
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import (
    HumanMessage, AIMessage, SystemMessage,
)

from .state import (
    AgentState, PlanStep, UserProfile,
    QuizData, ReflectionResult,
)
from .tools import (
    fetch_farmer_profile,
    search_vector_db,
    search_knowledge_graph,
)
from .prompts import (
    PLANNER_SYSTEM_PROMPT,
    QA_GENERATOR_SYSTEM_PROMPT,
    QUIZ_GENERATOR_SYSTEM_PROMPT,
    REFLECTOR_QA_PROMPT,
    REFLECTOR_QUIZ_PROMPT,
    GRADER_SYSTEM_PROMPT,
    KEYWORD_EXTRACTION_PROMPT,
)
from .schemas import (
    ExecutionPlan, QuizGenerationOutput,
    GradingResult, ReflectionOutput,
    KeywordExtractionOutput,
)

load_dotenv()
logger = logging.getLogger(__name__)

# ============================================================
# LLM 实例
# ============================================================
llm = ChatOpenAI(
    model=os.getenv("LLM_MODEL_NAME", "gpt-4o"),
    temperature=0.3,
    openai_api_key=os.getenv("LLM_API_KEY", ""),
    openai_api_base=os.getenv("LLM_BASE_URL", None),
)

llm_structured = ChatOpenAI(
    model=os.getenv("LLM_MODEL_NAME", "gpt-4o"),
    temperature=0.1,
    openai_api_key=os.getenv("LLM_API_KEY", ""),
    openai_api_base=os.getenv("LLM_BASE_URL", None),
)


# ============================================================
# 辅助函数：LLM 关键词提取（✅ 修复1 核心）
# ============================================================
def _extract_keywords(query: str) -> list[str]:
    """
    使用 LLM 从用户问题中提取关键实体/关键词，
    用于知识图谱的精准检索。
    """
    try:
        s_llm = llm_structured.with_structured_output(
            KeywordExtractionOutput
        )
        result = s_llm.invoke([
            SystemMessage(content=KEYWORD_EXTRACTION_PROMPT),
            HumanMessage(content=f'请从以下问题中提取关键词，以json格式返回，字段名必须为"keywords"：\n{query}'),
        ])
        keywords = result.keywords if result.keywords else []
        logger.info(f"🔑 [关键词提取] '{query[:40]}...' -> {keywords}")
        return keywords
    except Exception as e:
        logger.warning(f"⚠️ 关键词提取失败: {e}，使用原始查询")
        return [query]


# ============================================================
# 辅助函数：构建反思反馈文本（✅ 修复3 核心）
# ============================================================
def _build_reflection_feedback(state: AgentState) -> str:
    """
    从 state 中读取 Reflector 的反馈结果，
    生成注入 Generator prompt 的反馈文本。
    如果没有反思结果或已满意，返回空字符串。
    """
    reflection = state.get("reflection")
    if reflection is None or reflection.is_satisfactory:
        return ""

    feedback_parts = []
    feedback_parts.append("\n## ⚠️ 上一轮质量检查反馈（请务必改进以下问题）")

    if reflection.issues:
        feedback_parts.append("### 发现的问题：")
        for i, issue in enumerate(reflection.issues, 1):
            feedback_parts.append(f"  {i}. {issue}")

    if reflection.suggestions:
        feedback_parts.append("### 改进建议：")
        for i, sug in enumerate(reflection.suggestions, 1):
            feedback_parts.append(f"  {i}. {sug}")

    feedback_parts.append(
        "\n⚠️ 请在本次回答中认真落实以上改进建议，"
        "特别是个性化内容（地区、作物、薄弱知识点）。\n"
    )

    return "\n".join(feedback_parts)


# ============================================================
# 辅助函数：格式化图谱结果为可读文本（✅ 修复2 核心）
# ============================================================
def _format_graph_context(graph_results: list[dict]) -> str:
    """
    将知识图谱检索结果格式化为 LLM 可读的文本。
    不再硬编码为 "(已合并)"。
    """
    if not graph_results:
        return "无图谱检索结果"

    parts = []
    entities = [r for r in graph_results if r.get("type") == "entity"]
    relations = [r for r in graph_results if r.get("type") == "relation"]

    if entities:
        parts.append("### 相关实体：")
        for e in entities:
            labels = ", ".join(e.get("labels", []))
            parts.append(f"- 【{labels}】{e.get('name', '未知')}")
            if e.get("desc"):
                parts.append(f"  描述: {e['desc']}")

    if relations:
        parts.append("### 相关关系：")
        for r in relations:
            rels = " → ".join(
                rel if isinstance(rel, str) else str(rel)
                for rel in r.get("relations", [])
            )
            tgt_types = ", ".join(r.get("target_types", []))
            parts.append(
                f"- {r.get('source', '?')} —[{rels}]→ "
                f"{r.get('target', '?')}（{tgt_types}）"
            )

    return "\n".join(parts)


# ============================================================
# Node 1 ─ Planner（计划）
# ============================================================
def planner_node(state: AgentState) -> dict[str, Any]:
    """
    分析用户意图，生成多步执行计划。

    读取: messages
    写入: plan, mode, query, current_step
    """
    logger.info("📋 [Planner] 分析意图…")

    last_msg = state["messages"][-1]
    user_query = (
        last_msg.content
        if hasattr(last_msg, "content")
        else str(last_msg)
    )

    structured = llm_structured.with_structured_output(ExecutionPlan)

    planner_messages = [
        SystemMessage(content=PLANNER_SYSTEM_PROMPT),
        HumanMessage(content=f"用户输入: {user_query}"),
    ]

    # ── 日志：Planner LLM 对话 ──
    logger.info("=" * 60)
    logger.info("📋 [Planner] LLM 对话")
    logger.info("-" * 60)
    for msg in planner_messages:
        role = msg.__class__.__name__
        logger.info(f"  [{role}]: {msg.content[:200]}...")
    logger.info("-" * 60)

    plan_resp = structured.invoke(planner_messages)

    # ── 日志：Planner LLM 输出 ──
    logger.info(f"  [LLM 输出] mode={plan_resp.mode}")
    logger.info(f"  [LLM 输出] reasoning={plan_resp.reasoning}")
    for s in plan_resp.plan:
        logger.info(
            f"  [LLM 输出] step {s.step_id}: "
            f"{s.action} - {s.description} "
            f"(depends_on={s.depends_on})"
        )
    logger.info("=" * 60)

    steps = [
        PlanStep(
            step_id=s.step_id,
            action=s.action,
            description=s.description,
            depends_on=s.depends_on,
            status="pending",
        )
        for s in plan_resp.plan
    ]

    logger.info(
        f"📋 mode={plan_resp.mode}, steps={len(steps)}"
    )
    return {
        "plan": steps,
        "mode": plan_resp.mode,
        "query": user_query,
        "current_step": 0,
    }


# ============================================================
# Node 2 ─ Executor（执行）
# ============================================================
def executor_node(state: AgentState) -> dict[str, Any]:
    """
    根据计划执行工具调用，支持并行。

    读取: plan, current_step, query, farmer_id
    写入: user_profile, vector_results, graph_results,
          extracted_keywords, merged_context, current_step, plan
    """
    logger.info("⚡ [Executor] 执行中…")

    plan = state["plan"]
    cur = state.get("current_step", 0)
    updates: dict[str, Any] = {}

    done_ids = {s.step_id for s in plan if s.status == "done"}
    runnable = [
        s for s in plan
        if s.status == "pending"
        and s.action in (
            "fetch_profile", "search_vector", "search_graph"
        )
        and all(d in done_ids for d in s.depends_on)
    ]

    if not runnable:
        return {"current_step": cur + 1}

    profile = state.get("user_profile")
    vec = state.get("vector_results", [])
    graph = state.get("graph_results", [])

    for step in runnable:
        step.status = "running"
        try:
            if step.action == "fetch_profile":
                fid = state.get("farmer_id", "default")
                data = fetch_farmer_profile.invoke(
                    {"farmer_id": fid}
                )
                profile = UserProfile(**data)
                updates["user_profile"] = profile

                # ── 日志：农户画像详情 ──
                logger.info("=" * 60)
                logger.info("👤 [Executor] 农户画像信息")
                logger.info("-" * 60)
                logger.info(f"  farmer_id    : {profile.farmer_id}")
                logger.info(f"  name         : {profile.name}")
                logger.info(f"  region       : {profile.region}")
                logger.info(f"  crops        : {profile.crops}")
                logger.info(f"  growth_stage : {profile.growth_stage}")
                logger.info(f"  soil_type    : {profile.soil_type}")
                logger.info(f"  recent_issues: {profile.recent_issues}")
                logger.info(f"  weak_topics  : {profile.weak_topics}")
                logger.info("=" * 60)

            elif step.action == "search_vector":
                q = state["query"]
                if profile:
                    q = (
                        f"{profile.region} "
                        f"{' '.join(profile.crops)} {q}"
                    )
                vec = search_vector_db.invoke(
                    {"query": q, "top_k": 5}
                )
                updates["vector_results"] = vec

                # ── 日志：向量检索 Top-K 结果 ──
                logger.info("=" * 60)
                logger.info(f"🔍 [Executor] 向量检索结果 (Top-{len(vec)})")
                logger.info(f"  查询语句: {q}")
                logger.info("-" * 60)
                for idx, doc in enumerate(vec, 1):
                    logger.info(f"  --- 第 {idx} 条 ---")
                    for line in doc.split("\n"):
                        logger.info(f"  {line[:300]}")
                logger.info("=" * 60)

            elif step.action == "search_graph":
                # ✅ 修复1: 先用 LLM 提取关键词，再用关键词检索图谱
                keywords = state.get("extracted_keywords", [])
                if not keywords:
                    keywords = _extract_keywords(state["query"])
                    updates["extracted_keywords"] = keywords

                graph = search_knowledge_graph.invoke(
                    {
                        "query": state["query"],
                        "keywords": keywords,
                        "max_depth": 2,
                        "limit": 10,
                    }
                )
                updates["graph_results"] = graph

                # ── 日志：知识图谱检索结果 ──
                logger.info("=" * 60)
                logger.info(
                    f"🕸️ [Executor] 知识图谱检索结果 ({len(graph)} 条)"
                )
                logger.info(f"  提取关键词: {keywords}")
                logger.info(f"  原始查询: {state['query']}")
                logger.info("-" * 60)
                for idx, item in enumerate(graph, 1):
                    if item.get("type") == "entity":
                        logger.info(
                            f"  [{idx}] 实体: {item.get('name')} "
                            f"| 标签: {item.get('labels')} "
                            f"| 描述: {item.get('desc', '')}"
                        )
                    elif item.get("type") == "relation":
                        logger.info(
                            f"  [{idx}] 关系: {item.get('source')} "
                            f"--{item.get('relations')}--> "
                            f"{item.get('target')} "
                            f"| 目标类型: {item.get('target_types')}"
                        )
                    else:
                        logger.info(
                            f"  [{idx}] {json.dumps(item, ensure_ascii=False)}"
                        )
                logger.info("=" * 60)

            step.status = "done"
        except Exception as e:
            step.status = "failed"
            updates["error"] = str(e)

    # 合并上下文
    parts = []
    if vec:
        parts.append(
            "=== 向量检索 ===\n" + "\n---\n".join(vec)
        )
    if graph:
        g_str = "\n".join(
            f"- [{it.get('type','?')}] "
            f"{json.dumps(it, ensure_ascii=False)}"
            for it in graph
        )
        parts.append("=== 知识图谱 ===\n" + g_str)

    updates["merged_context"] = "\n\n".join(parts)

    # ── 日志：合并后的上下文 ──
    logger.info("=" * 60)
    logger.info("📑 [Executor] 合并上下文")
    logger.info("-" * 60)
    merged = updates["merged_context"]
    if merged:
        for line in merged.split("\n")[:50]:
            logger.info(f"  {line[:300]}")
        if merged.count("\n") > 50:
            logger.info("  ... (上下文过长，已截断)")
    else:
        logger.info("  (空)")
    logger.info("=" * 60)

    updates["plan"] = plan
    updates["current_step"] = cur + 1
    return updates


# ============================================================
# Node 3 ─ Generator（生成）
# ============================================================
def generator_node(state: AgentState) -> dict[str, Any]:
    """
    根据模式生成回答（QA）或题目（Quiz）。

    读取: mode, query, merged_context, user_profile, reflection
    写入: answer / quiz_data, messages
    """
    mode = state.get("mode", "qa")
    logger.info(f"🤖 [Generator] mode={mode}")
    if mode == "quiz":
        return _gen_quiz(state)
    return _gen_qa(state)


def _gen_qa(state: AgentState) -> dict[str, Any]:
    p = state.get("user_profile")
    pstr = "无画像"
    region = crops = stage = "未知"
    weak_topics_str = "无"
    if p:
        pstr = (
            f"地区:{p.region} 作物:{','.join(p.crops)} "
            f"阶段:{p.growth_stage} 土壤:{p.soil_type} "
            f"薄弱知识点:{','.join(p.weak_topics) if p.weak_topics else '无'}"
        )
        region = p.region
        crops = ",".join(p.crops)
        stage = p.growth_stage
        weak_topics_str = (
            ",".join(p.weak_topics) if p.weak_topics else "无"
        )

    # ✅ 修复2: 传入真实的图谱结果，不再硬编码 "(已合并)"
    graph_results = state.get("graph_results", [])
    graph_context = _format_graph_context(graph_results)

    # ✅ 修复3: 如果是重试，注入 Reflector 的改进建议
    reflection_feedback = _build_reflection_feedback(state)

    prompt = QA_GENERATOR_SYSTEM_PROMPT.format(
        user_profile=pstr,
        vector_context=state.get("merged_context", "无"),
        graph_context=graph_context,
        region=region,
        crops=crops,
        growth_stage=stage,
        weak_topics=weak_topics_str,
        reflection_feedback=reflection_feedback,
    )

    qa_messages = [
        SystemMessage(content=prompt),
        HumanMessage(content=state["query"]),
    ]

    # ── 日志：QA Generator LLM 对话（输入）──
    logger.info("=" * 60)
    logger.info("🤖 [QA Generator] LLM 对话")
    if reflection_feedback:
        logger.info("  ⚠️ 本次为重试生成，已注入反思反馈")
    logger.info("-" * 60)
    logger.info("  [SystemMessage]:")
    for line in prompt.split("\n"):
        logger.info(f"    {line[:300]}")
    logger.info(f"  [HumanMessage]: {state['query']}")
    logger.info("-" * 60)

    resp = llm.invoke(qa_messages)
    answer = resp.content

    # ── 日志：QA Generator LLM 对话（输出）──
    logger.info("  [AIMessage / LLM 回答]:")
    for line in answer.split("\n"):
        logger.info(f"    {line[:300]}")
    logger.info("=" * 60)

    plan = state["plan"]
    for s in plan:
        if s.action == "generate":
            s.status = "done"

    return {
        "answer": answer,
        "plan": plan,
        "messages": [AIMessage(content=answer)],
    }


def _gen_quiz(state: AgentState) -> dict[str, Any]:
    qd = state.get("quiz_data") or QuizData()
    ctx = state.get("merged_context", "")

    p = state.get("user_profile")
    extra = ""
    if p and p.weak_topics:
        extra = (
            f"\n⚠️ 薄弱点: {','.join(p.weak_topics)}，"
            "请优先出题。"
        )

    # ✅ 修复3: 如果是重试，注入 Reflector 的改进建议
    reflection_feedback = _build_reflection_feedback(state)

    prompt = QUIZ_GENERATOR_SYSTEM_PROMPT.format(
        knowledge_context=ctx + extra,
        num_questions=5,
        reflection_feedback=reflection_feedback,
    )

    s_llm = llm_structured.with_structured_output(
        QuizGenerationOutput
    )

    quiz_messages = [
        SystemMessage(content=prompt),
        HumanMessage(
            content=f"生成 5 道题目，分类: {qd.category or '综合'}"
        ),
    ]

    # ── 日志：Quiz Generator LLM 对话（输入）──
    logger.info("=" * 60)
    logger.info("🤖 [Quiz Generator] LLM 对话")
    if reflection_feedback:
        logger.info("  ⚠️ 本次为重试生成，已注入反思反馈")
    logger.info("-" * 60)
    logger.info("  [SystemMessage]:")
    for line in prompt.split("\n"):
        logger.info(f"    {line[:300]}")
    logger.info(
        f"  [HumanMessage]: 生成 5 道题目，"
        f"分类: {qd.category or '综合'}"
    )
    logger.info("-" * 60)

    out = s_llm.invoke(quiz_messages)

    # ── 日志：Quiz Generator LLM 对话（输出）──
    logger.info("  [LLM 输出] 生成题目:")
    for idx_q, q in enumerate(out.questions, 1):
        logger.info(
            f"    第{idx_q}题: [{q.type}/{q.difficulty}] "
            f"{q.stem[:100]}"
        )
    logger.info("=" * 60)

    qd.questions = [
        {
            "type": q.type, "stem": q.stem,
            "options": q.options,
            "correct_answer": q.correct_answer,
            "analysis": q.analysis,
            "difficulty": q.difficulty,
            "knowledge_point": q.knowledge_point,
        }
        for q in out.questions
    ]

    text = "📝 已生成题目：\n\n"
    for i, q in enumerate(out.questions, 1):
        text += f"第{i}题 [{q.type}/{q.difficulty}]\n{q.stem}\n"
        if q.options:
            text += "\n".join(f"  {o}" for o in q.options)
            text += "\n"
        text += "\n"

    plan = state["plan"]
    for s in plan:
        if s.action == "generate":
            s.status = "done"

    return {
        "quiz_data": qd, "answer": text,
        "plan": plan,
        "messages": [AIMessage(content=text)],
    }


# ============================================================
# Node 4 ─ Reflector（反思）
# ============================================================
def reflector_node(state: AgentState) -> dict[str, Any]:
    """
    质量反思：检查生成结果是否达标。

    QA:  个性化？有依据？完整？
    Quiz: JSON 合法？答案有据？

    读取: mode, answer, quiz_data, user_profile
    写入: reflection, plan
    """
    mode = state.get("mode", "qa")
    logger.info(f"🔍 [Reflector] mode={mode}")

    cur = state.get("reflection") or ReflectionResult()
    s_llm = llm_structured.with_structured_output(
        ReflectionOutput
    )

    if mode == "qa":
        p = state.get("user_profile")
        prompt = REFLECTOR_QA_PROMPT.format(
            question=state.get("query", ""),
            user_profile=str(p) if p else "无",
            answer=state.get("answer", ""),
            region=p.region if p else "未知",
            crops=",".join(p.crops) if p else "未知",
            growth_stage=p.growth_stage if p else "未知",
        )
    else:
        prompt = REFLECTOR_QUIZ_PROMPT.format(
            quiz_json=json.dumps(
                state.get("quiz_data", {}),
                ensure_ascii=False, indent=2, default=str,
            )
        )

    ref = s_llm.invoke([
        SystemMessage(content="你是严格的质量检查员。"),
        HumanMessage(content=prompt),
    ])

    # ── 日志：Reflector LLM 对话 ──
    logger.info("=" * 60)
    logger.info("🔍 [Reflector] LLM 对话")
    logger.info("-" * 60)
    logger.info("  [SystemMessage]: 你是严格的质量检查员。")
    logger.info("  [HumanMessage]:")
    for line in prompt.split("\n")[:30]:
        logger.info(f"    {line[:300]}")
    if prompt.count("\n") > 30:
        logger.info("    ... (已截断)")
    logger.info("-" * 60)
    logger.info(f"  [LLM 输出] is_satisfactory: {ref.is_satisfactory}")
    logger.info(f"  [LLM 输出] issues: {ref.issues}")
    logger.info(f"  [LLM 输出] suggestions: {ref.suggestions}")
    logger.info("=" * 60)

    result = ReflectionResult(
        is_satisfactory=ref.is_satisfactory,
        issues=ref.issues,
        suggestions=ref.suggestions,
        retry_count=cur.retry_count + (
            0 if ref.is_satisfactory else 1
        ),
        max_retries=2,
    )

    plan = state["plan"]
    for s in plan:
        if s.action == "reflect":
            s.status = "done"

    return {"reflection": result, "plan": plan}


# ============================================================
# Node 5 ─ Quiz Grader（评分）
# ============================================================
def quiz_grader_node(state: AgentState) -> dict[str, Any]:
    """
    LLM 自动评分：客观题精确判 + 主观题按要点给分。

    读取: quiz_data (questions + user_answers)
    写入: quiz_data (scores, total_score), messages
    """
    logger.info("📊 [Grader] 评分中…")
    qd = state.get("quiz_data")
    if not qd or not qd.questions:
        return {"error": "无题目数据"}

    s_llm = llm_structured.with_structured_output(GradingResult)
    scores = []
    total = 0.0

    for i, question in enumerate(qd.questions):
        ua = qd.user_answers[i] if i < len(qd.user_answers) else ""
        if not ua:
            scores.append({
                "score": 0, "max_score": 10,
                "is_correct": False, "feedback": "未作答",
                "key_points_hit": [], "key_points_missed": [],
            })
            continue

        q = question if isinstance(question, dict) else question.dict()
        prompt = GRADER_SYSTEM_PROMPT.format(
            question_type=q.get("type", "choice"),
            stem=q.get("stem", ""),
            correct_answer=q.get("correct_answer", ""),
            analysis=q.get("analysis", ""),
            user_answer=ua,
        )

        # ── 日志：Grader LLM 对话（输入）──
        logger.info("-" * 60)
        logger.info(f"📊 [Grader] 第 {i+1} 题 LLM 对话")
        logger.info(
            f"  题型: {q.get('type')} | "
            f"题干: {q.get('stem', '')[:100]}"
        )
        logger.info(f"  标准答案: {q.get('correct_answer', '')}")
        logger.info(f"  学员回答: {ua}")

        r = s_llm.invoke([
            SystemMessage(content="你是公正的阅卷老师。"),
            HumanMessage(content=prompt),
        ])

        # ── 日志：Grader LLM 对话（输出）──
        logger.info(
            f"  [LLM 输出] score={r.score}/{r.max_score} "
            f"is_correct={r.is_correct}"
        )
        logger.info(f"  [LLM 输出] feedback: {r.feedback[:200]}")
        logger.info(f"  [LLM 输出] key_points_hit: {r.key_points_hit}")
        logger.info(
            f"  [LLM 输出] key_points_missed: {r.key_points_missed}"
        )

        sd = {
            "score": r.score, "max_score": r.max_score,
            "is_correct": r.is_correct,
            "feedback": r.feedback,
            "key_points_hit": r.key_points_hit,
            "key_points_missed": r.key_points_missed,
        }
        scores.append(sd)
        total += r.score

    qd.scores = scores
    qd.total_score = total

    n = len(scores)
    acc = (
        sum(1 for s in scores if s["is_correct"]) / n
        if n else 0
    )

    # ── 日志：评分汇总 ──
    logger.info("=" * 60)
    logger.info(
        f"📊 [Grader] 评分汇总: "
        f"总分 {total:.1f}/{n*10} | 正确率 {acc:.0%}"
    )
    for idx_s, s in enumerate(scores, 1):
        emoji = "✅" if s["is_correct"] else "❌"
        logger.info(
            f"  第{idx_s}题 {emoji} {s['score']}/{s['max_score']} "
            f"- {s['feedback'][:80]}"
        )
    logger.info("=" * 60)

    report = (
        f"📊 评分报告\n总分: {total:.1f}/{n*10}\n"
        f"正确率: {acc:.0%}\n\n"
    )
    for i, s in enumerate(scores, 1):
        e = "✅" if s["is_correct"] else "❌"
        report += f"第{i}题 {e} {s['score']}/{s['max_score']}\n"
        report += f"  {s['feedback']}\n\n"

    return {
        "quiz_data": qd, "answer": report,
        "messages": [AIMessage(content=report)],
    }
