# TextProcessing Agent — 农业知识文本预处理智能体

## 一、项目简介

TextProcessing Agent 是 **农业知识培训系统（Agricultural Agent Knowledge Training）** 的核心预处理模块。它负责将爬虫模块（Crawler Agent）采集的原始网页文本，经过一系列自动化清洗、结构化分析和向量化处理后，存入 Milvus 向量数据库，为下游的 RAG（检索增强生成）提供高质量的知识语料。

系统采用 **ReAct（Reasoning + Acting）** 智能体架构，由三个核心角色——规划器（Planner）、执行器（Executor）、反思器（Reflector）——协同完成任务。在每个处理步骤执行完毕后，反思器会自动评估数据质量；若不达标，则由规划器动态调整参数并要求执行器重试，从而形成"规划 → 执行 → 反思"的闭环优化机制。

---

## 二、核心特性

- **ReAct 智能体架构**：Planner 分析数据特征制定策略、Executor 逐步执行处理工具、Reflector 评估质量并驱动重试，形成自适应优化闭环。
- **12 步处理管线**：从原始 JSONL 加载到向量入库，覆盖规范化、去噪、内部去重、质量过滤、跨文章去重、参考文献提取、文本分段、自动打标签、语义分块、向量化、入库存储全流程。
- **配置驱动的领域适配**：去噪正则规则和农业标签词库均通过 `processing_rules.yaml` 配置文件管理，修改配置即可适配其他垂直领域，无需改动代码。
- **断点续传（Checkpoint）**：每步成功后通过 pickle 序列化保存内存快照，中断后重启自动恢复到最近成功步骤，保障大批量数据处理的可靠性。
- **多模式 Embedding**：支持本地模型（SentenceTransformer）和 API（兼容 OpenAI 接口）两种向量化方式。
- **多模式 Milvus**：同时支持 Milvus Lite（本地文件，开发调试用）和 Milvus Standalone（生产部署用）。
- **容错与重试**：步骤执行失败时自动重试（可配次数），达到上限后记录警告并继续执行后续步骤，不会因单步问题导致整条管线崩溃。

---

## 三、环境要求与安装

### 3.1 环境要求

- **Python**：>= 3.9（推荐 3.10+）
- **操作系统**：Linux / macOS / Windows
- **外部服务**（可选）：
  - Milvus Standalone（生产环境），或直接使用 Milvus Lite（无需额外服务）
  - 兼容 OpenAI 接口的 Embedding API（如阿里云 DashScope）
  - 兼容 OpenAI 接口的 LLM API（仅在启用 LLM 标签或 LLM 规划时需要）

### 3.2 安装步骤

```bash
# 1. 克隆项目（或将代码复制到目标目录）
cd TextProcessing_agent

# 2. 创建并激活虚拟环境（推荐）
python -m venv venv
source venv/bin/activate    # Linux/macOS
# venv\Scripts\activate     # Windows

# 3. 安装依赖
pip install -r requirements.txt

# 4. （可选）如需使用本地 Embedding 模型
pip install sentence-transformers torch
```

### 3.3 依赖说明

| 依赖包 | 用途 | 备注 |
|--------|------|------|
| `pydantic` / `pydantic-settings` | 数据模型定义与配置管理 | >= 2.0 |
| `loguru` | 日志系统 | 自动格式化、文件轮转 |
| `jieba` | 中文分词 | 用于关键词提取、SimHash 计算 |
| `PyYAML` | 解析 YAML 配置文件 | |
| `langchain-text-splitters` | 语义分块 | RecursiveCharacterTextSplitter |
| `openai` | API Embedding 和 LLM 调用 | 兼容 OpenAI 接口 |
| `pymilvus` | Milvus 向量数据库客户端 | >= 2.3 |
| `sentence-transformers` | 本地 Embedding 模型（可选） | 仅本地模式需要 |

---

## 四、配置指南

系统采用**分层配置策略**，将敏感凭证与业务参数分开管理。

### 4.1 配置优先级

```
命令行参数 > 环境变量 > .env 文件 > 代码默认值
```

- **敏感凭证**（API Key、数据库连接等）：通过 `.env` 文件或环境变量注入，由 `pydantic-settings` 自动读取。
- **业务参数**（分块大小、过滤阈值等）：硬编码在 `settings.py` 中作为默认值，可通过命令行参数覆盖。

### 4.2 `.env` 配置文件

在项目根目录创建 `.env` 文件（可从 `.env.example` 复制）：

