"""
农业知识题目训练页面（工业级重构版）
======================================
重构要点：
  1. 彻底禁止 threading.Thread：Streamlit 的 session_state 不是线程安全的，
     直接在主线程中同步调用画像同步接口（非阻塞：接口本身很轻量）
  2. AI 批改改为调用 /grade_semantic 新接口（语义评分）
  3. Agent 超时/报错时给出明确的用户指引
  4. 状态管理更加严谨，避免 rerun 后丢失中间状态
"""
import streamlit as st
from utils import api_client
from utils.components import farmer_selector, render_agent_status
from utils.auth import init_auth_state, require_login, require_profile_completed


# 页面守卫：未登录不可访问
init_auth_state()
require_login()
require_profile_completed()

# ── 常量映射 ──────────────────────────────────

QUESTION_TYPES = {
    "choice": {"label": "📋 选择题", "icon": "📋", "color": "#2196F3"},
    "true_false": {"label": "✅ 判断题", "icon": "✅", "color": "#4CAF50"},
    "fill": {"label": "✏️ 填空题", "icon": "✏️", "color": "#FF9800"},
    "short": {"label": "📝 简答题", "icon": "📝", "color": "#9C27B0"},
}

DIFFICULTY_MAP = {
    "easy": ("🟢 简单", "#4CAF50"),
    "medium": ("🟡 中等", "#FF9800"),
    "hard": ("🔴 困难", "#F44336"),
}


# ── 状态初始化 ────────────────────────────────

