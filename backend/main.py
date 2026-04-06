"""
农业知识培训系统 - FastAPI 后端主入口（工业级重构版）
=====================================================
启动命令：uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

重构要点：
  1. CORS 白名单从 config.CORS_ORIGINS 读取，禁止 allow_origins=["*"]
  2. 诊断端点受 DEBUG_ENDPOINTS_ENABLED 控制，生产环境强制 403
  3. 启动时执行配置校验，输出安全警告
  4. 结构化日志增加请求 ID 追踪
"""
import sys
import uuid
import logging
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from backend.config import settings
from backend.database import init_db
from backend.routers import farmer, chat, quiz, auth, course

# ── 配置日志 ──────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
    force=True,
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    logger.info(f"应用启动中... ENV_MODE={settings.ENV_MODE}")

    # ── 配置校验 ──
    warnings = settings.validate()
    for w in warnings:
        logger.warning(w)

    # ── 数据库初始化 ──
    try:
        await init_db()
        logger.info("数据库初始化完成")
    except Exception as e:
        logger.error(f"数据库初始化失败: {e}")
        logger.error(traceback.format_exc())
        # 生产环境下数据库初始化失败应阻止启动
        if settings.is_prod:
            raise

    yield
    logger.info("应用关闭")


app = FastAPI(
    title="农业知识个性化培训系统",
    description="基于 LangGraph Agent + RAG 的农业知识智能问答与训练平台",
    version="1.0.0",
    lifespan=lifespan,
    # 生产环境关闭自动生成的 docs
    docs_url="/docs" if settings.is_dev else None,
    redoc_url="/redoc" if settings.is_dev else None,
)


# ═══════════════════════════════════════════════════════════
#  全局异常处理器 — 区分开发 / 生产环境
# ═══════════════════════════════════════════════════════════

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    error_id = str(uuid.uuid4())[:8]
    error_detail = f"{type(exc).__name__}: {str(exc)}"
    tb = traceback.format_exc()

    logger.error(
        f"[ERROR {error_id}] {request.method} {request.url} | {error_detail}\n{tb}"
    )

    if settings.is_dev:
        return JSONResponse(
            status_code=500,
            content={
                "error_id": error_id,
                "detail": error_detail,
                "path": str(request.url),
                "traceback": tb,
            },
        )
    else:
        return JSONResponse(
            status_code=500,
            content={
                "error_id": error_id,
                "detail": "服务器内部错误，请联系管理员并提供 error_id",
            },
        )


# ═══════════════════════════════════════════════════════════
#  CORS — 从配置读取白名单，禁止 ["*"]
# ═══════════════════════════════════════════════════════════

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,  # 不再使用 ["*"]
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],  # 显式列出，不再 ["*"]
    allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
)


# ═══════════════════════════════════════════════════════════
#  注册路由
# ═══════════════════════════════════════════════════════════

app.include_router(farmer.router)
app.include_router(chat.router)
app.include_router(quiz.router)
app.include_router(auth.router)
app.include_router(course.router)


# ═══════════════════════════════════════════════════════════
#  基础端点
# ═══════════════════════════════════════════════════════════

@app.get("/")
async def root():
    return {"message": "农业知识个性化培训系统 API 正在运行"}


@app.get("/api/system/info")
async def system_info():
    """系统信息接口（首页使用）——生产环境隐藏敏感细节"""
    info = {
        "system_name": "农业知识个性化培训系统",
        "version": "1.0.0",
        "features": [
            "基于农户画像的个性化知识检索",
            "向量语义匹配 + 知识图谱双通道检索",
            "Plan-Execute-Reflect Agent 智能规划",
            "自动生成选择题、判断题、填空题、简答题",
            "根据农户弱项重点出题与针对性训练",
            "AI 语义批改简答题",
        ],
    }
    # 仅开发环境暴露技术栈细节
    if settings.is_dev:
        info.update({
            "llm_model": settings.LLM_MODEL,
            "framework": "LangChain + LangGraph",
            "agent_mode": "Plan → Execute → Reflect",
            "databases": {
                "vector_db": "Milvus（向量语义检索）",
                "knowledge_graph": "Neo4j（知识图谱查询）",
                "relational_db": "PostgreSQL（农户数据管理）",
            },
        })
    return info


# ═══════════════════════════════════════════════════════════
#  诊断端点 — 受 DEBUG_ENDPOINTS_ENABLED 控制
# ═══════════════════════════════════════════════════════════

def _require_debug():
    """诊断端点前置检查：生产环境且未显式开启时返回 403"""
    if settings.is_prod and not settings.DEBUG_ENDPOINTS_ENABLED:
        raise HTTPException(
            status_code=403,
            detail="诊断端点在生产环境下已禁用",
        )


@app.get("/api/debug/ping")
async def debug_ping():
    """最简单的连通测试"""
    _require_debug()
    return {"status": "ok", "message": "API 路由正常"}


@app.post("/api/debug/test_agent")
async def debug_test_agent():
    """测试 Agent 是否可以正常导入和调用"""
    _require_debug()

    results = {}

    try:
        from backend.agent_bridge import _registry
        results["registered_agents"] = list(_registry.keys())
    except Exception as e:
        results["agent_registry"] = f"失败: {e}"

    try:
        from backend.database import async_session
        async with async_session() as session:
            from sqlalchemy import text
            await session.execute(text("SELECT 1"))
        results["database"] = "PostgreSQL 连接正常"
    except Exception as e:
        results["database"] = f"失败: {e}"

    return results