```env
# ==================== LLM 配置 ====================
# 仅在 enable_llm_tagging=True 或 enable_llm_planning=True 时需要
LLM_API_KEY=sk-your-llm-api-key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL_NAME=gpt-4o-mini
LLM_TEMPERATURE=0.7
LLM_MAX_TOKENS=2048

# ==================== Embedding 配置 ====================
EMBEDDING_TYPE=api                    # "api" 或 "local"
EMBEDDING_MODEL_NAME=text-embedding-v3
EMBEDDING_API_KEY=sk-your-embedding-key
EMBEDDING_API_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_DIMENSION=1024
EMBEDDING_BATCH_SIZE=10

# 本地模型路径（仅 EMBEDDING_TYPE=local 时生效）
EMBEDDING_LOCAL_MODEL_PATH=BAAI/bge-base-zh-v1.5

# ==================== Milvus 配置 ====================
MILVUS_MODE=standalone                # "lite" 或 "standalone"
MILVUS_LITE_PATH=./data/milvus.db    # lite 模式数据文件路径
MILVUS_HOST=localhost                 # standalone 模式主机地址
MILVUS_PORT=19530                     # standalone 模式端口
MILVUS_COLLECTION_NAME=agri_knowledge_chunks

# ==================== Neo4j 配置（预留） ====================
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your-neo4j-password
NEO4J_DATABASE=neo4j
```

`.env` 文件搜索顺序：当前目录 → 父目录 → 祖父目录 → `settings.py` 所在目录 → `settings.py` 父目录。

### 4.3 各配置项详解

#### LLM 配置

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `LLM_API_KEY` | （空） | LLM API 密钥，启用 LLM 功能时必填 |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | API 基础地址，兼容 OpenAI 接口的任何服务均可 |
| `LLM_MODEL_NAME` | `gpt-4o-mini` | 使用的模型名称 |
| `LLM_TEMPERATURE` | `0.7` | 生成温度，标签场景建议 0.3 |
| `LLM_MAX_TOKENS` | `2048` | 最大输出 token 数 |

#### Embedding 配置

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `EMBEDDING_TYPE` | `api` | 向量化模式。`api`：调用远程 API；`local`：加载本地模型 |
| `EMBEDDING_MODEL_NAME` | `text-embedding-v3` | 模型名称（API 模式下为请求参数，local 模式下不使用） |
| `EMBEDDING_API_KEY` | （空） | API 模式的密钥，API 模式下必填 |
| `EMBEDDING_API_URL` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | API 端点地址 |
| `EMBEDDING_DIMENSION` | `1024` | 向量维度，需与模型输出维度一致 |
| `EMBEDDING_BATCH_SIZE` | `10` | 批量处理大小 |
| `EMBEDDING_LOCAL_MODEL_PATH` | `BAAI/bge-base-zh-v1.5` | 本地模型的 HuggingFace 路径或本地路径 |

#### Milvus 配置

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `MILVUS_MODE` | `standalone` | 运行模式。`lite`：本地文件模式（零依赖）；`standalone`：连接 Milvus 服务器 |
| `MILVUS_LITE_PATH` | `./data/milvus.db` | lite 模式的数据文件路径 |
| `MILVUS_HOST` | `localhost` | standalone 模式的 Milvus 服务器地址 |
| `MILVUS_PORT` | `19530` | standalone 模式的端口号 |
| `MILVUS_COLLECTION_NAME` | `agri_knowledge_chunks` | Collection 名称 |

#### 业务参数（代码默认值）

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `chunk_size` | `512` | 分块目标大小（字符数） |
| `chunk_overlap` | `50` | 相邻分块重叠字符数 |
| `min_content_length` | `100` | 文章最小内容长度，低于此值被过滤 |
| `max_content_length` | `50000` | 文章最大内容长度，超过此值被过滤 |
| `similarity_threshold` | `0.85` | SimHash 去重相似度阈值（0~1），越大越严格 |
| `max_retries` | `3` | 每个步骤失败时的最大重试次数 |
| `enable_llm_tagging` | `False` | 是否启用 LLM 增强标签 |
| `enable_llm_planning` | `False` | 是否启用 LLM 辅助规划 |

### 4.4 `processing_rules.yaml` 配置文件

该文件是系统的业务"知识库"，存放在 `config/` 或项目根目录下，包含两大部分：

**噪声模式规则（`noise_patterns`）**：定义额外的正则表达式，用于识别和剔除网页残留噪声。每条规则包含 `pattern`（正则表达式）和 `name`（规则名称，用于日志）。这些规则会与代码中内置的 40+ 条默认规则叠加使用。

