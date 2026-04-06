"""
公共 UI 组件（重构版）
======================
- farmer_selector()     : 带缓存的农户选择器
- render_agent_status() : Agent 执行过程可视化（已移除人为延迟）
"""

import streamlit as st
from typing import Optional
from utils import api_client


# ────────────────────────────────────────────────
#  农户列表缓存（TTL 600 秒）
# ────────────────────────────────────────────────
@st.cache_data(ttl=600, show_spinner=False)
def _fetch_farmers() -> list[dict]:
    """从后端拉取农户简要列表并缓存"""
    resp = api_client.get("/api/farmer/simple/all")
    if resp.ok and isinstance(resp.data, list):
        return resp.data
    return []


def farmer_selector(key: str = "farmer_selector") -> Optional[str]:
    """
    渲染农户选择下拉框，返回选中的 farmer_id。
    若后端不可用则退化为手动输入。
    """
    farmers = _fetch_farmers()
    if farmers:
        options = {f"{f['name']}（{f['farmer_id']}）": f["farmer_id"] for f in farmers}
        label = st.selectbox("👤 选择农户", list(options.keys()), key=key)
        return options[label]
    else:
        return st.text_input("👤 输入农户ID", value="default", key=key)


# ────────────────────────────────────────────────
#  会话列表缓存（TTL 300 秒）
# ────────────────────────────────────────────────
@st.cache_data(ttl=300, show_spinner=False)
def fetch_threads(farmer_id: str) -> list[dict]:
    """加载指定农户的历史会话列表"""
    resp = api_client.get("/api/chat/threads", params={"farmer_id": farmer_id})
    if resp.ok and isinstance(resp.data, list):
        return resp.data
    return []


# ────────────────────────────────────────────────
#  Agent 执行过程可视化（已移除人为延迟）
# ────────────────────────────────────────────────
_AGENT_STEPS_DEFAULT = [
    ("📋 规划中…", "Agent 正在分析问题，制定检索计划"),
    ("🔍 向量检索…", "正在 Milvus 中进行语义相似度匹配"),
    ("🕸️ 图谱查询…", "正在 Neo4j 知识图谱中执行结构化检索"),
    ("🧠 反思整合…", "Agent 正在对候选知识进行反思与筛选"),
    ("✍️ 生成回答…", "基于检索结果和农户画像生成个性化回答"),
]

_AGENT_STEPS_QUIZ = [
    ("📋 规划中…", "Agent 正在分析农户画像与出题主题"),
    ("🔍 知识检索…", "正在 Milvus + Neo4j 中检索相关知识点"),
    ("🧠 反思筛选…", "Agent 正在筛选最适合该农户的考察点"),
    ("📝 生成题目…", "根据模板与规则生成个性化试题"),
]


def render_agent_status(
    steps: list[tuple[str, str]] | None = None,
    mode: str = "qa",
) -> "st.status":
    """
    使用 st.status 动态展示 Agent 的多步执行过程。

    Parameters
    ----------
    steps : list of (label, description)  可选，自定义步骤
    mode  : "qa" | "quiz"  预设步骤集

    Returns
    -------
    st.status 对象（供调用方后续 .update 使用）

    Notes
    -----
    已移除人为的 time.sleep 延迟。步骤即时渲染，
    实际耗时取决于后端 Agent 的执行时长。
    """
    if steps is None:
        steps = _AGENT_STEPS_QUIZ if mode == "quiz" else _AGENT_STEPS_DEFAULT

    status = st.status("🤖 Agent 执行中…", expanded=True)
    for label, desc in steps:
        status.write(f"**{label}** {desc}")

    return status


def invalidate_farmer_cache():
    """清除农户列表缓存，强制下次重新拉取"""
    _fetch_farmers.clear()
