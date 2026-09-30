#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redis 通信包 - 统一对外入口

三层解耦结构：
    redis_config.py      配置层：定位 Redis 库（IP/端口/密码/库号，config/redis_config.json）
    redis_connection.py  连接层：单例连接管理、懒连接、ping 探活、指数退避重试
    redis_client.py      API 层：变量注册表映射 + 变量/key/hash 读写

业务脚本使用方式（只依赖本入口，与内部分层完全解耦）：

    from redis_communication import get_redis_client

    client = get_redis_client()
    client.write_variable("cycle_count", 1024)     # 按变量名写
    value = client.read_variable("cycle_count")    # 按变量名读
"""

from redis_communication.redis_config import RedisConfig, load_redis_config
from redis_communication.redis_connection import RedisConnectionManager, get_redis_manager
from redis_communication.redis_client import RedisVariableClient, get_redis_client

__all__ = [
    "RedisConfig",
    "load_redis_config",
    "RedisConnectionManager",
    "get_redis_manager",
    "RedisVariableClient",
    "get_redis_client",
]