def _init_quiz_state():
    defaults = {
        "quiz_data": None,
        "quiz_session_id": None,  # 新增：保存后端返回的 session_id
        "quiz_answers": {},
        "quiz_submitted": False,
        "quiz_type": None,
        "quiz_farmer_weak_topics": [],
        "quiz_ai_scores": {},
        "quiz_batch_grade_map": {},
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ── 获取农户薄弱知识点 ───────────────────────

@st.cache_data(ttl=600, show_spinner=False)
def _fetch_weak_topics(farmer_id: str) -> list[str]:
    """从后端获取农户画像中的薄弱知识点列表"""
    resp = api_client.get(f"/api/farmer/{farmer_id}")
    if resp.ok and isinstance(resp.data, dict):
        profile = resp.data.get("profile") or {}
        learn = resp.data.get("learning") or {}
        weaknesses = profile.get("weaknesses", [])
        weak_topics = learn.get("weak_topics", [])
        all_topics = []
        seen = set()
        for t in (weaknesses if isinstance(weaknesses, list) else []) + (
            weak_topics if isinstance(weak_topics, list) else []
        ):
            topic = t if isinstance(t, str) else str(t)
            if topic not in seen:
                all_topics.append(topic)
                seen.add(topic)
        return all_topics
    return []


# ── 题目渲染器 ────────────────────────────────

def _difficulty_badge(diff):
    if diff and diff in DIFFICULTY_MAP:
        label, color = DIFFICULTY_MAP[diff]
        return (
            f'<span style="background:{color};color:white;padding:2px 8px;'
            f'border-radius:10px;font-size:12px;">{label}</span>'
        )
    return ""


def _show_analysis(q):
    analysis = q.get("analysis")
    kp = q.get("knowledge_point")
    if analysis or kp:
        with st.expander("💡 查看解析"):
            if kp:
                st.markdown(f"**考查知识点：** {kp}")
            if analysis:
                st.markdown(f"**解析：** {analysis}")


def _render_choice(q, idx):
    st.markdown(
        f"**第 {idx + 1} 题** {_difficulty_badge(q.get('difficulty'))}",
        unsafe_allow_html=True,
    )
    st.markdown(f"**{q['stem']}**")
    options = q.get("options", [])
    key = f"answer_{idx}"

    if st.session_state.quiz_submitted:
        user_ans = st.session_state.quiz_answers.get(key, "")
        correct = q["correct_answer"]
        for opt in options:
            opt_letter = opt[0]
            if opt_letter == correct and opt_letter == user_ans:
                st.success(f"✅ {opt}")
            elif opt_letter == correct:
                st.success(f"✅ {opt} ← 正确答案")
            elif opt_letter == user_ans:
                st.error(f"❌ {opt} ← 你的答案")
            else:
                st.markdown(f"　　{opt}")
        _show_analysis(q)
    else:
        choice = st.radio("请选择答案：", options, key=key, label_visibility="collapsed")
        if choice:
            st.session_state.quiz_answers[key] = choice[0]


def _render_true_false(q, idx):
    st.markdown(
        f"**第 {idx + 1} 题** {_difficulty_badge(q.get('difficulty'))}",
        unsafe_allow_html=True,
    )
    st.markdown(f"**{q['stem']}**")
    key = f"answer_{idx}"
    options = q.get("options", ["A. 正确", "B. 错误"])

    if st.session_state.quiz_submitted:
        user_ans = st.session_state.quiz_answers.get(key, "")
        correct = q["correct_answer"]
        if user_ans == correct:
            st.success(f"✅ 回答正确！你选择了：{user_ans}")
        else:
            st.error(f"❌ 回答错误。你选择了：{user_ans}，正确答案：{correct}")
        _show_analysis(q)
    else:
        choice = st.radio("请判断：", options, key=key, label_visibility="collapsed")
        if choice:
            st.session_state.quiz_answers[key] = choice[0]


def _render_fill(q, idx):
    st.markdown(
        f"**第 {idx + 1} 题** {_difficulty_badge(q.get('difficulty'))}",
        unsafe_allow_html=True,
    )
    st.markdown(f"**{q['stem']}**")
    key = f"answer_{idx}"

    if st.session_state.quiz_submitted:
        user_ans = st.session_state.quiz_answers.get(key, "").strip()
        correct = q["correct_answer"]
        if user_ans == correct:
            st.success(f"✅ 回答正确！答案：{correct}")
        else:
            st.error(f"❌ 你的答案：{user_ans}")
            st.success(f"📝 正确答案：{correct}")
        _show_analysis(q)
    else:
        answer = st.text_input("请填写答案：", key=key, label_visibility="collapsed")
        st.session_state.quiz_answers[key] = answer


def _render_short(q, idx):
    st.markdown(
        f"**第 {idx + 1} 题** {_difficulty_badge(q.get('difficulty'))}",
        unsafe_allow_html=True,
    )
    st.markdown(f"**{q['stem']}**")

    key = f"answer_{idx}"
    score_key = f"ai_score_{idx}"

    if st.session_state.quiz_submitted:
        user_ans = st.session_state.quiz_answers.get(key, "")
        st.markdown("**📌 你的回答：**")
        st.info(user_ans if user_ans else "（未作答）")
        st.markdown("**📝 参考答案：**")
        st.success(q["correct_answer"])
        _show_analysis(q)

        # ── AI 语义批改 ──────────────────────
        ai_result = st.session_state.quiz_ai_scores.get(score_key)

        if ai_result:
            st.markdown("---")
            st.markdown("**🤖 AI 语义批改结果：**")
            score_val = ai_result.get("score", 0)
            color = (
                "#4CAF50" if score_val >= 80
                else "#FF9800" if score_val >= 60
                else "#F44336"
            )
            st.markdown(
                f'<div style="font-size:24px;font-weight:700;color:{color};">'
                f'语义匹配度：{score_val:.0f}%</div>',
                unsafe_allow_html=True,
            )
            suggestion = ai_result.get("suggestion", "")
            if suggestion:
                st.markdown(f"**改进建议：** {suggestion}")
        else:
            if user_ans and st.button(
                "🤖 申请 AI 语义批改",
                key=f"ai_grade_{idx}",
                use_container_width=True,
            ):
                session_id = st.session_state.quiz_session_id
                if not session_id:
                    st.warning("⚠️ 缺少 session_id，无法进行 AI 批改")
                else:
                    with st.spinner("AI 正在进行语义评阅…"):
                        payload = {
                            "session_id": session_id,
                            "question_index": idx,
                            "user_answer": user_ans,
                        }
                        resp = api_client.post(
                            "/api/quiz/grade_semantic",
                            json=payload,
                            timeout=60,
                        )
                        if resp.ok:
                            st.session_state.quiz_ai_scores[score_key] = resp.data
                            st.rerun()
                        else:
                            # 友好的错误指引
                            if resp.status_code == 504:
                                st.warning(
                                    "⏳ AI 批改服务响应超时，请稍后点击重试。"
                                    "如持续超时，请联系管理员。"
                                )
                            elif resp.status_code == 502:
                                st.error(
                                    "🛑 AI 批改服务暂时不可用，请稍后重试。"
                                )
                            elif resp.status_code == 404:
                                st.toast("⚠️ AI 批改接口尚未上线，敬请期待", icon="🔜")
                            else:
                                st.error(resp.error_msg)
    else:
        answer = st.text_area(
            "请输入你的回答：", key=key, height=120, label_visibility="collapsed"
        )
        st.session_state.quiz_answers[key] = answer


RENDERERS = {
    "choice": _render_choice,
    "true_false": _render_true_false,
    "fill": _render_fill,
    "short": _render_short,
}


# ── 画像反馈闭环（安全同步调用，替代 threading.Thread）──

def _sync_training_result(farmer_id: str, quiz: dict, questions: list):
    """
    提交后将训练成绩同步至农户画像。

    重构说明：
    原实现使用 threading.Thread 进行后台同步，但 Streamlit 的 session_state
    不是线程安全的，子线程访问可能导致竞态条件和数据损坏。

    改为主线程同步调用：/sync-profile 接口本身很轻量（无 Agent 调用），
    响应时间通常在 100ms 以内，不会阻塞用户体验。
    """
    results = []
    for idx, q in enumerate(questions):
        key = f"answer_{idx}"
        user_ans = st.session_state.quiz_answers.get(key, "").strip()
        is_correct = False
        if q.get("type") in ("choice", "true_false"):
            is_correct = user_ans.upper() == q.get("correct_answer", "").upper()
        elif q.get("type") == "fill":
            is_correct = user_ans == q.get("correct_answer", "")
        results.append({
            "question_type": q.get("type"),
            "knowledge_point": q.get("knowledge_point", ""),
            "is_correct": is_correct,
            "user_answer": user_ans,
        })

    payload = {
        "farmer_id": farmer_id,
        "category": quiz.get("category", ""),
        "results": results,
    }

    # 同步调用，超时 5 秒（接口本身很轻量）
    resp = api_client.post("/api/quiz/sync-profile", json=payload, timeout=5)
    if resp.ok:
        _fetch_weak_topics.clear()
        st.toast("📊 训练数据已同步至个人能力画像", icon="✅")
    else:
        # 同步失败不阻断用户操作，仅提示
        st.toast("⚠️ 画像同步未成功，不影响答题结果", icon="⚠️")


def _resolve_quiz_farmer_id() -> str:
    """普通用户固定本人；管理员可在页面选择农户。"""
    current_user = st.session_state.get("current_user") or {}
    return current_user.get("farmer_id") or ""


def _grade_objective_batch(session_id: str, questions: list[dict]) -> dict[int, bool]:
    """提交客观题到后端批量批改并落库，返回题号->正误映射。"""
    answers = []
    for idx, q in enumerate(questions):
        if q.get("type") == "short":
            continue
        answers.append(
            {
                "question_index": idx,
                "user_answer": (st.session_state.quiz_answers.get(f"answer_{idx}", "") or "").strip(),
            }
        )

    if not answers:
        return {}

    resp = api_client.post(
        "/api/quiz/grade_batch",
        json={"session_id": session_id, "answers": answers},
        timeout=20,
    )
    if not resp.ok:
        st.error(f"客观题批改失败：{resp.error_msg}")
        return {}

    result_map = {}
    for item in (resp.data or {}).get("results", []):
        result_map[int(item.get("question_index", -1))] = bool(item.get("is_correct", False))
    return result_map


def _render_wrong_question_bank(role: str, selected_farmer_id: str):
    """错题集展示：普通用户查看本人，管理员可按农户查看。"""
    with st.expander("📚 错题集", expanded=False):
        page = st.number_input("页码", min_value=1, value=1, step=1, key="wrong_q_page")
        page_size = st.selectbox("每页条数", options=[10, 20, 50], index=0, key="wrong_q_ps")

        params = {"page": int(page), "page_size": int(page_size)}
        if role == "admin" and selected_farmer_id:
            params["farmer_id"] = selected_farmer_id

        resp = api_client.get("/api/quiz/wrong_questions", params=params)
        if not resp.ok:
            st.error(resp.error_msg)
            return

        payload = resp.data or {}
        rows = payload.get("data", [])
        total = payload.get("total", 0)

        if not rows:
            st.info("当前暂无错题记录。")
            return

        st.caption(f"共 {total} 条错题")
        for i, q in enumerate(rows, 1):
            q_type = QUESTION_TYPES.get(q.get("question_type") or "", {}).get("label", q.get("question_type") or "未知题型")
            with st.container(border=True):
                st.markdown(f"**{i}. [{q_type}] {q.get('stem', '')}**")
                if q.get("options"):
                    for opt in q.get("options"):
                        st.markdown(f"- {opt}")
                st.markdown(f"**你的答案：** {q.get('user_answer') or '（未作答）'}")
                st.markdown(f"**正确答案：** {q.get('correct_answer') or '-'}")
                if q.get("knowledge_point"):
                    st.caption(f"知识点：{q.get('knowledge_point')}")
                if q.get("analysis"):
                    with st.expander("查看解析", expanded=False):
                        st.write(q.get("analysis"))


# ── 主渲染入口 ────────────────────────────────

def render():
    _init_quiz_state()

    st.markdown('<p class="page-title">📝 农业知识题目训练</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-subtitle">选择题型并开始个性化知识训练，支持错题集回顾</p>',
        unsafe_allow_html=True,
    )

    current_role = st.session_state.get("current_role", "user")
    current_farmer_id = _resolve_quiz_farmer_id()

    # ── 设置区域 ──────────────────────────────
    col1, col2, col3 = st.columns([2, 2, 2])

    with col1:
        if current_role == "admin":
            farmer_id = farmer_selector(key="quiz_farmer_selector")
            st.caption("管理员可切换农户查看训练与错题集")
        else:
            farmer_id = current_farmer_id
            st.text_input("👤 当前农户", value=current_farmer_id or "-", disabled=True)

    with col2:
        weak_topics = []
        if farmer_id:
            weak_topics = _fetch_weak_topics(farmer_id)

        if weak_topics:
            topic_options = weak_topics + ["✍️ 自定义主题…"]
            selected_topic = st.selectbox(
                "📂 出题主题（基于画像推荐）",
                topic_options,
                help="系统根据您的薄弱知识点推荐以下主题",
            )
            if selected_topic == "✍️ 自定义主题…":
                category = st.text_input(
                    "输入自定义主题",
                    placeholder="如：玉米病虫害、肉牛养殖",
                    key="custom_category",
                )
            else:
                category = selected_topic
        else:
            category = st.text_input(
                "📂 出题主题",
                placeholder="如：玉米病虫害、肉牛养殖、水稻种植",
            )

    with col3:
        st.markdown("<br>", unsafe_allow_html=True)

    _render_wrong_question_bank(current_role, farmer_id)

    # ── 题型选择卡片 ──────────────────────────
    st.markdown("#### 选择题型")
    type_cols = st.columns(4)

    for i, (type_key, type_info) in enumerate(QUESTION_TYPES.items()):
        with type_cols[i]:
            is_selected = st.session_state.quiz_type == type_key
            border_color = type_info["color"] if is_selected else "#ddd"
            bg_color = f"{type_info['color']}15" if is_selected else "white"

            st.markdown(
                f'<div style="background:{bg_color};border:2px solid {border_color};'
                f'border-radius:12px;padding:16px;text-align:center;cursor:pointer;">'
                f'<div style="font-size:32px;">{type_info["icon"]}</div>'
                f'<div style="font-size:14px;font-weight:600;margin-top:4px;">'
                f'{type_info["label"]}</div></div>',
                unsafe_allow_html=True,
            )
            if st.button(
                "选择" if not is_selected else "✓ 已选",
                key=f"btn_{type_key}",
                use_container_width=True,
                type="primary" if is_selected else "secondary",
            ):
                st.session_state.quiz_type = type_key
                st.session_state.quiz_data = None
                st.session_state.quiz_session_id = None
                st.session_state.quiz_answers = {}
                st.session_state.quiz_submitted = False
                st.session_state.quiz_ai_scores = {}
                st.session_state.quiz_batch_grade_map = {}
                st.rerun()

    # ── 生成题目 ──────────────────────────────
    st.markdown("---")

    if st.session_state.quiz_type and category:
        col_gen, col_reset = st.columns([3, 1])
        with col_gen:
            if st.button(
                "🚀 生成题目",
                type="primary",
                use_container_width=True,
                disabled=st.session_state.quiz_submitted,
            ):
                status = render_agent_status(mode="quiz")

                payload = {
                    "category": category,
                    "farmer_id": farmer_id,
                    "question_type": st.session_state.quiz_type,
                }
                resp = api_client.post("/api/quiz/generate", json=payload, timeout=120)

                if resp.ok:
                    status.update(label="✅ 题目生成完毕", state="complete", expanded=False)
                    st.session_state.quiz_data = resp.data
                    st.session_state.quiz_session_id = resp.data.get("session_id")
                    st.session_state.quiz_answers = {}
                    st.session_state.quiz_submitted = False
                    st.session_state.quiz_ai_scores = {}
                    st.session_state.quiz_batch_grade_map = {}
                    st.rerun()
                else:
                    status.update(label="❌ 生成失败", state="error", expanded=False)
                    # 友好的错误指引
                    if resp.status_code == 504:
                        st.error(
                            "⏳ 题目生成超时。可能原因：\n"
                            "- 当前 AI 服务负载较高\n"
                            "- 出题主题过于复杂\n\n"
                            "**建议：** 请稍后重试，或尝试更简短的出题主题。"
                        )
                    elif resp.status_code == 502:
                        st.error(
                            "🛑 AI 出题服务暂时不可用，请稍后重试。"
                            "如持续出现请联系管理员。"
                        )
                    else:
                        st.error(resp.error_msg)

        with col_reset:
            if st.button("🔄 重新开始", use_container_width=True):
                st.session_state.quiz_data = None
                st.session_state.quiz_session_id = None
                st.session_state.quiz_answers = {}
                st.session_state.quiz_submitted = False
                st.session_state.quiz_ai_scores = {}
                st.session_state.quiz_batch_grade_map = {}
                _fetch_weak_topics.clear()
                st.rerun()

    elif not st.session_state.quiz_type:
        st.info("👆 请先选择题型")
    elif not category:
        st.info("👆 请输入出题主题")

    # ── 展示题目 ──────────────────────────────
    if st.session_state.quiz_data:
        quiz = st.session_state.quiz_data
        questions = quiz.get("questions", [])

        if not questions:
            st.warning("未生成任何题目，请尝试更换主题或题型。")
            return

        st.markdown(
            f"### 📑 {quiz.get('category', '')} - "
            f"{QUESTION_TYPES.get(st.session_state.quiz_type, {}).get('label', '题目')}"
            f"（共 {len(questions)} 题）"
        )

        for idx, q in enumerate(questions):
            with st.container():
                st.markdown("---")
                renderer = RENDERERS.get(q.get("type", "choice"), _render_choice)
                renderer(q, idx)

        # ── 提交答案 ─────────────────────────
        st.markdown("---")
        if not st.session_state.quiz_submitted:
            if st.button("📮 提交答案", type="primary", use_container_width=True):
                session_id = st.session_state.quiz_session_id
                st.session_state.quiz_batch_grade_map = _grade_objective_batch(session_id, questions) if session_id else {}
                st.session_state.quiz_submitted = True
                # 同步调用画像反馈（安全，无线程）
                _sync_training_result(farmer_id, quiz, questions)
                st.rerun()
        else:
            # ── 答题统计 ─────────────────────
            total = len(questions)
            correct_count = 0
            for idx, q in enumerate(questions):
                if q.get("type") == "short":
                    continue
                if st.session_state.quiz_batch_grade_map.get(idx, False):
                    correct_count += 1

            scorable = sum(1 for q in questions if q.get("type") != "short")
            short_count = total - scorable

            st.markdown("### 📊 答题统计")
            col_s1, col_s2, col_s3 = st.columns(3)
            with col_s1:
                st.metric(
                    "客观题正确率",
                    f"{correct_count}/{scorable}" if scorable > 0 else "N/A",
                )
            with col_s2:
                score_pct = (correct_count / scorable * 100) if scorable > 0 else 0
                st.metric("得分", f"{score_pct:.0f}分")
            with col_s3:
                st.metric("简答题（可申请 AI 语义批改）", f"{short_count} 题")

            if st.button("🔄 再做一套", type="primary", use_container_width=True):
                st.session_state.quiz_data = None
                st.session_state.quiz_session_id = None
                st.session_state.quiz_answers = {}
                st.session_state.quiz_submitted = False
                st.session_state.quiz_ai_scores = {}
                st.session_state.quiz_batch_grade_map = {}
                _fetch_weak_topics.clear()
                st.rerun()


# ─── st.navigation 入口 ──────────────────────
render()
