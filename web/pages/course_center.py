"""农业课程页面（普通用户学习 / 管理员管理）。"""

from __future__ import annotations

import importlib
import streamlit as st

try:
    # 标准启动方式：在 web 目录执行 streamlit run app.py
    api_client = importlib.import_module("utils.api_client")
    auth_mod = importlib.import_module("utils.auth")
except ModuleNotFoundError:
    # 兼容从项目根目录启动时的导入路径
    api_client = importlib.import_module("web.utils.api_client")
    auth_mod = importlib.import_module("web.utils.auth")

init_auth_state = auth_mod.init_auth_state
require_login = auth_mod.require_login
require_profile_completed = auth_mod.require_profile_completed


CATEGORY_OPTIONS = {
    "planting": "种植业",
    "livestock": "畜牧业",
    "forestry": "林业",
}


def _category_label(code: str) -> str:
    return CATEGORY_OPTIONS.get(code, code)


def _list_courses(*, page: int = 1, page_size: int = 50, category: str | None = None, keyword: str = "") -> dict:
    params: dict[str, int | str] = {"page": page, "page_size": page_size}
    if category:
        params["category"] = category
    if keyword.strip():
        params["keyword"] = keyword.strip()

    resp = api_client.get("/api/courses", params=params)
    if not resp.ok:
        st.error(resp.error_msg)
        return {"data": [], "total": 0}
    return resp.data or {"data": [], "total": 0}


def _render_user_learning() -> None:
    """普通用户课程学习界面。"""
    require_profile_completed()

    st.markdown('<p class="page-title">🎓 农业课程</p>', unsafe_allow_html=True)
    st.markdown('<p class="page-subtitle">选择分类后观看对应网课视频</p>', unsafe_allow_html=True)

    tab1, tab2, tab3 = st.tabs(["🌱 种植业", "🐄 畜牧业", "🌲 林业"])
    tab_map = [(tab1, "planting"), (tab2, "livestock"), (tab3, "forestry")]

    for tab, category in tab_map:
        with tab:
            data = _list_courses(category=category, page_size=100)
            rows = data.get("data", [])
            if not rows:
                st.info(f"暂无{_category_label(category)}课程。")
                continue

            for course in rows:
                with st.container(border=True):
                    st.markdown(f"### {course.get('title', '-')}")
                    st.caption(_category_label(course.get("category", "")))
                    if course.get("description"):
                        st.write(course.get("description"))

                    videos = course.get("videos", [])
                    if not videos:
                        st.warning("该课程暂未上传视频。")
                        continue

                    st.markdown("**课程视频**")
                    video_options = {
                        f"{idx + 1}. {v.get('title', '-')}": v for idx, v in enumerate(videos)
                    }
                    selected_label = st.selectbox(
                        "选择视频",
                        list(video_options.keys()),
                        key=f"learn_video_select_{course.get('id')}",
                    )
                    selected_video = video_options[selected_label]

                    if selected_video.get("description"):
                        st.caption(selected_video.get("description"))

                    if st.button("▶ 开始播放", key=f"play_btn_{selected_video.get('id')}", use_container_width=True):
                        stream_resp = api_client.get_binary(f"/api/courses/videos/{selected_video.get('id')}/stream")
                        if not stream_resp.ok:
                            st.error(stream_resp.error_msg)
                        else:
                            payload = stream_resp.data or {}
                            st.video(payload.get("content"), format=payload.get("content_type", "video/mp4"))


