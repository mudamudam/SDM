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

---

## 4. 部署速通指令（SSH 到 Linux 后逐条执行）

### 4.1 创建目录与脚本

```bash
# 创建脚本目录
mkdir -p ~/sgzn/SDM/watchdog

# 创建 watchdog.sh（直接在Linux上创建，避免CRLF换行符问题）
cat > ~/sgzn/SDM/watchdog/watchdog.sh << 'WATCHDOGEOF'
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
WATCHDOGEOF

# 给执行权限
chmod +x ~/sgzn/SDM/watchdog/watchdog.sh
```

### 4.2 创建 systemd 服务文件

```bash
# 创建 sdm-server.service
sudo tee /etc/systemd/system/sdm-server.service > /dev/null << 'SERVICEEOF'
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
SERVICEEOF

# 创建 sdm-server-watchdog.service
sudo tee /etc/systemd/system/sdm-server-watchdog.service > /dev/null << 'WATCHDOGSVCEOF'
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
WATCHDOGSVCEOF
```

### 4.3 启动服务并设置开机自启

```bash
# 重新加载 systemd 配置
sudo systemctl daemon-reload

# 启动服务
sudo systemctl start sdm-server.service
sudo systemctl start sdm-server-watchdog.service

# 设置开机自启
sudo systemctl enable sdm-server.service
sudo systemctl enable sdm-server-watchdog.service

# 验证状态
systemctl status sdm-server.service --no-pager | head -10
systemctl status sdm-server-watchdog.service --no-pager | head -10
```

### 4.4 常见问题

| 问题 | 原因 | 解决 |
|------|------|------|
| `status=203/EXEC` | 脚本无执行权限 或 CRLF换行符 | `chmod +x` + `sed -i 's/\r$//' watchdog.sh` |
| `Interactive authentication required` | 普通用户无 sudo 权限 | 所有 systemctl 命令前加 `sudo` |
| 服务启动后又立即停止 | Python路径不对 | 检查 `ExecStart` 中的 python3 路径是否存在 |
| 看门狗不触发重启 | 权限不够 | 确保 watchdog 服务有 `systemctl start` 权限 |
| 日志为空 | 日志目录权限 | `sudo chmod 777 /var/log` 或修改 LOGFILE 路径 |
