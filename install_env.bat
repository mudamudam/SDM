@echo off
echo ============================================
echo SDM - Stayble 项目环境安装脚本
echo ============================================
echo.

REM 检查Python是否安装
echo 检查Python环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo 错误: Python未安装或不在PATH中
    echo 请安装Python 3.7或更高版本
    pause
    exit /b 1
)

REM 获取Python版本
for /f "tokens=2" %%i in ('python --version 2^>^&1') do set PYTHON_VERSION=%%i
echo 检测到Python版本: %PYTHON_VERSION%

REM 检查Python版本是否满足要求
for /f "tokens=1,2 delims=." %%a in ("%PYTHON_VERSION%") do (
    set MAJOR=%%a
    set MINOR=%%b
)

if %MAJOR% LSS 3 (
    echo 错误: Python版本过低，需要Python 3.7+
    pause
    exit /b 1
)

if %MAJOR% EQU 3 (
    if %MINOR% LSS 7 (
        echo 错误: Python版本过低，需要Python 3.7+
        pause
        exit /b 1
    )
)

echo Python版本检查通过
echo.

REM 验证标准库
echo 验证Python标准库...
python -c "import json, sqlite3, socket, struct, threading, multiprocessing, ctypes, os, time, datetime, logging, signal, importlib, pathlib, tempfile, shutil, collections, typing, traceback, stat, sys" >nul 2>&1
if errorlevel 1 (
    echo 错误: 标准库验证失败
    echo 请检查Python安装是否完整
    pause
    exit /b 1
)
echo 标准库验证通过
echo.

REM 安装第三方依赖
echo 安装第三方依赖: redis...
python -m pip install redis --quiet --disable-pip-version-check
if errorlevel 1 (
    echo 警告: redis 安装失败，请手动执行: pip install redis
) else (
    echo redis 安装完成
)
echo.

REM 创建必要的目录
echo 创建项目目录结构...
if not exist "config" mkdir config
if not exist "log" mkdir log
echo 目录结构创建完成
echo.

REM 检查数据库文件
echo 检查数据库文件...
if exist "SDM_DATA.db" (
    echo 发现现有数据库文件: SDM_DATA.db
    echo 建议备份现有数据库
) else (
    echo 未找到数据库文件，运行时将自动创建
)
echo.

REM 检查共享库文件
echo 检查共享库文件...
if exist "libpmitmsapi.so" (
    echo 发现共享库文件: libpmitmsapi.so
    echo 注意: 此文件为ARM架构专用
) else (
    echo 警告: 未找到共享库文件 libpmitmsapi.so
    echo SDK通信功能可能受限
)
echo.

REM 显示配置文件
echo 检查配置文件...
dir config\*.json >nul 2>&1
if errorlevel 1 (
    echo 警告: 未找到配置文件
    echo 请确保config目录中有必要的JSON配置文件
) else (
    echo 发现配置文件:
    dir config\*.json /b
)
echo.

REM 显示安装总结
echo ============================================
echo 环境安装完成总结
echo ============================================
echo 1. Python环境: %PYTHON_VERSION% ✓
echo 2. 标准库验证: 通过 ✓
echo 3. 目录结构: 已创建 ✓
echo 4. 数据库文件: %SDM_DATA_STATUS%
echo 5. 共享库文件: %SO_LIB_STATUS%
echo 6. 配置文件: %CONFIG_STATUS%
echo.
echo 下一步操作:
echo 1. 检查config目录中的配置文件
echo 2. 根据需要修改IP地址等配置
echo 3. 运行主程序: python sdm_server.py
echo ============================================
echo.

REM 设置状态变量
if exist "SDM_DATA.db" (set SDM_DATA_STATUS=已存在) else (set SDM_DATA_STATUS=未找到)
if exist "libpmitmsapi.so" (set SO_LIB_STATUS=已存在) else (set SO_LIB_STATUS=未找到)
dir config\*.json >nul 2>&1 && set CONFIG_STATUS=已存在 || set CONFIG_STATUS=未找到

pause