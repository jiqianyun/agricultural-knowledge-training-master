"""
统一 API 客户端封装（工业级重构版）
=====================================
重构要点：
  1. 每个请求生成唯一 request_id，便于前后端日志关联排查
  2. 超时配置更加精细：区分连接超时和读取超时
  3. 增加请求重试机制（仅对连接错误自动重试，非幂等请求不重试）
  4. 保持纯网络层：不依赖任何 UI 框架
"""

import os
import uuid
import logging
import requests
from typing import Any, Optional
import streamlit as st

logger = logging.getLogger(__name__)

# ── 后端基础地址 ──────────────────────────────
API_BASE: str = os.getenv("API_BASE", "http://localhost:8000")

# 默认超时（秒）—— (连接超时, 读取超时)
_DEFAULT_TIMEOUT = (5, 10)
_LONG_TIMEOUT = (5, 120)   # Agent 类请求

# 连接错误最大重试次数
_MAX_CONNECT_RETRIES = 2


class ApiResponse:
    """统一的 API 返回包装"""

    def __init__(
        self,
        ok: bool,
        data: Any = None,
        status_code: int = 0,
        error_msg: str = "",
        request_id: str = "",
    ):
        self.ok = ok
        self.data = data
        self.status_code = status_code
        self.error_msg = error_msg
        self.request_id = request_id


def _make_request_id() -> str:
    return str(uuid.uuid4())[:8]


def _handle_error(e: Exception, request_id: str = "") -> ApiResponse:
    """将各类异常转为统一的 ApiResponse"""
    rid_suffix = f"（请求ID: {request_id}）" if request_id else ""

    if isinstance(e, requests.exceptions.ConnectTimeout):
        msg = f"⚠️ 连接后端服务超时，请检查网络或确认 FastAPI 已启动。{rid_suffix}"
    elif isinstance(e, requests.exceptions.ConnectionError):
        msg = f"⚠️ 无法连接后端服务，请确认 FastAPI 已在端口运行。{rid_suffix}"
    elif isinstance(e, requests.exceptions.ReadTimeout):
        msg = f"⏳ 请求处理超时，AI 可能正在执行复杂推理，请稍后重试。{rid_suffix}"
    elif isinstance(e, requests.exceptions.HTTPError):
        resp: requests.Response = e.response
        code = resp.status_code if resp is not None else 0
        if code == 404:
            msg = f"🔍 请求的资源不存在（404），请检查参数是否正确。{rid_suffix}"
        elif code == 504:
            msg = f"⏳ AI 服务响应超时（504），请稍后重试。{rid_suffix}"
        elif code == 502:
            msg = f"🛑 AI 服务暂时不可用（502），请稍后重试。{rid_suffix}"
        elif 500 <= code < 600:
            detail = ""
            try:
                detail = resp.json().get("detail", resp.text[:200])
            except Exception:
                detail = resp.text[:200]
            msg = f"🛑 服务器错误（{code}）：{detail} {rid_suffix}"
        else:
            msg = f"❌ 请求失败（{code}）：{resp.text[:200]} {rid_suffix}"
        return ApiResponse(ok=False, status_code=code, error_msg=msg, request_id=request_id)
    else:
        msg = f"❌ 未知错误：{e} {rid_suffix}"

    return ApiResponse(ok=False, error_msg=msg, request_id=request_id)


def _process_response(resp: requests.Response, request_id: str) -> ApiResponse:
    """处理正常返回的 Response 对象"""
    try:
        resp.raise_for_status()
    except requests.exceptions.HTTPError as e:
        return _handle_error(e, request_id)
    try:
        data = resp.json()
    except ValueError:
        data = resp.text
    return ApiResponse(ok=True, data=data, status_code=resp.status_code, request_id=request_id)


def _normalize_timeout(timeout) -> tuple:
    """统一超时格式为 (connect_timeout, read_timeout)"""
    if isinstance(timeout, (int, float)):
        return (5, timeout)
    return timeout


