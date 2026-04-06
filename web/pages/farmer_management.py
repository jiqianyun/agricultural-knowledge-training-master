"""
农户信息管理页面（重构版）
==========================
- 详情页使用 st.container + st.expander 组织数据
- 分页逻辑使用 @st.fragment 避免整页刷新
- 删除确认使用 @st.dialog 弹窗
- 错误信息在页面层级通过 st.error 展示（api_client 已解耦 UI）
"""
import streamlit as st
import pandas as pd
from utils import api_client
from utils.components import invalidate_farmer_cache
from utils.auth import init_auth_state, require_login, ADMIN_INVITE_CODE


# 页面守卫：未登录不可访问
init_auth_state()
require_login()


# ────────────────────────────────────────────────
#  删除确认弹窗（使用 @st.dialog）
# ────────────────────────────────────────────────
@st.dialog("确认删除农户")
def _confirm_delete_dialog(farmer_id: str, name: str):
    """弹窗式删除确认，替代原有的 session_state 状态管理方案"""
    st.warning(f"⚠️ 确认删除农户「{name}」（ID: {farmer_id}）？此操作不可撤销！")

    col_yes, col_no = st.columns(2)
    with col_yes:
        if st.button("确认删除", type="primary", use_container_width=True):
            resp = api_client.delete(f"/api/farmer/{farmer_id}")
            if resp.ok:
                st.toast("✅ 已删除", icon="🗑️")
                invalidate_farmer_cache()
                st.rerun()
            else:
                st.error(resp.error_msg)
    with col_no:
        if st.button("取消", use_container_width=True):
            st.rerun()