**农业关键词体系（`agriculture_keywords`）**：定义标签分类的关键词映射，采用二级结构。一级 key 为领域大类（如"大田作物""畜禽养殖"），仅用于组织；二级 key 为实际输出的标签名称（如"水稻种植""生猪养殖"），对应的 value 为关键词列表。`TaggingTool` 会自动展平为 `{标签名: [关键词]}` 字典使用。

目前已覆盖的领域包括：大田作物（水稻、小麦、玉米、大豆、棉花、油料、薯类等）、园艺作物（果树、蔬菜、茶叶、花卉苗木、食用菌等）、中药材、畜禽养殖（生猪、肉牛、奶牛、肉羊、家禽等）、水产养殖（淡水鱼、虾蟹、海水养殖等）、通用技术（病虫害防治、施肥、灌溉、土壤改良、品种选育等）、农业工程（农业机械、设施农业、智慧农业）、生态与政策（有机农业、农业气象、耕地保护等）。

---

## 五、快速上手

### 5.1 最简运行

```bash
# 确保已创建 .env 并填入 Embedding API 密钥
python main.py -i ./input/articles.jsonl -o ./output/
```

### 5.2 常用命令示例

```bash
# 使用默认配置运行
python main.py

# 指定输入目录（会自动扫描目录下所有 articles_*.jsonl 文件）
python main.py -i ../Crawler_agent/output/

# 自定义分块参数
python main.py --chunk-size 768 --chunk-overlap 100

# 提高去重严格度
python main.py --similarity-threshold 0.9

# 开启详细调试日志
python main.py -v

# 查看当前生效的全部配置（不执行处理）
python main.py --show-config

# 指定 .env 文件路径
python main.py --env-file /path/to/your/.env

# 跳过配置验证（不推荐，调试用）
python main.py --skip-validation
```

### 5.3 Python 代码调用

```python
from agent_core import TextProcessingAgent
from pathlib import Path

agent = TextProcessingAgent(
    input_path=Path("./input/articles.jsonl"),
    output_path=Path("./output/"),
    max_retries=3
)

result = agent.run()

print(f"处理完成：{result.processed_count} 篇文章")
print(f"过滤文章：{result.filtered_count} 篇")
print(f"去重数量：{result.duplicates_removed} 篇")
print(f"生成分块：{result.chunks_created} 个")
print(f"入库向量：{result.vectors_stored} 条")
print(f"总耗时：{result.processing_time:.2f} 秒")
```

---

## 六、命令行参数详解

| 参数 | 缩写 | 类型 | 默认值 | 说明 |
|------|------|------|--------|------|
| `--input` | `-i` | `str` | `../Crawler_agent/output/` | 输入 JSONL 文件路径或目录路径。目录模式下自动扫描所有 `articles_*.jsonl` 文件 |
| `--output` | `-o` | `str` | `./output/` | 输出目录路径，处理结果、分块数据和报告均保存于此 |
| `--chunk-size` | — | `int` | `512` | 语义分块的目标大小（字符数）。长文可设 768，短文建议 256 |
| `--chunk-overlap` | — | `int` | `50` | 分块间的重叠字符数，用于保持上下文连贯性 |
| `--min-length` | — | `int` | `100` | 质量过滤的最小内容长度阈值（字符数） |
| `--similarity-threshold` | — | `float` | `0.85` | SimHash 去重的相似度阈值（0~1）。越大越宽松（需要更相似才算重复），越小越严格 |
| `--max-retries` | — | `int` | `3` | 每个步骤的最大重试次数 |
| `--verbose` | `-v` | flag | `False` | 启用 DEBUG 级别的控制台日志输出 |
| `--show-config` | — | flag | `False` | 打印当前所有配置信息后退出，不执行处理 |
| `--skip-validation` | — | flag | `False` | 跳过启动时的配置验证（不推荐，仅调试用） |
| `--env-file` | — | `str` | 自动搜索 | 指定 `.env` 文件路径，覆盖自动搜索逻辑 |

---

## 七、系统架构与逻辑流程

### 7.1 ReAct 智能体架构

系统的核心循环遵循 ReAct 模式：