def _auth_headers(request_id: str) -> dict:
    """生成请求头，自动附带 JWT。"""
    headers = {"X-Request-ID": request_id}
    token = st.session_state.get("access_token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


# ── 公开的请求方法 ────────────────────────────

def get(
    path: str,
    params: Optional[dict] = None,
    timeout=_DEFAULT_TIMEOUT,
) -> ApiResponse:
    """发送 GET 请求"""
    url = f"{API_BASE}{path}"
    request_id = _make_request_id()
    timeout = _normalize_timeout(timeout)

    for attempt in range(1, _MAX_CONNECT_RETRIES + 1):
        try:
            resp = requests.get(
                url,
                params=params,
                timeout=timeout,
                headers=_auth_headers(request_id),
            )
            return _process_response(resp, request_id)
        except requests.exceptions.ConnectionError:
            if attempt < _MAX_CONNECT_RETRIES:
                logger.warning(f"[API] GET {path} 连接失败，重试 {attempt}/{_MAX_CONNECT_RETRIES}")
                continue
            return _handle_error(
                requests.exceptions.ConnectionError(f"连接 {url} 失败"),
                request_id,
            )
        except Exception as e:
            return _handle_error(e, request_id)


def post(
    path: str,
    json: Optional[dict] = None,
    timeout=_LONG_TIMEOUT,
) -> ApiResponse:
    """发送 POST 请求（不自动重试，因为 POST 非幂等）"""
    url = f"{API_BASE}{path}"
    request_id = _make_request_id()
    timeout = _normalize_timeout(timeout)

    try:
        resp = requests.post(
            url,
            json=json,
            timeout=timeout,
            headers=_auth_headers(request_id),
        )
        return _process_response(resp, request_id)
    except Exception as e:
        return _handle_error(e, request_id)


def put(
    path: str,
    json: Optional[dict] = None,
    timeout=_DEFAULT_TIMEOUT,
) -> ApiResponse:
    """发送 PUT 请求"""
    url = f"{API_BASE}{path}"
    request_id = _make_request_id()
    timeout = _normalize_timeout(timeout)

    try:
        resp = requests.put(
            url,
            json=json,
            timeout=timeout,
            headers=_auth_headers(request_id),
        )
        return _process_response(resp, request_id)
    except Exception as e:
        return _handle_error(e, request_id)


def delete(
    path: str,
    timeout=_DEFAULT_TIMEOUT,
) -> ApiResponse:
    """发送 DELETE 请求"""
    url = f"{API_BASE}{path}"
    request_id = _make_request_id()
    timeout = _normalize_timeout(timeout)

    try:
        resp = requests.delete(
            url,
            timeout=timeout,
            headers=_auth_headers(request_id),
        )
        return _process_response(resp, request_id)
    except Exception as e:
        return _handle_error(e, request_id)


def post_multipart(
    path: str,
    data: Optional[dict] = None,
    files: Optional[dict] = None,
    timeout=_LONG_TIMEOUT,
) -> ApiResponse:
    """发送 multipart/form-data POST 请求（文件上传）。"""
    url = f"{API_BASE}{path}"
    request_id = _make_request_id()
    timeout = _normalize_timeout(timeout)

    try:
        resp = requests.post(
            url,
            data=data,
            files=files,
            timeout=timeout,
            headers=_auth_headers(request_id),
        )
        return _process_response(resp, request_id)
    except Exception as e:
        return _handle_error(e, request_id)


def get_binary(
    path: str,
    params: Optional[dict] = None,
    timeout=_LONG_TIMEOUT,
) -> ApiResponse:
    """发送 GET 请求并返回二进制内容（视频播放等场景）。"""
    url = f"{API_BASE}{path}"
    request_id = _make_request_id()
    timeout = _normalize_timeout(timeout)

    try:
        resp = requests.get(
            url,
            params=params,
            timeout=timeout,
            headers=_auth_headers(request_id),
        )
        try:
            resp.raise_for_status()
        except requests.exceptions.HTTPError as e:
            return _handle_error(e, request_id)

        return ApiResponse(
            ok=True,
            data={
                "content": resp.content,
                "content_type": resp.headers.get("Content-Type", "application/octet-stream"),
            },
            status_code=resp.status_code,
            request_id=request_id,
        )
    except Exception as e:
        return _handle_error(e, request_id)

