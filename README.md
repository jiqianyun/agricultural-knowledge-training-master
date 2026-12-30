# 🌾 智能农业技能培训平台（毕业设计）

> 面向基层农户的大模型应用平台：智能问答 · 个性化测评训练 · 课程视频 · 农户管理。
> 本科毕业设计项目（河南农业大学 · 计算机科学与技术 · 2026 届）。

**个人角色**：本项目由毕业设计小组完成——**本人负责前端（`web/`）全部开发与前后端全链路联调**；后端接口与 AI 链路由项目组同学实现，本人参与接口设计讨论与一致性测试。代码结题后由本人汇总上传。

## 系统架构

```mermaid
flowchart LR
    subgraph 前端 [web/ · Streamlit（本人负责）]
        P1[登录/注册]
        P2[知识问答·流式]
        P3[测评训练·JSON表单]
        P4[课程视频]
        P5[农户/系统管理]
    end
    subgraph 后端 [backend/ · FastAPI]
        A1[auth / farmer / chat / quiz / course 五域接口]
        A2[JWT + RBAC 双角色]
    end
    subgraph AI [app/ · Agent 模块]
        R1[Playwright 语料采集] --> R2[清洗/知识图谱/向量入库] --> R3[LangChain/LangGraph RAG]
    end
    DB[(PostgreSQL + Alembic 迁移)]
    前端 -- "统一 API 客户端（超时/Token注入/401处理）" --> 后端
    后端 --> AI
    后端 --> DB
    后端 -. "SSE 流式输出" .-> 前端
```

## 技术栈

| 层 | 选型 |
|---|---|
| 前端 | Streamlit（多页路由、Session State 全局状态） |
| 后端 | FastAPI（前后端分离、RESTful 五域接口） |
| 数据库 | PostgreSQL + SQLAlchemy + Alembic 迁移 |
| 认证 | JWT、密码哈希、RBAC（农户 / 管理员双角色） |
| AI | LangChain / LangGraph RAG、向量检索、知识图谱、LLM 兼容 OpenAI 接口 |
| 语料 | Playwright 自动化采集农业知识 |

## 本人在项目中的工作（`web/` + 联调）

- **多页应用与状态管理**：Streamlit 整页重跑机制下，用 Session State 统一管理登录态、当前角色、表单草稿，按登录角色动态渲染菜单与页面
- **JSON 驱动的测评表单**：题型、选项、批改结果全部由后端 JSON 配置驱动渲染，新增题型不改前端代码；支持批改结果可视化与错题集
- **流式问答前端**：对接 SSE 流式输出，实现打字机渲染、中断防误触、回答与题目生成的即时反馈
- **统一 API 客户端**：封装请求层——超时控制、Token 自动注入、401 自动清理登录态并回退登录页
- **联调与测试**：对齐 auth/farmer/chat/quiz/course 五域接口字段与错误码约定；完成双角色权限一致性测试
- **数据库迁移参与**：农户主表 `farmer_basic` 统一承载登录/注册/手机号/密码字段的设计，配套迁移脚本 `alembic/versions/`

## 界面预览

<!-- 投递前补充截图：建 docs/screenshots/ 目录放 3-5 张 PNG，取消注释即可 -->
<!--
| 知识问答（流式） | 测评训练 | 批改结果 | 农户管理 |
|---|---|---|---|
| ![](docs/screenshots/chat.png) | ![](docs/screenshots/quiz.png) | ![](docs/screenshots/result.png) | ![](docs/screenshots/admin.png) |
-->

## 目录结构

```text
agricultural-knowledge-training-master/
├── backend/          # FastAPI 后端：接口、模型、认证、路由
├── web/              # Streamlit 前端：页面、布局、菜单、交互（本人主要负责）
├── app/              # 爬虫、文本处理、知识图谱、RAG、画像等 Agent 模块
├── alembic/          # 数据库迁移脚本
├── alembic.ini       # Alembic 配置
├── requirements.txt  # Python 依赖
└── README.md
```

## 快速启动

```powershell
# 1) 安装依赖（建议先建虚拟环境 python -m venv .venv; .venv\Scripts\activate）
pip install -r requirements.txt

# 2) 在项目根目录创建 .env，配置数据库、JWT、LLM 等信息

# 3) 执行数据库迁移
alembic -c alembic.ini upgrade head

# 4) 启动后端（端口 8000）
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# 5) 另开终端启动前端
cd web
streamlit run app.py
```

## 权限与菜单逻辑

- **普通用户（农户）**：登录后可见 农业知识问答 / 农业课程 / 知识训练 / 个人中心；仅能访问自己的农户信息与错题集
- **管理员**：可见 农户管理 / 课程管理 / 知识训练管理 / 系统功能；可查看全部数据，支持增删改查与软删除；注册需邀请码

## 常见问题

1. **登录后跳转报错**：Streamlit 页面跳转使用相对 `web/` 目录的页面路径，统一从主入口切换
2. **数据迁移失败**：检查 PostgreSQL 连接、`alembic.ini` 配置与历史数据唯一约束是否冲突
3. **课程或问答不可用**：确认后端已启动（8000 端口），且前端配置的 API 地址正确

## 说明

- 系统的完整需求分析、设计与测试过程见本人毕业论文（未公开，可面试时讲解）
- 本项目用于学习与演示，未附开源许可证；如需引用请先联系作者
