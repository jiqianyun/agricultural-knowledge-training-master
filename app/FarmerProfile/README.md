# 农户画像智能体系统（Farmer Profile Agent）

## 目录

- [项目概述](#项目概述)
- [系统架构](#系统架构)
- [文件结构与职责](#文件结构与职责)
- [核心数据流程](#核心数据流程)
- [模块详细说明](#模块详细说明)
  - [schemas.py —— 数据校验层](#schemasspy--数据校验层)
  - [models.py —— ORM 模型层](#modelspy--orm-模型层)
  - [db\_manager.py —— 数据库操作层](#db_managerpy--数据库操作层)
  - [agent\_core.py —— 智能体业务层](#agent_corepy--智能体业务层)
- [数据库表结构](#数据库表结构)
- [API 接口说明](#api-接口说明)
- [环境搭建与启动指南](#环境搭建与启动指南)
- [关键技术实现细节](#关键技术实现细节)
- [完整业务流程示例](#完整业务流程示例)
- [常见问题与注意事项](#常见问题与注意事项)

---

## 项目概述

本系统是一个**农户画像智能体**（Farmer Profile Agent），用于管理农户的全生命周期数据，并为 RAG（检索增强生成）智能体提供结构化的用户上下文信息。

系统的核心目标有三个：

1. **数据管理**：提供农户基础信息、生产信息、学习行为的完整 CRUD 操作。
2. **画像生成**：将多维度数据聚合为自然语言描述，注入到 RAG 系统的 System Prompt 中，使 AI 回答具备个性化能力。
3. **标准化接口**：对外暴露统一的业务操作接口，供 FastAPI 路由层或其他智能体（如 LangChain Tool）直接调用。

典型应用场景：一个农业知识问答系统中，用户提问"我的小麦为什么叶子发黄？"，系统通过农户画像得知该用户位于河南、种植50亩小麦、农业基础为中等水平，从而给出更精准、更贴合实际的回答。

---

## 系统架构

系统采用经典的**四层分层架构**，自上而下依次为：

```
┌─────────────────────────────────────────────────────┐
│              FastAPI 路由层 / LangChain Tool         │  ← 外部调用入口
│                  （本项目未包含）                      │
├─────────────────────────────────────────────────────┤
│              agent_core.py                           │  ← 智能体业务层
│         FarmerProfileAgent 类                        │
│    · RAG 上下文生成                                   │
│    · 业务操作封装（注册/更新/查询）                      │
├─────────────────────────────────────────────────────┤
│              db_manager.py                           │  ← 数据库操作层
│         FarmerDBManager 类                           │
│    · CRUD 操作封装                                    │
│    · JSONB 追加策略                                   │
│    · 联表查询（eager loading）                         │
├─────────────────────────────────────────────────────┤
│              models.py                               │  ← ORM 模型层
│    · SQLAlchemy 声明式模型                             │
│    · PostgreSQL 特殊类型映射（ARRAY、JSONB）            │
│    · 表间关系定义（relationship）                      │
├─────────────────────────────────────────────────────┤
│              schemas.py                              │  ← 数据校验层
│    · Pydantic 请求/响应模型                            │
│    · 类型安全 & 数据验证                               │
└─────────────────────────────────────────────────────┘
                        │
                        ▼
               PostgreSQL 数据库
```

**数据流向**：外部请求 → `agent_core`（业务逻辑） → `db_manager`（数据库操作） → `models`（ORM 映射） → PostgreSQL。其中 `schemas` 贯穿所有层，负责数据校验和类型转换。

---

## 文件结构与职责

| 文件 | 职责 | 核心类 | 依赖关系 |
|------|------|--------|---------|
| `schemas.py` | 定义 API 请求/响应的 Pydantic 数据模型，确保类型安全和数据验证 | `FarmerCreate`、`ProductionUpdate`、`LearningUpdate`、`FarmerContext` 等 | 无（最底层） |
| `models.py` | 定义 SQLAlchemy ORM 模型，映射数据库表结构和表间关系 | `FarmerBasic`、`FarmerProduction`、`FarmerLearning`、`FarmerProfileResult` | 依赖 SQLAlchemy |
| `db_manager.py` | 封装所有数据库 CRUD 操作，处理 JSONB 字段追加和联表查询 | `FarmerDBManager` | 依赖 `models.py`、`schemas.py` |
| `agent_core.py` | 智能体核心，封装业务逻辑，提供 RAG 上下文生成和标准化操作接口 | `FarmerProfileAgent` | 依赖 `db_manager.py`、`schemas.py` |

---

## 核心数据流程

### 流程一：农户注册

```
外部调用 register_farmer(FarmerCreate)
    │
    ▼
agent_core.py: FarmerProfileAgent.register_farmer()
    │  接收 FarmerCreate 校验后的数据
    ▼
db_manager.py: FarmerDBManager.create_farmer()
    │  1. 检查 farmer_id 是否已存在（去重）
    │  2. 创建 FarmerBasic ORM 实例
    │  3. session.add() → session.commit()
    ▼
返回 {"status": "success", "farmer_id": "F001", ...}
```

### 流程二：更新生产信息

```
外部调用 update_production_info(farmer_id, ProductionUpdate)
    │
    ▼
agent_core.py: FarmerProfileAgent.update_production_info()
    │
    ▼
db_manager.py: FarmerDBManager.update_production()
    │  1. 检查农户是否存在
    │  2. 查找已有生产信息
    │  3. 存在 → UPDATE（仅更新非 None 字段）
    │     不存在 → INSERT（创建新记录）
    ▼
返回 {"status": "success", "crops": [...], ...}
```

### 流程三：更新学习记录

```
外部调用 update_learning(farmer_id, LearningUpdate)
    │
    ▼
agent_core.py: FarmerProfileAgent.update_learning()
    │
    ▼
db_manager.py: FarmerDBManager.add_learning_record()
    │  1. 检查农户是否存在
    │  2. 查找最近的学习记录（按 id DESC 排序）
    │  3. 不存在 → 创建新记录
    │  4. 更新基础字段（course_chapter, agri_foundation）
    │  5. JSONB 追加策略：
    │     a. 深拷贝 (copy.deepcopy) 原有列表
    │     b. append 新数据到拷贝
    │     c. 将拷贝重新赋值给字段（触发 ORM 脏检测）
    │  6. 薄弱知识点追加时执行去重逻辑
    ▼
返回 {"status": "success", "current_chapter": "...", ...}
```

### 流程四：RAG 上下文生成（核心）

```
RAG 智能体调用 get_user_profile_for_rag(farmer_id)
    │
    ▼
agent_core.py: FarmerProfileAgent.get_user_profile_for_rag()
    │
    ▼
db_manager.py: FarmerDBManager.get_full_profile()
    │  1. 联表查询（joinedload）：
    │     farmer_basic + farmer_production
    │                   + farmer_learning（取最新一条）
    │                   + farmer_profile_result
    │  2. 组装为 FarmerContext（Pydantic 模型）
    │
    ▼ 回到 agent_core.py
    │  将 FarmerContext 转换为自然语言描述：
    │  "当前用户张三，男，45岁，位于河南省郑州市，
    │   学历高中。主要种植小麦、玉米（50.0亩），
    │   经营类型为家庭农场。农业基础水平：中等……"
    ▼
注入到 RAG 的 System Prompt 中 → 实现个性化回答
```

---

## 模块详细说明

### schemas.py —— 数据校验层

此文件使用 Pydantic v2 定义所有进出系统的数据结构，分为**请求模型（Input）**和**响应模型（Output）**两类。

#### 请求模型

**`FarmerCreate`** —— 农户注册请求

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| `farmer_id` | `str` | 是 | 最大32字符 | 农户唯一标识，主键 |
| `name` | `str` | 是 | 最大50字符 | 姓名 |
| `gender` | `Optional[str]` | 否 | 最大4字符 | 性别（如"男"、"女"） |
| `age` | `Optional[int]` | 否 | 0–120 | 年龄 |
| `region` | `Optional[str]` | 否 | 最大100字符 | 所在地区（如"河南省郑州市"） |
| `education` | `Optional[str]` | 否 | 最大20字符 | 学历（如"高中"、"大专"） |

**`ProductionUpdate`** —— 生产信息更新请求（Upsert 语义）

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| `main_crops` | `Optional[List[str]]` | 否 | — | 主要种植作物列表，如 `["小麦", "玉米"]` |
| `scale` | `Optional[float]` | 否 | ≥ 0 | 经营规模数值 |
| `scale_unit` | `str` | 否 | 默认值"亩"，最大10字符 | 规模单位 |
| `operation_type` | `Optional[str]` | 否 | 最大30字符 | 经营类型（如"家庭农场"、"合作社"） |

**`TrainingRecordInput`** —— 单条培训记录

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `course` | `str` | 是 | 课程名称 |
| `date` | `str` | 是 | 培训日期 |
| `duration` | `str` | 是 | 培训时长 |

**`ScoreRecordInput`** —— 单条考试成绩

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| `subject` | `str` | 是 | — | 科目 |
| `score` | `float` | 是 | 0–100 | 分数 |
| `date` | `str` | 是 | — | 考试日期 |

**`LearningUpdate`** —— 学习行为更新请求

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `course_chapter` | `Optional[str]` | 否 | 当前学习章节 |
| `agri_foundation` | `Optional[str]` | 否 | 农业基础水平（如"初级"、"中等"、"高级"） |
| `new_training` | `Optional[TrainingRecordInput]` | 否 | 新增的培训记录，追加到 JSONB 列表 |
| `new_score` | `Optional[ScoreRecordInput]` | 否 | 新增的考试成绩，追加到 JSONB 列表 |
| `add_weak_topics` | `Optional[List[str]]` | 否 | 新增的薄弱知识点，去重追加 |

#### 响应模型

**`ProductionInfo`** —— 生产信息响应

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `main_crops` | `List[str]` | `[]` | 主要种植作物 |
| `scale` | `Optional[float]` | `None` | 经营规模 |
| `scale_unit` | `str` | `"亩"` | 规模单位 |
| `operation_type` | `Optional[str]` | `None` | 经营类型 |

**`LearningInfo`** —— 学习信息响应

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `course_chapter` | `Optional[str]` | `None` | 当前学习章节 |
| `agri_foundation` | `Optional[str]` | `None` | 农业基础水平 |
| `training_history` | `List[Any]` | `[]` | 培训历史（JSONB 列表） |
| `score_records` | `List[Any]` | `[]` | 考试成绩（JSONB 列表） |
| `weak_topics` | `List[Any]` | `[]` | 薄弱知识点（JSONB 列表） |

**`ProfileResultInfo`** —— 画像结果响应

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `experience_level` | `Optional[str]` | `None` | 经验等级（如"初级"、"中级"、"高级"） |
| `weaknesses` | `List[Any]` | `[]` | 薄弱环节 |
| `focus_topics` | `List[Any]` | `[]` | 关注领域 |
| `updated_at` | `Optional[datetime]` | `None` | 更新时间 |

**`FarmerContext`** —— 农户完整上下文（聚合模型）

这是系统对外输出的核心数据结构，聚合了农户的所有维度信息：

| 字段 | 类型 | 说明 |
|------|------|------|
| `farmer_id` | `str` | 农户ID |
| `name` | `str` | 姓名 |
| `gender` | `Optional[str]` | 性别 |
| `age` | `Optional[int]` | 年龄 |
| `region` | `Optional[str]` | 地区 |
| `education` | `Optional[str]` | 学历 |
| `production` | `Optional[ProductionInfo]` | 生产信息子对象 |
| `learning` | `Optional[LearningInfo]` | 学习信息子对象 |
| `profile_result` | `Optional[ProfileResultInfo]` | 画像结果子对象 |

所有响应模型均设置了 `model_config = {"from_attributes": True}`，允许直接从 SQLAlchemy ORM 对象转换为 Pydantic 模型（即 `model_validate()` 方法可接收 ORM 实例）。

---

### models.py —— ORM 模型层

此文件使用 SQLAlchemy 2.0 的声明式映射风格（`DeclarativeBase` + `Mapped` + `mapped_column`），定义了四张数据库表及其关系。

#### 基类

```python
class Base(DeclarativeBase):
    pass
```

所有 ORM 模型都继承自此基类。在项目启动时可以调用 `Base.metadata.create_all(engine)` 来自动建表。

#### FarmerBasic（农户基础信息表）

表名：`farmer_basic`

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `farmer_id` | `String(32)` | PRIMARY KEY | 农户唯一标识 |
| `name` | `String(50)` | NOT NULL | 姓名 |
| `gender` | `String(4)` | 可为空 | 性别 |
| `age` | `SmallInteger` | 可为空 | 年龄 |
| `region` | `String(100)` | 可为空 | 所在地区 |
| `education` | `String(20)` | 可为空 | 学历 |

关系定义（relationship）：

| 关系名 | 目标模型 | 类型 | 级联策略 | 说明 |
|--------|---------|------|---------|------|
| `production` | `FarmerProduction` | 一对一（`uselist=False`） | `all, delete-orphan` | 删除农户时自动删除生产信息 |
| `learning_records` | `FarmerLearning` | 一对多（`List`） | `all, delete-orphan` | 删除农户时自动删除所有学习记录 |
| `profile_result` | `FarmerProfileResult` | 一对一（`uselist=False`） | `all, delete-orphan` | 删除农户时自动删除画像结果 |

#### FarmerProduction（农户生产信息表）

表名：`farmer_production`

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `farmer_id` | `String(32)` | PRIMARY KEY, FOREIGN KEY → `farmer_basic.farmer_id` | 与农户表的外键关联，`ON DELETE CASCADE` |
| `main_crops` | `ARRAY(Text)` | 可为空 | PostgreSQL 数组类型，存储作物列表，如 `{"小麦","玉米"}` |
| `scale` | `DECIMAL(10,2)` | 可为空 | 经营规模（支持两位小数） |
| `scale_unit` | `String(10)` | 默认值 `'亩'` | 规模单位 |
| `operation_type` | `String(30)` | 可为空 | 经营类型 |

注意：`main_crops` 使用了 PostgreSQL 原生的 `ARRAY` 类型（非 JSONB），这意味着它仅存储简单的文本数组，不支持嵌套结构。

#### FarmerLearning（农户学习行为信息表）

表名：`farmer_learning`

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `id` | `Integer` | PRIMARY KEY, 自增 | 记录主键 |
| `farmer_id` | `String(32)` | FOREIGN KEY → `farmer_basic.farmer_id` | 外键关联，`ON DELETE CASCADE` |
| `course_chapter` | `String(50)` | 可为空 | 当前学习章节 |
| `agri_foundation` | `String(20)` | 可为空 | 农业基础水平 |
| `training_history` | `JSONB` | 默认值 `'[]'::jsonb` | 培训历史记录（JSON 数组） |
| `score_records` | `JSONB` | 默认值 `'[]'::jsonb` | 考试成绩记录（JSON 数组） |
| `weak_topics` | `JSONB` | 默认值 `'[]'::jsonb` | 薄弱知识点（JSON 数组） |

此表的设计特点：一个农户可以有**多条**学习记录（一对多），系统在查询时取 `id` 最大的那条作为"最新学习状态"。JSONB 字段用于存储可变长度的结构化列表数据，适合记录培训、成绩等动态增长的信息。

#### FarmerProfileResult（农户画像结果表）

表名：`farmer_profile_result`

| 列名 | 类型 | 约束 | 说明 |
|------|------|------|------|
| `farmer_id` | `String(32)` | PRIMARY KEY, FOREIGN KEY → `farmer_basic.farmer_id` | 外键关联，`ON DELETE CASCADE` |
| `experience_level` | `String(20)` | 可为空 | 经验等级 |
| `weaknesses` | `JSONB` | 默认值 `'[]'::jsonb` | 薄弱环节 |
| `focus_topics` | `JSONB` | 默认值 `'[]'::jsonb` | 关注领域 |
| `updated_at` | `TIMESTAMP` | 默认值 `CURRENT_TIMESTAMP` | 更新时间 |

#### 表间关系总览

```
farmer_basic (1)
    │
    ├──── (1:1) ──── farmer_production
    │                  FK: farmer_id → farmer_basic.farmer_id
    │
    ├──── (1:N) ──── farmer_learning
    │                  FK: farmer_id → farmer_basic.farmer_id
    │
    └──── (1:1) ──── farmer_profile_result
                       FK: farmer_id → farmer_basic.farmer_id

所有外键均设置 ON DELETE CASCADE（级联删除）
```

---

### db_manager.py —— 数据库操作层

此文件封装了所有与数据库交互的 CRUD 操作，通过 `FarmerDBManager` 类统一管理，供上层 `agent_core.py` 调用。

#### 类初始化

```python
class FarmerDBManager:
    def __init__(self, session: Session):
        self.session = session
```

接收一个 SQLAlchemy `Session` 对象。Session 的生命周期由外部（通常是 FastAPI 的依赖注入）管理。

#### 方法详解

**`create_farmer(data: FarmerCreate) → FarmerBasic`**

功能：注册新农户。

执行逻辑：
1. 通过 `session.get(FarmerBasic, data.farmer_id)` 检查 ID 是否已存在。
2. 如已存在，抛出 `ValueError`。
3. 创建 `FarmerBasic` ORM 实例并写入数据库。
4. 执行 `commit()` 提交事务，`refresh()` 刷新获取数据库生成的默认值。
5. 返回完整的 ORM 对象。

**`update_production(farmer_id: str, data: ProductionUpdate) → FarmerProduction`**

功能：更新或新增生产信息（Upsert 语义）。

执行逻辑：
1. 先检查农户是否存在，不存在则抛出 `ValueError`。
2. 尝试获取现有的生产信息记录。
3. **如果记录已存在**（UPDATE 路径）：仅更新请求中非 `None` 的字段，保留未指定字段的原有值。
4. **如果记录不存在**（INSERT 路径）：创建新的 `FarmerProduction` 实例，对 `main_crops` 字段设默认空列表。
5. 提交事务并返回。

**`add_learning_record(farmer_id: str, data: LearningUpdate) → FarmerLearning`**

功能：添加或更新学习行为记录。

这是系统中最复杂的方法，核心在于 **JSONB 追加策略**。

执行逻辑：
1. 检查农户是否存在。
2. 查找该农户最近的一条学习记录（按 `id` 降序排序取第一条）。
3. 如无记录，创建新的 `FarmerLearning` 实例（JSONB 字段初始化为空列表）。
4. 更新普通字段（`course_chapter`、`agri_foundation`）。
5. 对三个 JSONB 字段执行追加操作：
   - `training_history`：追加新培训记录（`model_dump()` 序列化为字典）。
   - `score_records`：追加新考试成绩。
   - `weak_topics`：去重追加新的薄弱知识点。
6. 提交事务并返回。

JSONB 追加的关键实现——"深拷贝 + 重新赋值"策略：

```python
# 1. 深拷贝原有列表
history = copy.deepcopy(learning.training_history or [])
# 2. 追加新数据
history.append(data.new_training.model_dump())
# 3. 重新赋值（触发 SQLAlchemy 脏检测）
learning.training_history = history
```

为什么需要这样做？SQLAlchemy 默认通过**引用比较**检测字段变更。如果直接对 JSONB 字段内部的列表执行 `.append()`，由于列表引用未变，ORM 不会认为该字段已被修改，导致 `commit()` 时不会生成 UPDATE 语句。深拷贝后重新赋值会创建一个新的列表对象，从而触发脏检测机制。

**`get_full_profile(farmer_id: str) → Optional[FarmerContext]`**

功能：联表查询农户的完整画像数据。

执行逻辑：
1. 使用 `joinedload` 执行 eager loading，一次查询加载所有关联数据（避免 N+1 问题）。
2. 调用 `.unique()` 去重（`joinedload` 一对多关系可能产生重复行）。
3. 如果农户存在多条学习记录，按 `id` 降序排序取最新一条。
4. 使用 Pydantic 的 `model_validate()` 方法将 ORM 对象转换为响应模型。
5. 组装为 `FarmerContext` 聚合对象返回。

---

### agent_core.py —— 智能体业务层

此文件是系统的最上层，也是对外的唯一接口。`FarmerProfileAgent` 类封装了所有业务操作，屏蔽了底层数据库细节。

#### 类初始化

```python
class FarmerProfileAgent:
    def __init__(self, session: Session):
        self.db = FarmerDBManager(session)
```

内部持有一个 `FarmerDBManager` 实例，通过它完成所有数据库操作。

#### 方法详解

**`get_user_profile_for_rag(farmer_id: str) → str`**（核心方法）

功能：为 RAG 智能体生成自然语言格式的用户上下文。

这是本系统最重要的方法，它充当**农户画像智能体**与**RAG 问答智能体**之间的桥梁。生成的文本将被注入到 RAG 系统的 System Prompt 中。

生成逻辑：
1. 调用 `db.get_full_profile()` 获取完整画像数据。
2. 如果农户不存在，返回默认提示文本（建议用户先完善个人信息）。
3. 按照以下顺序拼接自然语言描述：
   - **基础信息段**：姓名、性别、年龄、地区、学历。
   - **生产信息段**：种植作物（用"、"分隔）、经营规模（数值+单位）、经营类型。
   - **学习信息段**：农业基础水平、当前学习进度、薄弱知识点。
   - **画像结果段**：经验等级、重点关注领域。
4. 返回拼接后的完整自然语言字符串。

输出示例：

> 当前用户张三，男，45岁，位于河南省郑州市，学历高中。主要种植小麦、玉米（50.0亩），经营类型为家庭农场。农业基础水平：中等，当前学习进度：第三章-土壤管理。薄弱知识点包括：施肥技术、病虫害防治、土壤改良。经验等级评估为中级。重点关注领域：小麦种植、土壤管理、有机农业。

**`register_farmer(data: FarmerCreate) → dict`**

功能：注册新农户。对外返回统一格式的结果字典。内部捕获 `ValueError`，将异常转化为错误响应。

**`update_production_info(farmer_id: str, data: ProductionUpdate) → dict`**

功能：更新农户生产信息。成功时返回更新后的作物列表。

**`update_learning(farmer_id: str, data: LearningUpdate) → dict`**

功能：更新学习行为记录。成功时返回当前章节和薄弱知识点数量。

**`get_farmer_context(farmer_id: str) → Optional[FarmerContext]`**

功能：获取农户完整上下文（结构化的 Pydantic 对象），适用于需要结构化数据的场景。

**`get_farmer_summary(farmer_id: str) → str`**

功能：获取农户摘要信息（自然语言字符串）。本质上是 `get_user_profile_for_rag` 的别名，可被 LangChain Tool 直接调用。

---

## 数据库表结构

系统依赖 PostgreSQL 数据库，使用了 PostgreSQL 特有的 `ARRAY` 和 `JSONB` 类型。以下是等效的建表 SQL：

```sql
-- 农户基础信息表
CREATE TABLE farmer_basic (
    farmer_id   VARCHAR(32)  PRIMARY KEY,
    name        VARCHAR(50)  NOT NULL,
    gender      VARCHAR(4),
    age         SMALLINT,
    region      VARCHAR(100),
    education   VARCHAR(20)
);

-- 农户生产信息表
CREATE TABLE farmer_production (
    farmer_id      VARCHAR(32) PRIMARY KEY
                   REFERENCES farmer_basic(farmer_id) ON DELETE CASCADE,
    main_crops     TEXT[],                    -- PostgreSQL 数组类型
    scale          DECIMAL(10,2),
    scale_unit     VARCHAR(10) DEFAULT '亩',
    operation_type VARCHAR(30)
);

-- 农户学习行为信息表
CREATE TABLE farmer_learning (
    id               SERIAL PRIMARY KEY,
    farmer_id        VARCHAR(32)
                     REFERENCES farmer_basic(farmer_id) ON DELETE CASCADE,
    course_chapter   VARCHAR(50),
    agri_foundation  VARCHAR(20),
    training_history JSONB DEFAULT '[]'::jsonb,  -- 培训历史 JSON 数组
    score_records    JSONB DEFAULT '[]'::jsonb,  -- 考试成绩 JSON 数组
    weak_topics      JSONB DEFAULT '[]'::jsonb   -- 薄弱知识点 JSON 数组
);

-- 农户画像结果表
CREATE TABLE farmer_profile_result (
    farmer_id        VARCHAR(32) PRIMARY KEY
                     REFERENCES farmer_basic(farmer_id) ON DELETE CASCADE,
    experience_level VARCHAR(20),
    weaknesses       JSONB DEFAULT '[]'::jsonb,
    focus_topics     JSONB DEFAULT '[]'::jsonb,
    updated_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## API 接口说明

以下是 `FarmerProfileAgent` 对外暴露的业务接口，可直接映射为 FastAPI 路由：

| 方法 | 建议路由 | HTTP 方法 | 输入 | 输出 | 说明 |
|------|---------|----------|------|------|------|
| `register_farmer` | `POST /farmers/` | POST | `FarmerCreate` | `dict` | 注册新农户 |
| `update_production_info` | `PUT /farmers/{id}/production` | PUT | `farmer_id` + `ProductionUpdate` | `dict` | 更新生产信息 |
| `update_learning` | `PUT /farmers/{id}/learning` | PUT | `farmer_id` + `LearningUpdate` | `dict` | 更新学习记录 |
| `get_farmer_context` | `GET /farmers/{id}/context` | GET | `farmer_id` | `FarmerContext` | 获取完整结构化上下文 |
| `get_farmer_summary` | （LangChain Tool 内部调用） | — | `farmer_id` | `str` | 获取自然语言摘要 |
| `get_user_profile_for_rag` | （RAG 智能体内部调用） | — | `farmer_id` | `str` | RAG 上下文生成 |

---

## 环境搭建与启动指南

### 1. 环境要求

- **Python**：3.10+
- **数据库**：PostgreSQL 12+（必须支持 JSONB 和 ARRAY 类型）
- **依赖包**：

```
sqlalchemy>=2.0
psycopg2-binary    # PostgreSQL 驱动（或使用 asyncpg 异步驱动）
pydantic>=2.0
```

### 2. 安装依赖

```bash
pip install sqlalchemy psycopg2-binary pydantic
```

### 3. 数据库配置

确保 PostgreSQL 服务已启动，创建数据库：

```sql
CREATE DATABASE farmer_profile_db;
```

### 4. 初始化数据库表

在项目入口中执行建表操作：

```python
from sqlalchemy import create_engine
from your_package.models import Base

DATABASE_URL = "postgresql://username:password@localhost:5432/farmer_profile_db"
engine = create_engine(DATABASE_URL, echo=True)

# 自动创建所有表
Base.metadata.create_all(engine)
```

### 5. 创建 Session 工厂

```python
from sqlalchemy.orm import sessionmaker

SessionLocal = sessionmaker(bind=engine)
```

### 6. 基本使用示例

```python
from sqlalchemy.orm import Session
from your_package.agent_core import FarmerProfileAgent
from your_package.schemas import FarmerCreate, ProductionUpdate, LearningUpdate

# 创建会话
session = SessionLocal()
agent = FarmerProfileAgent(session)

# ① 注册农户
result = agent.register_farmer(FarmerCreate(
    farmer_id="F001",
    name="张三",
    gender="男",
    age=45,
    region="河南省郑州市",
    education="高中"
))
print(result)
# → {"status": "success", "message": "农户 张三 注册成功", "farmer_id": "F001"}

# ② 更新生产信息
result = agent.update_production_info("F001", ProductionUpdate(
    main_crops=["小麦", "玉米"],
    scale=50.0,
    scale_unit="亩",
    operation_type="家庭农场"
))
print(result)
# → {"status": "success", "message": "生产信息更新成功", "crops": ["小麦", "玉米"]}

# ③ 更新学习记录
from your_package.schemas import TrainingRecordInput
result = agent.update_learning("F001", LearningUpdate(
    course_chapter="第三章-土壤管理",
    agri_foundation="中等",
    new_training=TrainingRecordInput(
        course="土壤改良技术培训",
        date="2025-03-01",
        duration="2小时"
    ),
    add_weak_topics=["施肥技术", "病虫害防治"]
))
print(result)
# → {"status": "success", "message": "学习记录更新成功",
#     "current_chapter": "第三章-土壤管理", "weak_topics_count": 2}

# ④ 获取 RAG 上下文
context_text = agent.get_user_profile_for_rag("F001")
print(context_text)
# → "当前用户张三，男，45岁，位于河南省郑州市，学历高中。
#     主要种植小麦、玉米（50.0亩），经营类型为家庭农场。
#     农业基础水平：中等，当前学习进度：第三章-土壤管理。
#     薄弱知识点包括：施肥技术、病虫害防治。"

# ⑤ 获取结构化上下文
context = agent.get_farmer_context("F001")
print(context.model_dump())

# 关闭会话
session.close()
```

### 7. 集成 FastAPI（参考示例）

```python
from fastapi import FastAPI, Depends
from sqlalchemy.orm import Session

app = FastAPI()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.post("/farmers/")
def create_farmer(data: FarmerCreate, db: Session = Depends(get_db)):
    agent = FarmerProfileAgent(db)
    return agent.register_farmer(data)

@app.put("/farmers/{farmer_id}/production")
def update_production(farmer_id: str, data: ProductionUpdate, db: Session = Depends(get_db)):
    agent = FarmerProfileAgent(db)
    return agent.update_production_info(farmer_id, data)

@app.put("/farmers/{farmer_id}/learning")
def update_learning(farmer_id: str, data: LearningUpdate, db: Session = Depends(get_db)):
    agent = FarmerProfileAgent(db)
    return agent.update_learning(farmer_id, data)

@app.get("/farmers/{farmer_id}/context")
def get_context(farmer_id: str, db: Session = Depends(get_db)):
    agent = FarmerProfileAgent(db)
    return agent.get_farmer_context(farmer_id)

@app.get("/farmers/{farmer_id}/rag-context")
def get_rag_context(farmer_id: str, db: Session = Depends(get_db)):
    agent = FarmerProfileAgent(db)
    return {"context": agent.get_user_profile_for_rag(farmer_id)}
```

启动服务：

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 8. 集成 LangChain Tool（参考示例）

```python
from langchain.tools import tool

@tool
def get_farmer_profile(farmer_id: str) -> str:
    """获取农户画像摘要信息，用于个性化回答。"""
    session = SessionLocal()
    try:
        agent = FarmerProfileAgent(session)
        return agent.get_farmer_summary(farmer_id)
    finally:
        session.close()
```

---

## 关键技术实现细节

### JSONB 字段的追加更新机制

这是本项目中最值得关注的技术点。PostgreSQL 的 JSONB 类型在 SQLAlchemy 中以 Python 原生对象（如 `list`、`dict`）呈现，但 ORM 的变更检测机制基于**对象引用比较**——如果直接在原列表上 `.append()`，ORM 不会感知到变化。

系统采用"深拷贝 + 重新赋值"的策略解决此问题：

```python
# ❌ 错误方式（ORM 检测不到变化，不会生成 UPDATE）
learning.training_history.append(new_record)

# ✅ 正确方式（创建新对象，触发脏检测）
history = copy.deepcopy(learning.training_history or [])
history.append(new_record)
learning.training_history = history
```

另一种可选方案是使用 `sqlalchemy.orm.attributes.flag_modified(learning, "training_history")`，但本项目选择了更安全的深拷贝方式。

### Eager Loading 与 N+1 问题

`get_full_profile` 方法使用 `joinedload` 策略一次性加载所有关联数据，避免了懒加载导致的 N+1 查询问题：

```python
stmt = (
    select(FarmerBasic)
    .options(
        joinedload(FarmerBasic.production),
        joinedload(FarmerBasic.learning_records),
        joinedload(FarmerBasic.profile_result),
    )
    .where(FarmerBasic.farmer_id == farmer_id)
)
```

由于 `learning_records` 是一对多关系，`joinedload` 会产生重复行，因此查询结果必须调用 `.unique()` 去重。

### 级联删除策略

所有子表的外键均设置了 `ON DELETE CASCADE`，且 ORM relationship 中配置了 `cascade="all, delete-orphan"`。这意味着删除一条 `farmer_basic` 记录时，其关联的生产信息、所有学习记录和画像结果会被自动清除，无需手动处理。

### Upsert 模式

`update_production` 方法实现了 Upsert（Update or Insert）语义：首先尝试查找现有记录，存在则更新，不存在则新增。虽然代码中导入了 `pg_insert`（PostgreSQL 原生的 `INSERT ... ON CONFLICT` 支持），但当前实现采用的是应用层的手动判断方式，代码可读性更好。

---

## 完整业务流程示例

以下是一个完整的业务场景，展示农户从注册到生成 RAG 上下文的全过程：

```
时间线：
═══════════════════════════════════════════════════════

T1: 农户注册
    POST /farmers/
    Body: {farmer_id: "F001", name: "张三", age: 45, ...}
    → 写入 farmer_basic 表

T2: 录入生产信息
    PUT /farmers/F001/production
    Body: {main_crops: ["小麦","玉米"], scale: 50.0, ...}
    → 写入 farmer_production 表（INSERT）

T3: 首次学习记录
    PUT /farmers/F001/learning
    Body: {course_chapter: "第一章", agri_foundation: "初级",
           new_training: {course: "基础培训", date: "2025-01", duration: "3h"}}
    → 写入 farmer_learning 表（INSERT），training_history = [{...}]

T4: 追加学习记录
    PUT /farmers/F001/learning
    Body: {course_chapter: "第三章",
           new_training: {course: "土壤培训", date: "2025-03", duration: "2h"},
           add_weak_topics: ["施肥技术", "病虫害防治"]}
    → 更新 farmer_learning 表（UPDATE）
      - course_chapter 更新为"第三章"
      - training_history 追加第二条记录
      - weak_topics 新增两个知识点

T5: RAG 问答触发
    用户提问："我的小麦为什么叶子发黄？"
    → RAG 智能体调用 get_user_profile_for_rag("F001")
    → 返回："当前用户张三，男，45岁，位于河南省郑州市……
             薄弱知识点包括：施肥技术、病虫害防治。"
    → 注入 System Prompt
    → AI 结合画像给出个性化回答：
       "张三您好，根据您在河南郑州地区种植50亩小麦的情况，
        叶片发黄可能与以下原因有关……
        考虑到您在施肥技术方面还在学习中，建议……"
```

---

## 常见问题与注意事项

**Q: 为什么项目中没有 FastAPI 路由文件？**

A: 本项目仅包含智能体核心逻辑层。FastAPI 路由层需要根据实际部署需求单独编写（参考上文的集成示例）。`agent_core.py` 的方法注释中已标明了建议的路由映射关系。

**Q: 为什么 `farmer_id` 是 `String(32)` 而不是自增整数？**

A: 采用字符串类型的 ID 允许业务层自定义编号规则（如"F001"、"HN-2025-001"等），更适合农业管理系统中已有编号体系的对接。

**Q: `pg_insert` 在 `db_manager.py` 中被导入但未使用？**

A: `pg_insert`（PostgreSQL 原生 upsert）已导入但当前 `update_production` 方法采用的是应用层判断逻辑。这可能是为后续优化预留的，开发者可以将其改为 `INSERT ... ON CONFLICT DO UPDATE` 语法以提高原子性。

**Q: 学习记录表为何使用一对多而非一对一？**

A: 设计上支持保留历史学习状态的快照。系统在查询时通过 `ORDER BY id DESC LIMIT 1` 取最新记录，但旧记录仍然保留在数据库中，可用于后续的学习轨迹分析。

**Q: JSONB 字段为什么不用 `flag_modified()`？**

A: `copy.deepcopy` + 重新赋值的方式虽然多了一次内存拷贝，但不依赖 SQLAlchemy 的内部 API，代码意图更明确，在多处追加操作中也更不容易遗漏标记。
