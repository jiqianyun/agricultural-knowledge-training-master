# 🌾 智能农业知识个性化服务系统 — 前端说明

`web/` 目录是本项目的 **Streamlit 前端层**，负责登录、注册、角色菜单渲染、页面跳转、课程学习、农户管理、知识问答与训练交互。

## 一、前端定位

前端的职责是：

- 提供 **登录 / 注册** 页面，并与后端 JWT 接口对接。
- 根据登录角色动态渲染左侧菜单，完成 **RBAC** 控制。
- 为普通用户提供：农业知识问答、农业课程、知识训练、个人中心（仅本人信息）。
- 为管理员提供：农户管理、课程管理、训练管理等后台页面。
- 统一处理 `Streamlit` 会话状态，避免页面切换时数据串页。

## 二、页面结构建议

```text
web/
├── app.py                 # 前端主入口，统一路由与菜单控制
├── pages/
│   ├── login.py           # 登录页
│   ├── register.py        # 注册页
│   ├── home.py            # 首页 / 仪表盘
│   ├── knowledge_qa.py    # 农业知识问答
│   ├── quiz_training.py   # 知识训练 / 错题集
│   ├── course_center.py   # 农业课程（普通用户）/ 课程管理（管理员）
│   ├── farmer_management.py # 管理员农户管理
│   └── ...                # 其他页面
└── utils/
    ├── api_client.py      # 统一请求封装
    ├── auth.py            # 登录态 / Token 辅助函数
    ├── navigation.py      # 安全跳转工具
    └── ui.py              # 公共 UI 组件
```

## 三、核心页面说明

### 1. `app.py`

- 前端主入口。
- 负责全局样式注入、会话初始化、菜单渲染和页面路由。
- 登录后根据角色动态展示侧边栏。
- 建议统一通过“安全跳转函数”返回到主入口，再由 `app.py` 重新路由，避免 `st.switch_page("pages/...")` 在不同运行目录下出错。

### 2. `pages/login.py`

- 账户名 + 密码登录。
- 调用后端 `/api/auth/login`。
- 成功后把 `access_token`、角色、用户名等写入 `st.session_state`。

### 3. `pages/register.py`

- 支持普通用户 / 管理员注册切换。
- 管理员注册需邀请码：`AGRI-ADMIN-2024`。
- 表单提交后调用后端注册接口，写入统一的农户信息表。

### 4. `pages/course_center.py`

- 普通用户：按“种植业 / 畜牧业 / 林业”等分类观看网课视频。
- 管理员：课程增删改查、视频上传、课程分类管理。

### 5. `pages/quiz_training.py`

- 普通用户：做题训练、错题集查看、训练结果反馈。
- 管理员：可切换农户查看各自错题集，辅助教学与管理。

### 6. `pages/farmer_management.py`

- 管理员农户管理页面。
- 支持分页、搜索、编辑、软删除与详情查看。

## 四、权限与菜单规则

### 普通用户

- 农业知识问答
- 农业课程
- 知识训练
- 个人中心（仅自己的农户信息）

### 管理员

- 农户管理
- 农业课程管理
- 知识训练管理
- 全量数据查看与维护

> 普通用户不能看到或访问管理员专属的农户管理、课程管理、全部错题查看等功能。

## 五、登录态与状态管理

建议在 `st.session_state` 中维护以下关键值：

- `access_token`：JWT Token
- `user_role`：`user` / `admin`
- `current_user`：当前登录用户信息
- `profile_completed`：是否已完成农户基础信息补全
- `active_page`：当前活动页面
- `sidebar_menu`：当前菜单项

### 页面切换原则

- 切换页面前先清理当前页临时状态。
- 所有跳转优先回到 `app.py`，再由主入口决定下一页。
- 避免直接跳转到 `pages/login.py`、`pages/home.py` 这类页面文件路径。

## 六、样式风格建议

本项目前端采用农业主题风格：

- 主色调：绿色、深绿、浅绿
- 辅助色：米白、土壤棕、浅灰
- 风格关键词：生态、科技、清爽、卡片化、轻量化

可在 `app.py` 中统一注入样式，页面内部只负责结构渲染。

## 七、运行方式

### 1）安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
```

### 2）启动后端

```powershell
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

### 3）启动前端

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master\web
streamlit run app.py
```

## 八、常见问题

### 1. `st.switch_page` 报找不到页面
请确保跳转路径与 Streamlit 当前运行目录一致。推荐统一使用主入口调度，不直接跳转到子页面文件。

### 2. 登录后菜单不更新
检查 `st.session_state` 是否在登录成功后正确写入 `user_role` 和 `access_token`。

### 3. 页面样式不统一
把全局 CSS 放到 `app.py`，不要在每个页面中重复写样式。

## 九、开发建议

- 所有 API 调用统一放入 `web/utils/api_client.py`。
- 所有跳转逻辑统一放入 `web/utils/navigation.py`。
- 如果新增页面，需要同步更新 `app.py` 的菜单与权限判断。