```
                    ┌─────────────────────────────────────────┐
                    │           TextProcessingAgent           │
                    │             (agent_core.py)             │
                    └──────┬──────────────┬──────────────┬────┘
                           │              │              │
                    ┌──────▼──────┐ ┌─────▼──────┐ ┌────▼──────┐
                    │   Planner   │ │  Executor  │ │ Reflector │
                    │ (planner.py)│ │(executor.py)│ │(reflector │
                    │             │ │ + tools.py)│ │   .py)    │
                    └──────┬──────┘ └─────┬──────┘ └────┬──────┘
                           │              │              │
              1. 采样分析数据  │  2. 逐步执行   │  3. 评估质量  │
              制定12步计划  │  12个处理工具  │  不达标则建议  │
                           │              │  调整参数重试  │
                           │              │              │
                           └──────────────┴──────────────┘
                                   闭环反馈
```

**运行流程**：

1. **Planner 阶段**：调用 `DataLoaderTool.quick_statistics()` 对输入数据进行采样分析（默认采样 50 篇），统计文章总数、平均字数、来源域名分布等特征，据此自动调整分块大小和去重阈值，生成包含 12 个步骤的执行计划。
2. **Executor 阶段**：按计划顺序执行每个步骤。每步执行前，先检查是否存在该步骤的检查点（断点续传），若有则直接恢复并跳过。
3. **Reflector 阶段**：每步执行完毕后，Reflector 按预定义的质量规则评估结果（如加载数量是否 >= 1、通过率是否 >= 10%、去重率是否 < 90% 等）。若未通过且未达最大重试次数，Planner 会根据建议调整参数（如降低阈值、调整分块大小），然后 Executor 重新执行该步骤。
4. **保存与报告**：全部步骤完成后，保存处理后的文章（JSONL）、分块数据（JSONL）和处理报告（JSON），并清理检查点文件。

### 7.2 十二步处理管线

```
 ① Load ──→ ② Normalize ──→ ③ Remove Noise ──→ ④ Internal Dedup
                                                        │
 ⑫ Store ←── ⑪ Embed ←── ⑩ Chunk ←── ⑨ Tag ←── ⑧ Segment
                                                        │
                          ⑦ Extract Refs ←── ⑥ Deduplicate ←── ⑤ Filter Quality
```

各步骤详细说明：

**步骤 1：Load（数据加载）**
- 工具：`DataLoaderTool`
- 功能：从指定路径加载 JSONL 文件。目录模式下仅加载 `articles_*.jsonl` 文件（忽略 `results_*.jsonl` 等状态文件），逐行解析为 `RawArticle` 对象。
- 输入：JSONL 文件或目录路径
- 输出：`List[RawArticle]`

**步骤 2：Normalize（文本规范化）**
- 工具：`TextNormalizeTool`
- 功能：移除零宽字符（U+200B ~ U+206F、U+FEFF 等）、替换 HTML 实体（`&nbsp;`、`&ldquo;` 等 20 种）、处理 HTML 数字实体（`&#xxx;` / `&#xFFF;`）、统一换行符、压缩连续空行（最多保留两个换行）、清除行首行尾空白。
- 目的：确保后续正则匹配和分词在干净的文本上进行。

**步骤 3：Remove Noise（噪声去除）**
- 工具：`NoiseRemovalTool`
- 功能：使用 40+ 条内置正则规则和 `processing_rules.yaml` 中的自定义规则，识别并剔除搜狐平台导航、通用版权声明、政府网站导航链接及备案信息、分页导航、微信公众号关注引导、广告推广、编辑/来源/记者信息、阅读引导、网页残留标记等噪声内容。
- 特点：v2 版本将省级导航正则从枚举省份名称改为通用行政区划匹配，实现全国通用。

**步骤 4：Internal Dedup（内部去重）**
- 工具：`InternalDeduplicationTool`
- 功能：移除单篇文章内部的重复段落。按段落分割后，对每段计算 MD5 哈希进行精确去重，同时通过字符级 Jaccard 相似度检测"略有不同"的重复段落（默认阈值 0.9）。
- 目的：解决爬取过程中网页模板导致的文章内段落重复问题。

**步骤 5：Filter Quality（质量过滤）**
- 工具：`ContentQualityFilterTool`
- 功能：过滤不合格文章。检查项包括——最小/最大长度限制、目录型内容检测（通过目录指示词数量和短行占比识别）、内容密度计算（中文字符占比，低于 0.3 过滤）、低质量模式匹配（纯数字标点、纯空白等）。通过的文章从 `RawArticle` 转化为 `ProcessedArticle`，并附带综合质量分数。

