#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redis 软编码写入测试：把 config/redis_variables.json 中配置的 write_value 写入 Redis

运行方式（项目根目录下）：
    python test_redis_write.py                    # 写入所有配置了 write_value 的变量
    python test_redis_write.py write_demo         # 只写指定变量（仍按配置的 write_value）
    python test_redis_write.py write_demo 889900  # 指定变量并临时用给定值覆盖写入

写入值在 config/redis_variables.json 各变量条目的 "write_value" 字段中配置，
修改后重新运行本脚本即生效（新进程自动加载最新配置）。
"""

import sys

from redis_communication import get_redis_client, get_redis_manager


def main():
    client = get_redis_client()

    manager = get_redis_manager()
    print(f"连接目标: {manager.config.host}:{manager.config.port} db={manager.config.db}")
    if not manager.ping():
        print("[失败] 无法连接 Redis，请检查 config/redis_config.json 的 host/port/password")
        return

    args = sys.argv[1:]

    # 用法一/二：按注册表 write_value 写入
    if not args:
        print("\n--- 批量按配置写入 (write_all_configured) ---")
        results = client.write_all_configured()
        if not results:
            print("注册表中没有配置 write_value 的变量，请在 config/redis_variables.json 中添加")
        for name, ok in results.items():
            print(f"  {name}: 写入{'成功' if ok else '失败'} -> 当前值 {client.read_variable(name)!r}")
        return

    name = args[0]
    # 用法三：命令行临时指定值（优先级高于配置，仅本次运行有效）
    if len(args) >= 2:
        value = json_value(args[1])
        print(f"\n--- 临时指定值写入: write_variable({name!r}, {value!r}) ---")
        ok = client.write_variable(name, value)
    # 用法二：按配置写入单个变量
    else:
        print(f"\n--- 按配置写入: write_configured_value({name!r}) ---")
        ok = client.write_configured_value(name)

    print(f"  写入{'成功' if ok else '失败'} -> 当前值 {client.read_variable(name)!r} "
          f"(类型 {type(client.read_variable(name)).__name__})")


def json_value(text):
    """把命令行文本转成合适的 Python 值（int/float/bool/json/字符串）"""
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    if text[:1] in ("{", "["):
        import json
        return json.loads(text)
    return text


if __name__ == "__main__":
    main()
