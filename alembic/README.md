# Alembic 迁移说明

本目录用于维护数据库结构迁移，当前已包含一次性迁移脚本：
- `20260315_01_migrate_farmer_basic_auth_schema.py`

该迁移会把 `farmer_basic` 升级到统一账号+农户结构：
- 新增：`username`、`phone`、`password_hash`、`role`、`is_deleted`、`profile_completed`、`created_at`、`updated_at`
- 回填历史数据并加唯一索引（`username`、`phone`）

## 快速执行

```powershell
cd D:\Code\pycharm\agricultural-knowledge-training-master
pip install -r requirements.txt
alembic upgrade head
```

## 查看当前版本

```powershell
alembic current
alembic history
```

## 回滚（谨慎）

```powershell
alembic downgrade -1
```

> 注意：回滚会移除新增字段，可能导致鉴权功能不可用。