**步骤 6：Deduplicate（跨文章去重）**
- 工具：`DeduplicationTool`
- 功能：在全局范围检测重复文章。先进行标题精确匹配（规范化后移除空白和中英文标点再比较），再计算 SimHash（64 位，基于 jieba 分词的特征向量）并通过汉明距离转换为相似度，超过阈值的视为重复。
- 算法：标题规范化匹配 + SimHash 汉明距离。

**步骤 7：Extract Refs（参考文献提取）**
- 工具：`ReferenceExtractorTool`
- 功能：识别文末"参考文献"/"References"等段落，解析出参考文献列表存为元数据，同时清除正文中的 `[1]`、`[1-3]`、`[1,2,3]` 等引用标记，保持向量库内容纯净。

**步骤 8：Segment（文本分段）**
- 工具：`TextSegmentationTool`
- 功能：识别文本的结构化信息，包括——摘要（"摘要："/"Abstract:"等）、层级标题（中文数字序号"一、"、阿拉伯数字"1."、章节"第一章"、括号序号"（一）"）、按标题切分的段落。结果存储到 `ProcessedArticle` 的 `abstract`、`headings`、`sections` 字段。

**步骤 9：Tag（自动打标签）**
- 工具：`TaggingTool`
- 功能：三阶段标签生成——① 基于 `processing_rules.yaml` 的关键词精确匹配；② 基于 jieba TF-IDF 提取的 top15 关键词进行二次模糊匹配；③（可选）当标签不足 2 个且启用 LLM 时，调用 LLM 生成标签，但只保留配置中预定义的合法标签。每篇文章最多输出 5 个标签。

**步骤 10：Chunk（智能分块）**
- 工具：`ChunkingTool`
- 功能：使用 `langchain` 的 `RecursiveCharacterTextSplitter` 按语义层级分割文本（分隔符优先级：双换行 > 单换行 > 句号 > 感叹号 > 问号 > 分号 > 逗号 > 空格）。分割后进行质量验证——过滤纯数字/符号分块、URL 开头分块、版权残留分块、中文比例低于 30% 的分块，以及长度不足 80 字的分块。过小的分块会被自动合并到相邻分块中。

**步骤 11：Embed（文本向量化）**
- 工具：`EmbeddingTool`
- 功能：将每个文本块转化为高维向量。支持两种模式——`local` 模式使用 SentenceTransformer 在本地推理（默认 `BAAI/bge-base-zh-v1.5`）；`api` 模式调用兼容 OpenAI 接口的 Embedding API（默认阿里云 DashScope）。按批次处理（默认每批 10 条）。

**步骤 12：Store（向量入库）**
- 工具：`MilvusStoreTool`
- 功能：连接 Milvus，创建 Collection（Dynamic Schema 模式，支持灵活的元数据字段），批量插入向量数据（每批 100 条）。Collection 包含固定字段 `chunk_id`（主键）、`embedding`（向量）、`article_id`、`chunk_index`，以及通过 Dynamic Field 自动存储的 `text`、`title`、`url`、`domain`、`tags` 等元数据。向量索引使用 IVF_FLAT 类型，内积（IP）距离。
- 特点：所有数据库操作均带有重试装饰器（3 次重试、指数退避）。

---

## 八、文件系统说明

```
TextProcessing_agent/
│
├── main.py                     # 入口文件：命令行参数解析、日志配置、配置验证、启动 Agent
├── agent_core.py               # Agent 核心循环：协调 Planner/Executor/Reflector，管理重试和报告
├── planner.py                  # 规划器：采样分析数据特征、生成 12 步执行计划、动态调整策略
├── executor.py                 # 执行器：分发步骤到对应工具、管理处理状态、断点续传、保存输出
├── reflector.py                # 反思器：按规则评估每步质量、计算评分、生成改进建议和最终报告
├── tools.py                    # 工具集：12 个处理工具的完整实现（约 1700 行）
├── schemas.py                  # 数据模型：Pydantic 模型定义（RawArticle、ProcessedArticle、TextChunk 等）
├── settings.py                 # 配置管理：多级 .env 搜索、分层配置、验证方法、敏感信息掩码
├── prompts.py                  # Prompt 模板：Planner/Reflector/Tagging 的 LLM 提示词
├── processing_rules.yaml       # 业务规则配置：去噪正则规则 + 农业关键词体系（也可放在 config/ 目录下）
├── stopwords.txt               # 停用词表：供 jieba 分词使用
├── requirements.txt            # Python 依赖列表
├── CHANGELOG2.md               # 代码改进日志
├── README.md                   # 项目说明文档
│
├── config/                     # 配置目录（自动创建）
│   └── processing_rules.yaml   # 也可放置在此处
├── data/                       # 数据目录（自动创建）
│   └── milvus.db               # Milvus Lite 数据文件（lite 模式）
├── logs/                       # 日志目录（自动创建）
│   └── processing_*.log        # 带时间戳的运行日志
└── output/                     # 输出目录（自动创建）
    ├── .checkpoints/           # 断点续传检查点（运行完毕后自动清理）
    │   └── ckpt_*.pkl          # pickle 序列化的步骤快照
    ├── processed_articles_*.jsonl  # 清洗后的文章数据
    ├── chunks_*.jsonl              # 分块数据
    └── report_*.json               # 处理报告
```

