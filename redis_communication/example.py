#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Redis 通信模块连通性自测示例

用法（在项目根目录下执行）：
    python -m redis_communication.example
    python redis_communication/example.py

执行前请在 config/redis_config.json 中填入真实的 host/port/password。
"""

import os
import sys

# 保证直接以脚本方式运行时也能找到项目根下的 log_config 等模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from redis_communication import get_redis_client, get_redis_manager


def main():
    # ---------- 1. 连接诊断：定位数据库 ----------
    manager = get_redis_manager()
    print(f"连接配置: {manager.config!r}")
    print(f"连接状态: {manager.get_status()}")

    if not manager.ping():
        print("\n[失败] 无法连接 Redis，请检查 config/redis_config.json 中的 host/port/password")
        return

    client = get_redis_client()
    print(f"已注册变量: {client.get_registered_variables()}\n")

    # ---------- 2. 单变量读写 ----------
    ok = client.write_variable("cycle_count", 1024)
    print(f"写入 cycle_count=1024 -> {ok}")
    print(f"读取 cycle_count -> {client.read_variable('cycle_count')} (类型 {type(client.read_variable('cycle_count')).__name__})")

    ok = client.write_variable("last_cycle_info", {"weight": 25.5, "duration": 87})
    print(f"写入 last_cycle_info=dict -> {ok}")
    print(f"读取 last_cycle_info -> {client.read_variable('last_cycle_info')}")

    # ---------- 3. 批量读写 ----------
    ok = client.write_variables({"hoist1_run_time": 123.4, "power_active": 56.7})
    print(f"批量写入 2 个变量 -> {ok}")
    print(f"批量读取 -> {client.read_variables(['hoist1_run_time', 'power_active', 'daily_energy'])}")

    # ---------- 4. hash 表读写 ----------
    ok = client.write_hash_field("CT1:STATUS", "hoist1", "running")
    print(f"hash 写 CT1:STATUS[hoist1]=running -> {ok}")
    print(f"hash 读 CT1:STATUS -> {client.read_hash_all('CT1:STATUS')}")

    # ---------- 5. 清理演示数据 ----------
    status_table = f"{manager.config.key_prefix}:CT1:STATUS" if manager.config.key_prefix else "CT1:STATUS"
    client.delete_key(
        client.get_variable_key("cycle_count"),
        client.get_variable_key("last_cycle_info"),
        client.get_variable_key("hoist1_run_time"),
        client.get_variable_key("power_active"),
        status_table,
    )
    print("\n演示数据已清理，自测完成")


if __name__ == "__main__":
    main()