def _render_admin_manage() -> None:
    """管理员课程管理界面（课程 CRUD + 视频上传管理）。"""
    st.markdown('<p class="page-title">🎓 农业课程管理</p>', unsafe_allow_html=True)
    st.markdown('<p class="page-subtitle">管理员可创建课程、上传网课视频并维护课程内容</p>', unsafe_allow_html=True)

    if "course_admin_page" not in st.session_state:
        st.session_state.course_admin_page = 1

    tab_list, tab_create = st.tabs(["📋 课程列表与管理", "➕ 新建课程"])

    with tab_list:
        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            keyword = st.text_input("关键词搜索", placeholder="输入课程名称")
        with c2:
            category = st.selectbox("分类", options=["全部"] + list(CATEGORY_OPTIONS.values()))
        with c3:
            page_size = st.selectbox("每页条数", options=[5, 10, 20], index=1)

        category_code = None
        if category != "全部":
            for code, label in CATEGORY_OPTIONS.items():
                if label == category:
                    category_code = code
                    break

        data = _list_courses(
            page=st.session_state.course_admin_page,
            page_size=page_size,
            category=category_code,
            keyword=keyword,
        )
        rows = data.get("data", [])
        total = data.get("total", 0)
        total_pages = max(1, (total + page_size - 1) // page_size)

        if not rows:
            st.info("暂无课程数据。")
        else:
            options = {f"{r.get('title')}（{_category_label(r.get('category'))}）": r for r in rows}
            selected_label = st.selectbox("选择要管理的课程", list(options.keys()))
            selected_course = options[selected_label]

            with st.container(border=True):
                st.markdown(f"### {selected_course.get('title')}")
                st.caption(_category_label(selected_course.get("category", "")))
                st.write(selected_course.get("description") or "暂无课程简介")

                with st.expander("✏️ 编辑课程", expanded=False):
                    with st.form(f"edit_course_{selected_course.get('id')}"):
                        new_title = st.text_input("课程名称", value=selected_course.get("title") or "")
                        new_category = st.selectbox(
                            "课程分类",
                            options=list(CATEGORY_OPTIONS.keys()),
                            format_func=lambda x: CATEGORY_OPTIONS[x],
                            index=list(CATEGORY_OPTIONS.keys()).index(selected_course.get("category")),
                        )
                        new_desc = st.text_area("课程简介", value=selected_course.get("description") or "")
                        submitted = st.form_submit_button("保存课程修改", type="primary", use_container_width=True)
                        if submitted:
                            resp = api_client.put(
                                f"/api/courses/{selected_course.get('id')}",
                                json={
                                    "title": new_title,
                                    "category": new_category,
                                    "description": new_desc,
                                },
                            )
                            if resp.ok:
                                st.success("课程更新成功。")
                                st.rerun()
                            else:
                                st.error(resp.error_msg)

                if st.button("🗑️ 删除课程", type="secondary", use_container_width=True):
                    resp = api_client.delete(f"/api/courses/{selected_course.get('id')}")
                    if resp.ok:
                        st.success("课程已删除。")
                        st.rerun()
                    else:
                        st.error(resp.error_msg)

                st.markdown("---")
                st.markdown("#### 🎬 课程视频管理")
                videos = selected_course.get("videos", [])
                if videos:
                    for v in videos:
                        with st.container(border=True):
                            st.markdown(f"**{v.get('title')}**")
                            st.caption(
                                f"文件：{v.get('file_name')} | 大小：{round((v.get('file_size') or 0) / 1024 / 1024, 2)} MB"
                            )
                            if v.get("description"):
                                st.write(v.get("description"))

                            e1, e2 = st.columns(2)
                            with e1:
                                with st.form(f"edit_video_{v.get('id')}"):
                                    v_title = st.text_input("视频标题", value=v.get("title") or "")
                                    v_desc = st.text_area("视频简介", value=v.get("description") or "")
                                    v_sort = st.number_input("排序", min_value=0, value=int(v.get("sort_order") or 0))
                                    save_video = st.form_submit_button("保存视频信息", use_container_width=True)
                                    if save_video:
                                        update_resp = api_client.put(
                                            f"/api/courses/videos/{v.get('id')}",
                                            json={"title": v_title, "description": v_desc, "sort_order": int(v_sort)},
                                        )
                                        if update_resp.ok:
                                            st.success("视频信息已更新。")
                                            st.rerun()
                                        else:
                                            st.error(update_resp.error_msg)
                            with e2:
                                if st.button("删除该视频", key=f"del_video_{v.get('id')}", type="secondary", use_container_width=True):
                                    del_resp = api_client.delete(f"/api/courses/videos/{v.get('id')}")
                                    if del_resp.ok:
                                        st.success("视频已删除。")
                                        st.rerun()
                                    else:
                                        st.error(del_resp.error_msg)
                else:
                    st.info("该课程暂无视频。")

                with st.expander("⬆️ 上传新视频", expanded=True):
                    with st.form(f"upload_video_{selected_course.get('id')}"):
                        up_title = st.text_input("视频标题 *")
                        up_desc = st.text_area("视频简介")
                        up_sort = st.number_input("排序", min_value=0, value=0)
                        up_file = st.file_uploader(
                            "选择视频文件",
                            type=["mp4", "mov", "avi", "mkv", "webm"],
                            key=f"up_file_{selected_course.get('id')}",
                        )
                        up_submit = st.form_submit_button("上传视频", type="primary", use_container_width=True)
                        if up_submit:
                            if not up_title.strip() or not up_file:
                                st.error("请填写视频标题并选择视频文件。")
                            else:
                                files = {
                                    "video_file": (up_file.name, up_file.getvalue(), up_file.type or "video/mp4")
                                }
                                data = {
                                    "title": up_title,
                                    "description": up_desc,
                                    "sort_order": str(int(up_sort)),
                                }
                                upload_resp = api_client.post_multipart(
                                    f"/api/courses/{selected_course.get('id')}/videos/upload",
                                    data=data,
                                    files=files,
                                    timeout=(10, 300),
                                )
                                if upload_resp.ok:
                                    st.success("视频上传成功。")
                                    st.rerun()
                                else:
                                    st.error(upload_resp.error_msg)

            p1, p2, p3 = st.columns([1, 3, 1])
            with p1:
                if st.button("◀ 上一页", disabled=st.session_state.course_admin_page <= 1):
                    st.session_state.course_admin_page -= 1
                    st.rerun()
            with p2:
                st.markdown(
                    f"<div style='text-align:center;padding:8px;'>"
                    f"第 {st.session_state.course_admin_page}/{total_pages} 页 · 共 {total} 条"
                    f"</div>",
                    unsafe_allow_html=True,
                )
            with p3:
                if st.button("下一页 ▶", disabled=st.session_state.course_admin_page >= total_pages):
                    st.session_state.course_admin_page += 1
                    st.rerun()

    with tab_create:
        with st.container(border=True):
            st.markdown("#### 新建课程")
            with st.form("create_course_form"):
                title = st.text_input("课程名称 *")
                category = st.selectbox(
                    "课程分类 *",
                    options=list(CATEGORY_OPTIONS.keys()),
                    format_func=lambda x: CATEGORY_OPTIONS[x],
                )
                description = st.text_area("课程简介")
                submit = st.form_submit_button("创建课程", type="primary", use_container_width=True)
                if submit:
                    if not title.strip():
                        st.error("课程名称不能为空。")
                    else:
                        resp = api_client.post(
                            "/api/courses",
                            json={
                                "title": title,
                                "category": category,
                                "description": description,
                            },
                            timeout=20,
                        )
                        if resp.ok:
                            st.success("课程创建成功。")
                            st.rerun()
                        else:
                            st.error(resp.error_msg)


def render() -> None:
    init_auth_state()
    require_login()

    role = st.session_state.get("current_role", "user")
    if role == "admin":
        _render_admin_manage()
    else:
        _render_user_learning()


render()




