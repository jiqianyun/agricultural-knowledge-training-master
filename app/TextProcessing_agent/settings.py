# settings.py - 独立配置管理
"""
TextProcessing Agent 配置管理模块

配置分层策略：
- 敏感凭证（API Key、数据库连接等）：从 .env 文件 / 环境变量读取
- 业务逻辑配置（路径、处理参数、开关等）：直接硬编码为类属性默认值

优先级（仅对敏感凭证生效）：环境变量 > .env 文件 > 默认值

.env 文件搜索路径（按优先级）：
1. 当前目录 .env
2. 父目录 ../.env（根目录）
3. 祖父目录 ../../.env
4. settings.py 所在目录 .env
5. settings.py 父目录 .env
"""
import os
import warnings
from pathlib import Path
from typing import Literal, Optional, List
from pydantic_settings import BaseSettings
from pydantic import Field, field_validator, model_validator


def find_env_file() -> Optional[str]:
    """
    查找 .env 文件，支持多级目录搜索

    Returns:
        找到的 .env 文件路径，如果没找到返回 None
    """
    possible_paths = [
        Path(".env"),                           # 当前目录
        Path("../.env"),                        # 父目录（根目录）
        Path("../../.env"),                     # 祖父目录
        Path(__file__).parent / ".env",         # settings.py 所在目录
        Path(__file__).parent.parent / ".env",  # settings.py 父目录
    ]

    for path in possible_paths:
        abs_path = path.resolve()
        if abs_path.exists():
            return str(abs_path)

    return None


