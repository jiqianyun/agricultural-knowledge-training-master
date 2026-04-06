# 🌾 智能农业知识个性化服务系统

本项目是一个面向农业知识服务的全链路系统，覆盖：

- 数据采集与清洗（Crawler + TextProcessing）
- 知识结构化（KG Building）
- 农户画像与个性化问答/训练（RAG + Quiz + Grading）
- 基于 `FastAPI + PostgreSQL + JWT + RBAC` 的权限化应用层
- 基于 `Streamlit` 的可视化前端交互

---

## 1. 主要能力

- **农业知识问答**：融合向量检索（Milvus）与图谱检索（Neo4j）输出个性化答案。
- **智能题目训练**：按农户画像薄弱点生成训练题并支持 AI 语义批改。
- **账号与权限控制**：支持登录/注册、JWT 鉴权、基于角色的菜单与接口权限（RBAC）。
- **统一用户模型**：用户账号信息与农户基础信息统一落在 `farmer_basic` 表。

---

## 2. 目录结构（关键部分）

```text
agricultural-knowledge-training-master/
├── app/
│   ├── Crawler_agent/          # 爬取农业数据
│   ├── TextProcessing_agent/   # 文本清洗、分块、向量化
│   ├── KGBuilding_agent/       # 知识图谱构建
│   ├── FarmerProfile/          # 农户画像相关
│   └── RAG_agent/              # QA / Quiz / Grading Agent
├── backend/
│   ├── main.py                 # FastAPI 入口
│   ├── models.py               # ORM 模型
│   ├── security.py             # JWT / 密码哈希 / 权限依赖
│   └── routers/
│       ├── auth.py             # 登录注册 + 用户管理 API
│       ├── farmer.py           # 农户信息 API（含本人资料接口）
│       ├── chat.py             # 问答 API
│       └── quiz.py             # 出题/批改 API
├── web/
│   ├── app.py                  # Streamlit 入口 + 动态菜单
│   ├── pages/login.py          # 登录页
│   ├── pages/register.py       # 注册页
│   ├── pages/farmer_management.py
│   └── pages/user_admin.py     # 管理员用户管理页
├── alembic/
│   ├── env.py
│   └── versions/
│       └── 20260315_01_migrate_farmer_basic_auth_schema.py
├── alembic.ini
└── requirements.txt
```

---

## 3. 技术栈

- **后端**：FastAPI、SQLAlchemy、PostgreSQL、PyJWT、bcrypt
- **前端**：Streamlit
- **检索与知识库**：Milvus、Neo4j
- **智能体框架**：LangChain、LangGraph

---

## 4. 环境变量配置（`.env`）

在项目根目录创建 `.env`，至少配置以下内容：

```env
# --- 运行环境 ---
ENV_MODE=development
LOG_LEVEL=INFO
CORS_ORIGINS=http://localhost:8501,http://127.0.0.1:8501

# --- JWT ---
JWT_SECRET_KEY=replace-with-your-secret
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=1440

# --- LLM / Embedding ---
LLM_API_KEY=sk-xxxx
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL_NAME=qwen-plus
EMBEDDING_API_KEY=sk-xxxx
EMBEDDING_MODEL_NAME=text-embedding-v3

# --- PostgreSQL ---
PG_HOST=localhost
PG_PORT=5432
PG_NAME=agri_training
PG_USER=postgres
PG_PASSWORD=your_password

# --- Milvus ---
MILVUS_HOST=localhost
MILVUS_PORT=19530
MILVUS_COLLECTION=agri_knowledge

# --- Neo4j ---
NEO4J_URI=bolt://localhost:7687
NEO4J_DB=neo4j
```

---

## 5. 一键上手（推荐顺序）

### 5.1 安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
playwright install chromium
```

### 5.2 执行数据库迁移（必须）

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
alembic -c alembic.ini upgrade head
```

### 5.3 启动后端

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

### 5.4 启动前端

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master\web
streamlit run app.py --server.port 8501
```

---

## 6. 鉴权与 RBAC 说明

### 6.1 登录注册

- 注册接口：`POST /api/auth/register`
- 登录接口：`POST /api/auth/login`
- 当前用户信息：`GET /api/auth/me`
- 登录成功后前端在 `session_state` 保存 `access_token`，请求时自动附带 `Authorization: Bearer <token>`。

### 6.2 角色与权限

- `user`（普通用户）
  - 仅可查看/修改自己的农户资料（`/api/farmer/me`、`/api/farmer/me/profile`）
  - 不可访问“用户管理”
  - 首次登录若 `profile_completed=false`，前端仅开放“个人中心”页面
- `admin`（管理员）
  - 可访问全部菜单
  - 可进行用户管理（分页、搜索、创建、编辑、软删除）
  - 可执行农户信息增删改查

### 6.3 管理员邀请码

- 管理员注册需要邀请码：`AGRI-ADMIN-2024`

---

## 7. 数据库迁移说明

当前版本包含 Alembic 迁移脚本：

- `alembic/versions/20260315_01_migrate_farmer_basic_auth_schema.py`

该迁移会将 `farmer_basic` 升级到统一账号模型，新增：

- `username`, `phone`, `password_hash`
- `role`, `is_deleted`, `profile_completed`
- `created_at`, `updated_at`

并执行历史数据回填与索引创建。

常用命令：

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
alembic -c alembic.ini history
alembic -c alembic.ini current
alembic -c alembic.ini upgrade head
alembic -c alembic.ini downgrade -1
```

---

## 8. 知识库构建流程（可选）

如果你要从零构建知识库，按以下顺序执行：

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
python app\Crawler_agent\agent_core.py --topic "水稻病虫害" --target 50
python app\TextProcessing_agent\main.py -i .\app\Crawler_agent\output\articles.jsonl
python app\KGBuilding_agent\executor.py --input .\app\TextProcessing_agent\output\chunks.jsonl
```

---

## 9. 常见问题

### 9.1 登录 401 / 无法鉴权

- 检查后端是否启动在 `http://localhost:8000`
- 检查前端是否已登录并持有 `access_token`
- 检查 `JWT_SECRET_KEY` 是否一致

### 9.2 403 权限不足

- 普通用户访问了管理员接口或页面
- 普通用户尝试访问其他农户的数据

### 9.3 迁移失败

- 检查 PostgreSQL 连接配置 `PG_*`
- 执行 `alembic -c alembic.ini history` 看版本是否可识别
- 若是历史脏数据导致唯一约束冲突，先清洗 `username/phone`

### 9.4 前端连不上后端

- 检查 `web/utils/api_client.py` 中 `API_BASE`（默认 `http://localhost:8000`）
- 检查 `CORS_ORIGINS` 配置是否包含前端地址

---

## 10. 许可证与说明

本仓库用于学习与研究用途。若用于生产，请务必补充：

- 密钥管理与机密托管
- 完整审计日志
- 更严格的密码策略与重置流程
- 数据备份与迁移回滚预案
