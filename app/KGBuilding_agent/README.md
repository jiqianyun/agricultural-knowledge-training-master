# KGBuilding Agent — 农业知识图谱构建模块

`KGBuilding_agent` 负责把 `TextProcessing_agent` 输出的农业知识分块抽取为实体和关系，并写入 Neo4j 知识图谱。

## 一、模块定位

本模块位于知识链路的“结构化”阶段，核心职责是：

- 从文本分块中抽取实体与关系
- 对抽取结果进行校验、清洗和消歧
- 将结果写入 Neo4j 图数据库
- 维护进度与报告，支持断点续传

## 二、核心技术栈

- **LangGraph**：工作流编排
- **Neo4j**：图数据库存储
- **Milvus**：实体向量消歧
- **LLM**：实体与关系抽取、语义判别
- **Pydantic**：数据校验
- **asyncio**：异步执行

## 三、工作流概览

```text
Chunk 输入
  ↓
Plan：读取 Schema
  ↓
Extract：LLM 抽取实体与关系
  ↓
Validate：清洗并校验结果
  ↓
Resolve：向量 + LLM 消歧
  ↓
Write：写入 Neo4j
  ↓
生成进度与报告
```

## 四、文件说明

- `agent_core.py`：LangGraph 图定义、条件路由、编排器
- `schemas.py`：状态与数据模型
- `tools.py`：Schema 查询、抽取、校验、消歧、写入等工具
- `prompts.py`：抽取与修正提示词
- `settings.py`：配置加载
- `kg_config.yaml`：业务配置
- `executor.py`：CLI 入口

## 五、输入与输出

### 输入

输入通常为 `TextProcessing_agent` 生成的 `chunks_*.jsonl`。

### 输出

- Neo4j 图谱数据
- `progress.json`
- `report_*.json`
- 日志文件

## 六、常用运行方式

### 1）安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
```

### 2）启动 Neo4j / Milvus

确保图数据库和向量库可用后，再执行构建任务。

### 3）执行构建

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
python app\KGBuilding_agent\executor.py --input .\app\TextProcessing_agent\output\chunks.jsonl
```

## 七、关键配置

- `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`
- `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL_NAME`
- `EMBEDDING_API_KEY`、`EMBEDDING_MODEL_NAME`
- `MILVUS_HOST`、`MILVUS_PORT`、`MILVUS_COLLECTION_NAME`
- `entity_resolution.enabled`
- `entity_resolution.high_threshold` / `low_threshold`

## 八、与项目主线的关系

图谱构建是知识检索与问答的重要底座：

`Crawler_agent` → `TextProcessing_agent` → `KGBuilding_agent` → `RAG_agent`

## 九、常见问题

### 1. 抽取结果为空怎么办？
检查输入分块是否过短，或 LLM 抽取 Prompt 是否可用。

### 2. Neo4j 写入失败怎么办？
检查数据库连接、标签映射和权限配置。

### 3. 重复实体很多怎么办？
调低消歧阈值或检查 Milvus / Embedding 配置。
