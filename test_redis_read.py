#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redis 软编码配置读取测试：读取 config/redis_variables.json 中登记的变量

运行方式（项目根目录下）：
    python test_redis_read.py
    python test_redis_read.py test_Uint32        # 指定单个变量
    python test_redis_read.py 变量A 变量B ...     # 指定多个变量
不带参数时读取注册表中的全部变量。
"""

import sys

from redis_communication import get_redis_client, get_redis_manager


def main():
    client = get_redis_client()

    # 1. 连接诊断
    manager = get_redis_manager()
    print(f"连接目标: {manager.config.host}:{manager.config.port} db={manager.config.db}")
    if not manager.ping():
        print("[失败] 无法连接 Redis，请检查 config/redis_config.json 的 host/port/password")
        return
    print("连接成功\n")

    # 2. 确定要读取的变量：命令行参数指定，否则读全部已注册变量
    names = sys.argv[1:] or client.get_registered_variables()
    print(f"待读取变量: {names}\n")

    # 3. 逐个读取（含类型和原始值展示）
    for name in names:
        value = client.read_variable(name)
        if value is None:
            print(f"  {name} = <未读到>（key 不存在且未配置 default，或读取失败）")
        else:
            print(f"  {name} = {value!r}  (类型: {type(value).__name__})")

    # 4. 批量读取演示（单次 MGET）
    print(f"\n批量读取: {client.read_variables(names)}")

    # 5. 诊断信息
    print(f"连接状态: {client.get_status()}")


if __name__ == "__main__":
    main()
