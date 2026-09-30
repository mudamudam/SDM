#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redis 变量读写客户端

业务调用方只需使用"变量名"（如 hoist1_run_time）进行读写，
变量名到 Redis key 的映射由 config/redis_variables.json 注册表管理，
物理 key 结构（前缀、分隔符）对业务代码完全透明——这是本模块与
连接层解耦的关键：连接层管"连哪个库"，本层管"读写哪个变量"。

返回值约定（与 database_utils 一致）：
    - 读操作：失败返回 None，不抛异常
    - 写操作：成功返回 True，失败返回 False
    - 参数错误（如未注册的变量名）：抛 ValueError / 记录日志后返回 None/False

序列化约定：
    - str          原样存储
    - bool         存 "true"/"false"
    - int/float    存十进制字符串
    - dict/list    存 JSON 字符串
    - 已注册变量   按注册表 type 字段在读取时强类型还原（int/float/bool/str/json）
"""

import json
import os
from typing import Any, Dict, List, Optional, Union

from log_config import logger as global_logger
from redis_communication.redis_connection import RedisConnectionManager, get_redis_manager

logger = global_logger

# 变量注册表路径（相对项目根目录）
VARIABLES_FILE = "config/redis_variables.json"

_INT_TYPES = ("int", "integer")
_FLOAT_TYPES = ("float", "number", "real")
_BOOL_TYPES = ("bool", "boolean")
_STR_TYPES = ("str", "string")
_JSON_TYPES = ("json", "dict", "list")


class RedisVariableClient:
    """Redis 变量读写客户端（基于变量注册表 + 通用 key/hash 操作）"""

    def __init__(self,
                 manager: Optional[RedisConnectionManager] = None,
                 variables_file: Optional[str] = None):
        self._manager = manager or get_redis_manager()
        self._variables = self._load_variables(variables_file)

    # ------------------------------------------------------------------
    # 变量注册表
    # ------------------------------------------------------------------
    @staticmethod
    def _load_variables(variables_file: Optional[str] = None) -> Dict[str, dict]:
        """加载变量注册表：变量名 -> {key, type, default, desc}"""
        path = variables_file or VARIABLES_FILE
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                variables = data.get("variables", data) if isinstance(data, dict) else None
                if isinstance(variables, dict):
                    return variables
                logger.error(f"[Redis] 变量注册表格式错误({path})，应为 {{\"variables\": {{...}}}}")
            else:
                logger.warning(f"[Redis] 变量注册表不存在({path})，仅支持通用 key/hash 操作")
        except (json.JSONDecodeError, OSError) as e:
            logger.error(f"[Redis] 变量注册表加载失败({path}): {e}")
        return {}

    def _build_key(self, name: str) -> str:
        """变量名 -> 完整 Redis key（前缀:注册key）"""
        var = self._variables.get(name)
        if var is None:
            raise ValueError(f"未注册的变量: {name}，请在 {VARIABLES_FILE} 中登记")
        key = var.get("key")
        if not key:
            raise ValueError(f"变量 {name} 未配置 key")
        prefix = self._manager.config.key_prefix
        # key_prefix 为空表示 key 直接位于库根目录（不加前缀）
        return f"{prefix}:{key}" if prefix else key

    # ------------------------------------------------------------------
    # 序列化 / 反序列化
    # ------------------------------------------------------------------
    @staticmethod
    def _serialize(value: Any) -> str:
        """统一序列化为字符串存储"""
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        if isinstance(value, str):
            return value
        return str(value)  # int/float

    @staticmethod
    def _cast_value(value: Any, var_type: Optional[str]) -> Any:
        """按注册表声明的类型还原值，转换失败时返回原值"""
        if value is None or not var_type:
            return value
        try:
            if var_type in _INT_TYPES:
                return int(float(value))
            if var_type in _FLOAT_TYPES:
                return float(value)
            if var_type in _BOOL_TYPES:
                if isinstance(value, str):
                    return value.strip().lower() in ("1", "true", "yes", "on")
                return bool(value)
            if var_type in _STR_TYPES:
                return value if isinstance(value, str) else str(value)
            if var_type in _JSON_TYPES:
                return json.loads(value) if isinstance(value, str) else value
        except (ValueError, TypeError, json.JSONDecodeError):
            logger.warning(f"[Redis] 值按类型 {var_type} 还原失败，返回原值: {value!r}")
        return value

    @classmethod
    def _deserialize(cls, raw: Optional[str], var_type: Optional[str] = None) -> Any:
        """反序列化：已注册变量按声明类型还原；未注册 key 做启发式推断"""
        if raw is None:
            return None
        if var_type:
            return cls._cast_value(raw, var_type)
        # 启发式推断：json -> 原样字符串
        stripped = raw.strip()
        if stripped[:1] in ("{", "["):
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                pass
        return raw

    # ------------------------------------------------------------------
    # 按变量名读写（推荐业务使用）
    # ------------------------------------------------------------------
    def _get_raw(self, key: str):
        """
        读取原始 key 值，并区分"连接失败"与"key 不存在"

        :return: (connected, raw)；connected=False 表示连接失败（重试耗尽），
                 connected=True 且 raw=None 表示 key 不存在
        """
        # 成功时恒返回 tuple，execute_with_retry 失败固定返回 None，二者不会混淆
        result = self._manager.execute_with_retry(lambda c: ("ok", c.get(key)))
        if result is None:
            return False, None
        return True, result[1]

    def read_variable(self, name: str) -> Any:
        """
        按变量名读取

        :param name: 注册表中的变量名
        :return: 变量值；连接失败/读取异常返回 None；key 不存在时返回注册表 default
        """
        try:
            key = self._build_key(name)
        except ValueError as e:
            logger.error(f"[Redis] {e}")
            return None
        connected, raw = self._get_raw(key)
        if not connected:
            return None
        if raw is None:
            return self._variables.get(name, {}).get("default")
        return self._deserialize(raw, self._variables.get(name, {}).get("type"))

    def write_variable(self, name: str, value: Any, ttl: Optional[int] = None) -> bool:
        """
        按变量名写入

        :param name: 注册表中的变量名
        :param value: 待写入的值（int/float/str/bool/dict/list）
        :param ttl: 过期时间（秒），None 表示永不过期
        :return: 是否成功
        """
        try:
            key = self._build_key(name)
        except ValueError as e:
            logger.error(f"[Redis] {e}")
            return False
        return self.write_key(key, self._serialize(value), ttl=ttl)

    def read_variables(self, names: List[str]) -> Dict[str, Any]:
        """
        批量按变量名读取（单次 MGET）

        :return: {变量名: 值}；未注册/读取失败的变量值为 None
        """
        result: Dict[str, Any] = {name: None for name in names}
        key_name_map: Dict[str, str] = {}
        for name in names:
            try:
                key_name_map[self._build_key(name)] = name
            except ValueError as e:
                logger.error(f"[Redis] {e}")

        if not key_name_map:
            return result

        keys = list(key_name_map.keys())
        values = self._manager.execute_with_retry(lambda c: c.mget(keys))
        if values is None:
            return result

        for key, raw in zip(keys, values):
            name = key_name_map[key]
            if raw is None:
                result[name] = self._variables.get(name, {}).get("default")
            else:
                result[name] = self._deserialize(raw, self._variables.get(name, {}).get("type"))
        return result

    def write_variables(self, name_value_map: Dict[str, Any], ttl: Optional[int] = None) -> bool:
        """
        批量按变量名写入（pipeline 一次提交）

        :param name_value_map: {变量名: 值}；任一变量未注册则整批放弃（返回 False）
        :return: 是否全部成功
        """
        key_value_map: Dict[str, str] = {}
        for name, value in name_value_map.items():
            try:
                key_value_map[self._build_key(name)] = self._serialize(value)
            except ValueError as e:
                logger.error(f"[Redis] {e}")
                return False

        if not key_value_map:
            return False

        def _pipeline(client):
            pipe = client.pipeline(transaction=False)
            for key, val in key_value_map.items():
                pipe.set(key, val, ex=ttl)
            return pipe.execute()

        return self._manager.execute_with_retry(_pipeline) is not None

    # ------------------------------------------------------------------
    # 按配置值写入（值软编码）
    # ------------------------------------------------------------------
    def write_configured_value(self, name: str) -> bool:
        """
        按注册表中配置的值写入

        值来自 redis_variables.json 该变量条目的 "write_value" 字段，
        修改配置文件后调用 reload_variables() 即可生效，无需改代码。

        :return: 是否成功；变量未注册或未配置 write_value 时返回 False
        """
        var = self._variables.get(name)
        if var is None:
            logger.error(f"[Redis] 未注册的变量: {name}，请在 {VARIABLES_FILE} 中登记")
            return False
        if var.get("write_value") is None:
            logger.error(f"[Redis] 变量 {name} 未配置 write_value，无法按配置写入")
            return False
        return self.write_variable(name, var["write_value"])

    def write_all_configured(self) -> Dict[str, bool]:
        """
        批量按注册表 write_value 写入所有配置了该字段的变量

        :return: {变量名: 是否成功}
        """
        results: Dict[str, bool] = {}
        for name, var in self._variables.items():
            if var.get("write_value") is not None:
                results[name] = self.write_configured_value(name)
        if not results:
            logger.warning("[Redis] 注册表中没有任何变量配置 write_value")
        return results

    def reload_variables(self):
        """重新加载变量注册表（修改配置文件后无需重启进程）"""
        self._variables = self._load_variables()

    # ------------------------------------------------------------------
    # 通用 key 操作（不依赖注册表）
    # ------------------------------------------------------------------
    def read_key(self, key: str) -> Optional[str]:
        """读取原始 key 值（字符串），失败或不存在返回 None"""
        value = self._manager.execute_with_retry(lambda c: c.get(key))
        return value

    def write_key(self, key: str, value: Union[str, int, float], ttl: Optional[int] = None) -> bool:
        """写入原始 key 值"""
        result = self._manager.execute_with_retry(lambda c: c.set(key, value, ex=ttl))
        return result is True

    def delete_key(self, *keys: str) -> bool:
        """删除指定 key"""
        if not keys:
            return False
        result = self._manager.execute_with_retry(lambda c: c.delete(*keys))
        return result is not None

    def exists(self, key: str) -> bool:
        """判断 key 是否存在"""
        result = self._manager.execute_with_retry(lambda c: c.exists(key))
        return bool(result)

    # ------------------------------------------------------------------
    # hash 表操作（一张 hash 视作一张"表格"，field 为行/列名）
    # ------------------------------------------------------------------
    def _build_table_key(self, table: str) -> str:
        prefix = self._manager.config.key_prefix
        return f"{prefix}:{table}" if prefix else table

    def read_hash_field(self, table: str, field: str) -> Optional[str]:
        """读取 hash 表中指定字段的原始值"""
        table_key = self._build_table_key(table)
        return self._manager.execute_with_retry(lambda c: c.hget(table_key, field))

    def write_hash_field(self, table: str, field: str, value: Any) -> bool:
        """写入 hash 表指定字段（值按统一序列化约定存储）"""
        table_key = self._build_table_key(table)
        result = self._manager.execute_with_retry(
            lambda c: c.hset(table_key, field, self._serialize(value))
        )
        return result is not None

    def read_hash_all(self, table: str) -> Dict[str, str]:
        """读取整张 hash 表，失败返回空 dict"""
        table_key = self._build_table_key(table)
        result = self._manager.execute_with_retry(lambda c: c.hgetall(table_key))
        return result or {}

    def delete_hash_field(self, table: str, *fields: str) -> bool:
        """删除 hash 表中指定字段"""
        if not fields:
            return False
        table_key = self._build_table_key(table)
        result = self._manager.execute_with_retry(lambda c: c.hdel(table_key, *fields))
        return result is not None

    # ------------------------------------------------------------------
    # 诊断
    # ------------------------------------------------------------------
    def get_variable_key(self, name: str) -> str:
        """
        返回变量名对应的完整 Redis key（用于诊断/清理演示数据）

        :raises ValueError: 变量未注册时抛出
        """
        return self._build_key(name)

    def get_registered_variables(self) -> List[str]:
        """返回已注册的变量名列表"""
        return list(self._variables.keys())

    def get_status(self) -> dict:
        """返回连接诊断信息（透传连接层）"""
        return self._manager.get_status()


# 模块级工厂（与 database_utils.db_manager 导出风格一致）
_default_client: Optional[RedisVariableClient] = None


def get_redis_client(variables_file: Optional[str] = None) -> RedisVariableClient:
    """获取全局 Redis 变量客户端（单例）"""
    global _default_client
    if _default_client is None:
        _default_client = RedisVariableClient(variables_file=variables_file)
    return _default_client
