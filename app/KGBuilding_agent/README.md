# KGBuilding_agent — 农业知识图谱自动构建系统

> 基于 LangGraph ReAct 工作流 + Neo4j + Milvus + LLM 的全自动知识图谱构建引擎

---

## 目录

- [1. 项目概述](#1-项目概述)
  - [1.1 项目定位](#11-项目定位)
  - [1.2 核心技术栈](#12-核心技术栈)
  - [1.3 整体架构图](#13-整体架构图)
- [2. 特性亮点](#2-特性亮点)
- [3. 项目结构与文件说明](#3-项目结构与文件说明)
  - [3.1 文件总览](#31-文件总览)
  - [3.2 agent_core.py — 核心图引擎与编排器](#32-agent_corepy--核心图引擎与编排器)
  - [3.3 schemas.py — 数据模型定义](#33-schemaspy--数据模型定义)
  - [3.4 tools.py — 六大工具类与工具管理器](#34-toolspy--六大工具类与工具管理器)
  - [3.5 prompts.py — LLM Prompt 模板](#35-promptspy--llm-prompt-模板)
  - [3.6 settings.py — 配置加载与管理](#36-settingspy--配置加载与管理)
  - [3.7 kg_config.yaml — YAML 业务配置](#37-kg_configyaml--yaml-业务配置)
  - [3.8 executor.py — CLI 执行入口](#38-executorpy--cli-执行入口)
- [4. 环境要求与依赖安装](#4-环境要求与依赖安装)
  - [4.1 Python 版本](#41-python-版本)
  - [4.2 外部服务依赖](#42-外部服务依赖)
  - [4.3 Python 包依赖](#43-python-包依赖)
  - [4.4 外部服务部署](#44-外部服务部署)
- [5. 配置说明](#5-配置说明)
  - [5.1 配置优先级体系](#51-配置优先级体系)
  - [5.2 环境变量（.env 文件）](#52-环境变量env-文件)
  - [5.3 YAML 配置详解（kg_config.yaml）](#53-yaml-配置详解kg_configyaml)
  - [5.4 .env.example 模板](#54-envexample-模板)
- [6. 快速启动](#6-快速启动)
- [7. 命令行参数详解](#7-命令行参数详解)
  - [7.1 参数一览表](#71-参数一览表)
  - [7.2 使用示例](#72-使用示例)
- [8. 输入数据格式](#8-输入数据格式)
  - [8.1 JSONL 字段定义](#81-jsonl-字段定义)
  - [8.2 完整样例](#82-完整样例)
- [9. 核心流程详解](#9-核心流程详解)
  - [9.1 总体执行流程](#91-总体执行流程)
  - [9.2 LangGraph 节点详解](#92-langgraph-节点详解)
  - [9.3 条件路由逻辑](#93-条件路由逻辑)
  - [9.4 自我修正循环（Self-Correction Loop）](#94-自我修正循环self-correction-loop)
- [10. 实体消歧深入说明](#10-实体消歧深入说明)
  - [10.1 v3 混合消歧架构](#101-v3-混合消歧架构)
  - [10.2 三段阈值分流策略](#102-三段阈值分流策略)
  - [10.3 LLM 语义判别三分类](#103-llm-语义判别三分类)
  - [10.4 Milvus Collection Schema](#104-milvus-collection-schema)
  - [10.5 冷启动策略](#105-冷启动策略)
  - [10.6 降级行为](#106-降级行为)
  - [10.7 调参建议](#107-调参建议)
- [11. 输出说明](#11-输出说明)
  - [11.1 执行报告（report JSON）](#111-执行报告report-json)
  - [11.2 进度文件（progress.json）](#112-进度文件progressjson)
  - [11.3 Neo4j 数据结构](#113-neo4j-数据结构)
- [12. 安全机制](#12-安全机制)
- [13. 设计决策与注意事项](#13-设计决策与注意事项)
- [14. 扩展指南](#14-扩展指南)
- [15. 常见问题（FAQ）](#15-常见问题faq)

---

## 1. 项目概述

### 1.1 项目定位

KGBuilding_agent 是一个**全自动农业知识图谱构建系统**，设计用于从经过预处理的农业技术文档（由上游 `TextProcessing_agent` 产出的 JSONL 文本分块）中，自动抽取实体和关系，并持久化写入 Neo4j 图数据库。

系统面向的核心场景包括：

- **大田作物**：病虫害防治、农药施用、肥料管理、种植技术等
- **畜牧水产**：生猪/家禽饲养、饲料配方、疫苗接种、疫病防控等
- **农业机械**：植保无人机、智能装备、作业规范、配件搭配等

通过 LLM 驱动的智能抽取 + 向量消歧 + 图数据库写入三阶段流水线，系统能够将非结构化农业文本自动转化为结构化的知识图谱。

### 1.2 核心技术栈

| 组件 | 技术选型 | 用途 |
|------|---------|------|
| **工作流引擎** | LangGraph (StateGraph) | 构建 ReAct 循环工作流，支持条件路由与重试 |
| **图数据库** | Neo4j (AsyncDriver) | 存储知识图谱的实体节点与关系边 |
| **向量数据库** | Milvus | 实体消歧阶段的向量相似度检索 |
| **大语言模型** | 阿里云 DashScope / OpenAI 兼容接口 | 实体关系抽取、语义消歧判别 |
| **Embedding 模型** | text-embedding-v3 (或自定义) | 生成实体名称的语义向量 |
| **数据模型** | Pydantic v2 + TypedDict | 数据校验与序列化 |
| **异步框架** | asyncio + AsyncOpenAI + AsyncGraphDatabase | 全链路异步 IO |
| **日志系统** | Loguru | 结构化日志、文件轮转 |
| **配置管理** | python-dotenv + PyYAML | 三级配置回落（Env → YAML → 默认值） |

### 1.3 整体架构图

```
┌─────────────────────────────────────────────────────────────────────┐
│                        KGBuilding_agent                             │
│                                                                     │
│  ┌──────────┐    ┌─────────────────────────────────────────────┐   │
│  │executor. │    │           KGBuildingOrchestrator              │   │
│  │   py     │───▶│  (逐 Chunk 调用 LangGraph compiled graph)    │   │
│  │ (CLI)    │    │                                               │   │
│  └──────────┘    └───────────────────┬───────────────────────────┘   │
│                                      │                               │
│                    ┌─────────────────▼──────────────────┐           │
│                    │     LangGraph StateGraph            │           │
│                    │                                      │           │
│                    │  plan ──▶ extract ──▶ validate       │           │
│                    │    │         ▲          │  │  │      │           │
│                    │    │         └──────────┘  │  │      │           │
│                    │    │        (自我修正)      │  │abort │           │
│                    │    │                       ▼  ▼      │           │
│                    │    │              resolve ──▶ write   │           │
│                    │    │                                  │           │
│                    └────┼──────────────────────────────────┘           │
│                         │                                             │
│         ┌───────────────┼────────────────────────────────┐           │
│         │               │         ToolManager            │           │
│         │   ┌───────────▼──────────┐  ┌──────────────┐  │           │
│         │   │   SchemaQuerier      │  │  ChunkLoader  │  │           │
│         │   │   (Neo4j Schema)     │  │  (JSONL 加载) │  │           │
│         │   └──────────────────────┘  └──────────────┘  │           │
│         │   ┌──────────────────────┐  ┌──────────────┐  │           │
│         │   │ EntityRelation       │  │  Extraction   │  │           │
│         │   │ Extractor (LLM)      │  │  Validator    │  │           │
│         │   └──────────────────────┘  └──────────────┘  │           │
│         │   ┌──────────────────────┐  ┌──────────────┐  │           │
│         │   │ EntityResolver       │  │  Neo4jWriter  │  │           │
│         │   │ (Milvus+LLM 消歧)   │  │  (异步写入)   │  │           │
│         │   └──────────────────────┘  └──────────────┘  │           │
│         └────────────────────────────────────────────────┘           │
│                                                                     │
└─────────┬───────────────┬────────────────┬──────────────────────────┘
          │               │                │
          ▼               ▼                ▼
    ┌──────────┐   ┌──────────┐    ┌──────────────┐
    │  Neo4j   │   │  Milvus  │    │  LLM API     │
    │  (图DB)  │   │  (向量DB) │    │  (DashScope) │
    └──────────┘   └──────────┘    └──────────────┘
```

---

## 2. 特性亮点

**智能抽取**

- 基于 LangGraph 的 ReAct 工作流，实现「计划 → 执行 → 反思」循环
- LLM 驱动的实体/关系抽取，支持开放式本体（无需预定义 Schema）
- Schema 对齐机制：读取 Neo4j 现有标签，引导 LLM 优先复用已有类型
- 多领域 Few-Shot 示例，覆盖大田作物、畜牧水产、农业机械三大场景

**自我修正**

- validate → extract 自动重试循环（最多 3 次，可配置）
- 校验失败的具体问题会注入下一轮 Prompt，引导 LLM 定向修正
- 存活率阈值机制：清洗后存活节点占比低于 30% 即判定失败，触发重试
- 重试耗尽后走 abort 路径，直接结束，**绝不写入脏数据**

**向量 + LLM 混合实体消歧（v3）**

- LRU 内存缓存快查，避免重复计算
- Milvus 向量 Top-1 召回，高效近邻检索
- 三段阈值分流：高相似度直接合并、低相似度直接新建、模糊区域交由 LLM 精判
- LLM 三分类判别（SYNONYM / HIERARCHY / DISTINCT），区分同义词与层级关系
- 冷启动友好：新实体边判定边入库 Milvus，同一批次内后续实体即可被召回
- 全链路降级：Milvus 不可用 / Embedding 失败 / LLM 失败时均有保守策略

**工程可靠性**

- 全链路异步 IO（AsyncOpenAI + AsyncGraphDatabase）
- Cypher 注入防护（预编译正则校验标签和关系类型）
- Neo4j MERGE 幂等写入，支持重复执行不产生脏数据
- 断点续传：progress.json 记录已处理 Chunk，中断后可从断点恢复
- Env → YAML → 默认值三级配置回落，敏感凭证与业务逻辑分离
- Loguru 结构化日志，支持文件轮转与保留策略
- 完善的错误处理与降级机制

---

## 3. 项目结构与文件说明

### 3.1 文件总览

```
KGBuilding_agent/
├── agent_core.py        # LangGraph 图定义、节点函数、条件路由、编排器
├── schemas.py           # 全部数据模型（AgentState + Pydantic 模型）
├── tools.py             # 六大工具类 + ToolManager 生命周期管理
├── prompts.py           # LLM Prompt 模板、Few-Shot 示例、自我修正块
├── settings.py          # 配置加载系统（Env/YAML/默认值三级回落）
├── kg_config.yaml       # YAML 业务配置文件
├── executor.py          # CLI 薄入口（参数解析 + 日志 + 调用编排器）
├── .env                 # 环境变量文件（敏感凭证，不提交版本控制）
├── output/              # 输出目录（报告、进度文件）
│   ├── progress.json    # 断点续传进度
│   └── report_*.json    # 执行报告
└── logs/                # 日志目录
    └── kg_building_*.log
```

### 3.2 agent_core.py — 核心图引擎与编排器

此文件是整个系统的大脑，包含三大核心组件：

#### 3.2.1 `_make_nodes()` — 节点函数工厂

这是一个工厂函数，接收注入的工具实例（SchemaQuerier、Extractor、Validator、Resolver、Writer），返回五个闭包函数，每个闭包对应 LangGraph 图中的一个节点：

| 节点函数 | 输入 State 键 | 输出 State 键 | 职责 |
|----------|-------------|-------------|------|
| `plan_node` | `chunk` | `schema` | 查询 Neo4j Schema，带 60s TTL 缓存 |
| `extract_node` | `chunk`, `schema`, `retry_count`, `last_validation_issues` | `extraction` | 调用 LLM 抽取实体/关系 |
| `validate_node` | `extraction` | `validation_result`, `retry_count`, `last_validation_issues`, `errors` | 校验 + 清洗抽取结果 |
| `resolve_node` | `validation_result` | `resolved_extraction` | 向量 + LLM 实体消歧 |
| `write_node` | `chunk`, `resolved_extraction` | `write_result` | 异步写入 Neo4j |

**Schema 缓存机制**：`_schema_cache` 是一个闭包内的可变字典 `{"schema": None, "ts": 0.0}`，在 `plan_node` 中读取和更新，TTL 为 60 秒。在 `write_node` 完成写入后会将缓存清空（因为新数据改变了 Schema）。需要注意的是，此缓存基于闭包可变字典，**非线程安全**，仅适用于当前的串行处理模式。

#### 3.2.2 条件路由函数

- **`_should_skip_empty(state)`**：extract_node 之后判断抽取结果是否为空（`extraction is None` 或 `node_count == 0`），为空则直接跳到 END。
- **`_should_retry_or_continue(state)`**：validate_node 之后的三路分支——校验未通过且有重试余量返回 `"extract"`（重试）；重试耗尽返回 `"abort"`（直接 END）；校验通过返回 `"resolve"`。

#### 3.2.3 `build_kg_graph()` — 图构建函数

调用 `_make_nodes()` 获取节点函数，然后构建 `StateGraph(AgentState)`，添加五个节点和对应的边（包括两个条件边），最后调用 `graph.compile()` 返回编译后的图。

#### 3.2.4 `KGBuildingOrchestrator` — 编排器

编排器是多 Chunk 批量处理的控制中心，职责包括：

1. **初始化**（`initialize()`）：创建 ToolManager → 初始化所有工具 → 编译 LangGraph
2. **执行**（`run()`）：加载 JSONL 数据 → 逐个 Chunk 构造初始 AgentState → 调用 `compiled_graph.ainvoke()` → 根据 final_state 判定成功/跳过/abort/失败 → 更新进度 → 定期保存
3. **报告**（`_print_report()` / `_save_report()`）：打印和保存 JSON 格式的执行报告
4. **生命周期**（`__aenter__` / `__aexit__`）：支持 `async with` 上下文管理器

编排器对 final_state 的四种判定逻辑：

| 条件 | 判定 | 处理 |
|------|------|------|
| `write_result` 存在且 `success=True` | 成功 | 累加节点/关系计数，标记已处理 |
| `write_result is None` 且抽取结果为空 | 跳过（空抽取） | 计入 skipped_chunks |
| `write_result is None` 且抽取结果非空 | abort（校验耗尽） | 计入 aborted_chunks + failed_chunks |
| `write_result` 存在且 `success=False` | 写入失败 | 计入 failed_chunks，收集错误信息 |

#### 3.2.5 `build_knowledge_graph()` — 便捷函数

对外暴露的一站式异步函数，封装了编排器的完整生命周期：

```python
import asyncio
report = asyncio.run(build_knowledge_graph("data/chunks.jsonl"))
```

### 3.3 schemas.py — 数据模型定义

#### 3.3.1 `AgentState`（TypedDict）— LangGraph 状态

这是整个 LangGraph 图流转的核心数据容器，使用 `TypedDict` 而非 Pydantic 以兼容 LangGraph 的 reducer 语义。

| 字段 | 类型 | 阶段 | 说明 |
|------|------|------|------|
| `chunk` | `ChunkData` | 输入 | 当前待处理的文本分块 |
| `schema` | `GraphSchema` | Plan | Neo4j 中已有的图谱 Schema |
| `extraction` | `Optional[KGExtraction]` | Act | LLM 抽取的实体/关系原始结果 |
| `validation_result` | `Optional[ValidationResult]` | Reflect | 校验器输出（含清洗后数据） |
| `resolved_extraction` | `Optional[KGExtraction]` | Reflect | 消歧 + 清洗后的最终结果 |
| `write_result` | `Optional[WriteResult]` | Write | Neo4j 写入结果 |
| `retry_count` | `int` | 控制 | 当前重试次数 |
| `max_retries` | `int` | 控制 | 最大重试次数（默认 3） |
| `errors` | `Annotated[list, operator.add]` | 控制 | **追加式**错误列表，跨节点累积不丢失 |
| `last_validation_issues` | `List[str]` | 修正 | 上一轮校验失败的具体问题 |

**关键设计**：`errors` 字段使用了 `Annotated[list, operator.add]` 的 LangGraph reducer 语义。这意味着当多个节点向 `errors` 写入时，LangGraph 会自动将新列表与已有列表**拼接**（而非覆盖），确保整个执行过程中的所有错误信息都被完整保留。

#### 3.3.2 `ChunkData` — 文本分块数据

对应上游 `TextProcessing_agent` 输出的 JSONL 中的每一行，包含分块文本、元数据和来源信息。

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `chunk_id` | `str` | 是 | 分块唯一标识符，格式如 `article_0000_chunk_002` |
| `article_id` | `str` | 是 | 所属文章标识符 |
| `title` | `str` | 是 | 文章标题 |
| `url` | `str` | 否 | 原始文章 URL |
| `domain` | `str` | 否 | 来源域名 |
| `tags` | `List[str]` | 否 | 文章标签列表 |
| `text` | `str` | 是 | 分块文本内容 |
| `chunk_index` | `int` | 是 | 分块在文章中的索引（从 0 开始） |
| `total_chunks` | `int` | 是 | 文章总分块数 |
| `word_count` | `int` | 否 | 分块字数 |
| `is_valid` | `bool` | 否 | 分块是否有效（默认 True） |
| `created_at` | `Optional[str]` | 否 | 创建时间 |

带有 `@field_validator` 校验：`chunk_id`、`article_id`、`text` 不能为空或仅含空白字符。

#### 3.3.3 `Node` — 知识图谱节点（实体）

| 字段 | 类型 | 说明 |
|------|------|------|
| `name` | `str` | 实体名称（≤100 字符，简洁去修饰词） |
| `label` | `str` | 实体类型标签（PascalCase 英文，如 `Crop`、`Disease`） |
| `properties` | `Dict[str, Any]` | 实体属性字典 |
| `source_chunk_id` | `str` | 来源分块 ID |

实现了 `__hash__` 和 `__eq__`（基于 `name` + `label`），可用于集合去重。

#### 3.3.4 `Relationship` — 知识图谱关系（三元组）

| 字段 | 类型 | 说明 |
|------|------|------|
| `source` | `str` | 源实体名称 |
| `target` | `str` | 目标实体名称 |
| `type` | `str` | 关系类型（全大写下划线，如 `TREATS`、`APPLIED_TO`） |
| `properties` | `Dict[str, Any]` | 关系属性字典 |
| `source_chunk_id` | `str` | 来源分块 ID |

提供 `to_tuple()` 方法返回 `(source, type, target)` 三元组。

#### 3.3.5 `KGExtraction` — 抽取结果

包含 `nodes` 和 `relationships` 列表，提供 `node_count`、`relationship_count` 属性和 `summary()` 方法。`get_node_names()` 返回所有实体名称集合，`get_node_by_name()` 按名称查找节点。

#### 3.3.6 `GraphSchema` — 图谱 Schema

| 字段 | 类型 | 说明 |
|------|------|------|
| `labels` | `List[str]` | Neo4j 中已有的节点标签列表 |
| `relation_types` | `List[str]` | Neo4j 中已有的关系类型列表 |
| `label_counts` | `Dict[str, int]` | 各标签的节点数量统计 |

核心方法 `to_prompt_context()` 将 Schema 转化为自然语言描述，注入 LLM Prompt 中引导其优先复用已有标签。输出示例：

```
当前数据库中已有的标签和关系类型：
- 实体标签: Crop(1523), Disease(892), Pesticide(456), ...
- 关系类型: TREATS, APPLIED_TO, CAUSES, ...
请优先使用以上已有的标签和关系类型，保持图谱一致性。
```

#### 3.3.7 `ValidationResult` — 校验结果

| 字段 | 类型 | 说明 |
|------|------|------|
| `is_valid` | `bool` | 校验是否通过 |
| `cleaned_data` | `Optional[KGExtraction]` | 清洗后的抽取数据 |
| `issues` | `List[str]` | 校验发现的问题列表 |
| `nodes_removed` | `int` | 被移除的节点数 |
| `relationships_removed` | `int` | 被移除的关系数 |
| `labels_mapped` | `int` | 被映射的标签数 |

#### 3.3.8 `EntityMerge` 与 `ResolvedNodes` — 消歧结果

`EntityMerge` 记录单次合并操作（原始名称、合并目标、相似度、原因）。`ResolvedNodes` 包含消歧后的完整节点列表、合并日志和合并操作记录。

#### 3.3.9 `WriteResult` — 写入结果

| 字段 | 类型 | 说明 |
|------|------|------|
| `success` | `bool` | 写入是否成功 |
| `nodes_created` | `int` | 新创建的节点数 |
| `nodes_updated` | `int` | 更新的节点数 |
| `rels_created` | `int` | 新创建的关系数 |
| `rels_updated` | `int` | 更新的关系数 |
| `source_created` | `bool` | 是否创建了新的 Source 溯源节点 |
| `errors` | `List[str]` | 写入过程中的错误信息 |
| `chunk_id` | `str` | 对应的分块 ID |
| `execution_time` | `float` | 写入耗时（秒） |

#### 3.3.10 `ProcessingProgress` — 处理进度

用于断点续传，记录 `processed_chunks`（已处理列表）、`failed_chunks`（失败列表）、`total_nodes_created`、`total_rels_created` 和 `last_updated` 时间戳。

#### 3.3.11 `LLMExtractionResponse` — LLM 响应解析

中间模型，用于将 LLM 返回的原始 JSON 解析为 `KGExtraction`。`to_kg_extraction()` 方法内部对每个实体和关系做 `try/except` 包裹，单条解析失败不影响整体。

### 3.4 tools.py — 六大工具类与工具管理器

#### 3.4.1 模块级工具函数

**预编译正则**：

```python
LABEL_PATTERN = re.compile(r'^[A-Z][a-zA-Z0-9]*$')      # PascalCase 标签
RELATION_PATTERN = re.compile(r'^[A-Z][A-Z0-9_]*$')      # 全大写下划线关系类型
```

**校验函数**：

- `sanitize_label(label)` — 校验标签是否符合 PascalCase，不合规则抛出 `ValueError`
- `sanitize_relation_type(rel_type)` — 校验关系类型是否符合全大写下划线格式

这两个函数在 `Neo4jWriter._write_transaction()` 中调用，**在 Cypher 语句拼接之前**完成校验，从源头防止注入攻击。

#### 3.4.2 Tool 1: `ChunkLoader`（同步）

**职责**：从 JSONL 文件加载文本分块数据，支持断点续传和 article_id 过滤。

**核心方法**：

| 方法 | 说明 |
|------|------|
| `load_chunks(jsonl_path, article_ids, resume)` | 加载 JSONL，返回 `(chunks, progress)` 元组 |
| `load_progress()` | 从 `progress.json` 加载断点进度 |
| `save_progress(progress)` | 保存当前进度到文件 |

**加载逻辑**：

1. 如果 `resume=True`，先加载 `progress.json` 获取已处理的 `chunk_id` 集合
2. 逐行读取 JSONL，解析为 `ChunkData`
3. 跳过已处理的 Chunk（断点续传）
4. 跳过 `is_valid=False` 的 Chunk（如果 `skip_invalid_chunks=True`）
5. 如果指定了 `article_ids`，过滤不在列表中的 Chunk
6. 返回待处理的 Chunk 列表和进度对象

#### 3.4.3 Tool 2: `SchemaQuerier`（异步）

**职责**：异步查询 Neo4j 中现有的图谱 Schema（标签、关系类型、各标签节点计数）。

**核心方法**：

| 方法 | 说明 |
|------|------|
| `get_graph_schema()` | 执行三条 Cypher 查询，返回 `GraphSchema` 对象 |

**执行的 Cypher 查询**：

1. `CALL db.labels() YIELD label RETURN label` — 获取所有节点标签
2. `CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType` — 获取所有关系类型
3. `MATCH (n) WITH labels(n) as lbls UNWIND lbls as lbl RETURN lbl as label, count(*) as count` — 统计各标签节点数

查询失败时返回空的 `GraphSchema()`，不会阻断流程。

#### 3.4.4 Tool 3: `EntityRelationExtractor`（异步）

**职责**：调用 LLM 从文本中抽取实体和关系。

**核心方法**：

| 方法 | 说明 |
|------|------|
| `extract_entities_relations(text, existing_schema, ...)` | 构建 Prompt → 调用 LLM → 解析响应 |
| `_parse_llm_response(content, chunk_id)` | 从 LLM 输出中提取 JSON 并转换为 `KGExtraction` |

**Prompt 构建流程**：

1. 调用 `existing_schema.to_prompt_context()` 获取 Schema 对齐上下文
2. 调用 `build_extraction_prompt()` 组装完整 Prompt（包含 Schema 上下文、文本内容、元数据、Few-Shot 示例）
3. 如果是重试轮次（`previous_issues` 非空），自动注入自我修正块
4. 使用 `SYSTEM_PROMPT` 作为系统消息，组装后的 Prompt 作为用户消息
5. 调用 `AsyncOpenAI.chat.completions.create()`

**JSON 解析策略**：先尝试用正则 `` ```json...``` `` 提取代码块，如果没有则直接尝试解析整个响应内容。解析失败返回空的 `KGExtraction`。

#### 3.4.5 Tool 4: `ExtractionValidator`（纯 CPU）

**职责**：对 LLM 抽取结果进行规则校验和清洗，**不涉及任何 IO 操作**。

**校验清洗规则链**（按执行顺序）：

| 步骤 | 规则 | 处理方式 |
|------|------|---------|
| 1 | 实体名称为空或纯数字 | 移除该节点 |
| 2 | 实体名称超过 50 字符 | 截断至 50 字符 |
| 3 | 标签中英文映射 | 通过 `label_mapping` 字典映射 |
| 4 | 标签 PascalCase 规范化 | 按空格/下划线/连字符分词后首字母大写拼接 |
| 5 | 标签不符合 `LABEL_PATTERN` | 移除该节点 |
| 6 | 实体名称重复 | 移除后出现的重复节点 |
| 7 | 关系 source/target 不存在于节点列表 | 移除该关系（悬挂关系） |
| 8 | 关系类型映射 | 通过 `relation_mapping` 字典映射 |
| 9 | 关系类型规范化 | 空格/连字符转下划线后全大写 |
| 10 | 关系类型不符合 `RELATION_PATTERN` | 移除该关系 |
| 11 | 关系三元组重复 | 移除后出现的重复关系 |
| 12 | **存活率阈值检查** | 存活节点数/原始节点数 < 30% → `is_valid=False` |

**存活率阈值（P3 修复）**：默认 `_DEFAULT_SURVIVAL_RATE_THRESHOLD = 0.3`（30%）。这意味着如果 LLM 抽取了 10 个实体，但清洗后只剩 2 个（存活率 20%），整体会被判定为无效，触发重试。这避免了低质量数据进入后续流程。

#### 3.4.6 Tool 5: `EntityResolver`（异步，v3 向量 + LLM 混合模式）

这是系统中最复杂的工具类，实现了「向量检索 + LLM 语义判别」混合消歧流水线。详细说明见[第 10 章](#10-实体消歧深入说明)。

**核心方法**：

| 方法 | 说明 |
|------|------|
| `initialize_milvus()` | 连接 Milvus，初始化/加载 Collection |
| `resolve_entities(nodes)` | 对节点列表执行消歧，返回 `ResolvedNodes` |
| `_get_embedding(text)` | 调用 Embedding API 获取文本向量 |
| `_search_milvus(vector, top_k)` | Milvus 向量检索 |
| `_insert_entity(name, label, vector)` | 将新实体插入 Milvus |
| `_llm_semantic_judge(...)` | LLM 语义三分类判别 |
| `clear_cache()` | 清除 LRU 缓存 |
| `close_milvus()` | 关闭 Milvus 连接 |

**LRU 缓存**（`_LRUCache` 类）：基于 `OrderedDict` 实现，默认容量 1000（可配置）。缓存键为 `(entity_name, label)` 元组，值为最终映射的实体名称。命中缓存后直接返回映射结果，无需进行 Embedding + Milvus 检索。

#### 3.4.7 Tool 6: `Neo4jWriter`（异步）

**职责**：将消歧后的实体和关系异步写入 Neo4j。

**核心方法**：

| 方法 | 说明 |
|------|------|
| `write_to_neo4j(extraction, source_meta)` | 开启事务，调用 `_write_transaction` |
| `_write_transaction(tx, extraction, source_meta)` | 静态方法，在事务内执行所有写入 |

**写入流程**（`_write_transaction` 内部）：

**第 1 步：创建 Source 溯源节点**

```cypher
MERGE (s:Source {chunk_id: $chunk_id})
ON CREATE SET s.url = $url, s.title = $title, s.article_id = $article_id,
              s.created_at = datetime(), s.updated_at = datetime()
ON MATCH SET  s.updated_at = datetime()
RETURN s.created_at = s.updated_at as is_new
```

通过 `MERGE` 保证幂等，`is_new` 字段判断是新创建还是已存在。

**第 2 步：创建实体节点 + MENTIONED_IN 关系**

对每个 `Node`：

1. 调用 `sanitize_label()` 校验标签（防注入）
2. 执行带标签的 `MERGE` 语句：`MERGE (n:{Label} {name: $name})`
3. `ON CREATE SET` 设置 `created_at`、`updated_at` 和属性
4. `ON MATCH SET` 更新 `updated_at` 和属性
5. 创建 `MENTIONED_IN` 溯源关系：`MERGE (n)-[:MENTIONED_IN]->(s)`

**第 3 步：创建关系**

对每个 `Relationship`：

1. 调用 `sanitize_relation_type()` 校验关系类型（防注入）
2. 构建带标签约束的 MATCH 语句（如果能在 `name_to_label` 映射中找到标签）
3. 执行 `MERGE (source)-[r:{REL_TYPE}]->(target)`
4. 设置 `created_at`、`updated_at` 和属性

**标签约束优化**：在写入关系时，如果 source/target 的标签已知，会在 MATCH 中附加标签约束（如 `MATCH (source:Crop {name: $name})`），提升查询性能并避免跨标签的错误匹配。

#### 3.4.8 `ToolManager` — 工具生命周期管理器

**职责**：统一管理所有异步工具和外部连接的初始化与关闭。

**初始化流程**（`initialize()` 方法）：

1. 创建 Neo4j `AsyncDriver`
2. 创建 LLM `AsyncOpenAI` 客户端
3. 创建 Embedding `AsyncOpenAI` 客户端（如果配置了独立的 base_url/api_key 则独立创建，否则复用 LLM 客户端）
4. 实例化六大工具类，注入依赖
5. 如果实体消歧启用，调用 `resolver.initialize_milvus()`

**关闭流程**（`close()` 方法）：

1. 调用 `resolver.close_milvus()` 释放 Milvus 连接
2. 调用 `driver.close()` 关闭 Neo4j 连接

支持 `async with` 上下文管理器。

### 3.5 prompts.py — LLM Prompt 模板

#### 3.5.1 `SYSTEM_PROMPT` — 系统 Prompt

定义 LLM 的角色（农业知识图谱构建专家）和核心原则：

- **实体抽取原则**：简洁性（名称去修饰词，参数放 properties）、原子性（一个实体一个概念）、一致性（避免同义词重复）
- **关系抽取原则**：明确性（文本中有依据）、方向性（source 是主语）、完整性（source/target 必须存在于实体列表）
- **命名规范**：实体标签 PascalCase、关系类型全大写下划线

#### 3.5.2 `EXTRACTION_PROMPT_TEMPLATE` — 抽取 Prompt 模板

占位符包括：`{schema_context}`（Schema 对齐指导）、`{text}`（文本内容）、`{source_title}`（来源）、`{tags}`（标签）、`{few_shot_examples}`（示例）、`{self_correction_block}`（自我修正块，可为空）。

#### 3.5.3 `SELF_CORRECTION_BLOCK` — 自我修正块

当 `validate_node` 校验失败后，下一轮 `extract_node` 会将此模板注入 Prompt。模板包含上一轮校验的具体问题列表（最多 10 条），并明确要求 LLM 在本次输出中重点修正。

#### 3.5.4 `FEW_SHOT_EXAMPLES` — 三大领域 Few-Shot 示例

| 示例 ID | 领域 | 文本描述 |
|---------|------|---------|
| 1 | 大田作物 | 小麦条锈病防治（农药选择、施用方法） |
| 2 | 畜牧养殖 | 育肥猪饲养 + 仔猪猪瘟疫苗接种 |
| 3 | 农业机械 | 大疆T40植保无人机作业规范 |

每个示例包含完整的输入文本和期望的 JSON 输出（entities + relationships），帮助 LLM 理解抽取粒度和命名规范。通过 `few_shot_count` 参数控制注入数量（默认 3）。

#### 3.5.5 辅助 Prompt

- `ENTITY_RESOLUTION_PROMPT` — 旧版实体消歧 Prompt（v3 中由 `_SEMANTIC_JUDGE_USER_PROMPT` 在 tools.py 中替代）
- `LABEL_MAPPING_PROMPT` — 标签映射 Prompt（中文标签转英文 PascalCase）
- `COMMON_ENTITY_LABELS` — 常用农业实体标签列表（37 种）
- `COMMON_RELATION_TYPES` — 常用农业关系类型列表（31 种）

#### 3.5.6 构建函数

| 函数 | 说明 |
|------|------|
| `format_few_shot_examples(examples, count)` | 格式化 Few-Shot 示例为 Markdown 字符串 |
| `build_self_correction_block(issues)` | 构建自我修正提示块 |
| `build_extraction_prompt(text, schema_context, ...)` | 组装完整的抽取 Prompt |
| `build_entity_resolution_prompt(...)` | 构建实体消歧 Prompt |
| `get_label_mapping_prompt(chinese_label)` | 构建标签映射 Prompt |

### 3.6 settings.py — 配置加载与管理

#### 3.6.1 配置数据类总览

| 数据类 | 说明 | 来源 |
|--------|------|------|
| `Neo4jSettings` | Neo4j 连接参数 | Env → YAML → 默认值 |
| `LLMSettings` | LLM API 配置 | Env → YAML → 默认值 |
| `EmbeddingSettings` | Embedding 模型配置 | Env → YAML → 默认值 |
| `MilvusSettings` | Milvus 向量数据库配置 | Env → YAML → 默认值 |
| `ExtractionSettings` | 实体关系抽取参数 | 仅 YAML |
| `EntityResolutionSettings` | 消歧策略参数 | 仅 YAML |
| `ProcessingSettings` | 数据处理流程参数 | 仅 YAML |
| `LoggingSettings` | 日志配置 | 仅 YAML |
| `PathSettings` | 路径配置 | 仅 YAML |

#### 3.6.2 `Settings` 主类

**`Settings.load()`** 类方法执行以下步骤：

1. 调用 `load_dotenv()` 加载 `.env` 文件中的环境变量
2. 调用 `load_yaml_config()` 加载 `config/kg_config.yaml`
3. 按「Env → YAML → 默认值」优先级逐一组装各配置块
4. 返回完整的 `Settings` 实例

**`Settings.validate()`** 方法校验配置有效性：

- LLM API Key 是否配置
- Neo4j URI 是否配置
- 消歧阈值范围是否合法（`0 ≤ low < high ≤ 1`）
- Milvus `embedding_dimension` 与 Embedding `dimension` 是否一致

**`Settings.get_absolute_path(relative_path)`** 方法将相对路径转换为基于 `module_root` 的绝对路径。

#### 3.6.3 全局单例

```python
_settings: Optional[Settings] = None

def get_settings() -> Settings:     # 懒加载单例
def reload_settings() -> Settings:  # 强制重新加载
```

### 3.7 kg_config.yaml — YAML 业务配置

详见[第 5.3 节](#53-yaml-配置详解kg_configyaml)的完整参数说明。

### 3.8 executor.py — CLI 执行入口

executor.py 是一个**薄入口**，职责仅限于：

1. **参数解析**：使用 `argparse` 解析命令行参数
2. **日志配置**：调用 `setup_logging()` 配置 Loguru（控制台 + 文件双输出）
3. **配置验证**：调用 `settings.validate()` 确认配置有效
4. **输入路径处理**：如果未指定 `--input`，自动在默认路径下查找 `.jsonl` 文件
5. **异步调用**：通过 `asyncio.run()` 驱动 `async_main()` → `KGBuildingOrchestrator`
6. **终端报告**：调用 `print_summary()` 打印格式化摘要

---

## 4. 环境要求与依赖安装

### 4.1 Python 版本

- **最低要求**：Python 3.10+（需要 `TypedDict` 的 `total=False` 支持和 `Annotated` 语法）
- **推荐版本**：Python 3.11 或 3.12

### 4.2 外部服务依赖

| 服务 | 最低版本 | 用途 | 是否必须 |
|------|---------|------|---------|
| Neo4j | 5.0+ | 图数据库存储 | **是** |
| Milvus | 2.3+ | 向量检索（实体消歧） | 否（可降级运行） |
| LLM API | — | 实体关系抽取 | **是** |
| Embedding API | — | 实体向量生成 | 否（消歧禁用时不需要） |

### 4.3 Python 包依赖

```bash
pip install langgraph neo4j openai pymilvus pydantic loguru python-dotenv pyyaml
```

详细依赖列表：

| 包名 | 用途 |
|------|------|
| `langgraph` | 构建 StateGraph 工作流 |
| `neo4j` | Neo4j 异步 Python 驱动 |
| `openai` | AsyncOpenAI 客户端（兼容 DashScope 接口） |
| `pymilvus` | Milvus Python SDK |
| `pydantic` (v2) | 数据模型校验与序列化 |
| `loguru` | 结构化日志 |
| `python-dotenv` | 加载 `.env` 环境变量 |
| `pyyaml` | 解析 YAML 配置 |

### 4.4 外部服务部署

#### Neo4j（Docker 快速启动）

```bash
docker run -d \
  --name neo4j \
  -p 7474:7474 \
  -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/your_password \
  -e NEO4J_PLUGINS='["apoc"]' \
  -v neo4j_data:/data \
  neo4j:5-community
```

启动后可访问 `http://localhost:7474` 进入 Neo4j Browser。

#### Milvus（Docker Compose 快速启动）

```bash
# 下载 docker-compose 文件
wget https://github.com/milvus-io/milvus/releases/download/v2.4.0/milvus-standalone-docker-compose.yml -O docker-compose.yml

# 启动
docker compose up -d
```

默认端口 `19530`。如果不需要实体消歧功能，可以跳过 Milvus 部署，在配置中设置 `entity_resolution.enabled: false`。

---

## 5. 配置说明

### 5.1 配置优先级体系

系统采用三级配置回落机制：

```
环境变量（.env）  >  YAML 配置（kg_config.yaml）  >  代码默认值
     ▲                      ▲                          ▲
     │                      │                          │
  敏感凭证              业务逻辑参数               兜底安全网
  (API Key,            (阈值, 批量大小,           (硬编码在
   密码等)              映射表等)                 dataclass 中)
```

**适用范围**：

- **Env → YAML → 默认值**：Neo4j、LLM、Embedding、Milvus 四大基础设施配置的所有字段
- **仅 YAML → 默认值**：extraction、entity_resolution、processing、logging、paths、label_mapping、relation_mapping

### 5.2 环境变量（.env 文件）

以下是系统支持的所有环境变量及其说明：

#### Neo4j 相关

| 环境变量 | 说明 | 默认值 |
|---------|------|--------|
| `NEO4J_URI` | Neo4j 连接地址 | `bolt://localhost:7687` |
| `NEO4J_USER` | 数据库用户名 | `neo4j` |
| `NEO4J_PASSWORD` | 数据库密码 | `neo4j` |
| `NEO4J_DATABASE` | 数据库名称 | `neo4j` |
| `NEO4J_MAX_POOL_SIZE` | 连接池最大连接数 | `50` |
| `NEO4J_CONN_TIMEOUT` | 连接超时时间（秒） | `30` |

#### LLM 相关

| 环境变量 | 说明 | 默认值 |
|---------|------|--------|
| `LLM_API_KEY` | LLM API 密钥 | 空（**必须配置**） |
| `LLM_BASE_URL` | LLM API 基础 URL | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| `LLM_MODEL_NAME` | 模型名称 | `qwen-plus-2025-01-25` |
| `LLM_TEMPERATURE` | 温度参数 | `0.1` |
| `LLM_MAX_TOKENS` | 最大输出 Token 数 | `4096` |
| `LLM_TIMEOUT` | 请求超时（秒） | `60` |

#### Embedding 相关

| 环境变量 | 说明 | 默认值 |
|---------|------|--------|
| `EMBEDDING_API_KEY` | Embedding API 密钥 | 空（为空则复用 LLM 密钥） |
| `EMBEDDING_API_URL` | Embedding API 基础 URL | 空（为空则复用 LLM URL） |
| `EMBEDDING_MODEL_NAME` | Embedding 模型名称 | `text-embedding-v3` |
| `EMBEDDING_DIMENSION` | 向量维度 | `1024` |

#### Milvus 相关

| 环境变量 | 说明 | 默认值 |
|---------|------|--------|
| `MILVUS_HOST` | Milvus 服务地址 | `localhost` |
| `MILVUS_PORT` | Milvus 服务端口 | `19530` |
| `MILVUS_COLLECTION_NAME` | Collection 名称 | `kg_entities` |
| `MILVUS_METRIC_TYPE` | 距离度量类型 | `IP`（内积） |
| `MILVUS_INDEX_TYPE` | 索引类型 | `IVF_FLAT` |
| `MILVUS_NLIST` | IVF 聚类数 | `128` |
| `MILVUS_NPROBE` | 搜索探测聚类数 | `16` |
| `MILVUS_TIMEOUT` | 连接超时（秒） | `10` |

### 5.3 YAML 配置详解（kg_config.yaml）

#### 5.3.1 `neo4j` — Neo4j 数据库配置

```yaml
neo4j:
  uri: "bolt://localhost:7687"         # Bolt 协议连接地址
  user: "neo4j"                        # 数据库用户名
  password: "your_neo4j_password"      # 数据库密码
  database: "neo4j"                    # 目标数据库名
  max_connection_pool_size: 50         # 异步连接池最大连接数
  connection_timeout: 30               # 连接超时（秒）
```

#### 5.3.2 `llm` — LLM 配置

```yaml
llm:
  model: "qwen-plus-2025-01-25"       # 模型标识符
  temperature: 0.1                     # 温度（0.1 适合抽取任务，输出更确定）
  max_tokens: 4096                     # 最大输出 Token
  timeout: 60                          # 请求超时（秒）
  json_mode: true                      # 是否启用 JSON 输出模式
```

- `temperature`：抽取任务建议使用低温度（0.1~0.3），以获得更严格、一致的 JSON 输出
- `json_mode`：设为 `true` 时会在 API 调用中传递 `response_format: {"type": "json_object"}`，确保 LLM 输出合法 JSON

#### 5.3.3 `extraction` — 抽取配置

```yaml
extraction:
  max_retries: 3                       # 校验失败后最大重试次数
  enable_few_shot: true                # 是否启用 Few-Shot 示例
  few_shot_count: 3                    # 注入的 Few-Shot 示例数量（1~3）
  max_entities_per_chunk: 30           # 单次抽取最大实体数（超出部分被截断）
  max_relations_per_chunk: 50          # 单次抽取最大关系数
```

- `max_retries`：控制 validate → extract 自我修正循环的最大次数。设为 0 表示不重试
- `few_shot_count`：1 = 仅大田作物示例；2 = +畜牧养殖；3 = +农业机械

#### 5.3.4 `entity_resolution` — 实体消歧配置

```yaml
entity_resolution:
  enabled: true                        # 是否启用实体消歧
  similarity_threshold: 0.85           # 旧参数（保留兼容，v3 不再使用）
  cache_size: 2000                     # LRU 缓存容量
  high_threshold: 0.95                 # 高阈值：>= 此值直接合并（无需 LLM）
  low_threshold: 0.75                  # 低阈值：< 此值直接判定为新实体
  llm_assisted: false                  # 是否启用 LLM 辅助消歧
  llm_temperature: 0.1                 # 消歧 LLM 调用的温度（低温度更确定）
  llm_max_tokens: 512                  # 消歧 LLM 的最大输出 Token
```

- `enabled: false`：完全跳过消歧步骤，所有实体直接写入
- `high_threshold` / `low_threshold`：定义三段分流区间，详见[第 10 章](#10-实体消歧深入说明)
- `llm_assisted: false`：即使在代码中 v3 默认启用 LLM，此处 YAML 可覆盖为 `false`

#### 5.3.5 `processing` — 数据处理配置

```yaml
processing:
  batch_size: 10                       # 每处理 N 个 Chunk 保存一次进度
  save_results: true                   # 是否保存执行报告到文件
  progress_file: "progress.json"       # 进度文件名
  extraction_output_file: "extraction_results.jsonl"  # 抽取结果输出文件名
  skip_invalid_chunks: true            # 是否跳过 is_valid=false 的 Chunk
```

- `batch_size`：进度保存频率。设为 1 表示每处理一个 Chunk 就保存（最安全但有 IO 开销）

#### 5.3.6 `label_mapping` — 标签映射配置

中文实体标签到英文 PascalCase 标签的静态映射表。在 `ExtractionValidator` 中使用，将 LLM 可能输出的中文标签自动转换为规范的英文标签。

```yaml
label_mapping:
  # 种植业
  作物: "Crop"
  农作物: "Crop"
  果树: "FruitTree"
  品种: "Variety"
  病害: "Disease"
  虫害: "Pest"
  农药: "Pesticide"
  肥料: "Fertilizer"
  # 畜牧水产
  家畜: "Livestock"
  饲料: "Feed"
  疫苗: "Vaccine"
  兽药: "VeterinaryDrug"
  # 农机
  机械: "Machinery"
  农机: "Machinery"
  设备: "Equipment"
  # 通用
  技术: "Technique"
  方法: "Method"
  机构: "Organization"
  地区: "Region"
  # ... 更多映射
```

#### 5.3.7 `relation_mapping` — 关系类型映射配置

中文关系类型到英文全大写下划线格式的静态映射表。

```yaml
relation_mapping:
  防治: "TREATS"
  治疗: "TREATS"
  适用于: "APPLIED_TO"
  用于: "USED_FOR"
  导致: "CAUSES"
  引起: "CAUSES"
  饲喂: "FED_TO"
  接种: "VACCINATED_WITH"
  搭载: "EQUIPPED_ON"
  # ... 更多映射
```

#### 5.3.8 `logging` — 日志配置

```yaml
logging:
  level: "INFO"                        # 日志级别：DEBUG / INFO / WARNING / ERROR
  format: "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}"
  rotation: "10 MB"                    # 日志文件轮转条件
  retention: "7 days"                  # 日志保留时间
  console_output: true                 # 是否输出到控制台
```

#### 5.3.9 `paths` — 路径配置

```yaml
paths:
  input: "../TextProcessing_agent/output/"   # 输入 JSONL 默认搜索路径
  output: "./output/"                         # 输出目录（报告、进度）
  logs: "./logs/"                             # 日志目录
  config: "./config/"                         # 配置文件目录
```

所有路径均为相对于 `settings.py` 所在目录的相对路径，在运行时通过 `Settings.get_absolute_path()` 转换为绝对路径。

### 5.4 .env.example 模板

```bash
# ============================================================
# KGBuilding_agent 环境变量配置
# 复制此文件为 .env 并填写实际值
# ============================================================

# ---- Neo4j ----
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_neo4j_password
NEO4J_DATABASE=neo4j

# ---- LLM（阿里云 DashScope）----
LLM_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL_NAME=qwen-plus-2025-01-25
LLM_TEMPERATURE=0.1

# ---- Embedding（留空则复用 LLM 配置）----
EMBEDDING_API_KEY=
EMBEDDING_API_URL=
EMBEDDING_MODEL_NAME=text-embedding-v3
EMBEDDING_DIMENSION=1024

# ---- Milvus ----
MILVUS_HOST=localhost
MILVUS_PORT=19530
MILVUS_COLLECTION_NAME=kg_entities
```

---

## 6. 快速启动

```bash
# 1. 克隆项目
git clone <repo_url>
cd KGBuilding_agent

# 2. 安装依赖
pip install langgraph neo4j openai pymilvus pydantic loguru python-dotenv pyyaml

# 3. 启动外部服务
# Neo4j（必须）
docker run -d --name neo4j -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/your_password neo4j:5-community

# Milvus（可选，实体消歧需要）
# 参考第 4.4 节的 docker-compose 方式

# 4. 配置环境变量
cp .env.example .env
# 编辑 .env，填写 LLM_API_KEY 和 NEO4J_PASSWORD

# 5. 准备输入数据
# 确保有上游 TextProcessing_agent 产出的 JSONL 文件
# 默认搜索路径：../TextProcessing_agent/output/*.jsonl

# 6. 运行
python executor.py --input path/to/chunks.jsonl

# 或使用默认路径
python executor.py
```

---

## 7. 命令行参数详解

### 7.1 参数一览表

| 参数 | 缩写 | 类型 | 默认值 | 说明 |
|------|------|------|--------|------|
| `--input` | `-i` | `str` | 自动查找默认路径下的 `.jsonl` | 指定 JSONL 输入文件路径 |
| `--resume` | `-r` | `flag` | `True`（默认启用） | 启用断点续传 |
| `--no-resume` | — | `flag` | `False` | 禁用断点续传，从头处理所有 Chunk |
| `--articles` | `-a` | `str[]` | `None`（处理全部） | 只处理指定的 article_id（空格分隔多个） |
| `--config` | `-c` | `str` | `None` | 配置文件路径（当前版本暂未实现自定义路径加载） |
| `--verbose` | `-v` | `flag` | `False` | 启用 DEBUG 级别日志 |

### 7.2 使用示例

```bash
# 基础用法：处理指定文件，启用断点续传
python executor.py --input ../TextProcessing_agent/output/chunks.jsonl

# 从头开始处理（忽略已有进度）
python executor.py --input data.jsonl --no-resume

# 只处理特定文章
python executor.py --input data.jsonl --articles article_0001 article_0002 article_0003

# 启用详细调试日志
python executor.py --input data.jsonl --verbose

# 组合使用：从头处理特定文章，并开启调试
python executor.py -i data.jsonl --no-resume -a article_0001 -v

# 不指定输入文件（自动在默认路径下查找 .jsonl）
python executor.py
```

---

## 8. 输入数据格式

### 8.1 JSONL 字段定义

输入文件为标准的 JSONL 格式（每行一个 JSON 对象），由上游 `TextProcessing_agent` 产出。

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| `chunk_id` | `string` | **是** | 非空，唯一 | 分块唯一标识符 |
| `article_id` | `string` | **是** | 非空 | 所属文章标识符 |
| `title` | `string` | **是** | 非空 | 文章标题 |
| `url` | `string` | 否 | — | 原始文章 URL |
| `domain` | `string` | 否 | — | 来源域名 |
| `tags` | `string[]` | 否 | — | 文章标签列表 |
| `text` | `string` | **是** | 非空 | 分块文本内容 |
| `chunk_index` | `integer` | **是** | ≥ 0 | 分块在文章中的索引 |
| `total_chunks` | `integer` | **是** | ≥ 1 | 文章总分块数 |
| `word_count` | `integer` | 否 | ≥ 0 | 分块字数 |
| `is_valid` | `boolean` | 否 | — | 分块是否有效（默认 `true`） |
| `created_at` | `string` | 否 | ISO 8601 | 创建时间 |

### 8.2 完整样例

```jsonl
{"chunk_id": "article_0001_chunk_000", "article_id": "article_0001", "title": "小麦条锈病综合防治技术", "url": "https://example.com/wheat-rust", "domain": "example.com", "tags": ["小麦", "病害防治", "农药"], "text": "小麦条锈病是由条形柄锈菌引起的气传性真菌病害，主要危害叶片和叶鞘。发病初期，叶片上出现鲜黄色的夏孢子堆，呈条状排列。在适宜温度（9-16℃）和高湿条件下，病害可迅速扩展蔓延。防治方法包括：选用抗病品种如西农979、矮抗58等；在发病初期喷施15%三唑酮可湿性粉剂1000-1500倍液，或25%丙环唑乳油2000倍液，每隔7-10天施药一次，连续2-3次。", "chunk_index": 0, "total_chunks": 3, "word_count": 186, "is_valid": true, "created_at": "2025-01-15T10:30:00"}
{"chunk_id": "article_0001_chunk_001", "article_id": "article_0001", "title": "小麦条锈病综合防治技术", "url": "https://example.com/wheat-rust", "domain": "example.com", "tags": ["小麦", "病害防治", "农药"], "text": "在田间管理方面，应合理密植，避免过量施用氮肥，增施磷钾肥以增强植株抗病力。播种前可用粉锈宁拌种处理，用量为种子重量的0.03%。收获后及时清除田间病残体，减少越冬菌源。", "chunk_index": 1, "total_chunks": 3, "word_count": 95, "is_valid": true, "created_at": "2025-01-15T10:30:00"}
```

---

## 9. 核心流程详解

### 9.1 总体执行流程

```
executor.py (CLI 入口)
    │
    ├── 1. 解析命令行参数
    ├── 2. 加载配置（Env → YAML → 默认值）
    ├── 3. 配置日志（控制台 + 文件）
    ├── 4. 验证配置有效性
    │
    └── 5. asyncio.run(async_main())
              │
              └── KGBuildingOrchestrator (async with)
                    │
                    ├── initialize()
                    │     ├── ToolManager.initialize()
                    │     │     ├── Neo4j AsyncDriver
                    │     │     ├── LLM AsyncOpenAI
                    │     │     ├── Embedding AsyncOpenAI
                    │     │     ├── ChunkLoader
                    │     │     ├── SchemaQuerier
                    │     │     ├── EntityRelationExtractor
                    │     │     ├── ExtractionValidator
                    │     │     ├── EntityResolver (+Milvus)
                    │     │     └── Neo4jWriter
                    │     │
                    │     └── build_kg_graph() → compiled_graph
                    │
                    ├── run(input_path)
                    │     ├── ChunkLoader.load_chunks()  ← 加载 JSONL + 断点过滤
                    │     │
                    │     └── for each chunk:
                    │           │
                    │           ├── 构造 initial AgentState
                    │           │     {chunk, retry_count=0, max_retries=3,
                    │           │      errors=[], last_validation_issues=[]}
                    │           │
                    │           ├── compiled_graph.ainvoke(initial_state)
                    │           │     │
                    │           │     └── [LangGraph 图执行，详见 9.2]
                    │           │
                    │           ├── 判定 final_state → 成功/跳过/abort/失败
                    │           ├── 更新进度
                    │           └── 定期保存 progress.json
                    │
                    ├── _save_report()  ← 保存 JSON 报告
                    └── close()         ← 关闭 Neo4j + Milvus
```

### 9.2 LangGraph 节点详解

#### 9.2.1 plan_node — Schema 查询与缓存

```
输入: state["chunk"]
输出: {"schema": GraphSchema}
```

**执行逻辑**：

1. 检查 Schema 缓存是否有效（`_schema_cache["schema"] is not None` 且未过 TTL）
2. 如果缓存有效，直接使用缓存的 Schema
3. 如果缓存失效，调用 `SchemaQuerier.get_graph_schema()` 查询 Neo4j
4. 更新缓存的 Schema 和时间戳
5. 返回 `{"schema": schema}`

**缓存机制**：

- TTL = 60 秒（`_schema_ttl`）
- 存储在闭包可变字典 `_schema_cache` 中
- 在 `write_node` 写入完成后会被清空（因为新数据改变了 Schema）
- **非线程安全**：仅适用于串行处理，并发需替换为 `asyncio.Lock + dict`

#### 9.2.2 extract_node — LLM 实体关系抽取

```
输入: state["chunk"], state["schema"], state["retry_count"], state["last_validation_issues"]
输出: {"extraction": KGExtraction}
```

**执行逻辑**：

1. 从 state 中读取 chunk、schema、retry_count、previous_issues
2. 调用 `EntityRelationExtractor.extract_entities_relations()`，传入：
   - `text`：分块文本
   - `existing_schema`：当前 Schema（用于对齐）
   - `source_title`：文章标题
   - `tags`：文章标签
   - `chunk_id`：分块 ID
   - `previous_issues`：上一轮校验问题（仅在 `retry > 0` 时传入）
3. Extractor 内部构建完整 Prompt：
   - Schema 对齐上下文（`schema.to_prompt_context()`）
   - Few-Shot 示例（`format_few_shot_examples(count=3)`）
   - 自我修正块（仅重试时注入，`build_self_correction_block(issues)`）
4. 调用 LLM API，解析 JSON 响应
5. 返回 `{"extraction": extraction}`

#### 9.2.3 validate_node — 校验与清洗

```
输入: state["extraction"]
输出: {"validation_result", "retry_count", "last_validation_issues", "errors"}
```

**执行逻辑**：

1. 调用 `ExtractionValidator.validate_extraction(extraction)`
2. 执行完整的清洗规则链（见 [3.4.5 节](#345-tool-4-extractionvalidator纯-cpu)）
3. 如果校验未通过（`is_valid=False`）：
   - 递增 `retry_count`
   - 记录 `last_validation_issues`（具体问题列表）
   - 追加 `errors`（利用 `operator.add` reducer）
4. 如果校验通过：
   - 清空 `last_validation_issues`
5. 返回更新后的 state 字段

#### 9.2.4 resolve_node — 实体消歧

```
输入: state["validation_result"]
输出: {"resolved_extraction": KGExtraction}
```

**执行逻辑**：

1. 如果消歧未启用或 `cleaned_data` 为 None，直接返回原始数据
2. 调用 `EntityResolver.resolve_entities(cleaned.nodes)` 执行消歧
3. 构建 `name_mapping`（原始名称 → 合并后名称）
4. 遍历所有关系，将 `source` 和 `target` 中的已合并名称替换为目标名称
5. 用消歧后的节点列表替换原始节点列表
6. 返回 `{"resolved_extraction": cleaned}`

#### 9.2.5 write_node — Neo4j 写入

```
输入: state["chunk"], state["resolved_extraction"]
输出: {"write_result": WriteResult}
```

**执行逻辑**：

1. 构造 `source_meta` 字典（chunk_id, article_id, title, url）
2. 调用 `Neo4jWriter.write_to_neo4j(extraction, source_meta)`
3. 在事务中依次写入：Source 节点 → 实体节点 + MENTIONED_IN 关系 → 实体间关系
4. 清除 Schema 缓存（`_schema_cache["schema"] = None`）
5. 返回 `{"write_result": result}`

### 9.3 条件路由逻辑

#### 9.3.1 `_should_skip_empty` — 空抽取检测

```
extract_node 之后执行

条件判断:
  extraction is None 或 extraction.node_count == 0
    → 返回 "end"   → 直接跳到 END（不进入 validate）
  否则
    → 返回 "validate" → 进入 validate_node
```

**场景**：当文本内容无法抽取出有意义的实体时（如纯数字表格、无关文本），直接跳过后续流程。在编排器中会被标记为 `skipped_chunks`。

#### 9.3.2 `_should_retry_or_continue` — 三路分支路由

```
validate_node 之后执行

条件判断:
  校验未通过 且 retry_count < max_retries
    → 返回 "extract" → 回到 extract_node（自我修正循环）

  校验未通过 且 retry_count >= max_retries
    → 返回 "abort"   → 直接跳到 END（不写入脏数据）

  校验通过
    → 返回 "resolve" → 进入 resolve_node
```

**abort 路径的必要性（P1 修复）**：在原始设计中，重试耗尽后仍然会将质量很差的数据写入 Neo4j，导致图谱被脏数据污染。新增 abort 路径后，重试耗尽的 Chunk 会被标记为失败，不执行任何写入操作。

### 9.4 自我修正循环（Self-Correction Loop）

```
                    第 1 次
extract_node ─────────────────────▶ validate_node
  (初始抽取)                           │
                                       │ 校验失败
                                       │ issues: ["标签格式不合规: '农药'",
                                       │          "关系 source 不存在: '三唑酮'"]
                                       ▼
                    第 2 次          retry_count = 1
extract_node ◀─────────────────── last_validation_issues 注入 Prompt
  (修正抽取)                           │
  Prompt 中包含:                       │
  "⚠️ 上一轮存在以下问题:              ▼
   - 标签格式不合规: '农药'       validate_node
   - 关系 source 不存在: '三唑酮'     │
   请在本次输出中重点修正"             │ 校验通过!
                                       ▼
                                  resolve_node → write_node → END
```

**修正机制的关键点**：

1. `validate_node` 将校验失败的具体问题写入 `state["last_validation_issues"]`
2. `extract_node` 检测到 `retry_count > 0` 时，将 `previous_issues` 传入 Extractor
3. Extractor 调用 `build_self_correction_block(issues)` 构建修正提示块
4. 修正提示块被注入到 Prompt 的 `{self_correction_block}` 占位符中
5. LLM 在新的 Prompt 引导下重新抽取，针对性修正上一轮的问题

---

## 10. 实体消歧深入说明

### 10.1 v3 混合消歧架构

```
输入: Node 列表（来自 validate_node 清洗后的结果）

对每个 Node 执行以下流水线：

┌──────────────┐
│ Step 0: LRU  │    命中 → 直接返回映射结果
│   缓存快查   │──────────────────────────────▶ 输出
└──────┬───────┘
       │ 未命中
       ▼
┌──────────────┐
│ Step 1:      │    失败 → 保守视为新实体
│  Embedding   │──────────────────────────────▶ 输出
│  生成向量    │
└──────┬───────┘
       │ 成功
       ▼
┌──────────────┐
│ Step 2:      │    无结果 → 新实体 → 入库 Milvus
│ Milvus Top-1 │──────────────────────────────▶ 输出
│   向量召回   │
└──────┬───────┘
       │ 有结果 (score)
       ▼
┌──────────────────────────────────────────────┐
│ Step 3: 三段阈值分流                          │
│                                              │
│  score >= 0.95 (high)                        │
│    → Case A: 直接合并                        │───▶ 输出（合并）
│                                              │
│  score < 0.75 (low)                          │
│    → Case B: 新实体 → 入库 Milvus            │───▶ 输出（新建）
│                                              │
│  0.75 <= score < 0.95 (中间)                 │
│    → Case C: LLM 语义判别                    │
│      ┌──────────────────────┐                │
│      │ SYNONYM  → 合并      │───────────────▶│───▶ 输出（合并）
│      │ HIERARCHY → 新实体   │───────────────▶│───▶ 输出（新建）
│      │ DISTINCT  → 新实体   │───────────────▶│───▶ 输出（新建）
│      └──────────────────────┘                │
└──────────────────────────────────────────────┘
```

### 10.2 三段阈值分流策略

| 区间 | 相似度范围 | 决策 | 说明 |
|------|-----------|------|------|
| **高区** | `score >= high_threshold (0.95)` | 直接合并 | 向量极度相似，几乎可以确定是同一实体 |
| **低区** | `score < low_threshold (0.75)` | 直接新建 | 差异明显，可以确定是不同实体 |
| **模糊区** | `0.75 <= score < 0.95` | LLM 判别 | 无法仅凭向量确定，需要语义理解 |

**设计考量**：

- 高区直接合并可以节省大量 LLM Token 消耗（对于大批量处理非常重要）
- 低区直接新建可以避免不必要的 LLM 调用
- 模糊区是最需要语义理解的区间，交由 LLM 做精确判断

### 10.3 LLM 语义判别三分类

在模糊区间，系统会构造专门的 Prompt 调用 LLM 进行三分类判别：

| 分类 | 含义 | 动作 | 示例 |
|------|------|------|------|
| **SYNONYM** | 同义词，完全等价 | 合并 | "马铃薯" vs "土豆"、"番茄" vs "西红柿" |
| **HIERARCHY** | 层级/包含关系 | **不合并** | "红富士苹果"(Variety) vs "苹果"(Crop) |
| **DISTINCT** | 不同实体 | **不合并** | "尿素"(Fertilizer) vs "复合肥"(Fertilizer) |

**HIERARCHY 的关键意义**：如果仅判断「是否相同」，那么 "杂交水稻" 和 "水稻" 可能被合并（因为语义很相似）。但在知识图谱中，它们是上下位关系，合并会丢失粒度信息。三分类设计明确区分了这种情况。

**LLM Prompt 中的 Few-Shot 示例**：

```
- "马铃薯"(Crop) vs "土豆"(Crop) → SYNONYM
- "番茄"(Crop) vs "西红柿"(Crop) → SYNONYM
- "红富士苹果"(Variety) vs "苹果"(Crop) → HIERARCHY
- "水稻"(Crop) vs "杂交水稻"(Variety) → HIERARCHY
- "尿素"(Fertilizer) vs "复合肥"(Fertilizer) → DISTINCT
- "草地贪夜蛾"(Pest) vs "草地螟"(Pest) → DISTINCT
- "猪瘟"(Disease) vs "非洲猪瘟"(Disease) → HIERARCHY
- "多菌灵"(Pesticide) vs "甲基硫菌灵"(Pesticide) → DISTINCT
```

### 10.4 Milvus Collection Schema

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | `INT64` | 主键，自增 |
| `entity_name` | `VARCHAR(256)` | 实体名称 |
| `label` | `VARCHAR(128)` | 实体标签 |
| `vector` | `FLOAT_VECTOR(1024)` | 实体语义向量 |

索引配置：

- 类型：`IVF_FLAT`
- 度量：`IP`（内积，适用于归一化向量的余弦相似度）
- 聚类数（nlist）：`128`
- 搜索探测数（nprobe）：`16`

### 10.5 冷启动策略

**问题**：系统启动时 Milvus Collection 可能为空（无任何已知实体），导致所有实体都被判定为「新实体」，失去消歧能力。

**解决方案**：**边判定边入库**。每当一个实体被判定为「新实体」时（Case B 或 Case C 中的 HIERARCHY/DISTINCT），立即调用 `_insert_entity()` 将其名称、标签和向量写入 Milvus 并执行 `flush()`。这样，同一批次中后续出现的相似实体就能被检索到并正确合并。

```
Chunk 中有: [小麦, 小麦条锈病, 小麦白粉病, 麦子]

处理 "小麦":     Milvus 空 → 新实体 → 入库
处理 "小麦条锈病": Milvus 有 "小麦" → 低相似 → 新实体 → 入库
处理 "小麦白粉病": Milvus 有 "小麦", "小麦条锈病" → 低相似 → 新实体 → 入库
处理 "麦子":      Milvus 有 "小麦" → 高相似 → 合并为 "小麦"
```

### 10.6 降级行为

系统在各环节失败时均有保守的降级策略：

| 失败环节 | 降级行为 | 影响 |
|---------|---------|------|
| Milvus 连接失败 | `_milvus_available = False`，所有实体视为新实体 | 不执行任何消歧 |
| Embedding API 失败 | 跳过该实体的消歧，保留原始名称 | 仅影响当前实体 |
| Milvus 搜索无结果 | 视为新实体并入库 | 正常行为（Collection 可能为空） |
| Milvus 插入失败 | 记录日志，继续处理 | 后续实体可能无法匹配 |
| LLM 语义判别失败 | 保守返回 `DISTINCT`（不合并） | 宁可不合并也不错误合并 |
| LLM 返回非法 JSON | 保守返回 `DISTINCT` | 同上 |

**设计原则**：在不确定的情况下，**宁可不合并（保留冗余）也不错误合并（丢失信息）**。

### 10.7 调参建议

| 参数 | 保守（精确优先） | 均衡（推荐） | 激进（合并优先） |
|------|-----------------|-------------|-----------------|
| `high_threshold` | 0.98 | 0.95 | 0.90 |
| `low_threshold` | 0.85 | 0.75 | 0.65 |
| `llm_assisted` | true | true | false |
| `cache_size` | 2000 | 2000 | 5000 |

- 如果不确定，使用默认的均衡配置
- 如果图谱中出现大量重复实体，适当降低 `high_threshold`
- 如果出现错误合并（不同实体被合并），提高 `low_threshold`
- 如果 LLM Token 预算有限，设置 `llm_assisted: false`（仅使用向量阈值分流）

---

## 11. 输出说明

### 11.1 执行报告（report JSON）

每次运行完成后，系统会在 `output/` 目录下生成报告文件（如 `report_20250115_103000.json`）。

```json
{
  "start_time": "2025-01-15T10:30:00.000000",
  "input_path": "../TextProcessing_agent/output/chunks.jsonl",
  "resume": true,
  "total_chunks": 150,
  "processed_chunks": 148,
  "successful_chunks": 140,
  "failed_chunks": 5,
  "skipped_chunks": 3,
  "aborted_chunks": 2,
  "total_nodes_created": 1823,
  "total_rels_created": 2456,
  "errors": [
    {
      "chunk_id": "article_0012_chunk_003",
      "errors": ["校验重试耗尽，放弃写入"]
    },
    {
      "chunk_id": "article_0025_chunk_001",
      "errors": ["LLM 调用失败: timeout"]
    }
  ],
  "end_time": "2025-01-15T11:45:30.000000",
  "duration_seconds": 4530.0
}
```

**字段说明**：

| 字段 | 说明 |
|------|------|
| `total_chunks` | 待处理的 Chunk 总数（已排除断点续传中的已处理） |
| `processed_chunks` | 实际进入图执行的 Chunk 数（= successful + failed + skipped） |
| `successful_chunks` | 成功写入 Neo4j 的 Chunk 数 |
| `failed_chunks` | 失败的 Chunk 数（包括 abort + 写入失败 + 异常） |
| `skipped_chunks` | 空抽取跳过的 Chunk 数 |
| `aborted_chunks` | 校验重试耗尽被放弃的 Chunk 数（包含在 failed 中） |
| `total_nodes_created` | 总共新创建的实体节点数 |
| `total_rels_created` | 总共新创建的关系数 |
| `errors` | 失败 Chunk 的详细错误信息列表 |

### 11.2 进度文件（progress.json）

```json
{
  "processed_chunks": [
    "article_0001_chunk_000",
    "article_0001_chunk_001",
    "article_0001_chunk_002"
  ],
  "failed_chunks": [
    "article_0012_chunk_003"
  ],
  "last_updated": "2025-01-15T11:45:30.000000",
  "total_nodes_created": 1823,
  "total_rels_created": 2456
}
```

**断点续传原理**：

1. 运行时，`ChunkLoader.load_chunks()` 首先加载 `progress.json`
2. 获取 `processed_chunks` 集合（包括成功和跳过的）
3. 遍历 JSONL 时，跳过已在集合中的 Chunk
4. 每处理 `batch_size` 个 Chunk，调用 `save_progress()` 更新文件
5. 下次运行时自动从断点位置继续

**注意**：`failed_chunks` 中的 Chunk 不会被跳过，下次运行时会重新处理。如果想彻底跳过某个反复失败的 Chunk，需要手动将其添加到 `processed_chunks` 列表中。

### 11.3 Neo4j 数据结构

#### 节点标签

系统创建的节点分为两大类：

**业务实体节点**（标签由 LLM 动态生成或映射）：

```
(:Crop {name, properties..., created_at, updated_at})
(:Disease {name, properties..., created_at, updated_at})
(:Pesticide {name, properties..., created_at, updated_at})
(:Livestock {name, properties..., created_at, updated_at})
(:Machinery {name, properties..., created_at, updated_at})
... (开放式本体，不限于上述类型)
```

**溯源节点**：

```
(:Source {chunk_id, article_id, title, url, created_at, updated_at})
```

#### 关系类型

**业务关系**（由 LLM 动态生成或映射）：

```
(:Pesticide)-[:TREATS]->(:Disease)
(:Disease)-[:AFFECTS]->(:Crop)
(:Feed)-[:FED_TO]->(:Livestock)
(:Vaccine)-[:VACCINATED_FOR]->(:Livestock)
(:Equipment)-[:EQUIPPED_ON]->(:Machinery)
... (开放式本体)
```

**溯源关系**：

```
(:Entity)-[:MENTIONED_IN]->(:Source)
```

所有节点和关系都带有 `created_at` 和 `updated_at` 属性（Neo4j `datetime` 类型），用于追踪数据的创建和最后更新时间。

#### Cypher 查询示例

```cypher
-- 查看知识图谱概览
MATCH (n) RETURN labels(n) as type, count(*) as count ORDER BY count DESC

-- 查看所有作物及其病害
MATCH (d:Disease)-[:AFFECTS]->(c:Crop) RETURN c.name, d.name

-- 查看某个实体的完整上下文
MATCH (n {name: "小麦"})-[r]-(m) RETURN n, r, m

-- 查看数据溯源
MATCH (n {name: "三唑酮"})-[:MENTIONED_IN]->(s:Source) RETURN s.title, s.url, s.chunk_id
```

---

## 12. 安全机制

### 12.1 Cypher 注入防护

所有动态拼接到 Cypher 查询中的标签和关系类型都必须通过预编译正则校验：

```python
LABEL_PATTERN = re.compile(r'^[A-Z][a-zA-Z0-9]*$')      # PascalCase
RELATION_PATTERN = re.compile(r'^[A-Z][A-Z0-9_]*$')      # UPPER_SNAKE_CASE
```

- `sanitize_label(label)` — 校验标签，不合规抛出 `ValueError`
- `sanitize_relation_type(rel_type)` — 校验关系类型，不合规抛出 `ValueError`

**防护原理**：Cypher 中的标签和关系类型无法使用参数化查询（`$param`），只能通过字符串拼接。因此必须在拼接前严格校验，确保只包含安全字符。属性值（name、properties 等）则通过参数化查询传递，天然防注入。

### 12.2 MERGE 幂等写入

所有写入操作都使用 `MERGE` 而非 `CREATE`：

- 相同 `chunk_id` 的 Source 节点不会重复创建
- 相同 `name` + 标签的实体节点不会重复创建
- 相同三元组的关系不会重复创建
- `ON CREATE SET` 设置初始属性，`ON MATCH SET` 仅更新时间戳和属性

这意味着即使对同一个 Chunk 重复处理，也不会产生脏数据或重复数据。

### 12.3 配置验证

`Settings.validate()` 在启动时执行以下校验：

1. `LLM_API_KEY` 是否为空
2. `NEO4J_URI` 是否为空
3. 消歧阈值是否满足 `0 ≤ low_threshold < high_threshold ≤ 1`
4. Milvus `embedding_dimension` 是否与 Embedding `dimension` 一致

任一校验失败会记录错误并返回 `False`，CLI 入口会退出（`sys.exit(1)`）。

---

## 13. 设计决策与注意事项

### 13.1 Schema 缓存的线程安全限制

Schema 缓存存储在 `_make_nodes()` 工厂函数的闭包字典中。这种设计简洁高效，但不支持并发访问。如果未来将多个 Chunk 的处理改为并发模式（如 `asyncio.gather`），需要将缓存替换为 `asyncio.Lock` 保护的字典或使用其他并发安全的数据结构。

### 13.2 AgentState.errors 的追加式归约

`errors: Annotated[list, operator.add]` 是 LangGraph 的 reducer 语义。当多个节点向 `errors` 写入新列表时，LangGraph 会自动执行列表拼接（而非覆盖）。这确保了整个执行链中所有节点产生的错误都被完整保留。但需要注意，每次写入 `errors` 时应该传递一个**列表**（即使只有一条错误也应该是 `["错误信息"]`），否则 `operator.add` 的行为可能不符合预期。

### 13.3 存活率阈值的意义

默认存活率阈值为 30%（`_DEFAULT_SURVIVAL_RATE_THRESHOLD = 0.3`）。这意味着如果 LLM 抽取的实体中有超过 70% 被清洗规则移除，说明 LLM 的输出质量太差，需要重试。这个阈值的设置考虑了以下因素：

- 太高（如 80%）：LLM 稍有格式问题就会触发重试，浪费 Token
- 太低（如 10%）：允许大量低质量数据通过，污染图谱
- 30% 是一个经验性的平衡点，在大多数场景下表现良好

### 13.4 abort 路径的必要性

在 v1 版本中，即使重试耗尽，系统仍然会将质量很差的数据（可能只有寥寥几个格式勉强合格的节点）写入 Neo4j。这些脏数据会：

1. 引入错误的实体和关系
2. 干扰后续的实体消歧（缓存和 Milvus 中会留下错误条目）
3. 增加人工审核的成本

v2 新增的 abort 路径确保了重试耗尽的 Chunk 不会执行任何写入操作，从源头杜绝了脏数据进入图谱。

### 13.5 开放式本体设计

系统采用开放式本体设计，实体标签和关系类型均为 `str`，不预定义固定的枚举。这意味着：

- **优点**：LLM 可以根据文本内容动态创建新的实体类型和关系类型，无需修改代码
- **缺点**：可能出现标签碎片化（如 `Crop` 和 `Plant` 并存，`TREATS` 和 `CURES` 并存）
- **缓解**：通过 Schema 对齐（`to_prompt_context()`）和标签映射（`label_mapping`）引导 LLM 优先复用已有类型

### 13.6 Embedding 文本的组合策略

在 `EntityResolver` 中，生成 Embedding 时使用的文本不是单纯的实体名称，而是 `"实体名 [标签]"` 的组合形式（如 `"小麦 [Crop]"`）。这样做的原因是：

- 单纯的名称可能有歧义（如 "苹果" 可能是水果也可能是公司）
- 加上标签可以提供类型约束，提升语义区分度
- 在农业领域尤为重要（如 "玉米" 作为 Crop 和 "玉米" 作为 Feed 的区别）

---

## 14. 扩展指南

### 14.1 添加新的实体标签映射

在 `kg_config.yaml` 的 `label_mapping` 中添加新的中文→英文映射：

```yaml
label_mapping:
  # 新增映射
  菌类: "Fungi"
  微生物: "Microorganism"
  有机肥: "OrganicFertilizer"
```

映射会在 `ExtractionValidator._normalize_label()` 中被使用。如果 LLM 输出了中文标签 "菌类"，会自动转换为 "Fungi"。

### 14.2 添加新的关系类型映射

在 `kg_config.yaml` 的 `relation_mapping` 中添加：

```yaml
relation_mapping:
  # 新增映射
  寄生于: "PARASITIZES"
  共生于: "SYMBIOTIC_WITH"
  分解: "DECOMPOSES"
```

### 14.3 新增 Few-Shot 示例

在 `prompts.py` 的 `FEW_SHOT_EXAMPLES` 列表中添加新示例：

```python
FEW_SHOT_EXAMPLES.append({
    "id": 4,
    "type": "水产养殖——鱼类饲养管理",
    "text": "草鱼养殖池塘水温应保持在...",
    "output": {
        "entities": [...],
        "relationships": [...]
    }
})
```

同时将 `kg_config.yaml` 中的 `few_shot_count` 增加到 4。

### 14.4 切换 LLM 模型

只需修改环境变量或 YAML 配置：

```bash
# 使用 OpenAI GPT-4
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-xxxxx
LLM_MODEL_NAME=gpt-4o
```

系统使用 OpenAI 兼容接口，任何支持该接口的 LLM 服务（如 DashScope、OpenRouter、vLLM、Ollama 等）都可以直接接入。

### 14.5 从串行改为并发处理

当前的编排器采用逐个 Chunk 串行处理。如果要改为并发处理，需要注意以下问题：

1. **Schema 缓存**：需要替换为 `asyncio.Lock` 保护的共享字典
2. **Milvus 插入/查询**：需要确保并发安全（pymilvus 的 Collection 对象支持并发读，但写入需要注意 flush 时机）
3. **LRU 缓存**：需要替换为线程安全的实现
4. **进度保存**：需要原子化写入，避免竞态条件
5. **Neo4j 连接池**：已支持并发（`max_connection_pool_size` 控制）

建议使用 `asyncio.Semaphore` 控制并发度，并对共享资源加锁。

---

## 15. 常见问题（FAQ）

**Q1：LLM 调用超时怎么办？**

调整 `.env` 中的 `LLM_TIMEOUT` 值（默认 60 秒）。如果使用较大的模型或网络较慢，建议设为 120 或更高。同时检查 LLM 服务是否正常、网络连接是否稳定。

**Q2：Milvus 不可用会怎样？**

系统会自动降级运行。`EntityResolver.initialize_milvus()` 连接失败时会将 `_milvus_available` 设为 `False`，之后所有实体都被视为新实体，不执行任何消歧。系统仍然可以正常抽取和写入，只是可能出现重复实体。

**Q3：如何重新处理失败的 Chunk？**

直接重新运行即可。`progress.json` 中的 `failed_chunks` 列表中的 Chunk **不会被跳过**，下次运行时会自动重新处理。

**Q4：如何清空进度从头开始？**

使用 `--no-resume` 参数：

```bash
python executor.py --input data.jsonl --no-resume
```

或者直接删除 `output/progress.json` 文件。

**Q5：如何查看详细调试日志？**

使用 `--verbose` 参数启用 DEBUG 级别日志：

```bash
python executor.py --input data.jsonl --verbose
```

日志会同时输出到控制台和 `logs/kg_building_YYYYMMDD.log` 文件。

**Q6：Neo4j 中出现大量重复实体怎么办？**

可能原因及解决方案：

1. **实体消歧未启用**：确认 `entity_resolution.enabled: true`
2. **Milvus 不可用**：确认 Milvus 服务正常运行
3. **阈值过高**：适当降低 `high_threshold`（如从 0.95 降到 0.90）
4. **标签映射不完整**：检查 LLM 是否输出了不一致的标签（如 "Crop" 和 "Plant" 并存），补充 `label_mapping`

也可以在 Neo4j 中手动合并重复节点：

```cypher
-- 查找可能的重复节点
MATCH (a:Crop), (b:Crop)
WHERE a.name CONTAINS b.name AND a <> b
RETURN a.name, b.name
```

**Q7：如何只处理某几篇文章？**

使用 `--articles` 参数指定 article_id：

```bash
python executor.py --input data.jsonl --articles article_0001 article_0002
```

**Q8：系统对 JSONL 中的一行解析失败会怎样？**

`ChunkLoader.load_chunks()` 对每行 JSONL 做独立的 `try/except`。解析失败的行会被跳过并记录警告日志（`解析第 N 行失败: 具体错误`），不影响其他行的处理。

**Q9：如何将系统接入其他领域（非农业）？**

1. 修改 `prompts.py` 中的 `SYSTEM_PROMPT`，更换领域描述
2. 替换 `FEW_SHOT_EXAMPLES` 为新领域的示例
3. 更新 `kg_config.yaml` 中的 `label_mapping` 和 `relation_mapping`
4. 更新 `COMMON_ENTITY_LABELS` 和 `COMMON_RELATION_TYPES`
5. 如果使用 LLM 消歧，更新 `_SEMANTIC_JUDGE_USER_PROMPT` 中的 Few-Shot 示例

系统的核心架构（LangGraph 工作流、校验清洗、向量消歧、Neo4j 写入）是**领域无关**的，只需更换 Prompt 和映射配置即可适配新领域。

---

## 许可证

[请在此处添加项目许可证信息]

---

> 本文档基于项目代码 v3（向量消歧升级版）编写，最后更新时间：2025 年。
