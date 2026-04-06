"""登录页面"""

import streamlit as st
from utils.auth import init_auth_state, login_user, pop_auth_message, safe_go_root


# 初始化认证状态
init_auth_state()

# 已登录用户直接跳转首页
if st.session_state.get("is_authenticated"):
    safe_go_root()

st.markdown('<p class="page-title">🔐 账号登录</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="page-subtitle">登录后可进入智能农业知识个性化服务系统</p>',
    unsafe_allow_html=True,
)

# 展示来自注册页的一次性提示
message, level = pop_auth_message()
if message:
    if level == "success":
        st.success(message)
    elif level == "error":
        st.error(message)
    else:
        st.info(message)

# 登录卡片
with st.container(border=True):
    st.markdown("### 欢迎回来")
    with st.form("login_form", clear_on_submit=False):
        username = st.text_input("账户名", placeholder="请输入账户名")
        password = st.text_input("密码", type="password", placeholder="请输入密码")
        submitted = st.form_submit_button("登录", use_container_width=True, type="primary")

        if submitted:
            ok, msg, _ = login_user(username, password)
            if ok:
                st.success("登录成功，正在进入系统主页...")
                safe_go_root()
            else:
                st.error(msg)

st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
if st.button("没有账号？去注册", use_container_width=True):
    safe_go_root("pages/register.py")

# 说明
st.caption("提示：系统使用后端 JWT 认证，登录后会根据角色自动进入对应功能菜单。")


