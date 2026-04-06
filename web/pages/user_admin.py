"""用户管理页面（仅管理员可访问，真实 CRUD）"""

import pandas as pd
import streamlit as st
from utils.auth import (
    ADMIN_INVITE_CODE,
    create_user_by_admin,
    delete_user,
    get_users_page,
    init_auth_state,
    require_role,
    update_user_by_admin,
)


init_auth_state()
require_role("admin")

if "admin_user_page" not in st.session_state:
    st.session_state.admin_user_page = 1

st.markdown('<p class="page-title">🛠️ 用户管理</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="page-subtitle">管理员可执行用户分页查询、创建、编辑与软删除</p>',
    unsafe_allow_html=True,
)

# 查询与分页
with st.container(border=True):
    st.markdown("#### 🔎 分页查询用户")
    c1, c2, c3 = st.columns([3, 1, 1])
    with c1:
        keyword = st.text_input("关键词（姓名/手机号/账户名）", key="admin_user_kw")
    with c2:
        page_size = st.selectbox("每页条数", options=[10, 20, 50], index=0)
    with c3:
        include_deleted = st.checkbox("包含已删除", value=False)

    ok, data, err = get_users_page(
        page=st.session_state.admin_user_page,
        page_size=page_size,
        keyword=keyword,
        include_deleted=include_deleted,
    )

    if not ok:
        st.error(err)
        st.stop()

    rows = data.get("data", [])
    total = data.get("total", 0)
    total_pages = max(1, (total + page_size - 1) // page_size)

    if rows:
        display_rows = []
        for r in rows:
            display_rows.append({
                "农户ID": r.get("farmer_id"),
                "账户名": r.get("username"),
                "姓名": r.get("name"),
                "手机号": r.get("phone"),
                "角色": "管理员" if r.get("role") == "admin" else "普通用户",
                "资料完成": "是" if r.get("profile_completed") else "否",
            })

        st.dataframe(pd.DataFrame(display_rows), use_container_width=True, hide_index=True)

        p1, p2, p3 = st.columns([1, 3, 1])
        with p1:
            if st.button("◀ 上一页", disabled=st.session_state.admin_user_page <= 1):
                st.session_state.admin_user_page -= 1
                st.rerun()
        with p2:
            st.markdown(
                f"<div style='text-align:center;padding:8px;'>"
                f"第 {st.session_state.admin_user_page}/{total_pages} 页 · 共 {total} 条"
                f"</div>",
                unsafe_allow_html=True,
            )
        with p3:
            if st.button("下一页 ▶", disabled=st.session_state.admin_user_page >= total_pages):
                st.session_state.admin_user_page += 1
                st.rerun()
    else:
        st.info("暂无匹配用户。")


# 创建用户
with st.container(border=True):
    st.markdown("#### ➕ 创建用户")
    with st.form("admin_create_user_form"):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("姓名 *")
            phone = st.text_input("手机号 *")
            role = st.radio("角色", options=["user", "admin"], horizontal=True)
        with c2:
            username = st.text_input("账户名 *")
            password = st.text_input("密码 *", type="password")
            invite_code = st.text_input("管理员邀请码", type="password") if role == "admin" else ""

        submitted = st.form_submit_button("创建", type="primary", use_container_width=True)
        if submitted:
            payload = {
                "name": name,
                "phone": phone,
                "username": username,
                "password": password,
                "role": role,
                "invite_code": invite_code if role == "admin" else None,
            }
            ok, msg = create_user_by_admin(payload)
            if ok:
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)

    st.caption(f"管理员邀请码常量：{ADMIN_INVITE_CODE}")


# 编辑与软删除
with st.container(border=True):
    st.markdown("#### ✏️ 编辑 / 🗑️ 软删除")

    # 使用当前页结果构建下拉框
    options = {f"{r.get('name') or '-'}（{r.get('farmer_id')}）": r for r in rows}
    if not options:
        st.info("当前页无可操作用户。")
    else:
        selected_label = st.selectbox("选择用户", list(options.keys()))
        selected = options[selected_label]
        target_farmer_id = selected.get("farmer_id")

        e1, e2 = st.columns(2)
        with e1:
            with st.form("admin_edit_user_form"):
                new_name = st.text_input("姓名", value=selected.get("name") or "")
                new_phone = st.text_input("手机号", value=selected.get("phone") or "")
                new_role = st.selectbox("角色", options=["user", "admin"], index=1 if selected.get("role") == "admin" else 0)
                save = st.form_submit_button("保存修改", type="primary", use_container_width=True)
                if save:
                    payload = {
                        "name": new_name or None,
                        "phone": new_phone or None,
                        "role": new_role,
                    }
                    ok, msg = update_user_by_admin(target_farmer_id, payload)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

        with e2:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("软删除该用户", type="secondary", use_container_width=True):
                ok, msg = delete_user(target_farmer_id)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)
