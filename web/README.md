# 🌾 农业知识个性化培训系统 —— 前端工程文档

> **技术栈**：Streamlit 1.33+ · FastAPI · LangChain + LangGraph · Qwen-Plus · Milvus · Neo4j · PostgreSQL  
> **Agent 模式**：Plan → Execute → Reflect  
> **版本**：v2.0（工程化重构版）

---

## 目录

- [1. 项目概述](#1-项目概述)
  - [1.1 系统定位](#11-系统定位)
  - [1.2 核心设计理念](#12-核心设计理念)
  - [1.3 功能全景图](#13-功能全景图)
- [2. 系统架构](#2-系统架构)
  - [2.1 整体技术架构](#21-整体技术架构)
  - [2.2 前端分层架构](#22-前端分层架构)
  - [2.3 Agent 工作流程](#23-agent-工作流程)
  - [2.4 数据流向图](#24-数据流向图)
- [3. 目录结构](#3-目录结构)
- [4. 快速开始](#4-快速开始)
  - [4.1 环境要求](#41-环境要求)
  - [4.2 安装依赖](#42-安装依赖)
  - [4.3 环境变量配置](#43-环境变量配置)
  - [4.4 启动服务](#44-启动服务)
- [5. 模块详解](#5-模块详解)
  - [5.1 主入口 app.py](#51-主入口-apppy)
  - [5.2 基础设施层 utils/](#52-基础设施层-utils)
  - [5.3 首页 pages/home.py](#53-首页-pageshomepy)
  - [5.4 智能问答页 pages/knowledge\_qa.py](#54-智能问答页-pagesknowledge_qapy)
  - [5.5 农户管理页 pages/farmer\_management.py](#55-农户管理页-pagesfarmer_managementpy)
  - [5.6 题目训练页 pages/quiz\_training.py](#56-题目训练页-pagesquiz_trainingpy)
- [6. 状态管理](#6-状态管理)
  - [6.1 Session State 完整键值表](#61-session-state-完整键值表)
  - [6.2 导航切换清理规则](#62-导航切换清理规则)
  - [6.3 缓存策略](#63-缓存策略)
- [7. 后端 API 接口契约](#7-后端-api-接口契约)
  - [7.1 接口总览](#71-接口总览)
  - [7.2 各接口详细说明](#72-各接口详细说明)
- [8. 重构变更日志](#8-重构变更日志)
  - [8.1 与旧版的关键差异](#81-与旧版的关键差异)
  - [8.2 新增能力清单](#82-新增能力清单)
- [9. 开发规范](#9-开发规范)
- [10. 常见问题 FAQ](#10-常见问题-faq)

---

## 1. 项目概述

### 1.1 系统定位

本系统是一个面向农户的**个性化农业知识培训平台**。系统利用大语言模型（通义千问 Qwen-Plus）驱动的 Agent，结合每位农户的个人画像，实现"千人千面"的知识推送、智能问答与自适应训练。

### 1.2 核心设计理念

本次重构围绕两条主线：

| 主线 | 说明 |
|------|------|
| **Agent 执行透明度** | 用户在问答和做题时，能实时看到 Agent 在"规划 → 检索 → 反思 → 生成"各阶段的执行状态，而非面对一个空白的加载动画。 |
| **农户画像深度绑定** | 所有功能模块以农户画像为中心——问答基于画像定制回答深度；出题基于画像弱项推荐主题；训练成绩反哺画像更新，形成完整的学习闭环。 |

### 1.3 功能全景图

```
┌──────────────────────────────────────────────────────────────┐
│                    🌾 农业知识个性化培训系统                     │
├──────────┬──────────────┬───────────────┬────────────────────┤
│  🏠 首页  │ 👤 农户管理   │ 💬 智能问答    │ 📝 题目训练        │
├──────────┼──────────────┼───────────────┼────────────────────┤
│ 系统简介  │ 农户列表      │ 多轮对话       │ 画像弱项推荐主题   │
│ 技术架构  │ 新增农户      │ Agent 过程展示  │ 四种题型生成       │
│ 工作流程  │ 详情/编辑     │ 流式回答输出    │ 自动评分 + AI 批改  │
│ 功能特性  │ 删除确认      │ 检索过程查看    │ 成绩同步画像       │
│          │ 画像分析      │ 历史会话切换    │ 答题统计报表       │
└──────────┴──────────────┴───────────────┴────────────────────┘
```

---

## 2. 系统架构

### 2.1 整体技术架构

```
┌─────────────────────────────────────────────────────────┐
│                     用户浏览器                            │
│                   Streamlit 前端                         │
└───────────────────────┬─────────────────────────────────┘
                        │ HTTP / JSON
                        ▼
┌─────────────────────────────────────────────────────────┐
│                   FastAPI 后端                            │
│  ┌────────────────────────────────────────────────────┐ │
│  │            LangChain + LangGraph Agent              │ │
│  │         Plan → Execute → Reflect 循环               │ │
│  └──────┬──────────────┬────────────────┬─────────────┘ │
│         │              │                │               │
│    ┌────▼────┐   ┌─────▼─────┐   ┌──────▼──────┐       │
│    │  Milvus  │   │   Neo4j   │   │ PostgreSQL  │       │
│    │ 向量检索  │   │ 知识图谱   │   │  农户数据    │       │
│    └─────────┘   └───────────┘   └─────────────┘       │
│                                                         │
│    ┌─────────────────────────────────────────────────┐  │
│    │          通义千问 Qwen-Plus（LLM）                │  │
│    └─────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
```

### 2.2 前端分层架构

```
┌──────────────────────────────────────────────┐
│  app.py  主入口层                              │
│  ├─ 页面配置 (st.set_page_config)             │
│  ├─ 全局 CSS 注入                             │
│  ├─ 侧边栏导航                                │
│  └─ 导航状态清理钩子 (_clean_state_for)        │
├──────────────────────────────────────────────┤
│  pages/*  页面逻辑层                           │
│  ├─ home.py           首页展示                 │
│  ├─ knowledge_qa.py   智能问答                 │
│  ├─ farmer_management.py 农户管理              │
│  └─ quiz_training.py  题目训练                 │
├──────────────────────────────────────────────┤
│  utils/*  基础设施层                           │
│  ├─ api_client.py     统一 API 客户端          │
│  └─ components.py     公共 UI 组件             │
└──────────────────────────────────────────────┘
```

### 2.3 Agent 工作流程

**智能问答 Agent 流程**：

```
用户提问
   │
   ▼
📋 Plan（规划）
   │  Agent 分析问题，制定检索计划
   ▼
🔍 Execute（执行）
   │  ├─ Milvus 向量语义检索
   │  └─ Neo4j 知识图谱结构化查询
   ▼
🧠 Reflect（反思）
   │  Agent 对候选知识进行反思与筛选
   ▼
✍️ Generate（生成）
   │  结合农户画像生成个性化回答
   ▼
返回回答 + 检索溯源
```

**题目生成 Agent 流程**：

```
农户选择 + 出题主题（来自画像弱项推荐）
   │
   ▼
📋 Plan（规划）
   │  Agent 分析农户画像与出题主题
   ▼
🔍 Execute（执行）
   │  Milvus + Neo4j 双通道检索知识点
   ▼
🧠 Reflect（反思）
   │  筛选最适合该农户水平的考察点
   ▼
📝 Generate（生成）
   │  按题型模板生成试题集合
   ▼
返回题目列表（含答案 + 解析）
```

### 2.4 数据流向图

```
                    ┌────────────────┐
                    │   农户画像数据   │
                    │  (PostgreSQL)  │
                    └──────┬─────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
        ┌──────────┐ ┌──────────┐ ┌──────────┐
        │ 问答页面  │ │ 出题页面  │ │ 管理页面  │
        │ 画像→回答  │ │ 弱项→出题 │ │ 画像展示  │
        │ 深度      │ │ 主题推荐  │ │ CRUD     │
        └────┬─────┘ └────┬─────┘ └──────────┘
             │            │
             │      ┌─────▼──────┐
             │      │ 提交答案    │
             │      │ AI 批改     │
             │      └─────┬──────┘
             │            │
             │      ┌─────▼──────┐
             └──────▶ 画像更新    │ ◀── 成绩同步闭环
                    │ sync-profile│
                    └────────────┘
```

---

## 3. 目录结构

```
web/
├── app.py                              # 主入口
│   ├── 页面配置 (st.set_page_config)
│   ├── 全局 CSS 样式注入
│   ├── API_BASE session_state 初始化
│   ├── _clean_state_for() 导航状态清理钩子
│   ├── 侧边栏导航 (st.radio)
│   └── 页面路由分发
│
├── utils/                              # 基础设施层
│   ├── __init__.py
│   │
│   ├── api_client.py                   # 统一 API 客户端
│   │   ├── API_BASE           环境变量获取后端地址
│   │   ├── ApiResponse        统一返回结构
│   │   ├── _handle_error()    精细异常分类处理
│   │   ├── _process_response()HTTP 响应处理
│   │   ├── get()              GET 请求
│   │   ├── post()             POST 请求
│   │   ├── put()              PUT 请求
│   │   ├── delete()           DELETE 请求
│   │   └── show_error()       UI 错误展示
│   │
│   └── components.py                   # 公共 UI 组件
│       ├── _fetch_farmers()            缓存的农户列表拉取
│       ├── farmer_selector()           农户选择下拉框
│       ├── fetch_threads()             缓存的会话列表拉取
│       ├── render_agent_status()       Agent 执行过程可视化
│       └── invalidate_farmer_cache()   手动清除农户缓存
│
└── pages/                              # 页面逻辑层
    ├── __init__.py
    │
    ├── home.py                         # 🏠 首页
    │   └── render()
    │       ├── 系统标题与副标题
    │       ├── 四宫格核心指标卡片
    │       ├── 系统简介 + 技术架构表
    │       ├── 三列工作流程说明
    │       └── 核心功能特性卡片
    │
    ├── knowledge_qa.py                 # 💬 智能问答
    │   ├── _init_chat_state()          状态初始化
    │   ├── reset_chat_session()        会话彻底重置
    │   ├── _load_history()             历史消息加载
    │   ├── _stream_answer()            流式输出生成器
    │   └── render()
    │       ├── 顶部设置栏（农户选择 + 会话选择 + 新建对话）
    │       ├── 农户切换 / 会话切换状态响应
    │       ├── 聊天消息展示区 (st.chat_message)
    │       ├── Agent 过程可视化 (st.status)
    │       ├── 流式回答输出 (st.write_stream)
    │       └── 检索过程折叠展示 (st.expander)
    │
    ├── farmer_management.py            # 👤 农户管理
    │   ├── _farmer_list_fragment()     @st.fragment 分页列表
    │   ├── _render_add_farmer()        新增农户表单
    │   ├── _render_detail()            详情 / 编辑 / 删除
    │   └── render()
    │       └── 三标签页：列表 | 新增 | 详情
    │
    └── quiz_training.py                # 📝 题目训练
        ├── _init_quiz_state()          状态初始化
        ├── _fetch_weak_topics()        缓存的弱项知识点获取
        ├── _render_choice()            选择题渲染器
        ├── _render_true_false()        判断题渲染器
        ├── _render_fill()              填空题渲染器
        ├── _render_short()             简答题渲染器（含 AI 批改）
        ├── _sync_training_result()     训练成绩同步画像
        └── render()
            ├── 设置区域（农户选择 + 画像弱项推荐主题）
            ├── 四宫格题型选择卡片
            ├── Agent 可视化题目生成
            ├── 题目展示与作答
            ├── 提交评分 + 画像同步
            └── 答题统计报表
```

---

## 4. 快速开始

### 4.1 环境要求

| 依赖 | 最低版本 | 说明 |
|------|---------|------|
| Python | 3.10+ | 使用了 `X \| Y` 联合类型语法 |
| Streamlit | 1.33.0+ | `@st.fragment` 局部刷新需要此版本 |
| requests | 2.28+ | HTTP 客户端 |
| pandas | 1.5+ | 农户列表表格渲染 |
| FastAPI 后端 | — | 需独立部署，默认监听 `localhost:8000` |

> **版本兼容提示**：
> - `st.status`：需要 Streamlit ≥ 1.25.0
> - `st.write_stream`：需要 Streamlit ≥ 1.31.0
> - `@st.fragment`：需要 Streamlit ≥ 1.33.0
> - 如果目标环境版本低于 1.33.0，`@st.fragment` 装饰的函数会退化为普通函数（全页 rerun）。

### 4.2 安装依赖

```bash
pip install streamlit>=1.33.0 requests pandas
```

### 4.3 环境变量配置

| 变量名 | 默认值 | 说明 |
|--------|-------|------|
| `API_BASE` | `http://localhost:8000` | FastAPI 后端服务地址 |

设置方式示例：

```bash
# Linux / macOS
export API_BASE="http://192.168.1.100:8000"

# Windows PowerShell
$env:API_BASE = "http://192.168.1.100:8000"

# Docker
docker run -e API_BASE=http://backend:8000 ...
```

### 4.4 启动服务

```bash
# 1. 确保 FastAPI 后端已启动
uvicorn main:app --host 0.0.0.0 --port 8000

# 2. 启动 Streamlit 前端
cd web/
streamlit run app.py --server.port 8501
```

浏览器访问 `http://localhost:8501` 即可使用。

---

## 5. 模块详解

### 5.1 主入口 `app.py`

`app.py` 是整个前端的唯一入口，职责清晰：

**（1）页面配置**

```python
st.set_page_config(
    page_title="农业知识个性化培训系统",
    page_icon="🌾",
    layout="wide",
    initial_sidebar_state="expanded",
)
```

**（2）全局 CSS 注入**

通过 `st.markdown(..., unsafe_allow_html=True)` 注入全局样式，定义了以下 CSS 类：

| CSS 类名 | 用途 | 使用位置 |
|----------|------|---------|
| `[data-testid="stSidebar"]` | 侧边栏深绿渐变背景 + 白色文字 | 全局侧边栏 |
| `.main .block-container` | 主内容区最大宽度 1200px | 全局 |
| `.metric-card` | 白底圆角卡片，左侧绿色边框 | 首页指标、流程、特性卡片 |
| `.chat-user` | 用户消息气泡（浅绿背景、右对齐） | 问答页 |
| `.chat-assistant` | 助手消息气泡（灰色背景、左对齐） | 问答页 |
| `.page-title` | 页面主标题（28px 粗体深绿色） | 所有页面顶部 |
| `.page-subtitle` | 页面副标题（16px 灰色） | 所有页面顶部 |

**（3）导航状态清理钩子 `_clean_state_for()`**

这是本次重构的关键机制。当用户在侧边栏切换页面时，该函数会自动清理"非目标页面"的 `session_state` 残留数据，避免跨页面状态污染：

```
用户从"问答页"切换到"题目训练页"
   │
   ▼
_clean_state_for("quiz") 被调用
   │
   ├─ 检测上一页是 "qa"
   ├─ 清理: chat_messages, chat_thread_id, chat_farmer_id
   └─ 记录当前页为 "quiz"
```

**（4）页面路由**

使用 `st.radio` 侧边栏导航 + `if-elif` 分支路由，每个分支先调用 `_clean_state_for()`，再导入对应页面的 `render()` 函数。

---

### 5.2 基础设施层 `utils/`

#### 5.2.1 `api_client.py` —— 统一 API 客户端

**设计目标**：消除各页面散落的 `requests.get/post` 裸调用，统一超时策略与错误处理。

**核心类 `ApiResponse`**：

```python
class ApiResponse:
    ok: bool            # 是否成功（HTTP 2xx）
    data: Any           # 成功时为 JSON 解析后的数据
    status_code: int    # HTTP 状态码
    error_msg: str      # 失败时的中文指引性提示
```

**异常分类与提示对照表**：

| 异常类型 | 触发条件 | 用户看到的提示 |
|---------|---------|---------------|
| `ConnectTimeout` | 后端服务连接超时 | ⚠️ 连接后端服务超时，请检查网络或确认 FastAPI 已启动。 |
| `ConnectionError` | 后端服务未启动 | ⚠️ 无法连接后端服务，请确认 FastAPI 已在端口运行（默认 8000）。 |
| `ReadTimeout` | Agent 推理耗时过长 | ⏳ 请求处理超时，Agent 可能正在执行复杂推理，请稍后重试。 |
| `HTTPError` 404 | 资源不存在 | 🔍 请求的资源不存在（404），请检查参数是否正确。 |
| `HTTPError` 5xx | 服务器内部错误 | 🛑 服务器内部错误（{code}）：{detail} |
| 其他 `Exception` | 未知异常 | ❌ 未知错误：{e} |

**超时常量**：

| 常量 | 值 | 适用场景 |
|------|---|---------|
| `_DEFAULT_TIMEOUT` | 10 秒 | 普通 CRUD 接口（农户列表、详情、编辑、删除） |
| `_LONG_TIMEOUT` | 120 秒 | Agent 类接口（智能问答、题目生成、AI 批改） |

**公开方法**：

| 方法 | 签名 | 默认超时 |
|------|------|---------|
| `get()` | `get(path, params=None, timeout=10)` | 10s |
| `post()` | `post(path, json=None, timeout=120)` | 120s |
| `put()` | `put(path, json=None, timeout=10)` | 10s |
| `delete()` | `delete(path, timeout=10)` | 10s |
| `show_error()` | `show_error(resp: ApiResponse)` | — |

#### 5.2.2 `components.py` —— 公共 UI 组件

**组件清单**：

| 组件 | 功能 | 缓存 | 使用页面 |
|------|------|------|---------|
| `farmer_selector(key)` | 渲染农户下拉框，返回 `farmer_id` | TTL 600s | 问答页、训练页 |
| `fetch_threads(farmer_id)` | 获取指定农户的历史会话列表 | TTL 300s | 问答页 |
| `render_agent_status(steps, mode)` | Agent 多步执行过程可视化 | 无 | 问答页、训练页 |
| `invalidate_farmer_cache()` | 手动清除农户列表缓存 | — | 管理页（增删后调用） |

**`farmer_selector()` 降级策略**：

```
后端可用 → 从缓存/API 加载农户列表 → 渲染 st.selectbox
后端不可用 → 退化为 st.text_input 手动输入农户 ID
```

**`render_agent_status()` 预设步骤集**：

问答模式（`mode="qa"`）共 5 步：
1. 📋 规划中… —— Agent 正在分析问题，制定检索计划
2. 🔍 向量检索… —— 正在 Milvus 中进行语义相似度匹配
3. 🕸️ 图谱查询… —— 正在 Neo4j 知识图谱中执行结构化检索
4. 🧠 反思整合… —— Agent 正在对候选知识进行反思与筛选
5. ✍️ 生成回答… —— 基于检索结果和农户画像生成个性化回答

出题模式（`mode="quiz"`）共 4 步：
1. 📋 规划中… —— Agent 正在分析农户画像与出题主题
2. 🔍 知识检索… —— 正在 Milvus + Neo4j 中检索相关知识点
3. 🧠 反思筛选… —— Agent 正在筛选最适合该农户的考察点
4. 📝 生成题目… —— 根据模板与规则生成个性化试题

也支持传入自定义 `steps: list[tuple[str, str]]` 覆盖默认步骤。

---

### 5.3 首页 `pages/home.py`

首页是纯展示页面，无复杂交互逻辑。

**页面结构**：

```
┌─ 标题区 ──────────────────────────────────────────────┐
│ 🌾 农业知识个性化培训系统                                │
│ 基于大语言模型与知识图谱的农业智能培训平台                  │
├─ 四宫格核心指标卡片 ─────────────────────────────────────┤
│ 🤖 Qwen-Plus │ 🧠 Plan-Execute-Reflect │ 🔗 LangChain │ 📚 多源融合 │
├─ 系统简介（左）+ 技术架构表（右）──────────────────────────┤
│ 核心能力介绍     │ 组件-技术选型 对照表                    │
├─ 三列工作流程 ──────────────────────────────────────────┤
│ 📥 数据处理层    │ 🔍 个性化检索层 │ 📝 知识生成层         │
├─ 核心功能特性卡片 ──────────────────────────────────────┤
│ 🎯🔗🧠📝📊（五项功能 + 图标）                            │
└─────────────────────────────────────────────────────────┘
```

**重构改动**：仅将 `requests.get(...)` 替换为 `api_client.get()`，其余保持不变。

---

### 5.4 智能问答页 `pages/knowledge_qa.py`

这是交互最复杂的页面，重构改动最大。

**页面结构**：

```
┌─ 顶部设置栏 ──────────────────────────────────────────┐
│ 👤 农户选择 │ 📂 会话选择 │ 🔄 新建对话                  │
├─ 聊天消息展示区 ─────────────────────────────────────────┤
│ 🧑‍🌾 用户消息                                             │
│           🤖 Agent 状态 + 流式回答                       │
│              └─ 🔎 查看检索过程（折叠）                    │
│ 🧑‍🌾 用户消息                                             │
│           🤖 ...                                        │
├─ 输入框 ────────────────────────────────────────────────┤
│ 请输入您的农业问题…                                       │
└─────────────────────────────────────────────────────────┘
```

**核心交互流程**：

```
用户输入问题
    │
    ▼
追加到 chat_messages + 显示用户消息气泡
    │
    ▼
render_agent_status(mode="qa")
    │  展示 5 步 Agent 执行状态
    ▼
api_client.post("/api/chat/ask", ...)
    │
    ├─ 成功 ──▶ status.update("✅ 完毕")
    │          ▶ st.write_stream(流式输出)
    │          ▶ 追加到 chat_messages
    │          ▶ 展示检索溯源（折叠）
    │
    └─ 失败 ──▶ status.update("❌ 失败")
               ▶ api_client.show_error()
```

**`reset_chat_session()` 调用时机**：

| 场景 | 触发方式 |
|------|---------|
| 用户切换农户 | `farmer_id != st.session_state.chat_farmer_id` |
| 用户点击"🔄 新建对话" | 按钮点击回调 |
| 用户从问答页导航到其他页面 | `_clean_state_for()` 钩子 |

**流式输出机制**：

```python
def _stream_answer(text: str):
    """每次 yield 4 个字符，间隔 20ms"""
    chunk_size = 4
    for i in range(0, len(text), chunk_size):
        yield text[i : i + chunk_size]
        time.sleep(0.02)
```

> 当前为模拟流式（后端返回完整文本后在前端逐字展示）。若后端未来支持 SSE（Server-Sent Events），可在此函数中直接接入真实流式响应，前端代码无需改动。

---

### 5.5 农户管理页 `pages/farmer_management.py`

**页面结构**（三标签页）：

```
┌─ Tab 1: 📋 农户列表（@st.fragment 局部刷新）──────────────┐
│ 🔎 搜索 │ 📍 地区筛选 │ [搜索]                            │
│ ┌────────────────────────────────────────────────────┐   │
│ │ 农户ID │ 姓名 │ 性别 │ 年龄 │ 地区 │ 学历           │   │
│ │ ...    │ ...  │ ...  │ ...  │ ...  │ ...            │   │
│ └────────────────────────────────────────────────────┘   │
│ [◀ 上一页]   第 1/5 页 · 共 48 条记录   [下一页 ▶]        │
├─ Tab 2: ➕ 新增农户 ─────────────────────────────────────┤
│ 农户ID* │ 姓名* │ 性别 │ 年龄                              │
│ 地区 │ 学历 │ 经营类型 │ 种养品种                           │
│ 经营规模 │ 规模单位                                        │
│ [✅ 提交新增]                                              │
├─ Tab 3: 🔍 农户详情 ─────────────────────────────────────┤
│ 输入农户ID: [________]                                    │
│                                                          │
│ 📋 基本信息         ← st.container(border=True) 始终展开  │
│ ▸ 🌱 生产经营信息   ← st.expander 默认折叠               │
│ ▸ 📖 学习记录       ← st.expander 默认折叠               │
│ ▾ 🎯 画像分析       ← st.expander 默认展开               │
│                                                          │
│ [✏️ 编辑基本信息]  [🗑️ 删除该农户]                         │
└──────────────────────────────────────────────────────────┘
```

**`@st.fragment` 局部刷新机制**：

```python
@st.fragment
def _farmer_list_fragment():
    # 搜索栏 + API 调用 + 表格渲染 + 分页按钮
    ...
    if st.button("下一页 ▶"):
        st.session_state.farmer_page += 1
        st.rerun(scope="fragment")  # 仅刷新此 fragment，不重绘整页
```

效果：点击翻页只刷新列表区域，不影响其他标签页状态，不丢失滚动位置。

**详情页布局改进对比**：

| 改进前 | 改进后 |
|-------|-------|
| 所有信息平铺，堆砌 `st.metric` | 按类别分组为 4 个面板 |
| 信息密度过高，难以聚焦 | 基本信息始终可见，其余按需展开 |
| 画像分析位置不突出 | 画像分析默认展开，强调其重要性 |

---

### 5.6 题目训练页 `pages/quiz_training.py`

**页面结构**：

```
┌─ 设置区域 ──────────────────────────────────────────────┐
│ 👤 农户选择 │ 📂 出题主题（画像弱项推荐 ▼）               │
├─ 题型选择（四宫格卡片）──────────────────────────────────┤
│ 📋 选择题 │ ✅ 判断题 │ ✏️ 填空题 │ 📝 简答题              │
├─ [🚀 生成题目] [🔄 重新开始] ────────────────────────────┤
├─ 题目展示区 ─────────────────────────────────────────────┤
│ 第 1 题 🟢简单   xxx？                                    │
│ ○ A. ...  ○ B. ...  ○ C. ...  ○ D. ...                   │
│ ───────────────────────────────────────────              │
│ 第 2 题 🟡中等   xxx？                                    │
│ ...                                                      │
├─ [📮 提交答案] ──────────────────────────────────────────┤
├─ 答题统计 ───────────────────────────────────────────────┤
│ 客观题正确率: 3/5 │ 得分: 60分 │ 简答题: 2题（需AI评阅）   │
│ 📊 训练数据已同步至您的个人能力画像 ✅                       │
└──────────────────────────────────────────────────────────┘
```

#### 5.6.1 画像驱动出题

```
选定农户
    │
    ▼
_fetch_weak_topics(farmer_id)
    │  从 /api/farmer/{id} 获取画像
    │  合并 profile.weaknesses + learning.weak_topics
    │  去重后返回列表
    ▼
┌──────────────────────┐
│ 有弱项 → st.selectbox │  选项 = 弱项列表 + "✍️ 自定义主题…"
│ 无弱项 → st.text_input│  手动输入出题主题
└──────────────────────┘
```

#### 5.6.2 四种题型渲染器

| 题型 | 渲染器 | 作答组件 | 自动评分 |
|------|-------|---------|---------|
| `choice` | `_render_choice()` | `st.radio`（选项列表） | ✅ 对比选项字母 |
| `true_false` | `_render_true_false()` | `st.radio`（正确/错误） | ✅ 对比 A/B |
| `fill` | `_render_fill()` | `st.text_input` | ✅ 精确匹配 |
| `short` | `_render_short()` | `st.text_area`（120px 高度） | ❌ 需 AI 批改 |

每种题型提交后都会展示难度标签（绿/黄/红）、正误反馈、正确答案，以及可折叠的解析面板。

#### 5.6.3 简答题 AI 批改

提交答案后，简答题区域会显示参考答案和一个「🤖 申请 AI 批改」按钮：

```
点击"🤖 申请 AI 批改"
    │
    ▼
api_client.post("/api/quiz/grade", {
    question: "题目原文",
    reference_answer: "参考答案",
    user_answer: "用户作答内容"
}, timeout=60)
    │
    ├─ 成功 ──▶ 展示匹配度分数（颜色编码）
    │          ▶ 展示改进建议
    │
    ├─ 404  ──▶ st.toast("AI 批改接口尚未上线")
    │
    └─ 其他失败 ▶ api_client.show_error()
```

分数颜色编码规则：

| 分数区间 | 颜色 | 含义 |
|---------|------|------|
| ≥ 80% | 绿色 `#4CAF50` | 回答质量好 |
| ≥ 60% | 橙色 `#FF9800` | 有待改进 |
| < 60% | 红色 `#F44336` | 需要重点学习 |

#### 5.6.4 画像反馈闭环

用户点击"📮 提交答案"时，`_sync_training_result()` 函数会被触发：

```
收集每道题的答题结果
    │  question_type, knowledge_point, is_correct, user_answer
    ▼
api_client.post("/api/quiz/sync-profile", {
    farmer_id, category, results
})
    │
    ├─ 成功 ──▶ st.toast("📊 训练数据已同步至您的个人能力画像")
    ├─ 404  ──▶ 静默忽略（接口可能尚未实现）
    └─ 其他失败 ▶ st.toast("⚠️ 画像同步失败，成绩已本地保存")
```

这实现了一个完整的学习闭环：

```
画像弱项 → 推荐出题主题 → 用户做题 → 成绩同步 → 更新画像弱项 → 下次推荐更精准
```

---

## 6. 状态管理

### 6.1 Session State 完整键值表

| 键名 | 类型 | 归属页面 | 说明 |
|------|------|---------|------|
| `api_base` | `str` | 全局 | 后端地址（兼容旧引用） |
| `_active_page` | `str` | 全局 | 当前活动页面标识（`home`/`farmer`/`qa`/`quiz`） |
| `chat_messages` | `list[dict]` | 问答页 | 聊天消息列表，每项含 `role` + `content` |
| `chat_thread_id` | `str \| None` | 问答页 | 当前会话 ID |
| `chat_farmer_id` | `str \| None` | 问答页 | 当前选中的农户 ID |
| `farmer_page` | `int` | 管理页 | 农户列表当前页码 |
| `confirm_delete` | `str \| None` | 管理页 | 待确认删除的农户 ID（二次确认机制） |
| `quiz_data` | `dict \| None` | 训练页 | 当前题目数据（从后端返回的完整题目集） |
| `quiz_answers` | `dict` | 训练页 | 用户答案映射 `{answer_0: "A", answer_1: "B", ...}` |
| `quiz_submitted` | `bool` | 训练页 | 是否已提交答案 |
| `quiz_type` | `str \| None` | 训练页 | 选中的题型（`choice`/`true_false`/`fill`/`short`） |
| `quiz_farmer_weak_topics` | `list[str]` | 训练页 | 缓存的农户薄弱知识点 |
| `quiz_ai_scores` | `dict` | 训练页 | AI 批改结果 `{ai_score_0: {score, suggestion}, ...}` |

### 6.2 导航切换清理规则

```
离开问答页(qa)   → 清理: chat_messages, chat_thread_id, chat_farmer_id
离开训练页(quiz)  → 清理: quiz_data, quiz_answers, quiz_submitted, quiz_type
离开管理页(farmer)→ 清理: confirm_delete
```

> **设计原则**：每个页面的 session 数据只在该页面活跃时存在，离开即清理，避免用户返回时看到过时数据。

### 6.3 缓存策略

| 缓存函数 | 数据内容 | TTL | 手动清除方式 |
|---------|---------|-----|-------------|
| `components._fetch_farmers()` | 农户简要列表 `[{name, farmer_id}]` | 600s（10分钟） | `invalidate_farmer_cache()` |
| `components.fetch_threads()` | 指定农户的会话列表 | 300s（5分钟） | 自动过期 |
| `quiz_training._fetch_weak_topics()` | 指定农户的薄弱知识点 | 600s（10分钟） | 自动过期 |

**缓存清除时机**：
- 新增农户后 → `invalidate_farmer_cache()`
- 删除农户后 → `invalidate_farmer_cache()`
- 编辑农户后 → `invalidate_farmer_cache()`

---

## 7. 后端 API 接口契约

### 7.1 接口总览

| 方法 | 路径 | 说明 | 默认超时 | 状态 |
|------|------|------|---------|------|
| GET | `/api/system/info` | 获取系统信息（功能特性列表等） | 5s | 已有 |
| GET | `/api/farmer/simple/all` | 获取所有农户的简要列表 | 10s | 已有 |
| GET | `/api/farmer/list` | 农户分页列表（支持 keyword/region 筛选） | 10s | 已有 |
| GET | `/api/farmer/{farmer_id}` | 农户完整详情 | 10s | 已有 |
| POST | `/api/farmer/create` | 新增农户 | 10s | 已有 |
| PUT | `/api/farmer/{farmer_id}` | 编辑农户基本信息 | 10s | 已有 |
| DELETE | `/api/farmer/{farmer_id}` | 删除农户 | 10s | 已有 |
| GET | `/api/chat/threads` | 获取指定农户的历史会话列表 | 10s | 已有 |
| GET | `/api/chat/history` | 获取指定会话的聊天记录 | 10s | 已有 |
| POST | `/api/chat/ask` | Agent 智能问答 | 120s | 已有 |
| POST | `/api/quiz/generate` | Agent 生成题目 | 120s | 已有 |
| POST | `/api/quiz/grade` | AI 批改简答题 | 60s | **新增** |
| POST | `/api/quiz/sync-profile` | 训练成绩同步至画像 | 10s | **新增** |

### 7.2 各接口详细说明

#### `GET /api/farmer/simple/all`

返回所有农户的 ID 和姓名，用于下拉框渲染。

```json
// Response 200
[
  { "farmer_id": "F001", "name": "张三" },
  { "farmer_id": "F002", "name": "李四" }
]
```

#### `GET /api/farmer/{farmer_id}`

返回农户完整信息，含四个子对象：

```json
// Response 200
{
  "basic": {
    "name": "张三",
    "gender": "男",
    "age": 45,
    "region": "山东省济南市",
    "education": "初中"
  },
  "production": {
    "operation_type": "种植",
    "main_crops": ["玉米", "小麦"],
    "scale": 50,
    "scale_unit": "亩"
  },
  "learning": {
    "agri_foundation": "中等",
    "course_chapter": "第三章",
    "weak_topics": ["病虫害防治", "土壤改良"]
  },
  "profile": {
    "experience_level": "中级",
    "focus_topics": ["粮食种植"],
    "weaknesses": ["玉米螟防治", "土壤酸碱调节"]
  }
}
```

#### `GET /api/farmer/list`

分页列表查询。

```
Query Params:
  page      int   页码（从1开始）
  page_size int   每页条数
  keyword   str   可选，按姓名/ID模糊搜索
  region    str   可选，按地区筛选
```

```json
// Response 200
{
  "total": 48,
  "data": [
    ["F001", "张三", "男", 45, "山东省济南市", "初中"],
    ["F002", "李四", "女", 38, "河南省郑州市", "高中"]
  ]
}
```

#### `POST /api/chat/ask`

Agent 智能问答。

```json
// Request
{
  "question": "玉米大斑病怎么防治？",
  "farmer_id": "F001",
  "thread_id": "abc-123"  // 可选，新会话传 null
}

// Response 200
{
  "answer": "根据您的种植情况，玉米大斑病的防治建议如下...",
  "thread_id": "abc-123",
  "vector_results": [
    { "score": 0.92, "content": "玉米大斑病主要由..." }
  ],
  "graph_results": [
    { "disease": "玉米大斑病", "treatment": ["抗病品种", "药剂防治"] }
  ]
}
```

#### `GET /api/chat/threads`

获取农户的历史会话列表。

```
Query Params:
  farmer_id  str  农户ID
```

```json
// Response 200
[
  {
    "thread_id": "abc-123",
    "first_message": "玉米大斑病怎么防治",
    "msg_count": 6
  }
]
```

#### `POST /api/quiz/generate`

Agent 生成题目。

```json
// Request
{
  "category": "玉米病虫害",
  "farmer_id": "F001",
  "question_type": "choice"
}

// Response 200
{
  "category": "玉米病虫害",
  "questions": [
    {
      "type": "choice",
      "stem": "玉米大斑病的主要传播途径是？",
      "options": ["A. 种子传播", "B. 气流传播", "C. 土壤传播", "D. 虫媒传播"],
      "correct_answer": "B",
      "difficulty": "medium",
      "knowledge_point": "玉米大斑病传播",
      "analysis": "玉米大斑病主要通过气流传播分生孢子..."
    }
  ]
}
```

#### `POST /api/quiz/grade` — **新增接口**

AI 批改简答题。

```json
// Request
{
  "question": "简述玉米大斑病的主要防治措施。",
  "reference_answer": "选用抗病品种，合理密植，加强田间管理，必要时使用药剂防治...",
  "user_answer": "用农药喷洒。"
}

// Response 200
{
  "score": 35,
  "suggestion": "您的回答过于简略，仅提及了化学防治。建议从以下几个维度展开：1）品种选择——优先使用抗病品种；2）栽培管理——合理密植、及时清除病残体；3）化学防治——在发病初期选用多菌灵等药剂。"
}
```

#### `POST /api/quiz/sync-profile` — **新增接口**

将训练成绩同步到农户画像。

```json
// Request
{
  "farmer_id": "F001",
  "category": "玉米病虫害",
  "results": [
    {
      "question_type": "choice",
      "knowledge_point": "玉米大斑病传播",
      "is_correct": true,
      "user_answer": "B"
    },
    {
      "question_type": "short",
      "knowledge_point": "玉米螟防治",
      "is_correct": false,
      "user_answer": "用农药喷洒。"
    }
  ]
}

// Response 200
{
  "ok": true,
  "updated_weak_topics": ["玉米螟防治"]
}
```

---

## 8. 重构变更日志

### 8.1 与旧版的关键差异

| 维度 | 旧版 | 重构版 |
|------|------|-------|
| API 调用 | 各页面直接 `import requests`，分散的 `try-except` | 统一通过 `api_client` 模块，精细异常分类 |
| 后端地址 | `st.session_state.api_base` 硬编码 | `os.getenv("API_BASE")` 环境变量注入 |
| 农户选择 | 各页面重复实现加载逻辑 | `farmer_selector()` 组件化 + 缓存 |
| Agent 过程 | `st.spinner("正在检索...")` 单行提示 | `st.status` 多步可视化（5 步详细展示） |
| 回答展示 | `st.markdown(answer)` 一次性渲染 | `st.write_stream()` 流式逐字输出 |
| 出题主题 | 手动输入 `st.text_input` | 从画像弱项自动推荐 `st.selectbox` |
| 简答题评分 | 仅展示参考答案 | 新增"AI 批改"按钮，给出分数 + 改进建议 |
| 训练成绩 | 仅前端展示得分 | 成绩自动同步至后端画像（反馈闭环） |
| 管理页详情 | `st.metric` 平铺堆砌 | `st.expander` 折叠面板分层展示 |
| 管理页分页 | `st.rerun()` 全页刷新 | `@st.fragment` + `st.rerun(scope="fragment")` 局部刷新 |
| 操作反馈 | `st.success` 阻塞式 | `st.toast` 非阻塞弹出 |
| 导航切换 | 无清理，状态残留 | `_clean_state_for()` 自动清理 |
| 缓存策略 | 无缓存 | 3 处 `@st.cache_data`（农户列表/会话列表/薄弱知识点） |

### 8.2 新增能力清单

1. **`utils/api_client.py`**：统一 API 客户端，精细异常处理，环境变量配置
2. **`utils/components.py`**：3 个公共组件（农户选择器、会话列表、Agent 状态展示）
3. **导航状态清理钩子**：`_clean_state_for()` 确保页面跳转时上下文干净
4. **Agent 执行可视化**：`render_agent_status()` 以 `st.status` 展示多步过程
5. **流式回答输出**：`_stream_answer()` + `st.write_stream()` 逐字呈现
6. **画像驱动出题**：`_fetch_weak_topics()` 自动获取弱项并推荐为出题主题
7. **简答题 AI 批改**：调用 `/api/quiz/grade`，展示匹配度分数与改进建议
8. **画像反馈闭环**：`_sync_training_result()` 提交后同步成绩至画像
9. **局部刷新分页**：`@st.fragment` 避免翻页导致整页重绘
10. **非阻塞反馈**：`st.toast` 替代 `st.success`，不打断操作流

---

## 9. 开发规范

### 9.1 代码风格

- **文件头部**：保留中文模块级 docstring，说明文件职责与核心特性。
- **函数命名**：私有函数以 `_` 前缀（如 `_init_chat_state`），公共组件使用 snake_case（如 `farmer_selector`）。
- **类型注解**：所有函数签名添加类型标注（使用 Python 3.10+ 的 `X | Y` 语法）。
- **CSS 样式**：全部集中在 `app.py` 中定义，各页面通过 class 名引用，禁止在页面中新增 `<style>` 标签。

### 9.2 API 调用规范

- **所有 API 调用必须通过 `utils.api_client` 模块**，禁止在页面中直接 `import requests`。
- **所有调用必须包含 `timeout`** 参数（默认值已内置，特殊场景可覆盖）。
- **所有失败路径必须有用户可见的反馈**——成功用 `st.toast`，失败用 `st.error` 或 `api_client.show_error()`。

### 9.3 状态管理规范

- 新增 `session_state` 键时，必须同步更新本 README 中的键值表。
- 新增页面时，必须在 `_clean_state_for()` 中添加对应的清理规则。
- 缓存函数必须提供手动清除机制（如 `invalidate_farmer_cache()`）。

### 9.4 新增页面步骤

1. 在 `pages/` 下新建 `xxx.py`，实现 `render()` 函数。
2. 在 `app.py` 的 `st.radio` 选项中添加页面名称。
3. 在 `app.py` 的路由分支中添加 `_clean_state_for("xxx")` + `from pages.xxx import render`。
4. 如有新的 `session_state` 键，在 `_clean_state_for()` 中添加清理规则。
5. 更新本 README 的目录结构、键值表和接口清单。

---

## 10. 常见问题 FAQ

### Q1: 启动后看到"无法连接后端服务"怎么办？

请确认 FastAPI 后端已启动并监听正确端口：

```bash
# 检查后端是否运行
curl http://localhost:8000/api/system/info

# 如果后端在其他地址，设置环境变量
export API_BASE="http://your-backend-host:8000"
```

### Q2: `@st.fragment` 报错怎么办？

`@st.fragment` 需要 Streamlit ≥ 1.33.0。请升级：

```bash
pip install streamlit>=1.33.0 --upgrade
```

如果无法升级，将 `@st.fragment` 装饰器移除，分页将退化为全页刷新（功能不受影响）。

### Q3: "AI 批改"按钮点击后提示"接口尚未上线"？

这说明后端尚未实现 `/api/quiz/grade` 接口。前端已做降级处理：接口返回 404 时会弹出 toast 提示而不报错。需后端团队按照第 7 节的契约实现该接口。

### Q4: 画像同步提示"同步失败"？

与 Q3 类似，`/api/quiz/sync-profile` 接口需后端实现。前端在该接口返回 404 时会静默忽略，不影响答题体验。

### Q5: 如何修改 Agent 状态展示的步骤文案？

编辑 `utils/components.py` 中的 `_AGENT_STEPS_DEFAULT`（问答）或 `_AGENT_STEPS_QUIZ`（出题）列表即可。每项是一个 `(标题, 描述)` 元组。

也可以在调用 `render_agent_status()` 时传入自定义 `steps` 参数覆盖默认步骤。

### Q6: 农户列表不更新怎么办？

农户列表有 10 分钟缓存（`@st.cache_data(ttl=600)`）。新增或删除农户后，代码会自动调用 `invalidate_farmer_cache()` 清除缓存。如果仍不更新，可尝试刷新浏览器页面。

### Q7: 如何将流式输出从"模拟"切换为"真实 SSE"？

修改 `pages/knowledge_qa.py` 中的 `_stream_answer()` 函数。当前它接收完整文本后逐字 yield；改为接收 SSE 流并逐 chunk yield 即可，外层的 `st.write_stream()` 调用方式无需变动。
