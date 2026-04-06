"""注册页面"""

import streamlit as st
from utils.auth import (
    ADMIN_INVITE_CODE,
    PASSWORD_MIN_LENGTH,
    init_auth_state,
    register_user,
    safe_go_root,
    set_auth_message,
)


# 初始化认证状态
init_auth_state()

st.markdown('<p class="page-title">🧾 新用户注册</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="page-subtitle">请选择注册身份，完成基础信息填写后即可登录系统</p>',
    unsafe_allow_html=True,
)

# 角色切换：普通用户 / 管理员
user_tab, admin_tab = st.tabs(["👨‍🌾 注册普通用户", "🛡️ 注册管理员"])

with user_tab:
    with st.container(border=True):
        st.markdown("### 普通用户注册")
        with st.form("register_user_form", clear_on_submit=False):
            name = st.text_input("姓名 *", placeholder="请输入真实姓名")
            phone = st.text_input("电话号码 *", placeholder="请输入 11 位手机号")
            username = st.text_input("账户名 *", placeholder="请输入登录账户名")
            password = st.text_input(
                f"密码 *（至少 {PASSWORD_MIN_LENGTH} 位）",
                type="password",
                placeholder="请输入登录密码",
            )
            submitted = st.form_submit_button("注册普通用户", use_container_width=True, type="primary")

            if submitted:
                ok, msg = register_user(
                    name=name,
                    phone=phone,
                    username=username,
                    password=password,
                    role="user",
                )
                if ok:
                    set_auth_message("普通用户注册成功，请登录。", "success")
                    st.success(msg)
                    safe_go_root("pages/login.py")
                else:
                    st.error(msg)

with admin_tab:
    with st.container(border=True):
        st.markdown("### 管理员注册")
        st.info("管理员注册需要邀请码，邀请码不正确将无法完成注册。")
        with st.form("register_admin_form", clear_on_submit=False):
            name = st.text_input("姓名 *", key="admin_name", placeholder="请输入真实姓名")
            phone = st.text_input("电话号码 *", key="admin_phone", placeholder="请输入 11 位手机号")
            username = st.text_input("账户名 *", key="admin_username", placeholder="请输入登录账户名")
            password = st.text_input(
                f"密码 *（至少 {PASSWORD_MIN_LENGTH} 位）",
                key="admin_password",
                type="password",
                placeholder="请输入登录密码",
            )
            invite_code = st.text_input(
                "邀请码 *",
                key="admin_invite_code",
                type="password",
                placeholder="请输入管理员邀请码",
            )
            submitted = st.form_submit_button("注册管理员", use_container_width=True, type="primary")

            if submitted:
                ok, msg = register_user(
                    name=name,
                    phone=phone,
                    username=username,
                    password=password,
                    role="admin",
                    invite_code=invite_code,
                )
                if ok:
                    set_auth_message("管理员注册成功，请登录。", "success")
                    st.success(msg)
                    safe_go_root("pages/login.py")
                else:
                    st.error(msg)

st.caption(f"当前演示邀请码：{ADMIN_INVITE_CODE}")
if st.button("已有账号？去登录", use_container_width=True):
    safe_go_root("pages/login.py")

