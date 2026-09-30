#!/bin/bash

echo "============================================"
echo "SDM - Stayble 项目环境安装脚本 (Linux)"
echo "============================================"
echo ""

# 检查Python是否安装
echo "检查Python环境..."
if ! command -v python3 &> /dev/null; then
    echo "错误: Python3未安装"
    echo "请安装Python 3.7或更高版本:"
    echo "  Ubuntu/Debian: sudo apt-get install python3"
    echo "  CentOS/RHEL: sudo yum install python3"
    echo "  Arch Linux: sudo pacman -S python"
    exit 1
fi

# 获取Python版本
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
echo "检测到Python版本: $PYTHON_VERSION"

# 检查Python版本是否满足要求
IFS='.' read -r MAJOR MINOR PATCH <<< "$PYTHON_VERSION"
if [[ $MAJOR -lt 3 ]]; then
    echo "错误: Python版本过低，需要Python 3.7+"
    exit 1
fi

if [[ $MAJOR -eq 3 && $MINOR -lt 7 ]]; then
    echo "错误: Python版本过低，需要Python 3.7+"
    exit 1
fi

echo "Python版本检查通过"
echo ""

# 验证标准库
echo "验证Python标准库..."
python3 -c "
import json, sqlite3, socket, struct, threading, multiprocessing, ctypes
import os, time, datetime, logging, signal, importlib, pathlib
import tempfile, shutil, collections, typing, traceback, stat, sys
print('所有标准库导入成功')
" 2>/dev/null

if [[ $? -ne 0 ]]; then
    echo "错误: 标准库验证失败"
    echo "请检查Python安装是否完整"
    exit 1
fi
echo "标准库验证通过"
echo ""

# 安装第三方依赖
echo "安装第三方依赖: redis..."
if python3 -m pip install redis --quiet --disable-pip-version-check; then
    echo "redis 安装完成"
else
    echo "警告: redis 安装失败，请手动执行: pip3 install redis"
fi
echo ""

# 创建必要的目录
echo "创建项目目录结构..."
mkdir -p config
mkdir -p log
echo "目录结构创建完成"
echo ""

# 检查数据库文件
echo "检查数据库文件..."
if [[ -f "SDM_DATA.db" ]]; then
    echo "发现现有数据库文件: SDM_DATA.db"
    echo "建议备份现有数据库"
    DB_STATUS="已存在"
else
    echo "未找到数据库文件，运行时将自动创建"
    DB_STATUS="未找到"
fi
echo ""

# 检查共享库文件
echo "检查共享库文件..."
if [[ -f "libpmitmsapi.so" ]]; then
    echo "发现共享库文件: libpmitmsapi.so"

    # 检查文件类型
    if command -v file &> /dev/null; then
        FILE_INFO=$(file libpmitmsapi.so)
        echo "文件信息: $FILE_INFO"
    fi

    # 检查架构
    if [[ "$FILE_INFO" == *"ARM"* ]] || [[ "$FILE_INFO" == *"aarch64"* ]]; then
        echo "注意: 此文件为ARM架构专用"
    fi
    SO_LIB_STATUS="已存在"
else
    echo "警告: 未找到共享库文件 libpmitmsapi.so"
    echo "SDK通信功能可能受限"
    SO_LIB_STATUS="未找到"
fi
echo ""

# 显示配置文件
echo "检查配置文件..."
CONFIG_FILES=$(ls config/*.json 2>/dev/null | wc -l)
if [[ $CONFIG_FILES -eq 0 ]]; then
    echo "警告: 未找到配置文件"
    echo "请确保config目录中有必要的JSON配置文件"
    CONFIG_STATUS="未找到"
else
    echo "发现配置文件:"
    ls config/*.json
    CONFIG_STATUS="已存在 ($CONFIG_FILES 个文件)"
fi
echo ""

# 设置文件权限
echo "设置文件权限..."
chmod +x *.py 2>/dev/null
echo "Python脚本权限设置完成"
echo ""

# 显示安装总结
echo "============================================"
echo "环境安装完成总结"
echo "============================================"
echo "1. Python环境: $PYTHON_VERSION ✓"
echo "2. 标准库验证: 通过 ✓"
echo "3. 目录结构: 已创建 ✓"
echo "4. 数据库文件: $DB_STATUS"
echo "5. 共享库文件: $SO_LIB_STATUS"
echo "6. 配置文件: $CONFIG_STATUS"
echo "7. 文件权限: 已设置 ✓"
echo ""
echo "下一步操作:"
echo "1. 检查config目录中的配置文件"
echo "2. 根据需要修改IP地址等配置"
echo "3. 运行主程序: python3 sdm_server.py"
echo ""
echo "常用命令:"
echo "  # 启动主服务器"
echo "  python3 sdm_server.py"
echo ""
echo "  # 运行CT1设备模块"
echo "  python3 CT1_device.py"
echo ""
echo "  # 检查和修复数据库"
echo "  python3 check_and_fix_db.py"
echo ""
echo "  # 查看日志"
echo "  tail -f log/sdm.log"
echo "============================================"
echo ""

# 检查网络连接（可选）
read -p "是否测试网络连接？(y/n): " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "测试网络连接..."
    if command -v ping &> /dev/null; then
        # 尝试ping一个常用地址
        ping -c 2 8.8.8.8 >/dev/null 2>&1
        if [[ $? -eq 0 ]]; then
            echo "网络连接: 正常 ✓"
        else
            echo "网络连接: 可能有问题（不影响本地运行）"
        fi
    else
        echo "无法测试网络连接（ping命令不可用）"
    fi
fi