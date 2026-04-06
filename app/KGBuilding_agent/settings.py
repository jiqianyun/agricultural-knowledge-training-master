"""
KGBuilding_agent 配置加载模块

功能：
1. 从项目根目录的 .env 文件加载环境变量
2. 从 config/kg_config.yaml 加载 YAML 配置
3. 环境变量优先级高于 YAML 配置
4. 提供统一的 Settings 类供其他模块使用

变更摘要（v3 — 向量消歧升级）：
- 新增 MilvusSettings：Milvus 向量数据库连接与 Collection 配置
- 新增 EmbeddingSettings：Embedding 模型配置（复用 LLM 的 AsyncOpenAI 客户端）
- EntityResolutionSettings 新增向量阈值参数（high_threshold / low_threshold）

变更摘要（v4 — 统一 Env 优先读取）：
- Neo4j / LLM / Embedding / Milvus 四大配置块的所有字段统一采用 Env → Yaml → 默认值 三级回落
- 修正 Embedding base_url 的 Env Key：EMBEDDING_BASE_URL → EMBEDDING_API_URL（与 .env 一致）
- 修正 Milvus collection_name 的 Env Key：MILVUS_COLLECTION → MILVUS_COLLECTION_NAME（与 .env 一致）
"""

import os
from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import dataclass, field
from dotenv import load_dotenv, find_dotenv
import yaml
from loguru import logger


def find_project_root() -> Path:
    """
    查找项目根目录（包含 .env 文件的目录）
    从当前模块目录向上查找，直到找到 .env 文件
    """
    current_path = Path(__file__).resolve().parent

    # 向上查找最多 5 层
    for _ in range(5):
        env_file = current_path / ".env"
        if env_file.exists():
            return current_path
        current_path = current_path.parent

    # 如果找不到，返回模块所在目录的上两级（假设标准项目结构）
    return Path(__file__).resolve().parent.parent.parent


def load_yaml_config(config_path: Path) -> Dict[str, Any]:
    """加载 YAML 配置文件"""
    if not config_path.exists():
        logger.warning(f"配置文件不存在: {config_path}")
        return {}
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.error(f"加载配置文件失败: {config_path}, 错误: {e}")
        return {}


@dataclass
class Neo4jSettings:
    """Neo4j 数据库配置"""
    uri: str = "bolt://localhost:7687"
    user: str = "neo4j"
    password: str = "neo4j"
    database: str = "neo4j"
    max_connection_pool_size: int = 50
    connection_timeout: int = 30


@dataclass
class LLMSettings:
    """LLM 配置"""
    api_key: str = ""
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    model: str = "qwen-plus-2025-01-25"
    temperature: float = 0.3
    max_tokens: int = 4096
    timeout: int = 60
    json_mode: bool = True


@dataclass
class EmbeddingSettings:
    """
    Embedding 模型配置

    默认使用与 LLM 相同的 AsyncOpenAI 客户端（共享 base_url / api_key），
    仅模型名称不同。若 Embedding 服务独立部署，可通过环境变量覆盖 base_url。
    """
    model: str = "text-embedding-v3"
    # 若为空字符串，则复用 LLMSettings 的 base_url 和 api_key
    base_url: str = ""
    api_key: str = ""
    dimension: int = 1024


@dataclass
class MilvusSettings:
    """
    Milvus 向量数据库配置

    用于实体消歧阶段的向量检索。
    """
    host: str = "localhost"
    port: str = "19530"
    collection_name: str = "kg_entities"
    embedding_dimension: int = 1024
    metric_type: str = "IP"        # "IP"（内积）或 "L2"（欧氏距离）
    index_type: str = "IVF_FLAT"
    nlist: int = 128               # IVF 索引的聚类数
    nprobe: int = 16               # 搜索时探测的聚类数
    # 连接超时（秒）
    timeout: int = 10


@dataclass
class ExtractionSettings:
    """实体关系抽取配置"""
    max_retries: int = 3
    enable_few_shot: bool = True
    few_shot_count: int = 3
    max_entities_per_chunk: int = 30
    max_relations_per_chunk: int = 50