# ────────────────────────────────────────────────
#  分页列表（使用 @st.fragment 局部刷新）
# ────────────────────────────────────────────────
@st.fragment
def _farmer_list_fragment():
    """农户列表 + 分页，仅局部刷新"""
    col_search, col_region, col_btn = st.columns([3, 2, 1])
    with col_search:
        keyword = st.text_input("🔎 搜索（姓名/ID）", key="farmer_search")
    with col_region:
        region = st.text_input("📍 按地区筛选", key="farmer_region")
    with col_btn:
        st.markdown("<br>", unsafe_allow_html=True)
        st.button("搜索", use_container_width=True, type="primary", key="farmer_search_btn")

    # 分页状态
    if "farmer_page" not in st.session_state:
        st.session_state.farmer_page = 1

    page_size = 10
    params: dict = {
        "page": st.session_state.farmer_page,
        "page_size": page_size,
    }
    if keyword:
        params["keyword"] = keyword
    if region:
        params["region"] = region

    resp = api_client.get("/api/farmer/list", params=params)

    if not resp.ok:
        st.error(resp.error_msg)
        return

    data = resp.data
    rows = data.get("data", [])

    if rows:
        # 仅展示管理所需字段，避免后端扩展字段导致列错位
        view_rows = [
            {
                "农户ID": r.get("farmer_id"),
                "姓名": r.get("name"),
                "性别": r.get("gender"),
                "年龄": r.get("age"),
                "地区": r.get("region"),
                "学历": r.get("education"),
            }
            for r in rows
        ]
        df = pd.DataFrame(view_rows)

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "农户ID": st.column_config.TextColumn(width="medium"),
                "姓名": st.column_config.TextColumn(width="medium"),
            },
        )

        # 分页控制
        total = data.get("total", 0)
        total_pages = max(1, (total + page_size - 1) // page_size)
        col_prev, col_info, col_next = st.columns([1, 3, 1])
        with col_prev:
            if st.button("◀ 上一页", disabled=(st.session_state.farmer_page <= 1)):
                st.session_state.farmer_page -= 1
                st.rerun(scope="fragment")
        with col_info:
            st.markdown(
                f"<div style='text-align:center;padding:8px;'>"
                f"第 {st.session_state.farmer_page}/{total_pages} 页 · 共 {total} 条记录"
                f"</div>",
                unsafe_allow_html=True,
            )
        with col_next:
            if st.button("下一页 ▶", disabled=(st.session_state.farmer_page >= total_pages)):
                st.session_state.farmer_page += 1
                st.rerun(scope="fragment")
    else:
        st.info("暂无农户数据。请先添加农户。")


# ────────────────────────────────────────────────
#  新增农户
# ────────────────────────────────────────────────
def _render_add_farmer():
    st.markdown("#### 填写农户基本信息")
    with st.form("add_farmer_form"):
        col1, col2 = st.columns(2)
        with col1:
            farmer_id = st.text_input("农户ID *", placeholder="如 F001")
            name = st.text_input("姓名 *", placeholder="请输入姓名")
            gender = st.selectbox("性别", ["男", "女", ""])
            age = st.number_input("年龄", min_value=0, max_value=120, value=0)
        with col2:
            region_val = st.text_input("地区", placeholder="如 山东省济南市")
            education = st.selectbox("学历", ["", "小学", "初中", "高中", "中专", "大专", "本科及以上"])
            operation_type = st.selectbox("经营类型", ["", "种植", "养殖", "种植+养殖"])
            main_crops_str = st.text_input("种养品种（逗号分隔）", placeholder="如 玉米,小麦,大豆")

        col3, col4 = st.columns(2)
        with col3:
            scale = st.number_input("经营规模", min_value=0.0, value=0.0, step=1.0)
        with col4:
            scale_unit = st.selectbox("规模单位", ["", "亩", "头", "只", "羽", "箱"])

        submitted = st.form_submit_button("✅ 提交新增", type="primary", use_container_width=True)

        if submitted:
            if not farmer_id or not name:
                st.error("农户ID和姓名为必填项！")
            else:
                payload = {
                    "farmer_id": farmer_id,
                    "name": name,
                    "gender": gender if gender else None,
                    "age": age if age > 0 else None,
                    "region": region_val if region_val else None,
                    "education": education if education else None,
                    "operation_type": operation_type if operation_type else None,
                    "main_crops": (
                        [c.strip() for c in main_crops_str.split(",") if c.strip()]
                        if main_crops_str
                        else None
                    ),
                    "scale": scale if scale > 0 else None,
                    "scale_unit": scale_unit if scale_unit else None,
                }
                resp = api_client.post("/api/farmer/create", json=payload, timeout=10)
                if resp.ok:
                    st.toast(f"✅ 农户「{name}」创建成功！", icon="✅")
                    invalidate_farmer_cache()
                else:
                    st.error(resp.error_msg)


# ────────────────────────────────────────────────
#  农户详情（查看 / 编辑 / 删除）
# ────────────────────────────────────────────────
def _render_detail():
    farmer_id_input = st.text_input("输入农户ID查看详情", key="detail_farmer_id")

    if not farmer_id_input:
        return

    resp = api_client.get(f"/api/farmer/{farmer_id_input}")

    if not resp.ok:
        if resp.status_code == 404:
            st.warning("未找到该农户")
        else:
            st.error(resp.error_msg)
        return

    info = resp.data
    basic = info.get("basic", {})
    prod = info.get("production") or {}
    learn = info.get("learning") or {}
    profile = info.get("profile") or {}

    # ── 基本信息（始终展示）───────────────────
    st.markdown("#### 📋 基本信息")
    with st.container(border=True):
        col1, col2, col3 = st.columns(3)
        with col1:
            st.markdown(f"**姓名：** {basic.get('name', '-')}")
            st.markdown(f"**性别：** {basic.get('gender', '-')}")
        with col2:
            st.markdown(f"**年龄：** {basic.get('age', '-')}")
            st.markdown(f"**学历：** {basic.get('education', '-')}")
        with col3:
            st.markdown(f"**地区：** {basic.get('region', '-')}")

    # ── 生产经营（折叠面板）──────────────────
    if prod:
        with st.expander("🌱 生产经营信息", expanded=False):
            col1, col2, col3 = st.columns(3)
            with col1:
                st.markdown(f"**经营类型：** {prod.get('operation_type', '-')}")
            with col2:
                crops = prod.get("main_crops", [])
                st.markdown(f"**种养品种：** {'、'.join(crops) if crops else '-'}")
            with col3:
                scale_str = f"{prod.get('scale', '-')} {prod.get('scale_unit', '')}"
                st.markdown(f"**经营规模：** {scale_str}")

    # ── 学习记录（折叠面板）──────────────────
    if learn:
        with st.expander("📖 学习记录", expanded=False):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown(f"**农业基础：** {learn.get('agri_foundation', '-')}")
                st.markdown(f"**当前章节：** {learn.get('course_chapter', '-')}")
            with col2:
                weak = learn.get("weak_topics")
                if weak:
                    st.markdown("**薄弱知识点：**")
                    st.json(weak)

    # ── 画像分析（折叠面板）──────────────────
    if profile:
        with st.expander("🎯 画像分析", expanded=True):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown(f"**经验等级：** {profile.get('experience_level', '-')}")
                focus = profile.get("focus_topics")
                if focus:
                    st.markdown("**关注主题：**")
                    st.json(focus)
            with col2:
                weak = profile.get("weaknesses")
                if weak:
                    st.markdown("**弱项总结：**")
                    st.json(weak)

    # ── 编辑 & 删除 ──────────────────────────
    st.markdown("---")
    col_edit, col_del = st.columns(2)

    with col_edit:
        with st.expander("✏️ 编辑基本信息"):
            with st.form("edit_form"):
                new_name = st.text_input("姓名", value=basic.get("name", ""))
                new_age = st.number_input("年龄", value=basic.get("age") or 0)
                new_region = st.text_input("地区", value=basic.get("region", ""))
                new_education = st.text_input("学历", value=basic.get("education", ""))
                if st.form_submit_button("保存修改", type="primary"):
                    payload = {
                        "name": new_name,
                        "age": new_age if new_age > 0 else None,
                        "region": new_region if new_region else None,
                        "education": new_education if new_education else None,
                    }
                    resp = api_client.put(f"/api/farmer/{farmer_id_input}", json=payload)
                    if resp.ok:
                        st.toast("✅ 修改成功！", icon="✅")
                        invalidate_farmer_cache()
                        st.rerun()
                    else:
                        st.error(resp.error_msg)

    with col_del:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("🗑️ 删除该农户", type="secondary", use_container_width=True):
            _confirm_delete_dialog(farmer_id_input, basic.get("name", farmer_id_input))


def _render_my_profile_only():
    """普通用户个人中心：仅展示和修改自己的农户信息。"""
    resp = api_client.get("/api/farmer/me")
    if not resp.ok:
        st.error(resp.error_msg)
        return

    info = resp.data
    basic = info.get("basic", {})
    prod = info.get("production") or {}

    st.markdown("#### 📋 我的农户基本信息")
    with st.container(border=True):
        col1, col2, col3 = st.columns(3)
        with col1:
            st.markdown(f"**姓名：** {basic.get('name', '-')}")
            st.markdown(f"**性别：** {basic.get('gender', '-')}")
        with col2:
            st.markdown(f"**年龄：** {basic.get('age', '-')}")
            st.markdown(f"**学历：** {basic.get('education', '-')}")
        with col3:
            st.markdown(f"**地区：** {basic.get('region', '-')}")
            st.markdown(f"**农户ID：** {basic.get('farmer_id', '-')}")

    with st.expander("✏️ 修改我的信息", expanded=True):
        with st.form("my_profile_edit_form"):
            c1, c2 = st.columns(2)
            with c1:
                name = st.text_input("姓名", value=basic.get("name") or "")
                gender = st.selectbox("性别", ["", "男", "女"], index=["", "男", "女"].index(basic.get("gender") or "") if (basic.get("gender") or "") in ["", "男", "女"] else 0)
                age = st.number_input("年龄", min_value=0, max_value=120, value=int(basic.get("age") or 0))
                education = st.text_input("学历", value=basic.get("education") or "")
            with c2:
                region = st.text_input("地区", value=basic.get("region") or "")
                operation_type = st.text_input("经营类型", value=prod.get("operation_type") or "")
                crops = st.text_input(
                    "种养品种（逗号分隔）",
                    value=",".join(prod.get("main_crops") or []),
                )
                scale = st.number_input("经营规模", min_value=0.0, value=float(prod.get("scale") or 0.0), step=1.0)
                scale_unit = st.text_input("规模单位", value=prod.get("scale_unit") or "")

            submitted = st.form_submit_button("保存我的信息", type="primary", use_container_width=True)
            if submitted:
                payload = {
                    "name": name or None,
                    "gender": gender or None,
                    "age": age if age > 0 else None,
                    "region": region or None,
                    "education": education or None,
                    "operation_type": operation_type or None,
                    "main_crops": [i.strip() for i in crops.split(",") if i.strip()] if crops else None,
                    "scale": scale if scale > 0 else None,
                    "scale_unit": scale_unit or None,
                }
                update_resp = api_client.put("/api/farmer/me/profile", json=payload)
                if update_resp.ok:
                    # 更新登录态中的资料完成标记
                    current_user = st.session_state.get("current_user") or {}
                    current_user["profile_completed"] = bool(update_resp.data.get("profile_completed", False))
                    st.session_state.current_user = current_user
                    st.success("信息更新成功。")
                    st.rerun()
                else:
                    st.error(update_resp.error_msg)


def _get_admin_users_page(page: int, page_size: int, keyword: str) -> tuple[list[dict], int]:
    """管理员分页查询统一农户/账号列表。"""
    params = {"page": page, "page_size": page_size}
    if keyword.strip():
        params["keyword"] = keyword.strip()

    resp = api_client.get("/api/users", params=params)
    if not resp.ok:
        st.error(resp.error_msg)
        return [], 0

    payload = resp.data or {}
    return payload.get("data", []), int(payload.get("total", 0))


def _render_admin_unified_management():
    """管理员统一农户管理：账号信息与农户信息合并在一个页面。"""
    st.markdown('<p class="page-title">👤 农户管理</p>', unsafe_allow_html=True)
    st.markdown('<p class="page-subtitle">用户即农户，可统一进行增删改查与完整信息查询</p>', unsafe_allow_html=True)

    if "merged_farmer_page" not in st.session_state:
        st.session_state.merged_farmer_page = 1

    tab_list, tab_create, tab_detail = st.tabs(["📋 农户列表", "➕ 新增农户", "🔎 完整信息查询"])

    with tab_list:
        c1, c2 = st.columns([3, 1])
        with c1:
            keyword = st.text_input("关键词（姓名/账户名/农户ID）", key="merged_kw")
        with c2:
            page_size = st.selectbox("每页条数", options=[10, 20, 50], index=0, key="merged_ps")

        rows, total = _get_admin_users_page(
            page=st.session_state.merged_farmer_page,
            page_size=page_size,
            keyword=keyword,
        )

        total_pages = max(1, (total + page_size - 1) // page_size)
        if rows:
            df = pd.DataFrame([
                {
                    "农户ID": r.get("farmer_id"),
                    "账户名": r.get("username"),
                    "姓名": r.get("name"),
                    "手机号": r.get("phone"),
                    "角色": "管理员" if r.get("role") == "admin" else "普通用户",
                    "资料完成": "是" if r.get("profile_completed") else "否",
                }
                for r in rows
            ])
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("暂无匹配数据。")

        p1, p2, p3 = st.columns([1, 3, 1])
        with p1:
            if st.button("◀ 上一页", key="merged_prev", disabled=st.session_state.merged_farmer_page <= 1):
                st.session_state.merged_farmer_page -= 1
                st.rerun()
        with p2:
            st.markdown(
                f"<div style='text-align:center;padding:8px;'>第 {st.session_state.merged_farmer_page}/{total_pages} 页 · 共 {total} 条</div>",
                unsafe_allow_html=True,
            )
        with p3:
            if st.button("下一页 ▶", key="merged_next", disabled=st.session_state.merged_farmer_page >= total_pages):
                st.session_state.merged_farmer_page += 1
                st.rerun()

    with tab_create:
        with st.form("merged_create_user_form"):
            c1, c2 = st.columns(2)
            with c1:
                name = st.text_input("姓名 *")
                phone = st.text_input("手机号 *")
                role = st.radio("角色", options=["user", "admin"], horizontal=True)
                gender = st.selectbox("性别", ["", "男", "女"])
                age = st.number_input("年龄", min_value=0, max_value=120, value=0)
            with c2:
                username = st.text_input("账户名 *")
                password = st.text_input("密码 *", type="password")
                region = st.text_input("地区")
                education = st.text_input("学历")
                invite_code = st.text_input("管理员邀请码", type="password") if role == "admin" else ""

            submitted = st.form_submit_button("创建农户", type="primary", use_container_width=True)
            if submitted:
                payload = {
                    "username": username,
                    "password": password,
                    "name": name,
                    "phone": phone,
                    "role": role,
                    "invite_code": invite_code if role == "admin" else None,
                    "gender": gender or None,
                    "age": age if age > 0 else None,
                    "region": region or None,
                    "education": education or None,
                }
                resp = api_client.post("/api/users", json=payload, timeout=20)
                if resp.ok:
                    st.success("创建成功。")
                    invalidate_farmer_cache()
                    st.rerun()
                else:
                    st.error(resp.error_msg)

        st.caption(f"管理员邀请码常量：{ADMIN_INVITE_CODE}")

    with tab_detail:
        query_kw = st.text_input("输入姓名/账户名/农户ID进行查询", key="merged_detail_kw")
        if not query_kw.strip():
            st.info("请输入关键词开始查询。")
            return

        rows, _ = _get_admin_users_page(page=1, page_size=50, keyword=query_kw)
        if not rows:
            st.warning("未查询到匹配用户。")
            return

        options = {
            f"{r.get('name') or '-'}（账户: {r.get('username') or '-'} | 农户ID: {r.get('farmer_id')}）": r
            for r in rows
        }
        selected = options[st.selectbox("选择用户", list(options.keys()), key="merged_selected_user")]
        farmer_id = selected.get("farmer_id")

        detail_resp = api_client.get(f"/api/farmer/{farmer_id}")
        if not detail_resp.ok:
            st.error(detail_resp.error_msg)
            return

        info = detail_resp.data or {}
        basic = info.get("basic", {})
        production = info.get("production") or {}
        learning = info.get("learning") or {}
        profile = info.get("profile") or {}

        st.markdown("#### 📋 基础账户与农户信息")
        with st.container(border=True):
            col1, col2, col3 = st.columns(3)
            with col1:
                st.markdown(f"**农户ID：** {basic.get('farmer_id', '-')}")
                st.markdown(f"**账户名：** {basic.get('username', '-')}")
                st.markdown(f"**姓名：** {basic.get('name', '-')}")
            with col2:
                st.markdown(f"**手机号：** {basic.get('phone', '-')}")
                st.markdown(f"**角色：** {'管理员' if basic.get('role') == 'admin' else '普通用户'}")
                st.markdown(f"**资料完成：** {'是' if basic.get('profile_completed') else '否'}")
            with col3:
                st.markdown(f"**性别：** {basic.get('gender', '-')}")
                st.markdown(f"**年龄：** {basic.get('age', '-')}")
                st.markdown(f"**地区：** {basic.get('region', '-')}")
                st.markdown(f"**学历：** {basic.get('education', '-')}")

        if production:
            with st.expander("🌱 生产经营信息", expanded=False):
                st.json(production)
        if learning:
            with st.expander("📖 学习记录", expanded=False):
                st.json(learning)
        if profile:
            with st.expander("🎯 农户画像", expanded=False):
                st.json(profile)

        st.markdown("---")
        left, right = st.columns(2)
        with left:
            with st.form(f"merged_edit_account_{farmer_id}"):
                st.markdown("##### ✏️ 编辑账号与基础信息")
                e_name = st.text_input("姓名", value=basic.get("name") or "")
                e_phone = st.text_input("手机号", value=basic.get("phone") or "")
                e_role = st.selectbox("角色", ["user", "admin"], index=1 if basic.get("role") == "admin" else 0)
                e_gender = st.selectbox("性别", ["", "男", "女"], index=["", "男", "女"].index(basic.get("gender") or "") if (basic.get("gender") or "") in ["", "男", "女"] else 0)
                e_age = st.number_input("年龄", min_value=0, max_value=120, value=int(basic.get("age") or 0))
                e_region = st.text_input("地区", value=basic.get("region") or "")
                e_edu = st.text_input("学历", value=basic.get("education") or "")
                save_account = st.form_submit_button("保存账号信息", type="primary", use_container_width=True)
                if save_account:
                    payload = {
                        "name": e_name or None,
                        "phone": e_phone or None,
                        "role": e_role,
                        "gender": e_gender or None,
                        "age": e_age if e_age > 0 else None,
                        "region": e_region or None,
                        "education": e_edu or None,
                    }
                    upd = api_client.put(f"/api/users/{farmer_id}", json=payload, timeout=20)
                    if upd.ok:
                        st.success("账号信息更新成功。")
                        invalidate_farmer_cache()
                        st.rerun()
                    else:
                        st.error(upd.error_msg)

        with right:
            with st.form(f"merged_edit_prod_{farmer_id}"):
                st.markdown("##### 🌱 编辑生产经营信息")
                p_type = st.text_input("经营类型", value=production.get("operation_type") or "")
                p_crops = st.text_input("种养品种（逗号分隔）", value=",".join(production.get("main_crops") or []))
                p_scale = st.number_input("经营规模", min_value=0.0, value=float(production.get("scale") or 0.0), step=1.0)
                p_unit = st.text_input("规模单位", value=production.get("scale_unit") or "")
                save_prod = st.form_submit_button("保存生产信息", use_container_width=True)
                if save_prod:
                    payload = {
                        "operation_type": p_type or None,
                        "main_crops": [c.strip() for c in p_crops.split(",") if c.strip()] if p_crops else None,
                        "scale": p_scale if p_scale > 0 else None,
                        "scale_unit": p_unit or None,
                    }
                    upd = api_client.put(f"/api/farmer/{farmer_id}", json=payload, timeout=20)
                    if upd.ok:
                        st.success("生产信息更新成功。")
                        invalidate_farmer_cache()
                        st.rerun()
                    else:
                        st.error(upd.error_msg)

            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("🗑️ 删除该农户", type="secondary", use_container_width=True, key=f"merged_delete_{farmer_id}"):
                d_resp = api_client.delete(f"/api/users/{farmer_id}")
                if d_resp.ok:
                    st.success("删除成功（软删除）。")
                    invalidate_farmer_cache()
                    st.rerun()
                else:
                    st.error(d_resp.error_msg)


# ────────────────────────────────────────────────
#  主渲染入口
# ────────────────────────────────────────────────
def render():
    role = st.session_state.get("current_role", "user")

    if role == "admin":
        _render_admin_unified_management()
    else:
        st.markdown('<p class="page-title">👤 个人中心</p>', unsafe_allow_html=True)
        st.markdown('<p class="page-subtitle">仅可查看和修改自己的农户信息</p>', unsafe_allow_html=True)
        _render_my_profile_only()


# ─── st.navigation 入口 ──────────────────────
render()
