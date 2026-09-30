#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SDM服务监控脚本
监测 sdm-server.service 运行状态，如果服务停止则自动重启
"""

import subprocess
import time
import sys
import signal
import os
from datetime import datetime

# 服务名称
SERVICE_NAME = "sdm-server.service"
MONITOR_SERVICE = "sdm-monitor"
CHECK_INTERVAL = 30  # 检测间隔（秒）

# 日志文件
LOG_FILE = "/home/firefly/sgzn/SDM/log/sdm_monitor.log"


def get_timestamp():
    """获取当前时间戳"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def write_log(message):
    """写入日志"""
    try:
        log_dir = os.path.dirname(LOG_FILE)
        if log_dir and not os.path.exists(log_dir):
            os.makedirs(log_dir, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{get_timestamp()} - {message}\n")
    except Exception as e:
        print(f"[警告] 日志写入失败: {e}")

# 信号标志
running = True


def signal_handler(signum, frame):
    global running
    running = False
    print(f"[监控] 接收到信号 {signum}，停止监控...")


def check_service_status():
    """检查服务状态"""
    try:
        result = subprocess.run(
            ["systemctl", "is-active", SERVICE_NAME],
            capture_output=True,
            text=True,
            timeout=5
        )
        status = result.stdout.strip()
        return status == "active"
    except subprocess.TimeoutExpired:
        return False
    except Exception as e:
        print(f"[监控] 检查服务状态失败: {e}")
        return False


def restart_service():
    """重启服务"""
    try:
        print(f"[监控] 检测到 {SERVICE_NAME} 已停止，正在重启...")
        subprocess.run(
            ["sudo", "systemctl", "restart", SERVICE_NAME],
            check=True,
            timeout=30
        )
        print(f"[监控] ✓ {SERVICE_NAME} 重启成功")
        return True
    except subprocess.TimeoutExpired:
        print(f"[监控] ✗ {SERVICE_NAME} 重启超时")
        return False
    except subprocess.CalledProcessError as e:
        print(f"[监控] ✗ {SERVICE_NAME} 重启失败: {e}")
        return False
    except Exception as e:
        print(f"[监控] ✗ {SERVICE_NAME} 重启失败: {e}")
        return False


def main():
    global running

    # 设置信号处理
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    timestamp = get_timestamp()
    print("=" * 50)
    print("SDM 服务监控程序启动")
    print(f"监测服务: {SERVICE_NAME}")
    print(f"检测间隔: {CHECK_INTERVAL} 秒")
    print(f"日志文件: {LOG_FILE}")
    print("=" * 50)

    # 写入启动日志
    write_log(f"=== 监控程序启动 {timestamp} ===")
    write_log(f"监测服务: {SERVICE_NAME}")
    write_log(f"检测间隔: {CHECK_INTERVAL} 秒")

    consecutive_failures = 0

    # 初始检查，等待服务完全启动
    print("[监控] 等待 SDM 服务启动...")
    time.sleep(10)

    while running:
        try:
            is_active = check_service_status()
            timestamp = get_timestamp()

            if is_active:
                msg = f"✓ {SERVICE_NAME} 运行正常"
                print(f"[{timestamp}] [监控] {msg}")
                write_log(msg)
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                msg = f"✗ {SERVICE_NAME} 已停止 (第 {consecutive_failures} 次检测)"
                print(f"[{timestamp}] [监控] {msg}")
                write_log(msg)

                # 连续3次检测失败才重启（避免抖动）
                if consecutive_failures >= 3:
                    restart_time = get_timestamp()
                    write_log(f"准备重启 {SERVICE_NAME}...")
                    success = restart_service()
                    if success:
                        write_log(f"✓ {SERVICE_NAME} 重启成功 于 {restart_time}")
                    else:
                        write_log(f"✗ {SERVICE_NAME} 重启失败 于 {restart_time}")
                    consecutive_failures = 0

        except Exception as e:
            print(f"[监控] 检测异常: {e}")

        # 分多次睡眠，以便能更快响应信号
        for _ in range(CHECK_INTERVAL):
            if not running:
                break
            time.sleep(1)

    print("[监控] 监控程序已停止")


if __name__ == "__main__":
    main()