### 各文件详细说明

**`main.py`（入口文件）**：负责命令行参数解析（argparse）、日志初始化（loguru，控制台 + 文件双输出、10MB 轮转、7 天保留）、`.env` 文件检查、配置验证（Embedding/LLM/路径）、创建 `TextProcessingAgent` 实例并启动运行。异常退出时返回对应退出码（0=成功，1=错误，130=用户中断）。

**`agent_core.py`（Agent 核心）**：`TextProcessingAgent` 类实现了整个 ReAct 循环。`run()` 方法依次调用 Planner 创建计划、遍历执行每个步骤（检查断点 → 执行 → 反思 → 保存检查点）、保存结果和生成报告。`_execute_with_retry()` 方法封装了单步执行的重试逻辑：失败后由 Planner 调整参数再重试，达到上限后标记警告继续。

**`planner.py`（规划器）**：`Planner` 类维护一个 `DataLoaderTool` 共享实例（避免与 Executor 重复加载数据）。`create_plan()` 通过采样统计自动调整参数：平均字数 > 3000 时增大分块至 768，< 500 时缩小至 256；文章数 > 1000 时提高去重阈值至 0.9。`adjust_strategy()` 方法根据 Reflector 的文本建议匹配关键词来调整参数。

**`executor.py`（执行器）**：`Executor` 类管理全部 12 个工具实例（Embedding 和 Milvus 延迟初始化以避免无用连接），维护处理状态（raw_articles → processed_articles → chunks → embedded_chunks）和统计计数器。通过 `_dispatch_step()` 方法将步骤名路由到对应的私有执行方法。检查点系统使用 pickle 序列化完整内存状态，以步骤名命名文件。

**`reflector.py`（反思器）**：`Reflector` 类内置每个步骤的质量检查规则（`QUALITY_RULES` 字典），每条规则是一个 lambda 函数。评估时先检查步骤状态，再运行规则函数，最后计算 0~1 的质量分数。`generate_report()` 汇总所有步骤评估结果，生成最终 `ProcessingResult`。

**`tools.py`（工具集）**：包含全部 12 个工具类，是系统代码量最大的文件。每个工具类独立封装，通过构造参数接收配置，对外暴露统一的主方法（如 `load()`、`normalize()`、`remove()`、`filter()`、`tag()`、`chunk()`、`embed()`、`insert()` 等）。此外还包含一个 `retry_operation` 装饰器，用于 Milvus 等网络操作的指数退避重试。

**`schemas.py`（数据模型）**：使用 Pydantic v2 定义了全部数据结构。`RawArticle` 对应爬虫原始输出；`ProcessedArticle` 在清洗后增加了 tags、references、abstract、headings、sections 等字段及质量指标；`TextChunk` 和 `EmbeddedChunk` 表示分块及其向量；`ExecutionPlan` / `ExecutionStep` 定义执行计划；`ReflectionResult` 记录反思评估结果；`ProcessingResult` 汇总最终统计。

**`prompts.py`（Prompt 模板）**：存放 Planner、Reflector、TaggingTool 使用的 LLM 提示词模板。TaggingTool 的 Prompt 包含 6 个多领域均衡示例（种植、养殖、水产、农业工程、设施园艺、土壤改良），并通过 `{available_tags}` 占位符注入当前可用标签列表。

**`settings.py`（配置管理）**：`Settings` 类继承自 `pydantic_settings.BaseSettings`，通过 `alias` 映射环境变量名。提供 `validate_embedding_config()`、`validate_llm_config()`、`validate_neo4j_config()` 等验证方法，`mask_sensitive()` 用于日志中隐藏 API Key，`print_config()` 格式化输出当前配置。模块级代码会自动创建必要目录。

---

## 九、输入数据格式

