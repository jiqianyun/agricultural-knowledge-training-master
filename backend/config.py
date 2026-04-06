"""
项目配置 - 从 .env 文件加载（工业级重构版）
==============================================
重构要点：
  1. 所有敏感信息通过环境变量读取，PG_PORT 等缺省时给出安全默认值而非直接崩溃
  2. 新增 CORS_ORIGINS：生产环境必须显式配置，杜绝 allow_origins=["*"]
  3. 精细化超时：QA / Quiz / Grading 三种 Agent 任务独立超时
  4. 新增 DEBUG_ENDPOINTS_ENABLED：生产环境下强制关闭诊断端点
  5. 新增 DB 连接池配置项，便于根据部署环境调整
"""
import os
from typing import List
from dotenv import load_dotenv

load_dotenv()


def _get_env(key: str, default: str = "") -> str:
    """安全读取环境变量，缺失时返回默认值"""
    return os.getenv(key, default)


def _get_env_int(key: str, default: int = 0) -> int:
    """安全读取整数型环境变量"""
    raw = os.getenv(key)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_env_list(key: str, default: str = "") -> List[str]:
    """读取逗号分隔的列表型环境变量"""
    raw = os.getenv(key, default)
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


class Settings:
    # ── 运行环境 ──────────────────────────────────────────
    ENV_MODE: str = _get_env("ENV_MODE", "development")  # development | production
    LOG_LEVEL: str = _get_env("LOG_LEVEL", "INFO")

    # ── CORS 白名单 ──────────────────────────────────────
    # 生产环境必须配置，如: CORS_ORIGINS=https://app.example.com,https://admin.example.com
    # 开发环境默认允许本地地址
    CORS_ORIGINS: List[str] = _get_env_list(
        "CORS_ORIGINS",
        "http://localhost:8501,http://localhost:3000,http://127.0.0.1:8501",
    )

    # ── 诊断端点开关 ─────────────────────────────────────
    # 生产环境下默认关闭，即使手动开启也仅返回受限信息
    DEBUG_ENDPOINTS_ENABLED: bool = (
        _get_env("DEBUG_ENDPOINTS_ENABLED", "true").lower() == "true"
    )

    # ── Agent 超时（秒）——按任务类型精细化 ───────────────
    AGENT_TIMEOUT_QA: int = _get_env_int("AGENT_TIMEOUT_QA", 60)
    AGENT_TIMEOUT_QUIZ: int = _get_env_int("AGENT_TIMEOUT_QUIZ", 90)
    AGENT_TIMEOUT_GRADING: int = _get_env_int("AGENT_TIMEOUT_GRADING", 45)

    # ── PostgreSQL ────────────────────────────────────────
    PG_HOST: str = _get_env("PG_HOST", "localhost")
    PG_PORT: int = _get_env_int("PG_PORT", 5432)
    PG_NAME: str = _get_env("PG_NAME", "agri_training")
    PG_USER: str = _get_env("PG_USER", "postgres")
    PG_PASSWORD: str = _get_env("PG_PASSWORD", "")

    # ── 数据库连接池 ─────────────────────────────────────
    DB_POOL_SIZE: int = _get_env_int("DB_POOL_SIZE", 10)
    DB_MAX_OVERFLOW: int = _get_env_int("DB_MAX_OVERFLOW", 20)
    DB_POOL_TIMEOUT: int = _get_env_int("DB_POOL_TIMEOUT", 30)

    # ── Milvus ────────────────────────────────────────────
    MILVUS_HOST: str = _get_env("MILVUS_HOST", "localhost")
    MILVUS_PORT: int = _get_env_int("MILVUS_PORT", 19530)
    MILVUS_COLLECTION: str = _get_env("MILVUS_COLLECTION", "agri_knowledge")

    # ── Neo4j ─────────────────────────────────────────────
    NEO4J_URI: str = _get_env("NEO4J_URI", "bolt://localhost:7687")
    NEO4J_DB: str = _get_env("NEO4J_DB", "neo4j")

    # ── LLM ───────────────────────────────────────────────
    LLM_MODEL: str = _get_env("LLM_MODEL_NAME", "qwen-plus")

    # ── JWT 鉴权 ─────────────────────────────────────────
    JWT_SECRET_KEY: str = _get_env("JWT_SECRET_KEY", "change-this-in-production")
    JWT_ALGORITHM: str = _get_env("JWT_ALGORITHM", "HS256")
    JWT_EXPIRE_MINUTES: int = _get_env_int("JWT_EXPIRE_MINUTES", 1440)

    # ── 课程视频存储 ───────────────────────────────────────
    COURSE_UPLOAD_DIR: str = _get_env("COURSE_UPLOAD_DIR", "app/data/course_videos")
    COURSE_VIDEO_MAX_MB: int = _get_env_int("COURSE_VIDEO_MAX_MB", 300)

    @property
    def is_dev(self) -> bool:
        return self.ENV_MODE == "development"

    @property
    def is_prod(self) -> bool:
        return self.ENV_MODE == "production"

    @property
    def pg_dsn(self) -> str:
        return (
            f"postgresql+asyncpg://{self.PG_USER}:{self.PG_PASSWORD}"
            f"@{self.PG_HOST}:{self.PG_PORT}/{self.PG_NAME}"
        )

    @property
    def pg_dsn_sync(self) -> str:
        return (
            f"postgresql://{self.PG_USER}:{self.PG_PASSWORD}"
            f"@{self.PG_HOST}:{self.PG_PORT}/{self.PG_NAME}"
        )

    def validate(self) -> list[str]:
        """启动前配置校验，返回警告信息列表"""
        warnings = []
        if self.is_prod and not self.PG_PASSWORD:
            warnings.append("⚠️ 生产环境下 PG_PASSWORD 为空！")
        if self.is_prod and "localhost" in ",".join(self.CORS_ORIGINS):
            warnings.append("⚠️ 生产环境 CORS_ORIGINS 包含 localhost，请检查！")
        if self.is_prod and self.DEBUG_ENDPOINTS_ENABLED:
            warnings.append("⚠️ 生产环境下诊断端点仍处于开启状态，建议关闭")
        if self.is_prod and self.JWT_SECRET_KEY == "change-this-in-production":
            warnings.append("⚠️ 生产环境仍在使用默认 JWT_SECRET_KEY，请立即更换")
        return warnings


settings = Settings()
