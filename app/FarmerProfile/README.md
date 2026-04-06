# 农户画像模块（Farmer Profile）

`FarmerProfile` 模块负责维护农户的基础信息、生产信息、学习信息和画像结果，是本项目中“用户即农户”统一数据模型的核心。

## 一、模块定位

当前项目中，登录账号、名称、手机号、密码与农户基础信息已经统一到同一套农户数据中。该模块的职责是：

- 为注册 / 登录提供统一的农户基础数据支撑
- 为普通用户个人中心提供“仅本人可见”的资料读取与修改能力
- 为管理员提供农户信息管理和查询能力
- 为问答与训练模块生成农户画像上下文

## 二、主要能力

- 农户基础信息 CRUD
- 生产信息维护
- 学习记录与错题反馈
- 农户画像聚合
- 为 RAG / Quiz 提供个性化上下文

## 三、文件说明

- `schemas.py`：请求/响应数据模型
- `models.py`：ORM 模型
- `db_manager.py`：数据库增删改查
- `agent_core.py`：对外业务封装

## 四、当前数据模型说明

统一后的 `farmer_basic` 既承载登录信息，也承载农户的基础身份信息，常见字段包括：

- `farmer_id`
- `name`
- `username`
- `phone`
- `password_hash`
- `role`
- `gender`
- `age`
- `region`
- `education`
- `profile_completed`
- `is_deleted`

生产、学习、画像结果等扩展信息可继续挂接在同一农户主键下。

## 五、典型流程

### 1）注册

用户在前端填写姓名、手机号、账户名、密码等信息后，写入统一农户数据表。

### 2）首次登录补全资料

如果普通用户是新农户，登录后需要先补全基本信息，之后才能进入业务页面。

### 3）个人中心

普通用户只能看到并修改自己的农户信息，不能新增其他农户，也不能查看全部农户。

### 4）管理员查看

管理员可查询所有农户信息，并作为“农户管理”页面的数据基础。

## 六、RAG 上下文输出

该模块还负责将农户结构化数据拼接为自然语言描述，供问答系统使用，例如：

- 姓名、性别、年龄、地区、学历
- 主要作物 / 养殖类型
- 当前学习章节
- 薄弱知识点
- 训练表现与画像标签

## 七、运行与依赖

### 安装依赖

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install sqlalchemy psycopg2-binary pydantic
```

### 数据库要求

- PostgreSQL 12+
- 支持 JSONB、ARRAY、外键与级联删除

## 八、与项目主线的关系

```text
web 登录/注册
  ↓
backend 鉴权与农户接口
  ↓
FarmerProfile 数据模型与业务层
  ↓
RAG / Quiz / 个人中心 / 管理页面
```

## 九、建议的接口

- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/auth/me`
- `GET /api/farmer/me`
- `PUT /api/farmer/me`
- `GET /api/farmer/list`
- `GET /api/farmer/{id}`

## 十、注意事项

- 所有与“个人中心”有关的接口都应以当前登录用户为准。
- 管理员可以查看全量农户，但普通用户只能访问自己的数据。
- 推荐把“农户管理”与“用户管理”统一成一套后台能力，避免两套数据重复维护。