系统接收的输入为 **JSONL 格式**（每行一个 JSON 对象），文件名必须以 `articles_` 开头（如 `articles_20250101.jsonl`）。

每行 JSON 需包含以下字段：

```json
{
    "url": "https://example.com/article/123",
    "title": "黄淮海冬小麦返青期田间管理技术要点",
    "content": "冬小麦进入返青期后，需及时进行镇压划锄...",
    "word_count": 2580,
    "overall_score": 0.85,
    "domain": "www.example.com",
    "saved_at": "2025-12-01T10:30:00"
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `url` | `str` | 文章原始 URL |
| `title` | `str` | 文章标题 |
| `content` | `str` | 文章正文内容 |
| `word_count` | `int` | 原始字数 |
| `overall_score` | `float` | 爬虫评估的质量分数 |
| `domain` | `str` | 来源域名 |
| `saved_at` | `datetime` | 采集时间 |

---

## 十、输出文件说明

处理完成后，输出目录下会生成以下文件：

### 10.1 `processed_articles_*.jsonl`

清洗后的文章数据，每行一个 JSON 对象，包含以下字段：

| 字段 | 说明 |
|------|------|
| `id` | 文章 ID（格式：`article_0001`） |
| `url` | 原始 URL |
| `title` | 清洗后的标题 |
| `content` | 清洗后的正文 |
| `domain` | 来源域名 |
| `tags` | 自动生成的标签列表（最多 5 个） |
| `references` | 提取的参考文献列表 |
| `abstract` | 识别的摘要（如有） |
| `headings` | 识别的标题列表 |
| `sections` | 结构化段落信息 |
| `word_count` | 清洗后字数 |
| `original_word_count` | 原始字数 |
| `quality_score` | 综合质量分数（0~1） |
| `noise_removed_count` | 去除的噪声数量 |
| `internal_duplicates_removed` | 内部去重移除的段落数 |

### 10.2 `chunks_*.jsonl`

分块数据，每行一个 JSON 对象：

| 字段 | 说明 |
|------|------|
| `chunk_id` | 分块 ID（格式：`article_0001_chunk_000`） |
| `article_id` | 所属文章 ID |
| `title` | 文章标题 |
| `url` | 文章 URL |
| `domain` | 来源域名 |
| `tags` | 文章标签 |
| `text` | 分块文本内容 |
| `chunk_index` | 分块在文章中的序号 |
| `total_chunks` | 文章的总分块数 |
| `word_count` | 分块字数 |
| `is_valid` | 是否为有效分块 |

### 10.3 `report_*.json`

处理报告，包含完整的处理统计、执行计划、各步骤评估结果和警告信息。

### 10.4 `logs/processing_*.log`

详细运行日志，包含 DEBUG 级别信息，文件自动轮转（10MB / 7 天保留）。

---

## 十一、进阶功能

### 11.1 断点续传机制

当处理大量数据时（如上万篇文章），网络中断、API 超限或意外断电可能导致中途失败。系统通过检查点机制保障断点续传：

1. 每个步骤执行成功后，Executor 将完整的内存状态（raw_articles、processed_articles、chunks、embedded_chunks、stats）通过 pickle 序列化保存到 `output/.checkpoints/ckpt_{step_name}.pkl`。
2. 重新启动时，Agent 在执行每个步骤前会检查该步骤的检查点文件是否存在，若存在则直接恢复内存状态并跳过该步骤。
3. 全部 12 步成功完成后，自动清理所有检查点文件。

如需强制重新处理，手动删除 `.checkpoints/` 目录即可。

### 11.2 反思与策略调整

Reflector 对每步执行结果进行规则化质量评估。当前内置的关键规则包括：

| 步骤 | 评估规则 | 不达标时的建议 |
|------|----------|---------------|
| `load_data` | 加载数量 >= 1 | 检查输入路径和文件格式 |
| `filter_quality` | 通过率 >= 10% | 降低最小内容长度阈值 |
| `deduplicate` | 重复率 < 90% | 检查数据源，降低相似度阈值 |
| `chunk` | 分块数 >= 1 | 检查文章是否过短，调整分块参数 |
| `embed` | 向量化数量 > 0 | 检查 Embedding 模型配置 |
| `store` | 入库数量 > 0 | 检查 Milvus 连接配置 |

规范化、去噪、内部去重、参考文献提取、分段、打标签等步骤默认总是通过（这些步骤即使没有处理效果也不应阻塞管线）。

### 11.3 LLM 增强功能（可选）

系统提供两个 LLM 增强开关（默认关闭）：

**`enable_llm_tagging`**：当常规关键词匹配产生的标签不足 2 个时，调用 LLM 进行智能分类。LLM 生成的标签会经过过滤，只保留 `processing_rules.yaml` 中预定义的合法标签，避免标签体系混乱。

**`enable_llm_planning`**：使用 LLM 辅助分析数据特征和制定执行计划（实验性功能，当前版本中 Planner 主要使用规则逻辑）。

### 11.4 Milvus Collection 结构

Collection 使用 Dynamic Schema 模式，固定字段和动态字段如下：

| 字段 | 类型 | 说明 |
|------|------|------|
| `chunk_id` (PK) | VARCHAR(128) | 分块唯一标识 |
| `embedding` | FLOAT_VECTOR | 向量字段，维度由 `EMBEDDING_DIMENSION` 决定 |
| `article_id` | VARCHAR(128) | 所属文章 ID |
| `chunk_index` | INT32 | 分块序号 |
| `text` | Dynamic | 分块文本（通过 Dynamic Field 存储） |
| `title` | Dynamic | 文章标题 |
| `url` | Dynamic | 文章 URL |
| `domain` | Dynamic | 来源域名 |
| `tags` | Dynamic | 标签列表（JSON 字符串） |

向量索引参数：IVF_FLAT，内积距离（IP），nlist=128。

---

## 十二、维护与扩展

### 12.1 如何适配其他垂直领域

1. 修改 `processing_rules.yaml` 中的 `agriculture_keywords` 节点，替换为目标领域的分类体系和关键词。
2. 如需新增去噪规则，在 `noise_patterns` 节点添加正则表达式。
3. 如果使用 LLM 标签功能，修改 `prompts.py` 中的 `TAGGING_SYSTEM_PROMPT`，将农业领域示例替换为目标领域示例。

### 12.2 如何添加新的处理工具

1. 在 `tools.py` 中创建新的工具类，实现主处理方法。
2. 在 `executor.py` 中注册工具实例（`self.tools` 字典）并添加对应的 `_execute_xxx()` 私有方法，更新 `_dispatch_step()` 的路由映射。
3. 在 `planner.py` 的 `DEFAULT_STEPS` 列表中添加新步骤。
4. 在 `reflector.py` 的 `QUALITY_RULES` 中添加该步骤的质量检查规则。
5. 如需新增数据字段，在 `schemas.py` 中更新对应的 Pydantic 模型。

### 12.3 性能调优建议

- **大数据量**（> 1000 篇）：适当提高 `similarity_threshold` 至 0.9 以加速去重（系统会自动调整），增大 `embedding_batch_size`。
- **长文章**（平均 > 3000 字）：增大 `chunk_size` 至 768~1024，相应增大 `chunk_overlap`。
- **短文章**（平均 < 500 字）：缩小 `chunk_size` 至 256，减小 `chunk_overlap`。
- **内存优化**：Executor 的检查点机制会在每步后序列化完整状态，极大数据量下可能消耗较多磁盘空间，处理完毕后会自动清理。

---

## 十三、常见问题

**Q：启动报错 `EMBEDDING_API_KEY 未设置`？**
A：API 模式下必须在 `.env` 中设置 `EMBEDDING_API_KEY`。如果暂时不需要向量化，可使用 `--skip-validation` 跳过检查（不推荐）。

**Q：如何使用本地 Embedding 模型？**
A：在 `.env` 中设置 `EMBEDDING_TYPE=local` 和 `EMBEDDING_LOCAL_MODEL_PATH=BAAI/bge-base-zh-v1.5`，并安装 `pip install sentence-transformers torch`。首次运行会自动下载模型（约 400MB~1.3GB）。

**Q：Milvus Lite 和 Standalone 如何选择？**
A：开发调试使用 Lite（零依赖、无需部署服务器），生产环境使用 Standalone（需部署 Milvus 服务，性能更好、支持分布式）。

**Q：处理中断后如何恢复？**
A：直接重新运行相同命令即可。系统会自动检测 `.checkpoints/` 目录中的检查点文件，跳过已完成的步骤。

**Q：如何完全重新处理？**
A：删除 `output/.checkpoints/` 目录后重新运行。

**Q：输入目录中有多种 JSONL 文件怎么办？**
A：系统只会加载文件名以 `articles_` 开头的 JSONL 文件，其他文件（如 `results_*.jsonl`）会被自动忽略。

---

## 十四、License

MIT License