@dataclass
class EntityResolutionSettings:
    """
    实体消歧配置（v3：向量 + LLM 混合模式）

    阈值说明（以 IP / cosine similarity 为例）：
    - high_threshold (>= 0.95)：向量极度相似，直接合并，无需 LLM
    - low_threshold  (< 0.75) ：向量差异大，直接判定为新实体
    - 介于两者之间  (0.75 ~ 0.95)：进入 LLM 语义判别
    """
    enabled: bool = True
    # ---- 旧参数（保留以兼容，但不再用于核心逻辑）----
    similarity_threshold: float = 0.85
    cache_size: int = 1000
    # ---- 新参数（向量 + LLM 混合模式）----
    high_threshold: float = 0.95
    low_threshold: float = 0.75
    llm_assisted: bool = True       # v3 默认启用 LLM 辅助判别
    llm_temperature: float = 0.1    # 消歧 LLM 调用使用低温度
    llm_max_tokens: int = 512


@dataclass
class ProcessingSettings:
    """数据处理配置"""
    batch_size: int = 10
    save_results: bool = True
    progress_file: str = "progress.json"
    extraction_output_file: str = "extraction_results.jsonl"
    skip_invalid_chunks: bool = True


@dataclass
class LoggingSettings:
    """日志配置"""
    level: str = "INFO"
    format: str = "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}"
    rotation: str = "10 MB"
    retention: str = "7 days"
    console_output: bool = True


@dataclass
class PathSettings:
    """路径配置"""
    input: str = "../TextProcessing_agent/output/"
    output: str = "./output/"
    logs: str = "./logs/"
    config: str = "./config/"


