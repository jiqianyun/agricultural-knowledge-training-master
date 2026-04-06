# 🌾 Crawler Agent — 农业知识采集模块

`Crawler_agent` 负责从互联网采集农业领域文本，为后续的文本清洗、知识图谱构建和 RAG 检索提供原始数据。

## 一、模块定位

本模块的目标不是“单纯爬网页”，而是围绕农业主题进行 **目标导向采集**：

- 按主题抓取高相关农业文章
- 对内容进行基础去噪与质量判断
- 支持断点续传与任务恢复
- 为后续 `TextProcessing_agent` 提供原始 JSONL 数据

## 二、核心职责

- 搜索主题相关网页并抓取正文
- 自动过滤低质量、广告页、列表页、无效页
- 记录任务状态，支持中断后继续
- 输出结构化采集结果，供下游模块使用

## 三、文件说明

- `agent_core.py`：爬虫智能体主入口，协调规划、执行与反思
- `planner.py`：生成采集计划、搜索词与优先级策略
- `executor.py`：执行抓取动作，保存结果
- `reflector.py`：根据采集结果判断是否需要调整方向
- `browser_service.py`：浏览器自动化封装
- `storage.py`：任务与数据持久化
- `tools.py`：抓取、评分、过滤等工具集合
- `utils.py`：URL 处理、哈希、文本辅助工具
- `schemas.py`：请求与响应数据模型
- `settings.py`：配置项
- `prompts.py`：Agent 提示词

## 四、工作流程

```text
输入主题
  ↓
Planner 生成搜索词 / 优先级
  ↓
Executor 采集网页并提取正文
  ↓
Tools 进行基础过滤与去噪
  ↓
Storage 保存文章与任务状态
  ↓
Reflector 评估质量并决定是否继续
```

## 五、配置与安装

### 1）安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
playwright install chromium
```

### 2）环境变量

可在项目根目录配置 LLM 相关变量，例如：

```env
LLM_API_KEY=your_key
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL_NAME=qwen-plus
```

## 六、常用运行示例

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
python app\Crawler_agent\agent_core.py --topic "水稻病虫害防治" --target 50
```

恢复任务：

```powershell
python app\Crawler_agent\agent_core.py --list-tasks
python app\Crawler_agent\agent_core.py --resume --task-id 20231027_153022
```

## 七、输出数据

采集结果通常会输出为 JSONL 或任务报告，供后续模块继续处理：

- 原始文章列表
- 任务执行报告
- 文章正文与元数据
- 任务状态快照

## 八、与项目主线的关系

采集模块是整个系统知识链路的上游输入层：

`Crawler_agent` → `TextProcessing_agent` → `KGBuilding_agent` → `RAG_agent` → `web`

## 九、注意事项

- 请遵守目标站点的使用规则和法律法规。
- 建议优先采集权威农业网站、科研机构与政府站点。
- 若 `jieba` 或浏览器依赖缺失，部分去噪与解析能力会降级。
