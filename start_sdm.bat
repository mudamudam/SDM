@echo off
chcp 65001 >nul
echo ================================================
echo            SDM服务器启动脚本
echo ================================================
echo 服务列表：
echo   1. CT1_Device_Health.py - 设备健康监控
echo   2. CT3_Device_Efficiency.py - 设备效率计算
echo   3. CT4_weight.py - 重量累加器
echo   4. CT6_daily_energy.py - 日能耗统计
echo ================================================

REM 检查Python环境
echo 检查Python环境...
python --version
if errorlevel 1 (
    echo 错误：未找到Python环境
    pause
    exit /b 1
)

REM 检查必要文件
echo 检查必要文件...
if not exist "sdm_server.py" (
    echo 错误：未找到 sdm_server.py
    pause
    exit /b 1
)

if not exist "config\sdm_config.json" (
    echo 警告：未找到配置文件，将创建默认配置
    python -c "from sdm_server import ConfigManager; ConfigManager('config/sdm_config.json')"
)

REM 检查服务文件
echo 检查服务文件...
set services=CT1_Device_Health.py CT3_Device_Efficiency.py CT4_weight.py CT6_daily_energy.py
for %%s in (%services%) do (
    if exist "%%s" (
        echo 找到服务文件: %%s
    ) else (
        echo 警告：未找到服务文件 %%s
    )
)

REM 启动SDM服务器
echo 启动SDM服务器...
echo 按 Ctrl+C 停止服务器
echo ================================================

python sdm_server.py

pause