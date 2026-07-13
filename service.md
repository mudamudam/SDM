# 10.20.164.16 上的看门狗与 SDM 服务脚本

---

## 1. watchdog.sh — 看门狗监控脚本
**路径**: `/home/firefly/sgzn/SDM/watchdog/watchdog.sh`

```bash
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
```

---

## 2. sdm-server-watchdog.service — 看门狗 systemd 服务
**路径**: `/etc/systemd/system/sdm-server-watchdog.service`

```ini
[Unit]
Description=Watchdog for sdm-server.service - auto restart on failure
After=network.target

[Service]
Type=simple
ExecStart=/home/firefly/sgzn/SDM/watchdog/watchdog.sh
Restart=always
RestartSec=5
StandardOutput=append:/var/log/sdm-server-watchdog.log
StandardError=append:/var/log/sdm-server-watchdog.log

[Install]
WantedBy=multi-user.target
```

---

## 3. sdm-server.service — SDM 服务 systemd 配置
**路径**: `/etc/systemd/system/sdm-server.service`

```ini
[Unit]
Description=SDM Device Monitor Server
After=network.target

[Service]
User=firefly
Group=firefly
WorkingDirectory=/home/firefly/sgzn/SDM
ExecStart=/home/firefly/miniconda3/envs/sdm/bin/python3 /home/firefly/sgzn/SDM/sdm_server.py
Restart=always
Environment="PATH=/home/firefly/miniconda3/envs/sdm/bin"
StandardOutput=null
StandardError=null

[Install]
WantedBy=multi-user.target
```
