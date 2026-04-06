"""
认证与权限控制工具模块（真实后端版）
=================================
通过 FastAPI + PostgreSQL + JWT 实现登录、注册与 RBAC。
"""

from __future__ import annotations

import re
import streamlit as st

from utils import api_client

# 管理员注册邀请码常量（与后端保持一致）
ADMIN_INVITE_CODE = "AGRI-ADMIN-2024"

# 手机号格式：大陆 11 位手机号
PHONE_PATTERN = re.compile(r"^1[3-9]\d{9}$")

# 密码最小长度
PASSWORD_MIN_LENGTH = 6
PENDING_PAGE_KEY = "_pending_page_target"


def init_auth_state() -> None:
    """初始化认证相关会话状态。"""
    if "auth_initialized" in st.session_state:
        return

    st.session_state.is_authenticated = False
    st.session_state.current_user = None
    st.session_state.current_role = None
    st.session_state.access_token = ""

    # 注册/登录页面提示消息
    st.session_state.auth_message = ""
    st.session_state.auth_message_type = "info"

    st.session_state.auth_initialized = True


def safe_go_root(page=None):
    """安全跳转页面"""
    try:
        if page:
            st.switch_page(page)
        else:
            # 回到主页不用 switch_page，用 rerun 代替
            st.rerun()
    except Exception as e:
        st.warning(f"跳转失败: {e}")
        st.rerun()  # ✅ 用 rerun 代替跳转到 app.py


def pop_pending_page() -> str:
    """读取并清空待跳转页面。"""
    return st.session_state.pop(PENDING_PAGE_KEY, "")


def set_auth_message(message: str, level: str = "info") -> None:
    st.session_state.auth_message = message
    st.session_state.auth_message_type = level


def pop_auth_message() -> tuple[str, str]:
    message = st.session_state.get("auth_message", "")
    level = st.session_state.get("auth_message_type", "info")
    st.session_state.auth_message = ""
    st.session_state.auth_message_type = "info"
    return message, level


def validate_phone(phone: str) -> bool:
    return bool(PHONE_PATTERN.match((phone or "").strip()))


def validate_password(password: str) -> bool:
    return len(password or "") >= PASSWORD_MIN_LENGTH


def refresh_current_user() -> tuple[bool, str]:
    """根据当前 token 从后端刷新用户信息。"""
    if not st.session_state.get("access_token"):
        return False, "缺少访问令牌"

    resp = api_client.get("/api/auth/me")
    if not resp.ok:
        logout_user()
        return False, resp.error_msg

    data = resp.data
    st.session_state.current_user = data
    st.session_state.current_role = data.get("role")
    st.session_state.is_authenticated = True
    return True, "ok"


def register_user(
    *,
    name: str,
    phone: str,
    username: str,
    password: str,
    role: str,
    invite_code: str | None = None,
) -> tuple[bool, str]:
    """调用后端注册接口。"""
    name = (name or "").strip()
    phone = (phone or "").strip()
    username = (username or "").strip()

    if not name or not phone or not username or not password:
        return False, "请完整填写所有必填字段。"
    if not validate_phone(phone):
        return False, "手机号格式不正确，请输入 11 位有效手机号。"
    if not validate_password(password):
        return False, f"密码长度不能少于 {PASSWORD_MIN_LENGTH} 位。"

    payload = {
        "name": name,
        "phone": phone,
        "username": username,
        "password": password,
        "role": role,
        "invite_code": (invite_code or "").strip() or None,
    }
    resp = api_client.post("/api/auth/register", json=payload, timeout=20)
    if resp.ok:
        return True, "注册成功，请登录。"

    if resp.status_code == 400:
        return False, str(getattr(resp, "error_msg", "注册失败"))
    return False, resp.error_msg


def login_user(username: str, password: str) -> tuple[bool, str, dict | None]:
    """调用后端登录接口，保存 JWT 与用户信息。"""
    payload = {"username": (username or "").strip(), "password": password or ""}
    if not payload["username"] or not payload["password"]:
        return False, "请输入账户名和密码。", None

    resp = api_client.post("/api/auth/login", json=payload, timeout=20)
    if not resp.ok:
        return False, resp.error_msg, None

    data = resp.data or {}
    token = data.get("access_token")
    user = data.get("user")
    if not token or not user:
        return False, "登录响应数据异常。", None

    st.session_state.access_token = token
    st.session_state.is_authenticated = True
    st.session_state.current_user = user
    st.session_state.current_role = user.get("role")

    return True, "登录成功。", user


def logout_user() -> None:
    st.session_state.is_authenticated = False
    st.session_state.current_user = None
    st.session_state.current_role = None
    st.session_state.access_token = ""


def is_profile_completed() -> bool:
    user = st.session_state.get("current_user") or {}
    return bool(user.get("profile_completed"))


def require_login() -> bool:
    if not st.session_state.get("is_authenticated", False):
        st.warning("请先登录后访问该页面。")
        safe_go_root("pages/login.py")
    return True


def require_role(role: str) -> bool:
    require_login()
    current_role = st.session_state.get("current_role")
    if current_role != role:
        st.error("当前账号无权限访问该页面。")
        st.stop()
    return True


def require_profile_completed() -> bool:
    """普通用户资料未完善时，强制跳转个人中心。"""
    require_login()
    role = st.session_state.get("current_role")
    if role == "user" and not is_profile_completed():
        st.warning("请先在个人中心完善农户基本信息。")
        safe_go_root("pages/farmer_management.py")
    return True


def get_users_page(
    *,
    page: int,
    page_size: int,
    keyword: str = "",
    include_deleted: bool = False,
) -> tuple[bool, dict | None, str]:
    """管理员分页查询用户。"""
    params = {
        "page": page,
        "page_size": page_size,
        "include_deleted": str(include_deleted).lower(),
    }
    if keyword:
        params["keyword"] = keyword.strip()

    resp = api_client.get("/api/users", params=params)
    if not resp.ok:
        return False, None, resp.error_msg
    return True, resp.data, ""


def create_user_by_admin(payload: dict) -> tuple[bool, str]:
    """管理员创建用户。"""
    resp = api_client.post("/api/users", json=payload, timeout=20)
    if not resp.ok:
        return False, resp.error_msg
    return True, "创建成功。"


def update_user_by_admin(farmer_id: str, payload: dict) -> tuple[bool, str]:
    """管理员更新用户。"""
    resp = api_client.put(f"/api/users/{farmer_id}", json=payload, timeout=20)
    if not resp.ok:
        return False, resp.error_msg
    return True, "更新成功。"


def delete_user(farmer_id: str) -> tuple[bool, str]:
    """管理员软删除用户。"""
    resp = api_client.delete(f"/api/users/{farmer_id}")
    if not resp.ok:
        return False, resp.error_msg
    return True, "删除成功。"

