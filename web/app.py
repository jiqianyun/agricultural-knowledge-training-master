"""
农业知识个性化培训系统 - Streamlit 前端主入口（重构版）
=====================================================
启动命令：streamlit run app.py --server.port 8501

路由方案：使用 Streamlit 1.36+ 原生 st.navigation + st.Page，
废弃手动 st.radio 导航和 _clean_state_for 状态清理钩子。
"""
import streamlit as st
from utils.api_client import API_BASE
from utils.auth import init_auth_state, logout_user, pop_pending_page, safe_go_root

# ─── 页面配置 ─────────────────────────────────────────────
st.set_page_config(
    page_title="农业知识个性化培训系统",
    page_icon="🌾",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── 初始化认证状态 ─────────────────────────────
init_auth_state()

# ─── 全局样式（保持原有 CSS）────────────────────────────────
st.markdown("""
<style>
    /* 侧边栏样式 */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #1B4332 0%, #2D6A4F 100%);
    }
    [data-testid="stSidebar"] * {
        color: white !important;
    }
    [data-testid="stSidebar"] .stRadio label {
        font-size: 16px;
        padding: 8px 0;
    }

    /* 主内容区 */
    .main .block-container {
        padding-top: 2rem;
        max-width: 1200px;
    }

    /* 卡片样式 */
    .metric-card {
        background: white;
        border-radius: 12px;
        padding: 20px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        border-left: 4px solid #2D6A4F;
        margin-bottom: 12px;
    }

    /* 聊天消息样式 */
    .chat-user {
        background: #E8F5E9;
        border-radius: 12px;
        padding: 12px 16px;
        margin: 8px 0;
        margin-left: 20%;
    }
    .chat-assistant {
        background: #F5F5F5;
        border-radius: 12px;
        padding: 12px 16px;
        margin: 8px 0;
        margin-right: 20%;
    }

    /* 隐藏默认 footer */
    footer { visibility: hidden; }

    /* 标题样式 */
    .page-title {
        font-size: 28px;
        font-weight: 700;
        color: #1B4332;
        margin-bottom: 4px;
    }
    .page-subtitle {
        font-size: 16px;
        color: #666;
        margin-bottom: 24px;
    }

    /* 登录注册卡片强化样式 */
    [data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 14px;
        border: 1px solid #D8F3DC;
        box-shadow: 0 4px 16px rgba(27, 67, 50, 0.08);
    }

    .auth-user-chip {
        background: transparent;
        border: none;
        border-radius: 10px;
        padding: 0;
        margin: 10px 0;
    }

    /* 侧边栏危险操作按钮（退出登录） */
    [data-testid="stSidebar"] div.stButton > button[kind="secondary"] {
    width: 100%;
    background: #DC2626 !important;      /* 大红色背景 */
    color: #FFFFFF !important;            /* 白色文字（保证可读性） */
    border: 1px solid #B91C1C !important; /* 深红色边框（增加层次） */
    border-radius: 10px;
    font-weight: 700;
}
    [data-testid="stSidebar"] div.stButton > button[kind="secondary"]:hover {
        background: #FFD6DC !important;
        color: #7F1D1D !important;
        border-color: #E85D75 !important;
    }
    [data-testid="stSidebar"] div.stButton > button[kind="secondary"]:active {
        background: #FFC2CC !important;
    }
    [data-testid="stSidebar"] div.stButton > button[kind="secondary"]:focus {
        box-shadow: 0 0 0 2px rgba(232, 93, 117, 0.35) !important;
        outline: none !important;
    }
</style>
""", unsafe_allow_html=True)

# ─── 将 API 地址存入 session_state（兼容旧页面引用）───────
if "api_base" not in st.session_state:
    st.session_state.api_base = API_BASE

# ─── 侧边栏底部信息 ──────────────────────────────────────
with st.sidebar:
    st.markdown("## 🌾 农业知识培训系统")
    st.markdown("---")

    # 登录信息展示
    if st.session_state.get("is_authenticated"):
        current_user = st.session_state.get("current_user", {})
        role = st.session_state.get("current_role", "user")
        role_cn = "管理员" if role == "admin" else "普通用户"
        profile_completed = bool(current_user.get("profile_completed", False))
        st.markdown(
            f"<div class='auth-user-chip'>"
            f"<div><b>当前用户：</b>{current_user.get('name', '-')}</div>"
            f"<div><b>账号：</b>{current_user.get('username', '-')}</div>"
            f"<div><b>角色：</b>{role_cn}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        if role == "user" and not profile_completed:
            st.warning("请先在个人中心完善农户基本信息，再使用其他功能。")
        if st.button("退出登录", use_container_width=True, type="secondary"):
            logout_user()
            safe_go_root("pages/login.py")
    else:
        st.info("请先登录或注册后使用系统。")


# ─── 根据登录状态与角色动态生成菜单（RBAC）──────────────
if not st.session_state.get("is_authenticated", False):
    pages = [
        st.Page("pages/login.py", title="登录", icon="🔐", default=True),
        st.Page("pages/register.py", title="注册", icon="🧾"),
    ]
    page_paths = {"pages/login.py", "pages/register.py"}
else:
    role = st.session_state.get("current_role", "user")
    current_user = st.session_state.get("current_user", {})

    if role == "admin":
        pages = [
            st.Page("pages/home.py", title="系统首页", icon="🏠", default=True),
            st.Page("pages/knowledge_qa.py", title="农业知识查询", icon="💬"),
            st.Page("pages/quiz_training.py", title="知识训练", icon="📝"),
            st.Page("pages/course_center.py", title="农业课程", icon="🎓"),
            st.Page("pages/farmer_management.py", title="农户管理", icon="👤"),
        ]
        page_paths = {
            "pages/home.py",
            "pages/knowledge_qa.py",
            "pages/quiz_training.py",
            "pages/course_center.py",
            "pages/farmer_management.py",
        }
    else:
        # 普通用户首次登录未完善资料时，仅开放个人中心
        if not bool(current_user.get("profile_completed", False)):
            pages = [
                st.Page("pages/farmer_management.py", title="个人中心", icon="👤", default=True),
            ]
            page_paths = {"pages/farmer_management.py"}
        else:
            pages = [
                st.Page("pages/home.py", title="系统首页", icon="🏠", default=True),
                st.Page("pages/knowledge_qa.py", title="农业知识查询", icon="💬"),
                st.Page("pages/quiz_training.py", title="知识训练", icon="📝"),
                st.Page("pages/course_center.py", title="农业课程", icon="🎓"),
                st.Page("pages/farmer_management.py", title="个人中心", icon="👤"),
            ]
            page_paths = {
                "pages/home.py",
                "pages/knowledge_qa.py",
                "pages/quiz_training.py",
                "pages/course_center.py",
                "pages/farmer_management.py",
            }

# 统一处理“先回 app.py 再二次跳页”的安全导航
pending_page = pop_pending_page()
if pending_page and pending_page in page_paths:
    st.switch_page(pending_page)

pg = st.navigation(pages)

# ─── 侧边栏底部署名 ──────────────────────────────────────
with st.sidebar:
    st.markdown("---")
    st.markdown(
        "<div style='text-align:center; font-size:12px; opacity:0.7;'>"
        "Powered by LangGraph + Qwen<br>© 2025 农业知识培训平台"
        "</div>",
        unsafe_allow_html=True,
    )

# ─── 运行当前页面 ────────────────────────────────────────
pg.run()
