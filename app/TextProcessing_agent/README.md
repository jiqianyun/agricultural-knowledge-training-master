# TextProcessing Agent — 农业知识文本预处理模块

`TextProcessing_agent` 负责把 `Crawler_agent` 采集到的原始文本，清洗、结构化、分块并输出为后续知识图谱和向量检索可直接使用的数据。

## 一、模块定位

本模块是农业知识链路中的“中台加工层”，目标是把网页原文变成高质量知识语料：

- 文本规范化与噪声清除
- 文章级去重与段内去重
- 标签生成与结构切分
- 语义分块与向量化
- 输出 JSONL / 报告供下游使用

## 二、处理流程

```text
原始 JSONL
  ↓
Load / Normalize
  ↓
Noise Removal / Dedup
  ↓
Reference Extract / Segment
  ↓
Tag / Chunk / Embed
  ↓
输出 processed_articles + chunks + report
```

## 三、核心特性

- **配置驱动**：通过 `processing_rules.yaml` 管理去噪规则与标签词库。
- **断点续传**：每一步生成检查点，支持中断恢复。
- **双模式 Embedding**：支持本地模型或远程 API。
- **多级质量控制**：过滤低质量文本、重复内容和异常分块。

## 四、文件说明

- `main.py`：命令行入口
- `agent_core.py`：处理智能体主流程
- `planner.py`：采样分析与参数规划
- `executor.py`：按步骤执行各处理工具
- `reflector.py`：评估每步输出质量
- `tools.py`：12 个处理工具实现
- `schemas.py`：数据模型
- `settings.py`：配置管理
- `prompts.py`：Prompt 模板
- `processing_rules.yaml`：去噪与标签规则

## 五、输入与输出

### 输入

输入为 JSONL，每行一个文章对象，通常来自爬虫模块。

### 输出

- `processed_articles_*.jsonl`：清洗后的文章
- `chunks_*.jsonl`：分块结果
- `report_*.json`：处理报告
- `logs/processing_*.log`：日志

## 六、常用命令

### 1）安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
```

### 2）最简运行

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
python app\TextProcessing_agent\main.py -i .\app\Crawler_agent\output\articles.jsonl
```

### 3）查看配置

```powershell
python app\TextProcessing_agent\main.py --show-config
```

## 七、关键配置项

- `chunk_size`：分块大小
- `chunk_overlap`：重叠长度
- `similarity_threshold`：去重阈值
- `enable_llm_tagging`：是否启用 LLM 辅助标签
- `EMBEDDING_TYPE`：`api` 或 `local`
- `MILVUS_MODE`：`lite` 或 `standalone`

## 八、与项目主线的关系

`TextProcessing_agent` 是知识入库前的关键预处理层，负责把杂乱原文转换为标准化知识块：

`Crawler_agent` → `TextProcessing_agent` → `KGBuilding_agent`

## 九、常见问题

### 1. 输入目录里有多个 JSONL 文件怎么办？
系统只会处理文件名符合规则的原始采集文件。

### 2. 处理中断后如何恢复？
重新执行相同命令即可，系统会自动读取检查点。

### 3. 向量模型报错怎么办？
检查 `.env` 中的 Embedding 配置是否正确，或切换到本地模式。
