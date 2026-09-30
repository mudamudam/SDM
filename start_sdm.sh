#!/bin/bash
# SDM服务器启动脚本

echo "================================================"
echo "           SDM服务器启动脚本"
echo "================================================"
echo "服务列表："
echo "  1. CT1_Device_Health.py - 设备健康监控"
echo "  2. CT3_Device_Efficiency.py - 设备效率计算"
echo "  3. CT4_weight.py - 重量累加器"
echo "  4. CT6_daily_energy.py - 日能耗统计"
echo "================================================"

# 检查Python环境
echo "检查Python环境..."
python --version
if [ $? -ne 0 ]; then
    echo "错误：未找到Python环境"
    exit 1
fi

# 检查必要文件
echo "检查必要文件..."
if [ ! -f "sdm_server.py" ]; then
    echo "错误：未找到 sdm_server.py"
    exit 1
fi

if [ ! -f "config/sdm_config.json" ]; then
    echo "警告：未找到配置文件，将创建默认配置"
    python -c "from sdm_server import ConfigManager; ConfigManager('config/sdm_config.json')"
fi

# 检查服务文件
services=("CT1_Device_Health.py" "CT3_Device_Efficiency.py" "CT4_weight.py" "CT6_daily_energy.py")
for service in "${services[@]}"; do
    if [ ! -f "$service" ]; then
        echo "警告：未找到服务文件 $service"
    else
        echo "找到服务文件: $service"
    fi
done

# 启动SDM服务器
echo "启动SDM服务器..."
echo "按 Ctrl+C 停止服务器"
echo "================================================"

python sdm_server.py