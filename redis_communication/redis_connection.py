#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redis 连接管理模块

负责 Redis 连接的建立、探活、自动重连与命令重试，采用与 database_utils.DatabaseManager
一致的"单例 + 双检锁 + 懒连接"模式：
    - 连接信息（IP/密码/库号）由 redis_config 层提供，本层不感知具体值
    - ping() 探活，失效自动重建（对应 database_utils 的 SELECT 1 探活）
    - 命令失败按指数退避重试，连续错误过多自动重置连接
上层业务只通过 get_redis_manager() 获取实例，无需关心连接细节。
"""

import threading
import time
from typing import Any, Callable, Optional

import redis

from log_config import logger as global_logger
from redis_communication.redis_config import RedisConfig, load_redis_config

logger = global_logger


class RedisConnectionManager:
    """Redis 连接管理器 - 单例模式（懒连接 + ping 探活自动重连）"""

    _instance = None
    _instance_lock = threading.Lock()

    def __new__(cls, config: Optional[RedisConfig] = None):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, config: Optional[RedisConfig] = None):
        # 避免重复初始化（与 DatabaseManager 一致）
        if getattr(self, "_initialized", False):
            return
        self._config = config or load_redis_config()
        self._client: Optional[redis.Redis] = None
        self._conn_lock = threading.Lock()
        self._last_error: Optional[str] = None
        self._error_count = 0
        self._max_errors = 5  # 最大连续错误次数，超过后重置连接
        self._initialized = True

    @property
    def config(self) -> RedisConfig:
        return self._config

    def _create_client(self) -> redis.Redis:
        """根据配置创建新的 Redis 客户端（内置连接池）"""
        cfg = self._config
        pool = redis.ConnectionPool(
            host=cfg.host,
            port=cfg.port,
            password=cfg.password or None,
            db=cfg.db,
            socket_timeout=cfg.socket_timeout,
            socket_connect_timeout=cfg.socket_connect_timeout,
            protocol=int(cfg.protocol),
            decode_responses=True,  # 返回 str 而非 bytes，便于直接使用
        )
        return redis.Redis(connection_pool=pool)

    def get_client(self) -> redis.Redis:
        """获取可用的 Redis 客户端，连接失效时自动重建"""
        with self._conn_lock:
            if self._client is not None:
                try:
                    self._client.ping()
                    return self._client
                except Exception as e:
                    self._last_error = str(e)
                    logger.warning(f"[Redis] 连接无效，重新创建: {e}")
                    self._client = None

            try:
                self._client = self._create_client()
                self._client.ping()  # 触发真实建连并验证
                self._error_count = 0
                logger.info(
                    f"[Redis] 新连接创建成功: {self._config.host}:{self._config.port} db={self._config.db}"
                )
                return self._client
            except Exception as e:
                self._last_error = str(e)
                self._error_count += 1
                self._client = None
                logger.error(f"[Redis] 连接创建失败: {e}")
                raise ConnectionError(f"Redis 连接失败: {e}") from e

    def _reset_connection(self):
        """重置 Redis 连接"""
        with self._conn_lock:
            self._client = None
            self._error_count = 0
            logger.info("[Redis] 连接已重置")

    def execute_with_retry(self, func: Callable[..., Any], *args, **kwargs) -> Any:
        """
        带重试的命令执行：连接类异常按指数退避重试并自动重连

        :param func: 接收 redis 客户端为第一个参数的可调用对象，如 lambda c: c.get("k")
        :return: 命令执行结果；重试耗尽或其他异常时返回 None（不抛出）
        """
        max_retry = max(1, int(self._config.max_retry))
        delay = float(self._config.retry_delay)
        retryable = (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError, ConnectionError)

        for attempt in range(max_retry):
            try:
                client = self.get_client()
                result = func(client, *args, **kwargs)
                self._error_count = 0
                return result
            except retryable as e:
                self._last_error = str(e)
                self._error_count += 1
                if attempt < max_retry - 1:
                    logger.warning(f"[Redis] 连接异常，{delay:.1f}s 后重试 ({attempt + 1}/{max_retry}): {e}")
                    time.sleep(delay)
                    delay *= 2  # 指数退避
                    self._reset_connection()
                else:
                    logger.error(f"[Redis] 重试耗尽，操作失败: {e}")
            except Exception as e:
                self._last_error = str(e)
                self._error_count += 1
                logger.error(f"[Redis] 操作失败: {e}")
                break
            finally:
                # 检查错误次数，必要时重置连接（与 DatabaseManager 一致）
                if self._error_count >= self._max_errors:
                    logger.warning("[Redis] 连续错误次数过多，重置连接")
                    self._reset_connection()

        return None

    def ping(self) -> bool:
        """测试连接是否可用"""
        try:
            client = self.get_client()
            return bool(client.ping())
        except Exception as e:
            self._last_error = str(e)
            return False

    def get_status(self) -> dict:
        """返回连接诊断信息"""
        status = {
            "host": self._config.host,
            "port": self._config.port,
            "db": self._config.db,
            "key_prefix": self._config.key_prefix,
            "connected": False,
            "error_count": self._error_count,
            "last_error": self._last_error,
        }
        try:
            if self._client is not None:
                status["connected"] = bool(self._client.ping())
        except Exception:
            pass
        return status


# 模块级单例工厂（与 database_utils.get_db_manager 风格一致）
_manager: Optional[RedisConnectionManager] = None


def get_redis_manager(config: Optional[RedisConfig] = None) -> RedisConnectionManager:
    """获取全局 Redis 连接管理器（单例）"""
    global _manager
    if _manager is None:
        _manager = RedisConnectionManager(config)
    return _manager
