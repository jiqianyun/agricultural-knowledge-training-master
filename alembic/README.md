# Alembic 迁移说明

本目录用于管理本项目的数据库结构迁移。当前项目已经从“农户基础信息”演进为“统一农户/账号模型”，因此 Alembic 的作用是：

- 初始化并演进 `farmer_basic` 等核心表结构
- 支持登录注册、角色权限、软删除、课程数据等字段升级
- 统一维护历史版本，方便回滚与审计

## 当前迁移文件

- `20260315_01_migrate_farmer_basic_auth_schema.py`
- `20260406_01_add_course_video_tables.py`

## 迁移内容概览

### 1. `20260315_01_migrate_farmer_basic_auth_schema.py`

将 `farmer_basic` 升级为统一账号 + 农户结构，常见新增字段包括：

- `username`
- `phone`
- `password_hash`
- `role`
- `is_deleted`
- `profile_completed`
- `created_at`
- `updated_at`

### 2. `20260406_01_add_course_video_tables.py`

用于支持农业课程功能，补充课程、视频与分类相关表结构。

## 常用命令

### 升级到最新版本

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
alembic -c alembic.ini upgrade head
```

### 查看当前版本

```powershell
alembic -c alembic.ini current
```

### 查看迁移历史

```powershell
alembic -c alembic.ini history
```

### 回滚到上一个版本

```powershell
alembic -c alembic.ini downgrade -1
```

## 使用建议

1. 修改模型或表结构后，先生成新的迁移脚本，再执行 `upgrade head`。
2. 若历史数据存在用户名、手机号冲突，需先清洗再迁移。
3. 回滚前请确认当前线上数据是否允许结构回退。

## 注意事项

- 迁移前请确认 PostgreSQL 连接配置正确。
- 执行迁移前建议先备份数据库。
- 如果后续继续增加课程、错题集、农户管理等功能，应持续通过 Alembic 管理表结构变化。
