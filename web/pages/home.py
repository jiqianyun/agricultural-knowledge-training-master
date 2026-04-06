"""首页 - 展示系统简介与大模型信息（重构版）"""
import streamlit as st
from utils import api_client
from utils.auth import init_auth_state, require_login, require_profile_completed


# 页面守卫：未登录不可访问
init_auth_state()
require_login()
require_profile_completed()


def render():
    # ── 标题 ──────────────────────────────────
    st.markdown('<p class="page-title">🌾 农业知识个性化培训系统</p>', unsafe_allow_html=True)
    st.markdown(
        '<p class="page-subtitle">基于大语言模型与知识图谱的农业智能培训平台</p>',
        unsafe_allow_html=True,
    )

    # ── 获取系统信息 ──────────────────────────
    resp = api_client.get("/api/system/info", timeout=5)
    info = resp.data if resp.ok else None

    # ── 核心指标卡片 ──────────────────────────
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(
            '<div class="metric-card">'
            '<div style="font-size:32px;">🤖</div>'
            '<div style="font-size:14px;color:#666;">大语言模型</div>'
            '<div style="font-size:20px;font-weight:700;color:#1B4332;">Qwen-Plus</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with col2:
        st.markdown(
            '<div class="metric-card">'
            '<div style="font-size:32px;">🧠</div>'
            '<div style="font-size:14px;color:#666;">Agent 模式</div>'
            '<div style="font-size:20px;font-weight:700;color:#1B4332;">Plan-Execute-Reflect</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with col3:
        st.markdown(
            '<div class="metric-card">'
            '<div style="font-size:32px;">🔗</div>'
            '<div style="font-size:14px;color:#666;">开发框架</div>'
            '<div style="font-size:20px;font-weight:700;color:#1B4332;">LangChain + LangGraph</div>'
            '</div>',
            unsafe_allow_html=True,
        )
    with col4:
        st.markdown(
            '<div class="metric-card">'
            '<div style="font-size:32px;">📚</div>'
            '<div style="font-size:14px;color:#666;">知识来源</div>'
            '<div style="font-size:20px;font-weight:700;color:#1B4332;">多源融合</div>'
            '</div>',
            unsafe_allow_html=True,
        )

    st.markdown("---")

    # ── 系统简介 ──────────────────────────────
    left, right = st.columns([3, 2])

    with left:
        st.markdown("### 📖 系统简介")
        st.markdown("""
        本系统是一个面向农户的**个性化农业知识培训平台**，采用先进的大语言模型技术，
        结合农户画像实现千人千面的知识推送与学习辅导。

        **核心能力：**

        - **智能问答**：结合向量检索（Milvus）与知识图谱（Neo4j）双通道检索，
          为每位农户提供精准、专业的农业知识解答。
        - **个性化出题**：根据农户画像中的薄弱知识点，自动生成选择题、判断题、
          填空题和简答题，实现针对性训练。
        - **农户画像管理**：记录每位农户的基本信息、种养类型、学习历史、
          能力水平等，驱动个性化学习路径。
        """)

    with right:
        st.markdown("### 🏗️ 技术架构")
        st.markdown("""
        | 组件 | 技术选型 |
        |:-----|:---------|
        | 大语言模型 | 通义千问 Qwen-Plus |
        | Agent 框架 | LangChain + LangGraph |
        | Agent 模式 | Plan → Execute → Reflect |
        | 向量数据库 | Milvus（语义检索） |
        | 知识图谱 | Neo4j（结构化查询） |
        | 关系数据库 | PostgreSQL（农户数据） |
        | 后端框架 | FastAPI |
        | 前端框架 | Streamlit |
        """)

    st.markdown("---")

    # ── 系统流程图 ────────────────────────────
    st.markdown("### 🔄 系统工作流程")
    col_a, col_b, col_c = st.columns(3)

    with col_a:
        st.markdown("""
        <div class="metric-card">
            <h4>📥 数据处理层</h4>
            <p style="font-size:14px;color:#555;">
            自动化爬取外部农业数据源（政策文档、技术文献、培训教材等），
            经过文本预处理与数据清洗后，分别进入<b>向量化数据库</b>和<b>知识图谱数据库</b>。
            </p>
        </div>
        """, unsafe_allow_html=True)

    with col_b:
        st.markdown("""
        <div class="metric-card">
            <h4>🔍 个性化检索层</h4>
            <p style="font-size:14px;color:#555;">
            从农户画像中提取个性化关键词和重难点知识，驱动<b>知识检索 Agent</b>
            在向量库和知识图谱中进行双通道检索，获取最相关的知识片段。
            </p>
        </div>
        """, unsafe_allow_html=True)

    with col_c:
        st.markdown("""
        <div class="metric-card">
            <h4>📝 知识生成层</h4>
            <p style="font-size:14px;color:#555;">
            基于检索到的候选知识片段和农户画像信息，<b>知识生成 Agent</b>
            根据模板和规则生成不同题型的个性化试题集合，实现精准培训。
            </p>
        </div>
        """, unsafe_allow_html=True)

    # ── 功能特性 ──────────────────────────────
    st.markdown("---")
    st.markdown("### ✨ 核心功能特性")

    if info and isinstance(info, dict) and "features" in info:
        features = info["features"]
    else:
        features = [
            "基于农户画像的个性化知识检索",
            "向量语义匹配 + 知识图谱双通道检索",
            "Plan-Execute-Reflect Agent 智能规划",
            "自动生成选择题、判断题、填空题、简答题",
            "根据农户弱项重点出题与针对性训练",
        ]

    feat_cols = st.columns(len(features))
    icons = ["🎯", "🔗", "🧠", "📝", "📊"]
    for i, (col, feat) in enumerate(zip(feat_cols, features)):
        with col:
            st.markdown(
                f'<div class="metric-card" style="text-align:center;">'
                f'<div style="font-size:28px;">{icons[i % len(icons)]}</div>'
                f'<div style="font-size:13px;color:#333;margin-top:8px;">{feat}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )


# ─── st.navigation 入口：直接调用 render ────────────────
render()
