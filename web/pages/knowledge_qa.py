"""
农业知识智能问答页面（重构版）
==============================
- Agent 执行过程可视化（st.status）
- 已移除模拟流式输出，使用 st.markdown 直接展示回答
- 彻底的会话状态管理
- 错误信息在页面层级展示（api_client 已解耦 UI）
"""
import streamlit as st
from utils import api_client
from utils.components import farmer_selector, fetch_threads, render_agent_status
from utils.auth import init_auth_state, require_login, require_profile_completed


# 页面守卫：未登录不可访问
init_auth_state()
require_login()
require_profile_completed()


# ── 状态初始化 & 重置 ─────────────────────────


def _init_chat_state():
    defaults = {
        "chat_messages": [],
        "chat_thread_id": None,
        "chat_farmer_id": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def reset_chat_session():
    """彻底清理聊天相关的 session_state"""
    st.session_state.chat_messages = []
    st.session_state.chat_thread_id = None
    # 注意：不清理 chat_farmer_id，由调用方决定


# ── 历史记录加载 ──────────────────────────────


def _load_history(farmer_id: str, thread_id: str) -> list[dict]:
    resp = api_client.get(
        "/api/chat/history",
        params={"farmer_id": farmer_id, "thread_id": thread_id},
    )
    if resp.ok and isinstance(resp.data, list):
        return resp.data
    return []


# ── 页面渲染 ──────────────────────────────────


def render():
    _init_chat_state()

    st.markdown('<p class="page-title">💬 农业知识智能问答</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-subtitle">选择农户身份，开始个性化农业知识问答</p>',
        unsafe_allow_html=True,
    )

    # ── 顶部设置栏 ───────────────────────────
    settings_col1, settings_col2, settings_col3 = st.columns([2, 2, 1])

    with settings_col1:
        farmer_id = farmer_selector(key="qa_farmer_selector")

    with settings_col2:
        if farmer_id:
            threads = fetch_threads(farmer_id)
            thread_options = {"🆕 新建会话": None}
            for t in threads:
                label = f"📄 {t['first_message']} ({t['msg_count']}条)"
                thread_options[label] = t["thread_id"]
            selected_thread = st.selectbox("📂 选择会话", list(thread_options.keys()))
            chosen_thread_id = thread_options[selected_thread]
        else:
            chosen_thread_id = None

    with settings_col3:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("🔄 新建对话", use_container_width=True):
            reset_chat_session()
            st.rerun()

    # ── 农户切换 → 重置会话 ──────────────────
    if farmer_id != st.session_state.chat_farmer_id:
        st.session_state.chat_farmer_id = farmer_id
        reset_chat_session()

    # ── 切换历史会话 → 加载记录 ──────────────
    if chosen_thread_id and chosen_thread_id != st.session_state.chat_thread_id:
        st.session_state.chat_thread_id = chosen_thread_id
        history = _load_history(farmer_id, chosen_thread_id)
        st.session_state.chat_messages = [
            {"role": h["role"], "content": h["content"]} for h in history
        ]

    st.markdown("---")

    # ── 聊天消息展示区 ───────────────────────
    chat_container = st.container()

    with chat_container:
        if not st.session_state.chat_messages:
            st.markdown(
                """
                <div style="text-align:center; padding:60px 20px; color:#999;">
                    <div style="font-size:48px;">🌾</div>
                    <div style="font-size:18px; margin-top:12px;">欢迎使用农业知识智能问答</div>
                    <div style="font-size:14px; margin-top:8px;">
                        请在下方输入您的农业问题，系统将基于知识图谱和向量检索为您提供专业解答。
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            for msg in st.session_state.chat_messages:
                avatar = "🧑‍🌾" if msg["role"] == "user" else "🤖"
                with st.chat_message(msg["role"], avatar=avatar):
                    st.markdown(msg["content"])

    # ── 输入框 ────────────────────────────────
    if prompt := st.chat_input("请输入您的农业问题…"):
        # 追加用户消息
        st.session_state.chat_messages.append({"role": "user", "content": prompt})
        with st.chat_message("user", avatar="🧑‍🌾"):
            st.markdown(prompt)

        # ── Agent 执行 + 回答 ────────────────
        with st.chat_message("assistant", avatar="🤖"):
            # 1) Agent 过程可视化
            status = render_agent_status(mode="qa")

            # 2) 调用后端
            payload = {
                "question": prompt,
                "farmer_id": farmer_id,
                "thread_id": st.session_state.chat_thread_id,
            }
            resp = api_client.post("/api/chat/ask", json=payload, timeout=120)

            if resp.ok:
                result = resp.data
                answer = result["answer"]
                st.session_state.chat_thread_id = result.get("thread_id")

                # 3) 更新状态栏为完成
                status.update(label="✅ Agent 执行完毕", state="complete", expanded=False)

                # 4) 直接展示回答（不再模拟流式输出）
                st.markdown(answer)

                st.session_state.chat_messages.append(
                    {"role": "assistant", "content": answer}
                )

                # 5) 检索过程折叠展示
                vector_results = result.get("vector_results")
                graph_results = result.get("graph_results")
                if vector_results or graph_results:
                    with st.expander("🔎 查看检索过程", expanded=False):
                        if vector_results:
                            st.markdown("**📊 向量检索结果：**")
                            for i, vr in enumerate(vector_results[:5], 1):
                                score = vr.get("score", "-")
                                content = vr.get("content", "")
                                display = (
                                    f"**{i}.** (相似度: {score}) {content[:200]}…"
                                    if len(content) > 200
                                    else f"**{i}.** (相似度: {score}) {content}"
                                )
                                st.markdown(display)
                        if graph_results:
                            st.markdown("**🕸️ 知识图谱结果：**")
                            for gr in graph_results[:5]:
                                st.json(gr)
            else:
                status.update(label="❌ 执行失败", state="error", expanded=False)
                st.error(resp.error_msg)


# ─── st.navigation 入口 ──────────────────────
render()
