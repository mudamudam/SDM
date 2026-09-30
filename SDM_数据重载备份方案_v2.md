# SDM 本地持久化数据重载服务 - 数据重载与备份方案

## 文档信息

| 项目 | 值 |
|------|-----|
| 文档版本 | v2.0 |
| 创建日期 | 2026-03-12 |
| 项目名称 | SDM (System Data Manager) |
| 设备部署路径 | `/home/firefly/sgzn/SDM/` |
| 本地开发路径 | `D:\苏港\扬州岗\代码文件\原型机\0312\SDM\` |

---

## 一、概述

本方案用于解决设备重启后，SDM 服务自动启动时无法正确加载持久化数据的问题。

通过多级恢复机制和自动备份功能，确保数据不会丢失。

### 需要重载的数据

| 服务模块 | 数据类型 | 文件路径 | 说明 |
|----------|----------|----------|------|
| CT1_Device_Health | 数据库 | SDM_DATA.db | 设备健康状态数据 |
| CT2_Device_Efficiency | 数据库 | SDM_DATA.db | 设备效率数据 |
| CT4_daily_energy | JSON文件 | config/load_CT4.json | 日能耗数据 |
| CYCLE | JSON文件 | config/load_CT7.json | 计重/作业循环数据 |

---

## 二、数据加载流程

### 流程图

```
设备重启 → SDM服务自动启动
    │
    ▼
步骤1: 从主文件加载
    │  ✓ 成功 → 返回数据，继续运行
    │  ✗ 失败
    ▼
步骤2: 从备份目录恢复（最新备份）
    │  ✓ 成功 → 写回主路径，返回数据
    │  ✗ 失败
    ▼
步骤3: 尝试更早的备份（最多5个）
    │  ✓ 成功 → 写回主路径，返回数据
    │  ✗ 失败
    ▼
停止整个SDM服务及所有子服务
```

---

## 三、自动备份机制

### 备份目录结构

```
config/store/
├── SDM_DB/                    # SDM数据库备份目录（CT1+CT2共用）
│   ├── backup_20260312_143000.db
│   ├── backup_20260312_143500.db
│   ├── backup_20260312_144000.db
│   ├── backup_20260312_144500.db
│   └── backup_20260312_145000.db  (最新)
├── CT4_JSON/                  # CT4 JSON备份目录
│   └── ...
├── CYCLE_JSON/                # CYCLE JSON备份目录
│   └── ...
└── logs/                      # 日志目录
    └── data_reload.log        # 数据重载日志
```

### 备份规则

| 参数 | 值 | 说明 |
|------|-----|------|
| 备份间隔 | 5分钟 | 每5分钟创建一次备份 |
| 保留数量 | 5个 | 最多保留最近的5个备份 |
| 备份文件格式 | `backup_YYYYMMDD_HHMMSS.ext` | 时间戳命名 |

---

## 四、需要替换/新增的文件

> **本地开发路径：** `D:\苏港\扬州岗\代码文件\原型机\0312\SDM\`
>
> **设备部署路径：** `/home/firefly/sgzn/SDM/`

### 文件清单

| 本地路径 | 设备路径 | 说明 |
|----------|----------|------|
| `data_reload_utils.py` | `/home/firefly/sgzn/SDM/data_reload_utils.py` | **新增** 数据重载与备份工具 |
| `json_utils.py` | `/home/firefly/sgzn/SDM/json_utils.py` | 已有，需集成备份调用 |

### 数据文件路径映射

| 数据类型 | 主文件路径 | 备份目录 |
|----------|------------|----------|
| SDM数据库 | `SDM_DATA.db` | `config/store/SDM_DB/` |
| CT4 JSON | `config/load_CT4.json` | `config/store/CT4_JSON/` |
| CYCLE JSON | `config/load_CT7.json` | `config/store/CYCLE_JSON/` |

---

## 五、部署步骤

### 1. 上传新文件

```bash
# 设备上执行
cp data_reload_utils.py /home/firefly/sgzn/SDM/data_reload_utils.py
cp json_utils.py /home/firefly/sgzn/SDM/json_utils.py
```

### 2. 创建备份目录（代码会自动创建）

```bash
# 设备上执行
mkdir -p /home/firefly/sgzn/SDM/config/store/SDM_DB
mkdir -p /home/firefly/sgzn/SDM/config/store/CT4_JSON
mkdir -p /home/firefly/sgzn/SDM/config/store/CYCLE_JSON
mkdir -p /home/firefly/sgzn/SDM/config/store/logs
```

### 3. 修改服务启动文件

在服务启动时调用数据重载函数：

```python
# sdm_server.py 或启动脚本中
from data_reload_utils import reload_all_data

# 服务启动时
reload_all_data()
```

### 4. 重启服务

```bash
# 设备上执行
sudo systemctl restart sdm-server.service
```

---

## 六、故障排查

### 查看数据重载日志

```bash
cat /home/firefly/sgzn/SDM/config/store/logs/data_reload.log
```

### 查看备份文件

```bash
# SDM 数据库备份（CT1+CT2共用）
ls -la /home/firefly/sgzn/SDM/config/store/SDM_DB/

# CT4 JSON备份
ls -la /home/firefly/sgzn/SDM/config/store/CT4_JSON/
```