class Settings(BaseSettings):
    """
    TextProcessing Agent 配置类

    字段分为两类：
    1. 带 alias 的字段 —— 敏感凭证 / 基础设施连接，从环境变量或 .env 读取
    2. 不带 alias 的字段 —— 业务逻辑配置，仅使用代码中的默认值
    """

    # =====================================================================
    #  敏感凭证 / 基础设施连接（从 .env / 环境变量读取）
    # =====================================================================

    # -------------------- LLM 配置 --------------------
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_base_url: str = Field(default="https://api.openai.com/v1", alias="LLM_BASE_URL")
    llm_model_name: str = Field(default="gpt-4o-mini", alias="LLM_MODEL_NAME")
    llm_temperature: float = Field(default=0.7, alias="LLM_TEMPERATURE")
    llm_max_tokens: int = Field(default=2048, alias="LLM_MAX_TOKENS")

    # -------------------- Embedding 配置 --------------------
    embedding_type: Literal["local", "api"] = Field(default="api", alias="EMBEDDING_TYPE")
    embedding_model_name: str = Field(default="text-embedding-v3", alias="EMBEDDING_MODEL_NAME")
    embedding_api_key: str = Field(default="", alias="EMBEDDING_API_KEY")
    embedding_api_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        alias="EMBEDDING_API_URL",
    )
    embedding_dimension: int = Field(default=1024, alias="EMBEDDING_DIMENSION")
    embedding_batch_size: int = Field(default=10, alias="EMBEDDING_BATCH_SIZE")
    embedding_local_model_path: str = Field(
        default="BAAI/bge-base-zh-v1.5",
        alias="EMBEDDING_LOCAL_MODEL_PATH",
    )

    # -------------------- Milvus 配置 --------------------
    milvus_mode: Literal["lite", "standalone"] = Field(default="standalone", alias="MILVUS_MODE")
    milvus_lite_path: str = Field(default="./data/milvus.db", alias="MILVUS_LITE_PATH")
    milvus_host: str = Field(default="localhost", alias="MILVUS_HOST")
    milvus_port: int = Field(default=19530, alias="MILVUS_PORT")
    milvus_collection_name: str = Field(default="agri_knowledge_chunks", alias="MILVUS_COLLECTION_NAME")

    # -------------------- Neo4j 配置（新增） --------------------
    neo4j_uri: str = Field(default="bolt://localhost:7687", alias="NEO4J_URI")
    neo4j_username: str = Field(default="neo4j", alias="NEO4J_USER")
    neo4j_password: str = Field(default="", alias="NEO4J_PASSWORD")
    neo4j_database: str = Field(default="neo4j", alias="NEO4J_DATABASE")

    # =====================================================================
    #  业务逻辑配置（硬编码默认值，不从环境变量读取）
    # =====================================================================

    # -------------------- 文本处理参数 --------------------
    chunk_size: int = 512
    chunk_overlap: int = 50
    min_content_length: int = 100
    max_content_length: int = 50000
    similarity_threshold: float = 0.85

    # -------------------- 路径配置 --------------------
    input_path: str = "../Crawler_agent/output/"
    output_path: str = "./output/"
    log_path: str = "./logs/"
    config_path: str = "./config/"
    data_path: str = "./data/"

    # -------------------- Agent 配置 --------------------
    max_retries: int = 3
    enable_llm_tagging: bool = False
    enable_llm_planning: bool = False

    # -----------------------------------------------------------------

    class Config:
        # 动态查找 .env 文件
        env_file = find_env_file() or ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"  # 忽略 .env 中多余的旧业务参数，避免报错
        populate_by_name = True  # 允许通过别名或字段名访问

    # =====================================================================
    #  辅助方法
    # =====================================================================

    def get_milvus_uri(self) -> str:
        """获取 Milvus 连接 URI"""
        if self.milvus_mode == "lite":
            lite_path = Path(self.milvus_lite_path)
            lite_path.parent.mkdir(parents=True, exist_ok=True)
            return str(lite_path)
        return f"http://{self.milvus_host}:{self.milvus_port}"

    def get_neo4j_uri(self) -> str:
        """获取 Neo4j 连接 URI（便捷方法）"""
        return self.neo4j_uri

    def validate_embedding_config(self) -> bool:
        """
        验证 Embedding 配置是否完整

        Returns:
            配置是否有效

        Raises:
            ValueError: 配置不完整时抛出
        """
        if self.embedding_type == "api":
            if not self.embedding_api_key:
                raise ValueError(
                    "使用 API Embedding 时必须设置 EMBEDDING_API_KEY\n"
                    "请在 .env 文件中设置或通过环境变量传入"
                )
            if not self.embedding_api_url:
                raise ValueError(
                    "使用 API Embedding 时必须设置 EMBEDDING_API_URL\n"
                    "请在 .env 文件中设置或通过环境变量传入"
                )
        return True

    def validate_llm_config(self) -> bool:
        """
        验证 LLM 配置是否完整（当启用 LLM 功能时）

        Returns:
            配置是否有效

        Raises:
            ValueError: 配置不完整时抛出
        """
        if self.enable_llm_tagging or self.enable_llm_planning:
            if not self.llm_api_key:
                raise ValueError(
                    "启用 LLM 功能时必须设置 LLM_API_KEY\n"
                    "请在 .env 文件中设置或通过环境变量传入"
                )
        return True

    def validate_neo4j_config(self) -> bool:
        """
        验证 Neo4j 配置是否完整

        Returns:
            配置是否有效

        Raises:
            ValueError: 配置不完整时抛出
        """
        if not self.neo4j_password:
            raise ValueError(
                "使用 Neo4j 时必须设置 NEO4J_PASSWORD\n"
                "请在 .env 文件中设置或通过环境变量传入"
            )
        return True

    def mask_sensitive(self, value: str, show_last: int = 4) -> str:
        """
        隐藏敏感信息，只显示最后几位

        Args:
            value: 原始值
            show_last: 显示最后几位字符

        Returns:
            掩码后的字符串
        """
        if not value:
            return "未设置"
        if len(value) <= show_last:
            return "*" * len(value)
        return "*" * 8 + value[-show_last:]

    def print_config(self, logger=None):
        """
        打印当前配置（隐藏敏感信息）

        Args:
            logger: 日志对象，如果为 None 则使用 print
        """
        output = logger.info if logger else print

        output("=" * 50)
        output("当前配置信息")
        output("=" * 50)

        # Embedding 配置
        output("[Embedding]")
        output(f"  类型: {self.embedding_type}")
        output(f"  模型: {self.embedding_model_name}")
        if self.embedding_type == "api":
            output(f"  API URL: {self.embedding_api_url}")
            output(f"  API Key: {self.mask_sensitive(self.embedding_api_key)}")
        else:
            output(f"  本地模型: {self.embedding_local_model_path}")
        output(f"  向量维度: {self.embedding_dimension}")
        output(f"  批处理大小: {self.embedding_batch_size}")

        # LLM 配置
        output("[LLM]")
        output(f"  启用标签: {self.enable_llm_tagging}")
        output(f"  启用规划: {self.enable_llm_planning}")
        if self.enable_llm_tagging or self.enable_llm_planning:
            output(f"  模型: {self.llm_model_name}")
            output(f"  API URL: {self.llm_base_url}")
            output(f"  API Key: {self.mask_sensitive(self.llm_api_key)}")

        # Milvus 配置
        output("[Milvus]")
        output(f"  模式: {self.milvus_mode}")
        if self.milvus_mode == "lite":
            output(f"  数据文件: {self.milvus_lite_path}")
        else:
            output(f"  地址: {self.milvus_host}:{self.milvus_port}")
        output(f"  Collection: {self.milvus_collection_name}")

        # Neo4j 配置
        output("[Neo4j]")
        output(f"  URI: {self.neo4j_uri}")
        output(f"  用户名: {self.neo4j_username}")
        output(f"  密码: {self.mask_sensitive(self.neo4j_password)}")
        output(f"  数据库: {self.neo4j_database}")

        # 处理配置
        output("[处理参数]")
        output(f"  分块大小: {self.chunk_size}")
        output(f"  分块重叠: {self.chunk_overlap}")
        output(f"  最小内容长度: {self.min_content_length}")
        output(f"  最大内容长度: {self.max_content_length}")
        output(f"  相似度阈值: {self.similarity_threshold}")

        # 路径配置
        output("[路径]")
        output(f"  输入: {self.input_path}")
        output(f"  输出: {self.output_path}")
        output(f"  日志: {self.log_path}")
        output(f"  配置: {self.config_path}")
        output(f"  数据: {self.data_path}")

        # Agent 配置
        output("[Agent]")
        output(f"  最大重试: {self.max_retries}")

        output("=" * 50)

    def to_dict(self, hide_sensitive: bool = True) -> dict:
        """
        转换为字典格式

        Args:
            hide_sensitive: 是否隐藏敏感信息

        Returns:
            配置字典
        """
        _mask = self.mask_sensitive if hide_sensitive else lambda v, **kw: v

        config = {
            "embedding": {
                "type": self.embedding_type,
                "model_name": self.embedding_model_name,
                "api_url": self.embedding_api_url if self.embedding_type == "api" else None,
                "api_key": _mask(self.embedding_api_key),
                "dimension": self.embedding_dimension,
                "batch_size": self.embedding_batch_size,
            },
            "llm": {
                "enable_tagging": self.enable_llm_tagging,
                "enable_planning": self.enable_llm_planning,
                "model_name": self.llm_model_name,
                "base_url": self.llm_base_url,
                "api_key": _mask(self.llm_api_key),
            },
            "milvus": {
                "mode": self.milvus_mode,
                "host": self.milvus_host,
                "port": self.milvus_port,
                "collection_name": self.milvus_collection_name,
            },
            "neo4j": {
                "uri": self.neo4j_uri,
                "username": self.neo4j_username,
                "password": _mask(self.neo4j_password),
                "database": self.neo4j_database,
            },
            "processing": {
                "chunk_size": self.chunk_size,
                "chunk_overlap": self.chunk_overlap,
                "min_content_length": self.min_content_length,
                "similarity_threshold": self.similarity_threshold,
                "max_content_length": self.max_content_length,
            },
            "paths": {
                "input": self.input_path,
                "output": self.output_path,
                "log": self.log_path,
                "config": self.config_path,
                "data": self.data_path,
            },
            "agent": {
                "max_retries": self.max_retries,
            },
        }
        return config


def load_settings(env_file: Optional[str] = None) -> Settings:
    """
    加载配置，支持指定 .env 文件路径

    Args:
        env_file: .env 文件路径，如果为 None 则自动搜索

    Returns:
        Settings 实例
    """
    if env_file:
        return Settings(_env_file=env_file)

    found_env = find_env_file()
    if found_env:
        return Settings(_env_file=found_env)

    # 没有找到 .env 文件，使用环境变量和默认值
    return Settings()


# 全局配置实例
settings = load_settings()

# 确保必要目录存在
Path(settings.output_path).mkdir(parents=True, exist_ok=True)
Path(settings.log_path).mkdir(parents=True, exist_ok=True)
Path(settings.config_path).mkdir(parents=True, exist_ok=True)
Path(settings.data_path).mkdir(parents=True, exist_ok=True)