@dataclass
class Settings:
    # ... (字段定义保持不变) ...
    neo4j: Neo4jSettings
    llm: LLMSettings
    embedding: EmbeddingSettings
    milvus: MilvusSettings
    extraction: ExtractionSettings
    entity_resolution: EntityResolutionSettings
    processing: ProcessingSettings
    logging: LoggingSettings
    paths: PathSettings
    label_mapping: Dict[str, str] = field(default_factory=dict)
    relation_mapping: Dict[str, str] = field(default_factory=dict)
    module_root: Path = field(default_factory=lambda: Path(__file__).resolve().parent)

    @classmethod
    def load(cls) -> "Settings":
        # 1. 加载环境变量 (用于凭证)
        load_dotenv(find_dotenv(usecwd=True))

        # 2. 加载 YAML (用于业务逻辑)
        module_root = Path(__file__).resolve().parent
        yaml_path = module_root / "config" / "kg_config.yaml"
        yaml_config = load_yaml_config(yaml_path)

        # 3. 混合组装配置
        # 原则：四大基础设施配置（Neo4j / LLM / Embedding / Milvus）
        #       所有字段统一 Env → Yaml → 默认值 三级回落

        # ==================== Neo4j ====================
        neo4j_yaml = yaml_config.get('neo4j', {})
        neo4j_settings = Neo4jSettings(
            uri=os.getenv('NEO4J_URI', neo4j_yaml.get('uri', 'bolt://localhost:7687')),
            user=os.getenv('NEO4J_USER', neo4j_yaml.get('user', 'neo4j')),
            password=os.getenv('NEO4J_PASSWORD', neo4j_yaml.get('password', 'neo4j')),
            database=os.getenv('NEO4J_DATABASE', neo4j_yaml.get('database', 'neo4j')),
            max_connection_pool_size=int(os.getenv('NEO4J_MAX_POOL_SIZE', neo4j_yaml.get('max_connection_pool_size', 50))),
            connection_timeout=int(os.getenv('NEO4J_CONN_TIMEOUT', neo4j_yaml.get('connection_timeout', 30)))
        )

        # ==================== LLM ====================
        llm_yaml = yaml_config.get('llm', {})
        llm_settings = LLMSettings(
            api_key=os.getenv('LLM_API_KEY', llm_yaml.get('api_key', '')),
            base_url=os.getenv('LLM_BASE_URL', llm_yaml.get('base_url', 'https://dashscope.aliyuncs.com/compatible-mode/v1')),
            model=os.getenv('LLM_MODEL_NAME', llm_yaml.get('model', 'qwen-plus-2025-01-25')),
            temperature=float(os.getenv('LLM_TEMPERATURE', llm_yaml.get('temperature', 0.1))),
            max_tokens=int(os.getenv('LLM_MAX_TOKENS', llm_yaml.get('max_tokens', 4096))),
            timeout=int(os.getenv('LLM_TIMEOUT', llm_yaml.get('timeout', 60))),
            json_mode=llm_yaml.get('json_mode', True)  # json_mode 保持仅 Yaml（布尔值不适合放 Env）
        )

        # ==================== Embedding ====================
        emb_yaml = yaml_config.get('embedding', {})
        embedding_settings = EmbeddingSettings(
            api_key=os.getenv('EMBEDDING_API_KEY', emb_yaml.get('api_key', '')),
            # 修正：Env Key 与 .env 文件中的 EMBEDDING_API_URL 保持一致
            base_url=os.getenv('EMBEDDING_API_URL', emb_yaml.get('base_url', '')),
            model=os.getenv('EMBEDDING_MODEL_NAME', emb_yaml.get('model', 'text-embedding-v3')),
            dimension=int(os.getenv('EMBEDDING_DIMENSION', emb_yaml.get('dimension', 1024))),
        )

        # ==================== Milvus ====================
        milvus_yaml = yaml_config.get('milvus', {})
        milvus_settings = MilvusSettings(
            host=os.getenv('MILVUS_HOST', milvus_yaml.get('host', 'localhost')),
            port=os.getenv('MILVUS_PORT', milvus_yaml.get('port', '19530')),
            # 修正：Env Key 与 .env 文件中的 MILVUS_COLLECTION_NAME 保持一致
            collection_name=os.getenv('MILVUS_COLLECTION_NAME', milvus_yaml.get('collection_name', 'kg_entities')),
            embedding_dimension=int(os.getenv('EMBEDDING_DIMENSION', milvus_yaml.get('embedding_dimension', 1024))),
            metric_type=os.getenv('MILVUS_METRIC_TYPE', milvus_yaml.get('metric_type', 'IP')),
            index_type=os.getenv('MILVUS_INDEX_TYPE', milvus_yaml.get('index_type', 'IVF_FLAT')),
            nlist=int(os.getenv('MILVUS_NLIST', milvus_yaml.get('nlist', 128))),
            nprobe=int(os.getenv('MILVUS_NPROBE', milvus_yaml.get('nprobe', 16))),
            timeout=int(os.getenv('MILVUS_TIMEOUT', milvus_yaml.get('timeout', 10)))
        )

        # ==================== 以下配置仅从 YAML 读取 ====================

        # 抽取配置
        ext_yaml = yaml_config.get('extraction', {})
        extraction_settings = ExtractionSettings(
            max_retries=ext_yaml.get('max_retries', 3),
            enable_few_shot=ext_yaml.get('enable_few_shot', True),
            few_shot_count=ext_yaml.get('few_shot_count', 3),
            max_entities_per_chunk=ext_yaml.get('max_entities_per_chunk', 30),
            max_relations_per_chunk=ext_yaml.get('max_relations_per_chunk', 50)
        )

        # 实体消歧配置
        er_yaml = yaml_config.get('entity_resolution', {})
        entity_resolution_settings = EntityResolutionSettings(
            enabled=er_yaml.get('enabled', True),
            similarity_threshold=float(er_yaml.get('similarity_threshold', 0.85)),
            cache_size=er_yaml.get('cache_size', 2000),
            high_threshold=float(er_yaml.get('high_threshold', 0.95)),
            low_threshold=float(er_yaml.get('low_threshold', 0.75)),
            llm_assisted=er_yaml.get('llm_assisted', False),
            llm_temperature=float(er_yaml.get('llm_temperature', 0.1)),
        )

        # 路径配置
        paths_yaml = yaml_config.get('paths', {})
        path_settings = PathSettings(
            input=paths_yaml.get('input', '../TextProcessing_agent/output/'),
            output=paths_yaml.get('output', './output/'),
            logs=paths_yaml.get('logs', './logs/'),
            config=paths_yaml.get('config', './config/')
        )

        # 处理流程配置
        proc_yaml = yaml_config.get('processing', {})
        processing_settings = ProcessingSettings(
            batch_size=proc_yaml.get('batch_size', 10),
            save_results=proc_yaml.get('save_results', True),
            skip_invalid_chunks=proc_yaml.get('skip_invalid_chunks', True),
            progress_file=proc_yaml.get('progress_file', 'progress.json'),
            extraction_output_file=proc_yaml.get('extraction_output_file', 'extraction_results.jsonl')
        )

        # 日志配置
        log_yaml = yaml_config.get('logging', {})
        logging_settings = LoggingSettings(
            level=log_yaml.get('level', 'INFO'),
            format=log_yaml.get('format', '{time} | {level} | {message}'),
            rotation=log_yaml.get('rotation', '10 MB'),
            retention=log_yaml.get('retention', '7 days'),
            console_output=log_yaml.get('console_output', True)
        )

        return cls(
            neo4j=neo4j_settings,
            llm=llm_settings,
            embedding=embedding_settings,
            milvus=milvus_settings,
            extraction=extraction_settings,
            entity_resolution=entity_resolution_settings,
            processing=processing_settings,
            logging=logging_settings,
            paths=path_settings,
            label_mapping=yaml_config.get('label_mapping', {}),
            relation_mapping=yaml_config.get('relation_mapping', {}),
            module_root=module_root
        )

    def get_absolute_path(self, relative_path: str) -> Path:
        """
        将相对路径转换为绝对路径

        Args:
            relative_path: 相对于模块根目录的路径

        Returns:
            绝对路径
        """
        path = Path(relative_path)
        if path.is_absolute():
            return path
        return (self.module_root / path).resolve()

    def ensure_directories(self) -> None:
        """确保所有必要的目录存在"""
        directories = [
            self.get_absolute_path(self.paths.output),
            self.get_absolute_path(self.paths.logs),
        ]

        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)
            logger.debug(f"确保目录存在: {directory}")

    def validate(self) -> bool:
        """
        验证配置的有效性

        Returns:
            配置是否有效
        """
        errors = []

        # 验证 LLM API Key
        if not self.llm.api_key:
            errors.append("LLM_API_KEY 未配置")

        # 验证 Neo4j 配置
        if not self.neo4j.uri:
            errors.append("NEO4J_URI 未配置")

        # 验证消歧阈值范围
        er = self.entity_resolution
        if not 0 <= er.low_threshold < er.high_threshold <= 1:
            errors.append(
                f"消歧阈值不合法: low_threshold({er.low_threshold}) "
                f"应 < high_threshold({er.high_threshold})，且均在 [0, 1] 内"
            )

        # 验证 Milvus 维度一致性
        if self.milvus.embedding_dimension != self.embedding.dimension:
            errors.append(
                f"Milvus embedding_dimension({self.milvus.embedding_dimension}) "
                f"与 Embedding dimension({self.embedding.dimension}) 不一致"
            )

        if errors:
            for error in errors:
                logger.error(f"配置验证失败: {error}")
            return False

        logger.info("配置验证通过")
        return True


# 全局配置实例（延迟加载）
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """
    获取全局配置实例（单例模式）

    Returns:
        Settings 实例
    """
    global _settings
    if _settings is None:
        _settings = Settings.load()
    return _settings


def reload_settings() -> Settings:
    """
    重新加载配置

    Returns:
        新的 Settings 实例
    """
    global _settings
    _settings = Settings.load()
    return _settings


# 导出
__all__ = [
    'Settings',
    'Neo4jSettings',
    'LLMSettings',
    'EmbeddingSettings',
    'MilvusSettings',
    'ExtractionSettings',
    'EntityResolutionSettings',
    'ProcessingSettings',
    'LoggingSettings',
    'PathSettings',
    'get_settings',
    'reload_settings',
]
