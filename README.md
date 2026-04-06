# 🌾 智能农业知识个性化服务系统

本项目面向农业知识服务场景，整合了 **FastAPI 后端、Streamlit 前端、PostgreSQL 数据库、Alembic 迁移、RAG/Agent 能力**，并围绕“农户即用户”的统一数据模型，提供登录注册、权限控制、农户管理、农业课程、知识问答与题目训练等功能。

## 一、项目定位

- **业务目标**：为农户提供个性化农业知识服务、课程学习与训练反馈。
- **核心设计**：将用户账号与农户基础信息统一落在 `farmer_basic` 表中，登录、注册、个人中心、训练画像均围绕同一份数据展开。
- **权限体系**：采用 JWT + RBAC。
  - `user`：普通农户，仅能查看/修改自己的农户信息、学习课程、参与知识训练。
  - `admin`：管理员，拥有农户管理、课程管理、知识训练管理等完整权限。

## 二、系统能力

1. **登录 / 注册**：支持普通用户与管理员注册，管理员注册需邀请码。
2. **农户管理**：管理员可对农户信息进行增删改查、分页、搜索、软删除。
3. **个人中心**：普通用户只能看到并修改自己的农户信息，首次登录需补全资料。
4. **农业课程**：普通用户可观看网课视频；管理员可维护课程与上传视频。
5. **知识问答 / 训练**：接入后端 Agent 能力，支持个性化问答、出题、批改与错题集。
6. **知识构建链路**：支持爬虫、文本清洗、知识图谱构建、向量检索与 RAG 服务。

## 三、技术栈

- **前端**：Streamlit
- **后端**：FastAPI
- **数据库**：PostgreSQL
- **迁移**：Alembic
- **认证**：JWT、密码哈希、RBAC
- **智能能力**：RAG、LangChain / LangGraph、向量检索、知识图谱
- **LLM**：兼容 OpenAI 接口的模型服务（如 Qwen 系列）

## 四、目录概览

```text
agricultural-knowledge-training-master/
├── backend/                 # FastAPI 后端：接口、模型、认证、路由
├── web/                     # Streamlit 前端：页面、布局、菜单、交互
├── app/                     # 爬虫、文本处理、知识图谱、RAG、画像等 Agent 模块
├── alembic/                 # 数据库迁移脚本
├── alembic.ini              # Alembic 配置
├── requirements.txt         # Python 依赖
└── README.md                # 项目总说明
```

## 五、推荐启动顺序

### 1）安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
```

### 2）配置环境变量

在项目根目录创建 `.env`，至少配置数据库、JWT、LLM 等信息。

### 3）执行数据库迁移

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
alembic -c alembic.ini upgrade head
```

### 4）启动后端

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

### 5）启动前端

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master\web
streamlit run app.py
```

## 六、数据库与迁移说明

当前项目采用统一的农户主表设计，用户登录、注册、手机号、密码、名称等信息都在同一套农户数据中维护。对应的迁移脚本位于：

- `alembic/versions/20260315_01_migrate_farmer_basic_auth_schema.py`
- `alembic/versions/20260406_01_add_course_video_tables.py`

常用命令：

```powershell
alembic -c alembic.ini history
alembic -c alembic.ini current
alembic -c alembic.ini upgrade head
alembic -c alembic.ini downgrade -1
```

## 七、权限与菜单逻辑

- **普通用户**
  - 登录后可见：农业知识问答、农业课程、知识训练、个人中心
  - 仅能访问自己的农户信息与错题集
  - 不可访问用户管理 / 农户管理
- **管理员**
  - 登录后可见：农户管理、课程管理、知识训练管理、系统功能等
  - 可查看全部农户、课程与训练数据
  - 可进行增删改查与软删除

## 八、常见问题

### 1. 登录后跳转报错
请确认 `Streamlit` 的页面跳转使用的是相对 `web/` 目录的正确页面路径，统一从主入口切换。

### 2. 数据迁移失败
先检查 PostgreSQL 连接、`alembic.ini` 配置和历史数据唯一约束是否冲突。

### 3. 课程或问答不可用
确认后端服务已启动，且前端配置的 API 地址正确。

## 九、许可证

本项目用于学习与演示，可根据需要补充正式许可证。
