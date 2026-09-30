#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redis 配置加载模块 - 定位 Redis 数据库的连接信息（IP、端口、密码、库编号等）

配置从 config/redis_config.json 读取，支持两种结构：
    {"redis": {...}}   嵌套结构（推荐，便于并入 sdm_config_new.json）
    {...}              扁平结构
文件或字段缺失时使用内置默认值，与 sdm_server.py 处理 modbus 配置的方式一致。
"""

import json
import os
from typing import Optional

# 默认配置文件路径（相对项目根目录，运行时工作目录须为项目根）
CONFIG_FILE = "config/redis_config.json"

# 内置默认值：配置文件缺失时的 fallback
DEFAULT_CONFIG = {
    "host": "127.0.0.1",           # Redis 服务器 IP
    "port": 6379,                  # 端口
    "password": "",                # 密码，无密码留空
    "db": 0,                       # 库编号
    "key_prefix": "SDM",           # key 统一前缀，最终 key 形如 SDM:CT1:HOIST1:run_time
    "socket_timeout": 5,           # 读写超时（秒）
    "socket_connect_timeout": 3,   # 建连超时（秒）
    "protocol": 2,                 # RESP 协议版本：2 兼容性最好，3 为 Redis 6+ 新协议
    "max_retry": 3,                # 命令失败重试次数
    "retry_delay": 0.5,            # 首次重试延迟（秒），按指数退避递增
}


class RedisConfig:
    """Redis 连接配置对象，字段见 DEFAULT_CONFIG"""

    def __init__(self, config_dict: Optional[dict] = None):
        merged = dict(DEFAULT_CONFIG)
        if isinstance(config_dict, dict):
            # 配置中的 None 值不覆盖默认值（如 "password": null）
            merged.update({k: v for k, v in config_dict.items() if v is not None})
        for key, value in merged.items():
            setattr(self, key, value)

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in DEFAULT_CONFIG}

    def __repr__(self) -> str:
        info = self.to_dict()
        if info.get("password"):
            info["password"] = "******"
        return f"RedisConfig({info})"


def load_redis_config(config_file: Optional[str] = None) -> RedisConfig:
    """
    加载 Redis 连接配置

    :param config_file: 配置文件路径，默认 config/redis_config.json
    :return: RedisConfig 对象；文件缺失或解析失败时返回内置默认值
    """
    path = config_file or CONFIG_FILE
    raw = {}
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                # 兼容 {"redis": {...}} 嵌套结构与扁平结构
                raw = data.get("redis", data)
    except (json.JSONDecodeError, OSError) as e:
        print(f"[Redis配置] 加载失败({path})，使用默认配置: {e}")
    return RedisConfig(raw)
