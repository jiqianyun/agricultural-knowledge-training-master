# 🌾 RAG Agent — 农业知识问答与训练模块

`RAG_agent` 是项目中的智能问答与训练中枢，负责把农户画像、向量检索、知识图谱检索和大模型生成能力串联起来。

## 一、模块定位

该模块服务于三个核心场景：

- **农业知识问答**：面向农户的个性化回答
- **知识训练 / 出题**：按知识点生成练习题
- **答案评分**：对用户提交内容进行自动评分或反馈

## 二、核心流程

```text
用户输入
  ↓
Planner 判断模式（qa / quiz / grading）
  ↓
Executor 检索农户画像、向量知识、图谱知识
  ↓
Generator 生成回答 / 题目
  ↓
Reflector 评估质量并决定是否重试
  ↓
输出最终结果
```

## 三、文件说明

- `graph.py`：LangGraph 状态图、路由和对外入口
- `state.py`：状态结构、题目与反思模型
- `nodes.py`：Planner / Executor / Generator / Reflector / Grader 实现
- `tools.py`：农户画像、向量检索、图谱检索工具
- `prompts.py`：问答、出题、评分 Prompt
- `schemas.py`：结构化输出校验

## 四、主要能力

### 1. 问答

- 输入农业问题
- 联合农户画像、Milvus、Neo4j 检索上下文
- 生成个性化回答

### 2. 出题

- 根据知识主题或农户薄弱点出题
- 支持选择题、判断题、填空题、简答题
- 生成题目后可继续评分

### 3. 评分

- 客观题自动判分
- 主观题给出建议和要点反馈
- 支持训练闭环

## 五、典型数据依赖

- **PostgreSQL**：农户画像数据
- **Milvus**：向量检索
- **Neo4j**：知识图谱检索
- **LLM**：回答生成、题目生成、评分与反思

## 六、运行方式

### 1）安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
```

### 2）运行示例

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
python app\RAG_agent\main.py
```

> 实际运行时，请确保 `PostgreSQL`、`Milvus`、`Neo4j` 和 LLM 服务已可用。

## 七、关键状态字段

- `mode`：`qa` / `quiz` / `grading`
- `plan`：执行计划
- `current_step`：当前步骤
- `user_profile`：农户画像
- `vector_results`：向量检索结果
- `graph_results`：图谱检索结果
- `answer`：最终回答或题目展示文本
- `reflection`：反思结果

## 八、与前端的关系

前端 `web/` 通过后端接口调用该模块的能力：

- 农业知识问答页面
- 知识训练页面
- 错题集与评分反馈页面

## 九、常见问题

### 1. 没有回答或题目结果
检查大模型、向量库和图数据库是否连接正常。

### 2. 评分结果不稳定
建议检查评分 Prompt 和输入题目格式是否完整。

### 3. 农户画像为空
先确认 `FarmerProfile` 中的用户数据是否已补全。
