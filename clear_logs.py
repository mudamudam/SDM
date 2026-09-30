#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志清除脚本
用于清除 SDM 服务中的所有日志文件
"""

import os
import glob
from pathlib import Path

# 日志文件路径配置
LOG_DIRS = ["log", "CYCLE"]

LOG_PATTERNS = [
    "log/sdm.log",
    "log/CT1.log",
    "log/CT2.log",
    "log/CT2_energy.log",
    "log/CT4.log",
    "log/CT6_daily_energy.log",
    "CYCLE/cycle.log",
]


def clear_logs():
    """清除所有日志文件"""
    cleared_files = []
    errors = []

    print("=" * 50)
    print("SDM 日志清除工具")
    print("=" * 50)

    for pattern in LOG_PATTERNS:
        # 支持通配符匹配
        if '*' in pattern:
            files = glob.glob(pattern)
        else:
            files = [pattern] if Path(pattern).exists() else []

        for file_path in files:
            try:
                if Path(file_path).exists():
                    # 获取文件大小
                    file_size = os.path.getsize(file_path)

                    # 清空文件内容而不是删除文件
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write('')

                    cleared_files.append((file_path, file_size))
                    print(f"[已清除] {file_path} ({file_size} bytes)")
            except Exception as e:
                errors.append(f"{file_path}: {str(e)}")
                print(f"[错误] {file_path}: {str(e)}")

    print("=" * 50)
    print(f"清除完成: {len(cleared_files)} 个文件")
    if errors:
        print(f"失败: {len(errors)} 个文件")
    print("=" * 50)

    return cleared_files, errors


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description='SDM 日志清除工具')
    parser.add_argument('-l', '--list', action='store_true', help='仅列出日志文件，不清除')
    parser.add_argument('-f', '--force', action='store_true', help='强制清除，不确认')

    args = parser.parse_args()

    # 收集日志文件列表
    log_files = []
    for pattern in LOG_PATTERNS:
        if '*' in pattern:
            files = glob.glob(pattern)
        else:
            files = [pattern] if Path(pattern).exists() else []
        log_files.extend(files)

    if not log_files:
        print("未找到任何日志文件")
        return

    print("\n找到以下日志文件:")
    total_size = 0
    for f in log_files:
        size = os.path.getsize(f) if Path(f).exists() else 0
        total_size += size
        print(f"  - {f} ({size} bytes)")
    print(f"总大小: {total_size} bytes")

    if args.list:
        return

    # 确认清除
    if args.force:
        confirm = 'y'
    else:
        confirm = input("\n确认清除所有日志文件? (y/n): ").strip().lower()

    if confirm == 'y':
        clear_logs()
    else:
        print("已取消")


if __name__ == "__main__":
    main()
