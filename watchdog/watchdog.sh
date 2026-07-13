#!/bin/bash
LOGFILE="/var/log/sdm-server-watchdog.log"

log_msg() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') - $1" >> $LOGFILE
}

log_msg "看门狗启动，开始监控 sdm-server.service"

while true; do
    if systemctl is-active --quiet sdm-server.service; then
        log_msg "sdm-server.service 运行正常"
    else
        log_msg "警告: sdm-server.service 已停止，正在尝试重启..."
        systemctl reset-failed sdm-server.service 2>/dev/null
        systemctl start sdm-server.service
        sleep 2
        if systemctl is-active --quiet sdm-server.service; then
            log_msg "sdm-server.service 重启成功"
        else
            log_msg "错误: sdm-server.service 重启失败，请手动检查"
        fi
    fi
    sleep 120
done
