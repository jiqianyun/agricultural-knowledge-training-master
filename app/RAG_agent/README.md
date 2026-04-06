# 🌾 农业知识 RAG Agent — 详细技术文档

## 目录

1. [项目概述](#1-项目概述)
2. [系统架构](#2-系统架构)
3. [核心流程详解](#3-核心流程详解)
4. [文件结构与功能说明](#4-文件结构与功能说明)
5. [状态数据结构详解](#5-状态数据结构详解)
6. [节点逻辑详解](#6-节点逻辑详解)
7. [工具集详解](#7-工具集详解)
8. [提示词模板详解](#8-提示词模板详解)
9. [Schema 数据校验详解](#9-schema-数据校验详解)
10. [环境变量与配置](#10-环境变量与配置)
11. [安装与启动指南](#11-安装与启动指南)
12. [运行模式说明](#12-运行模式说明)
13. [日志系统](#13-日志系统)
14. [常见问题与排错](#14-常见问题与排错)

---

## 1. 项目概述

本项目是一个基于 **LangGraph** 构建的 **Plan-Execute-Reflect** 模式的农业知识智能问答系统（RAG Agent）。系统面向农户群体，提供三大核心能力：

- **智能问答（QA）**：农户提出农业技术问题（病虫害防治、种植技术、施肥方案等），系统检索多源知识库后生成个性化回答。
- **知识刷题（Quiz）**：根据知识领域自动出题，支持选择题、判断题、填空题、简答题四种题型。
- **自动评分（Grading）**：对农户提交的答案进行 LLM 自动评分，客观题精确判分，主观题按要点评分。

### 技术栈

| 组件 | 技术选型 | 用途 |
|------|----------|------|
| 状态机框架 | LangGraph | 定义节点、边、条件路由，管理状态流转 |
| 大语言模型 | ChatOpenAI（兼容 DashScope 等） | 意图分析、回答生成、出题、评分、反思 |
| 向量数据库 | Milvus | 语义检索农业知识文档 |
| 图数据库 | Neo4j | 知识图谱实体与关系检索 |
| 关系型数据库 | PostgreSQL | 农户画像信息存储 |
| 向量化模型 | DashScope text-embedding-v3 | 查询文本向量化 |
| 数据校验 | Pydantic v2 | LLM 输出结构化约束 |

---

## 2. 系统架构

### 2.1 整体拓扑

系统采用 **有向状态图（StateGraph）** 组织各节点，支持条件分支、循环重试和并行执行。整体流转拓扑如下：

```
                          START
                            │
                            ▼
                      ┌──────────┐
                      │ Planner  │   ← 分析意图，生成执行计划
                      └────┬─────┘
                           │
              ┌────────────┴────────────┐
              │ (mode != grading)       │ (mode == grading)
              ▼                         ▼
        ┌──────────┐             ┌──────────┐
        │ Executor │ ◄─┐        │  Grader  │ ──▶ END
        └────┬─────┘   │        └──────────┘
             │         │
             ├─ 有待执行步骤 → 循环回 Executor
             │
             ▼ (全部完成)
        ┌──────────┐
        │Generator │ ◄──┐
        └────┬─────┘    │
             │          │
             ▼          │
        ┌──────────┐   │
        │Reflector │   │
        └────┬─────┘   │
             │         │
             ├─ 不满意 & 可重试 → 循环回 Generator
             │
             ▼ (满意 或 超过重试上限)
            END
```

### 2.2 数据流动方向

所有节点共享同一份 `AgentState` 字典。数据在节点之间通过状态传递，每个节点可读取任意字段、写入指定字段：

```
Planner ──写入──▶ plan, mode, query, current_step
    │
    ▼
Executor ──写入──▶ user_profile, vector_results, graph_results,
    │              extracted_keywords, merged_context
    ▼
Generator ──写入──▶ answer / quiz_data, messages
    │
    ▼
Reflector ──写入──▶ reflection
    │
    ▼ (如不满意)
Generator ──读取 reflection，注入改进建议后重新生成
```

---

## 3. 核心流程详解

### 3.1 QA 问答流程

1. **用户输入**：农户发送一条农业技术问题，如"我的鸡不吃东西，不下蛋，怎么治？"
2. **Planner 规划**：LLM 分析意图，判定 `mode=qa`，生成多步执行计划（通常包括 `fetch_profile` → `search_vector` → `search_graph` → `generate` → `reflect`）。
3. **Executor 执行**：
   - 调用 PostgreSQL 获取农户画像（地区、作物、薄弱知识点等）。
   - 调用 Milvus 进行语义向量检索，获取 Top-K 相关知识文档。
   - 使用 LLM 从问题中提取关键词，然后调用 Neo4j 进行知识图谱检索。
   - 支持**并行执行**：无依赖关系的步骤可同时运行。
   - 支持**循环执行**：如果仍有 pending 步骤，路由回 Executor 继续。
4. **Generator 生成**：将农户画像、向量检索结果、图谱检索结果合并为上下文，LLM 生成个性化回答。
5. **Reflector 反思**：LLM 从"个性化、准确性、完整性、实用性"四个维度评估回答质量。
   - 如满意 → 结束。
   - 如不满意且未超过重试上限（默认 2 次） → 将问题和改进建议注入 Generator 重新生成。
   - 如超过重试上限 → 使用当前结果结束。

### 3.2 Quiz 出题流程

1. **用户输入**：如"给我出几道关于病虫害防治的题"。
2. **Planner 规划**：判定 `mode=quiz`，生成计划（含检索 + 出题 + 反思）。
3. **Executor 执行**：同 QA 流程，检索相关知识作为出题素材。
4. **Generator 出题**：LLM 根据知识内容生成 5 道题目（JSON 格式），包含选择/判断/填空/简答四种题型，按 easy 40% / medium 40% / hard 20% 的难度分布。如果农户画像中有薄弱知识点，优先针对薄弱点出题。
5. **Reflector 反思**：检查题目 JSON 格式是否合法、字段是否完整、答案是否在选项中等。

### 3.3 Grading 评分流程

1. **用户提交答案**：附带之前生成的题目数据和用户作答。
2. **Planner 规划**：判定 `mode=grading`，路由直接跳转到 Grader 节点（跳过 Executor 和 Generator）。
3. **Grader 评分**：逐题调用 LLM 评分：
   - 客观题（选择/判断/填空）：完全正确 10 分，错误 0 分，填空允许近义词。
   - 主观题（简答）：满分 10 分，按要点给分。
4. **输出评分报告**：包含总分、正确率、每题的得分与反馈。

### 3.4 条件路由逻辑

系统中定义了三个条件路由函数，控制节点之间的跳转：

**`route_after_plan`**：Planner 之后根据 `mode` 决定走向。若 `mode == "grading"` 则直接去 Grader 节点，否则进入 Executor。

**`route_after_execute`**：Executor 之后检查 plan 中是否还有 `pending` 状态的可执行步骤（`fetch_profile` / `search_vector` / `search_graph`）。有则循环回 Executor，否则进入 Generator。

**`route_after_reflect`**：Reflector 之后根据反思结果决定是结束还是重试。满意则结束；不满意但未超过 `max_retries`（默认 2）则回 Generator 重新生成；超过重试上限则强制结束。

---

## 4. 文件结构与功能说明

```
项目根目录/
├── app/
│   └── RAG_agent/
│       ├── __init__.py
│       ├── graph.py       ← 状态图定义：节点注册、边连接、条件路由、编译
│       ├── state.py       ← AgentState 核心状态定义 + 嵌套数据模型
│       ├── nodes.py       ← 五个节点的具体实现逻辑
│       ├── tools.py       ← 三个检索工具：PostgreSQL / Milvus / Neo4j
│       ├── prompts.py     ← 所有 LLM System Prompt 模板
│       └── schemas.py     ← Pydantic Schema，用于 LLM 结构化输出约束
├── main.py                ← 入口文件：测试 QA 和 Quiz 模式
├── .env                   ← 环境变量配置（数据库连接、API Key 等）
└── README.md              ← 本文件
```

### 4.1 `graph.py` — 状态图定义与编译

**核心职责**：定义 LangGraph 的 `StateGraph`，注册所有节点和边，编译为可执行的图实例。

**关键内容**：

- **三个路由函数**（`route_after_plan`、`route_after_execute`、`route_after_reflect`）：决定图中的条件分支走向。
- **`build_rag_agent_graph()`**：构建并编译图的核心函数。注册 5 个节点（planner、executor、generator、reflector、grader），设置起始边（START → planner），以及各节点之间的固定边和条件边。使用 `MemorySaver` 作为 checkpointer 实现会话记忆。
- **`rag_agent`**：模块级全局实例，项目启动时即编译好的图对象。
- **三个便捷入口函数**：
  - `run_qa(question, farmer_id, thread_id)` — 问答模式，返回 `str`（回答文本）。
  - `run_quiz(category, farmer_id, thread_id)` — 出题模式，返回 `dict`（QuizData）。
  - `run_grading(quiz_data_dict, user_answers, thread_id)` — 评分模式，返回 `dict`（含分数的 QuizData）。

### 4.2 `state.py` — 状态定义

**核心职责**：定义 `AgentState`（TypedDict）以及所有嵌套的 Pydantic 数据模型。

**`AgentState` 字段一览**：

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `messages` | `Annotated[list[BaseMessage], add_messages]` | 核心消息流，使用 `add_messages` reducer 自动追加 |
| `mode` | `Literal["qa", "quiz", "grading"]` | 当前运行模式 |
| `plan` | `list[PlanStep]` | 执行计划步骤列表 |
| `current_step` | `int` | 当前执行到的步骤索引 |
| `query` | `str` | 用户原始查询文本 |
| `extracted_keywords` | `list[str]` | LLM 从问题中提取的关键词（用于图谱检索） |
| `vector_results` | `list[str]` | Milvus 向量检索返回的 Top-K 文档 |
| `graph_results` | `list[dict]` | Neo4j 知识图谱检索结果（实体 + 关系） |
| `merged_context` | `str` | 合并后的完整检索上下文 |
| `user_profile` | `Optional[UserProfile]` | 农户画像信息 |
| `farmer_id` | `str` | 农户 ID |
| `answer` | `str` | 生成的最终回答文本 |
| `quiz_data` | `Optional[QuizData]` | 刷题模块的完整数据 |
| `reflection` | `Optional[ReflectionResult]` | 反思节点输出 |
| `error` | `Optional[str]` | 错误信息 |

**嵌套数据模型**：

- **`PlanStep`**：执行计划中的单个步骤，包含 `step_id`、`action`（动作名称）、`description`、`depends_on`（依赖步骤 ID）和 `status`（pending / running / done / failed）。
- **`UserProfile`**：农户画像，包含 `farmer_id`、`name`、`region`（地区）、`crops`（作物列表）、`growth_stage`（生长阶段）、`soil_type`（土壤类型）、`recent_issues`（近期问题）、`weak_topics`（薄弱知识点）。
- **`QuizQuestion`**：单道题目，含 `type`（choice / true_false / fill / short）、`stem`（题干）、`options`、`correct_answer`、`analysis`（解析）、`difficulty`、`knowledge_point`。
- **`QuizData`**：完整刷题数据，含 `category`（分类）、`questions`（题目列表）、`user_answers`、`scores`、`total_score`。
- **`ReflectionResult`**：反思输出，含 `is_satisfactory`（是否满意）、`issues`（问题列表）、`suggestions`（改进建议）、`retry_count`（已重试次数）、`max_retries`（最大重试次数，默认 2）。

### 4.3 `nodes.py` — 节点逻辑实现

**核心职责**：实现图中 5 个节点的具体逻辑。每个节点函数接收 `AgentState`，返回需要更新的字段字典。

包含以下节点函数和辅助函数：

- `planner_node` — 计划节点
- `executor_node` — 执行节点
- `generator_node` — 生成节点（内部分派到 `_gen_qa` 或 `_gen_quiz`）
- `reflector_node` — 反思节点
- `quiz_grader_node` — 评分节点
- `_extract_keywords(query)` — 辅助：LLM 关键词提取
- `_build_reflection_feedback(state)` — 辅助：构建反思反馈注入文本
- `_format_graph_context(graph_results)` — 辅助：格式化图谱结果为可读文本

### 4.4 `tools.py` — 检索工具集

**核心职责**：封装三个外部数据源的检索工具，使用 `@tool` 装饰器注册为 LangChain 工具。

- **`fetch_farmer_profile(farmer_id)`** — 查询 PostgreSQL（关联 `farmer_basic`、`farmer_production`、`farmer_profile_result` 三张表），返回农户画像字典。
- **`search_vector_db(query, top_k, category_filter)`** — 调用 Milvus 向量检索，使用 DashScope Embedding 将查询文本向量化后进行 Inner Product 搜索，返回 Top-K 文档列表。
- **`search_knowledge_graph(query, keywords, entity_types, max_depth, limit)`** — 调用 Neo4j 图数据库，支持多关键词 OR 匹配、双向 CONTAINS（关键词包含实体名 OR 实体名包含关键词）、大小写不敏感，返回实体和关系列表。

另外包含 `DashScopeEmbeddingWrapper` 类，封装阿里云 DashScope text-embedding-v3 接口，提供 `embed_query` 和 `embed_documents` 方法。

### 4.5 `prompts.py` — 提示词模板

**核心职责**：集中管理所有 LLM System Prompt，通过 `.format()` 插入动态参数。

包含 6 个模板（详见第 8 节）。

### 4.6 `schemas.py` — 数据校验 Schema

**核心职责**：定义 Pydantic 模型，配合 `ChatOpenAI.with_structured_output()` 使用，确保 LLM 输出严格符合 JSON Schema。

包含多种防御性校验器（详见第 9 节）。

### 4.7 `main.py` — 入口文件

**核心职责**：作为测试入口，演示如何调用 QA 和 Quiz 两种模式。

配置日志格式，降低第三方库日志级别，导入编译好的图实例 `rag_agent`，提供 `run_consultant_mode()` 和 `run_examiner_mode()` 两个异步测试函数。

---

## 5. 状态数据结构详解

### 5.1 消息流的 `add_messages` Reducer

`messages` 字段使用 `Annotated[list[BaseMessage], add_messages]`，这是 LangGraph 的消息追加机制。当节点返回 `{"messages": [AIMessage(content="...")]}`时，新消息会**追加**到已有消息列表中，而不是覆盖。这确保了完整的对话历史被保留。

### 5.2 PlanStep 的状态机

每个 `PlanStep` 有四种状态：

```
pending ──▶ running ──▶ done
                  └──▶ failed
```

Executor 节点在执行前将步骤标记为 `running`，成功后标记为 `done`，异常时标记为 `failed`。`route_after_execute` 路由函数只关注 `pending` 状态的步骤来决定是否需要继续执行。

### 5.3 并行执行的依赖机制

`PlanStep.depends_on` 字段是一个整数列表，表示该步骤依赖哪些步骤先完成。Executor 节点在每次执行时会：

1. 收集所有 `status == "done"` 的步骤 ID（`done_ids`）。
2. 筛选所有 `status == "pending"` 且 `depends_on` 中的所有 ID 都在 `done_ids` 中的步骤。
3. 按顺序执行这些可运行的步骤。

典型的计划中，`fetch_profile`、`search_vector`、`search_graph` 三个步骤的 `depends_on` 为空列表，因此它们可以在同一轮 Executor 中全部执行。

---

## 6. 节点逻辑详解

### 6.1 Planner 节点

**输入**：`messages`（取最后一条消息作为用户查询）

**输出**：`plan`、`mode`、`query`、`current_step`

**逻辑**：

1. 提取用户最后一条消息的文本内容。
2. 使用 `llm_structured.with_structured_output(ExecutionPlan)` 调用 LLM，传入 `PLANNER_SYSTEM_PROMPT` 和用户输入。
3. LLM 返回结构化的 `ExecutionPlan`，包含 `mode`（qa / quiz / grading）、`reasoning`（推理过程）和 `plan`（步骤列表）。
4. 将返回的步骤转换为 `PlanStep` 对象，所有步骤初始状态为 `pending`。

### 6.2 Executor 节点

**输入**：`plan`、`current_step`、`query`、`farmer_id`、`user_profile`、`vector_results`、`graph_results`、`extracted_keywords`

**输出**：`user_profile`、`vector_results`、`graph_results`、`extracted_keywords`、`merged_context`、`current_step`、`plan`

**逻辑**：

1. 筛选出当前可执行的步骤（`pending` 状态 + 依赖全部完成 + 动作为三种检索之一）。
2. 对每个可执行步骤：
   - `fetch_profile`：调用 `fetch_farmer_profile` 工具，传入 `farmer_id`，返回农户画像。
   - `search_vector`：构建增强查询（拼接 region + crops + 原始 query），调用 `search_vector_db` 获取 Top-5 文档。
   - `search_graph`：先检查 `extracted_keywords` 是否已有，若无则调用 `_extract_keywords` 用 LLM 提取关键词；然后调用 `search_knowledge_graph` 传入关键词列表进行图谱检索。
3. 执行完毕后，将向量检索结果和图谱检索结果合并为 `merged_context` 文本。

### 6.3 Generator 节点

根据 `mode` 分派到不同的生成逻辑。

**QA 模式（`_gen_qa`）**：

1. 从 `user_profile` 中提取地区、作物、生长阶段、薄弱知识点等信息。
2. 调用 `_format_graph_context` 将图谱结果格式化为可读文本。
3. 如果是重试（`reflection` 存在且不满意），调用 `_build_reflection_feedback` 生成反馈文本，注入到 prompt 中。
4. 使用 `QA_GENERATOR_SYSTEM_PROMPT` 模板填充所有参数，调用 LLM 生成回答。
5. 返回 `answer`、更新后的 `plan`、新的 `AIMessage`。

**Quiz 模式（`_gen_quiz`）**：

1. 获取检索上下文和农户薄弱知识点信息。
2. 同样支持重试时注入反思反馈。
3. 使用 `QUIZ_GENERATOR_SYSTEM_PROMPT` 模板，通过 `with_structured_output(QuizGenerationOutput)` 调用 LLM，确保输出为严格的 JSON 格式。
4. 将生成的题目存入 `quiz_data.questions`，生成展示文本存入 `answer`。

### 6.4 Reflector 节点

**输入**：`mode`、`answer`、`quiz_data`、`user_profile`、`query`、`reflection`

**输出**：`reflection`、`plan`

**逻辑**：

1. 获取当前的 `ReflectionResult`（如果是首次反思，创建默认实例）。
2. 根据 `mode` 选择不同的 prompt 模板（`REFLECTOR_QA_PROMPT` 或 `REFLECTOR_QUIZ_PROMPT`）。
3. 使用 `with_structured_output(ReflectionOutput)` 调用 LLM 进行质量评估。
4. 构建新的 `ReflectionResult`，如果不满意则 `retry_count + 1`。
5. `route_after_reflect` 根据 `is_satisfactory` 和 `retry_count` 决定是结束还是回到 Generator。

### 6.5 Quiz Grader 节点

**输入**：`quiz_data`（含 `questions` 和 `user_answers`）

**输出**：`quiz_data`（更新 `scores` 和 `total_score`）、`answer`、`messages`

**逻辑**：

1. 遍历每道题目，取出对应的用户答案。
2. 未作答的题目直接给 0 分。
3. 对每道已作答的题，使用 `GRADER_SYSTEM_PROMPT` 模板 + `with_structured_output(GradingResult)` 调用 LLM 评分。
4. 汇总所有得分，计算总分和正确率，生成评分报告文本。

---

## 7. 工具集详解

### 7.1 PostgreSQL 农户画像查询

```python
fetch_farmer_profile(farmer_id: str) -> dict
```

**功能**：根据 `farmer_id` 联合查询三张表：

| 表名 | 字段 | 说明 |
|------|------|------|
| `farmer_basic` | farmer_id, name, region | 基本信息 |
| `farmer_production` | main_crops | 主要作物 |
| `farmer_profile_result` | weaknesses, experience_level | 画像分析结果 |

**返回**：包含 `farmer_id`、`name`、`region`、`crops`、`weak_topics` 等字段的字典。查询失败或未找到时返回默认画像（所有字段为"未知"或空列表）。

### 7.2 Milvus 向量检索

```python
search_vector_db(query: str, top_k: int = 5, category_filter: Optional[str] = None) -> List[str]
```

**功能**：对 `agri_knowledge` 集合进行语义检索。

**流程**：

1. 使用 `DashScopeEmbeddingWrapper.embed_query()` 将查询文本向量化。
2. 使用 Inner Product（IP）相似度度量进行搜索。
3. 返回格式为 `[ArticleID: xxx | 相似度: 0.xxxx]\n<文档内容>` 的字符串列表。

**参数说明**：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `query` | — | 查询文本（不可为空） |
| `top_k` | 5 | 返回的最相似文档数量 |
| `category_filter` | None | 分类过滤（当前代码未实际使用） |

**Milvus 集合字段**：`embedding`（向量字段）、`text`（文档内容）、`article_id`（文章 ID）、`chunk_index`（分块索引）。

### 7.3 Neo4j 知识图谱检索

```python
search_knowledge_graph(
    query: str,
    keywords: Optional[List[str]] = None,
    entity_types: Optional[List[str]] = None,
    max_depth: int = 2,
    limit: int = 10
) -> List[Dict[str, Any]]
```

**功能**：在知识图谱中搜索相关实体和关系。

**搜索策略**：

1. 优先使用 LLM 提取的 `keywords` 列表；如果为空，则对 `query` 进行简单分词（按标点和空格拆分，保留长度 ≥ 2 的词）；最终 fallback 为整个 `query`。
2. 对每个关键词执行两次 Cypher 查询：
   - **实体查询**：使用 `COALESCE(n.name, n.title, '')` 兼容不同类型节点，双向 `CONTAINS` + `toLower()` 忽略大小写。
   - **关系查询**：基于匹配到的实体，沿关系路径扩展 1 到 `max_depth` 跳。
3. 使用 `seen_entities` 和 `seen_relations` 集合去重。

**参数说明**：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `query` | — | 原始查询（fallback 用） |
| `keywords` | None | LLM 提取的关键词列表 |
| `entity_types` | None | 限定实体标签（如 `["Disease", "Animal"]`） |
| `max_depth` | 2 | 关系路径最大深度 |
| `limit` | 10 | 总返回上限，按关键词数量均分 |

**返回格式**：

```python
[
    {"type": "entity", "name": "新城疫", "labels": ["Disease"], "desc": ""},
    {"type": "relation", "source": "鸡", "relations": ["易感染"], "target": "新城疫", "target_types": ["Disease"]}
]
```

### 7.4 DashScopeEmbeddingWrapper

封装阿里云 DashScope 兼容 OpenAI 格式的 Embedding API，用于替代 `langchain_openai.OpenAIEmbeddings`：

| 方法 | 说明 |
|------|------|
| `embed_query(text)` | 单条文本向量化 |
| `embed_documents(texts)` | 批量文本向量化 |

API 端点默认为 `https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings`。

---

## 8. 提示词模板详解

### 8.1 PLANNER_SYSTEM_PROMPT

**用途**：Planner 节点使用，分析用户意图并生成执行计划。

**核心要素**：

- 列出 5 种可用动作：`fetch_profile`、`search_vector`、`search_graph`、`generate`、`reflect`。
- 定义 3 种模式判断标准：`qa`（农业技术提问）、`quiz`（要求出题/刷题）、`grading`（提交答案需要评分）。
- 提供 JSON 输出格式示例。
- 说明 `depends_on` 为空表示可并行执行。

### 8.2 KEYWORD_EXTRACTION_PROMPT

**用途**：从用户问题中提取用于知识图谱检索的关键词。

**提取规则**：提取具体实体名称（动物名、植物名、疾病名、药品名、症状等），每个关键词 1-4 个字，同时推理可能相关的专业术语。

### 8.3 QA_GENERATOR_SYSTEM_PROMPT

**用途**：QA 模式下生成个性化回答。

**模板参数**（通过 `.format()` 填充）：

| 参数 | 说明 |
|------|------|
| `{user_profile}` | 农户画像摘要 |
| `{vector_context}` | 向量检索文档 |
| `{graph_context}` | 知识图谱信息 |
| `{region}` | 地区 |
| `{crops}` | 作物/养殖品种 |
| `{growth_stage}` | 生长阶段 |
| `{weak_topics}` | 薄弱知识点 |
| `{reflection_feedback}` | 反思反馈（重试时注入） |

**回答要求**：个性化（明确提及地区、作物等）、有依据、实用性强、包含安全提示、结构清晰。

### 8.4 QUIZ_GENERATOR_SYSTEM_PROMPT

**用途**：Quiz 模式下生成题目。

**模板参数**：`{knowledge_context}`、`{num_questions}`、`{reflection_feedback}`。

**要求**：输出严格 JSON 格式，包含 `questions` 数组，每题含 `type`、`stem`、`options`、`correct_answer`、`analysis`、`difficulty`、`knowledge_point`。

### 8.5 REFLECTOR_QA_PROMPT / REFLECTOR_QUIZ_PROMPT

**用途**：分别用于 QA 和 Quiz 模式的质量反思。

- QA 检查维度：个性化、准确性、完整性、实用性。
- Quiz 检查维度：JSON 格式合法、字段完整、答案正确、表述清晰、难度合理。

两者均输出 `{"is_satisfactory": bool, "issues": [...], "suggestions": [...]}`。

### 8.6 GRADER_SYSTEM_PROMPT

**用途**：评分节点使用。

**模板参数**：`{question_type}`、`{stem}`、`{correct_answer}`、`{analysis}`、`{user_answer}`。

**评分规则**：客观题（choice / true_false / fill）完全正确 10 分，错误 0 分；主观题（short）满分 10 分，按要点给分。

---

## 9. Schema 数据校验详解

### 9.1 ExecutionPlan

Planner 节点的 LLM 输出约束，包含：

- `mode`：限定为 `"qa"` / `"quiz"` / `"grading"`。
- `plan`：`PlanStep` 列表，其中 `action` 限定为 5 种动作之一。
- `reasoning`：推理过程文本。

**防御性校验**：`PlanStep.depends_on` 添加了 `field_validator`，自动将 `null` 转为空列表，过滤空字符串和无法转为整数的值。

### 9.2 KeywordExtractionOutput

关键词提取输出，包含 `keywords` 字符串列表。

**特殊处理**：添加了 `model_validator`，兼容 LLM 返回中文字段名 `{"关键词": [...]}` 的情况，自动映射为 `keywords`。

### 9.3 QuizQuestionSchema / QuizGenerationOutput

题目生成的输出约束：

- `correct_answer` 添加了 `field_validator`：LLM 生成判断题时可能返回 `bool`（true/false），自动转为字符串"正确"/"错误"。
- `analysis` 和 `knowledge_point` 也添加了防御性校验，防止 LLM 返回非字符串类型。

### 9.4 GradingResult / BatchGradingResult

评分输出约束：

- `score` 限定范围 0-10，`accuracy_rate` 限定范围 0-1。
- `feedback` 添加防御性校验。

### 9.5 ReflectionOutput

反思输出约束：`is_satisfactory`（bool）、`issues`（字符串列表）、`suggestions`（字符串列表）。

---

## 10. 环境变量与配置

在项目根目录创建 `.env` 文件，配置以下变量：

### 10.1 LLM 配置

| 变量名 | 说明 | 示例值 |
|--------|------|--------|
| `LLM_MODEL_NAME` | 模型名称 | `gpt-4o` / `qwen-plus` |
| `LLM_API_KEY` | API 密钥 | `sk-xxxx` |
| `LLM_BASE_URL` | API 基础 URL（兼容 OpenAI 接口） | `https://dashscope.aliyuncs.com/compatible-mode/v1` |

### 10.2 Embedding 配置

| 变量名 | 说明 | 示例值 |
|--------|------|--------|
| `EMBEDDING_MODEL_NAME` | 向量化模型名 | `text-embedding-v3` |
| `EMBEDDING_API_KEY` | Embedding API 密钥 | `sk-xxxx` |
| `EMBEDDING_API_URL` | Embedding API URL | `https://dashscope.aliyuncs.com/compatible-mode/v1` |

### 10.3 Milvus 配置

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `MILVUS_HOST` | Milvus 服务地址 | `localhost` |
| `MILVUS_PORT` | Milvus 服务端口 | `19530` |
| `MILVUS_COLLECTION` | 集合名称 | `agri_knowledge` |
| `MILVUS_TOKEN` | 认证 Token（可选） | 空 |

### 10.4 Neo4j 配置

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `NEO4J_URI` | Neo4j 连接 URI | `bolt://localhost:7687` |
| `NEO4J_USER` | 用户名 | `neo4j` |
| `NEO4J_PASSWORD` | 密码 | `password` |

### 10.5 PostgreSQL 配置

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `PG_HOST` | 数据库地址 | `localhost` |
| `PG_PORT` | 数据库端口 | `5432` |
| `PG_NAME` | 数据库名称 | `agri_platform` |
| `PG_USER` | 用户名 | `postgres` |
| `PG_PASSWORD` | 密码 | `password` |

### 10.6 `.env` 文件示例

```env
# ── LLM ──
LLM_MODEL_NAME=qwen-plus
LLM_API_KEY=sk-your-api-key-here
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# ── Embedding ──
EMBEDDING_MODEL_NAME=text-embedding-v3
EMBEDDING_API_KEY=sk-your-embedding-key-here
EMBEDDING_API_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# ── Milvus ──
MILVUS_HOST=localhost
MILVUS_PORT=19530
MILVUS_COLLECTION=agri_knowledge

# ── Neo4j ──
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your-neo4j-password

# ── PostgreSQL ──
PG_HOST=localhost
PG_PORT=5432
PG_NAME=agri_platform
PG_USER=postgres
PG_PASSWORD=your-pg-password
```

---

## 11. 安装与启动指南

### 11.1 前置要求

- Python 3.10+
- 已部署并运行的 Milvus 实例（含 `agri_knowledge` 集合）
- 已部署并运行的 Neo4j 实例（含农业知识图谱数据）
- 已部署并运行的 PostgreSQL 实例（含 `farmer_basic`、`farmer_production`、`farmer_profile_result` 表）
- 可用的 LLM API（OpenAI 兼容接口，如 DashScope）
- 可用的 Embedding API（如 DashScope text-embedding-v3）

### 11.2 安装依赖

```bash
pip install langgraph langchain langchain-openai langchain-core
pip install pymilvus neo4j psycopg2-binary
pip install pydantic python-dotenv requests
```

### 11.3 配置环境变量

按照第 10 节的说明创建 `.env` 文件。

### 11.4 项目目录结构

确保目录结构如下（注意 `app/RAG_agent/` 是一个 Python 包，需要 `__init__.py`）：

```
project_root/
├── app/
│   └── RAG_agent/
│       ├── __init__.py      ← 必须存在
│       ├── graph.py
│       ├── state.py
│       ├── nodes.py
│       ├── tools.py
│       ├── prompts.py
│       └── schemas.py
├── main.py
└── .env
```

### 11.5 启动运行

**方式一：使用 main.py 入口**

```bash
cd project_root
python main.py
```

`main.py` 中默认运行 `run_examiner_mode()`（出题模式）。如需切换到问答模式，修改 `main.py` 底部：

```python
if __name__ == "__main__":
    try:
        asyncio.run(run_consultant_mode())   # 问答模式
        # asyncio.run(run_examiner_mode())   # 出题模式
    except KeyboardInterrupt:
        pass
```

**方式二：使用便捷 API 函数**

```python
import asyncio
from app.RAG_agent.graph import run_qa, run_quiz, run_grading

# 问答
answer = asyncio.run(run_qa(
    question="我的鸡不吃东西怎么办？",
    farmer_id="your-farmer-id",
    thread_id="session-001"
))
print(answer)

# 出题
quiz_data = asyncio.run(run_quiz(
    category="病虫害防治",
    farmer_id="your-farmer-id",
    thread_id="session-002"
))
print(quiz_data)

# 评分
result = asyncio.run(run_grading(
    quiz_data_dict=quiz_data.dict(),
    user_answers=["A", "正确", "新城疫", "B", "需要隔离病鸡..."],
    thread_id="session-003"
))
print(result)
```

**方式三：直接调用编译好的图实例**

```python
from app.RAG_agent.graph import rag_agent
from langchain_core.messages import HumanMessage

result = await rag_agent.ainvoke(
    {
        "messages": [HumanMessage(content="你的问题")],
        "farmer_id": "your-farmer-id",
        "mode": "qa",
        # ... 其他初始状态字段
    },
    {"configurable": {"thread_id": "your-thread-id"}}
)
```

### 11.6 关于 thread_id

`thread_id` 是 LangGraph `MemorySaver` 用来区分不同会话的标识符。同一个 `thread_id` 下的调用会共享 checkpoint 记忆。不同的会话应使用不同的 `thread_id`。

---

## 12. 运行模式说明

### 12.1 QA 模式（`mode="qa"`）

**触发条件**：用户提出农业技术问题（病虫害、种植、施肥等）。

**完整节点路径**：`START → Planner → Executor (循环) → Generator → Reflector → (Generator → Reflector →) END`

**关键特性**：

- 向量检索查询会拼接农户的地区和作物信息，提升检索相关性。
- 回答会明确提及农户的地区、作物、生长阶段和薄弱知识点。
- 涉及农药/兽药时会提醒安全注意事项。
- 反思不满意时最多重试 2 次，每次重试都会将 Reflector 的改进建议注入 Generator 的 prompt。

### 12.2 Quiz 模式（`mode="quiz"`）

**触发条件**：用户要求出题/刷题/练习。

**完整节点路径**：同 QA 模式（检索 + 生成 + 反思）。

**关键特性**：

- 支持 4 种题型：选择题（choice）、判断题（true_false）、填空题（fill）、简答题（short）。
- 难度分布：easy 40% / medium 40% / hard 20%。
- 农户有薄弱知识点时优先出题。
- 使用结构化输出确保 JSON 格式严格。

### 12.3 Grading 模式（`mode="grading"`）

**触发条件**：用户提交答案需要评分。

**完整节点路径**：`START → Planner → Grader → END`（跳过 Executor 和 Generator）。

**关键特性**：

- 客观题精确判分，填空题允许近义词。
- 主观题按要点给分，提供命中要点和遗漏要点的详细反馈。
- 输出包含总分、正确率和逐题评分报告。

---

## 13. 日志系统

系统使用 Python `logging` 模块，日志级别为 `INFO`，格式为：

```
2025-01-01 12:00:00 [module_name] INFO: message
```

### 13.1 各节点日志标识

| 节点 | 日志前缀 | 说明 |
|------|----------|------|
| Planner | 📋 | 意图分析和计划生成 |
| Executor | ⚡ | 工具执行 |
| Generator | 🤖 | 回答/题目生成 |
| Reflector | 🔍 | 质量反思 |
| Grader | 📊 | 评分 |

### 13.2 工具日志标识

| 工具 | 日志前缀 | 说明 |
|------|----------|------|
| PostgreSQL | 👤 | 农户画像查询 |
| Milvus | 📄 | 向量检索结果 |
| Neo4j | 🔵 / 🔗 | 实体 / 关系检索 |
| 关键词提取 | 🔑 | LLM 关键词提取结果 |

### 13.3 路由日志标识

路由决策使用 🔀 标识，如 `🔀 grading → grader`、`🔀 all done → generator`、`🔀 ✅ → END`。

### 13.4 降噪配置

`main.py` 中已将以下第三方库的日志级别设为 WARNING，避免干扰核心日志：

```python
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
```

---

## 14. 常见问题与排错

### Q1: 运行时报 `ModuleNotFoundError: No module named 'app'`

确保 `main.py` 中 `sys.path.append(os.path.dirname(os.path.abspath(__file__)))` 正确指向项目根目录，且 `app/RAG_agent/` 下存在 `__init__.py` 文件。

### Q2: Neo4j 查询无结果

- 确认 Neo4j 中存在数据，节点有 `name` 或 `title` 属性。
- 检查关键词提取结果（日志中 🔑 标记）是否合理。
- 检查 `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD` 配置是否正确。

### Q3: Milvus 检索报错 `Collection not found`

确认 Milvus 中存在名为 `agri_knowledge`（或 `MILVUS_COLLECTION` 环境变量指定的名称）的集合，且集合中的向量字段名为 `embedding`。

### Q4: LLM 返回格式错误导致 Pydantic 校验失败

`schemas.py` 中已添加多种防御性校验器（如 `correct_answer` 的 bool 转字符串、`depends_on` 的 null 转空列表等）。如果仍然出现校验错误，检查日志中 LLM 原始输出，可能需要在对应的 Schema 中添加新的 `field_validator`。

### Q5: Windows 下报 `RuntimeError: Event loop is closed`

这是 Python `asyncio` 在 Windows 平台的已知小问题，不影响实际运行结果，可以安全忽略。

### Q6: 反思循环一直不满意怎么办？

系统设有 `max_retries=2` 的上限保护。即使 Reflector 始终不满意，最多重试 2 次后会强制使用当前结果结束，不会陷入无限循环。

### Q7: 如何修改重试上限？

在 `state.py` 的 `ReflectionResult` 类中修改 `max_retries` 的默认值：

```python
class ReflectionResult(BaseModel):
    max_retries: int = 2  # ← 修改此值
```

### Q8: 如何增加向量检索返回的文档数量？

在 `nodes.py` 的 `executor_node` 中，`search_vector_db` 调用的 `top_k` 参数默认为 5，直接修改即可：

```python
vec = search_vector_db.invoke({"query": q, "top_k": 10})  # ← 改为 10
```

### Q9: 如何添加新的检索工具或节点？

1. 在 `tools.py` 中定义新工具函数并使用 `@tool` 装饰器。
2. 在 `state.py` 中为新数据添加字段。
3. 在 `nodes.py` 的 `executor_node` 中添加对应的 `step.action` 分支。
4. 在 `prompts.py` 的 `PLANNER_SYSTEM_PROMPT` 中添加新动作说明。
5. 在 `schemas.py` 的 `PlanStep.action` 的 `Literal` 中添加新动作名。
6. 如果需要新节点，在 `graph.py` 中使用 `wf.add_node()` 注册并配置相应的边。
