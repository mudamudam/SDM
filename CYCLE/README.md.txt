项目名称：工业级抓斗作业循环自动统计与高精度计重系统实现

本项目在边缘计算网关上运行，通过 Modbus TCP 轮询抓斗开闭信号与重量数据，在缺失限位开关的情况下自动识别作业循环，并计算高精度重量。

核心模块
- `test_modbus_communication.py`：提供 Modbus TCP 读写客户端 `EdgeModbusTCP`，支持寄存器读写、位读写、自动重连等。
- `weighing_state_machine.py`：主业务逻辑 `WeighingStateMachine`，包含状态机、消抖、峰值追踪、去极值均值计算与持久化。

通信与数据定义
- 通信方式：Modbus TCP（默认轮询周期 0.2s）。
- 开斗信号：读取寄存器 3233（寄存器地址），使用 bit3 作为 Open。
- 闭斗信号：读取寄存器 3232（寄存器地址），使用 bit4 作为 Close。
- 上升信号：读取寄存器 3233 的 bit5，作为起升上升沿触发信号。
- 重量值：读取寄存器 6600 的 2 字节大端有符号数，再乘以 0.001（即除以 1000）得到实际重量。

状态机逻辑（三阶段）
使用枚举定义状态：`IDLE -> RECORDING -> DISCHARGING`（当前不使用 COMPLETED）。

1) IDLE（空闲）
- 条件：等待闭斗稳定边沿触发后，持续检测起升上升沿。
- 进入 RECORDING：闭斗稳定边沿后出现起升上升沿时进入。

2) RECORDING（重载运输）
- 动作：持续记录重量采样到 `deque(maxlen=100)`；实时更新峰值与峰值时间。
- 触发 DISCHARGING：Open 信号稳定 3s。
- 超时保护：若 `now - cycle_start_time > 600s`，强制回到 IDLE。

3) DISCHARGING（卸料触发）
- 动作：执行“去极值均值法”计算 Final_Weight，并记录触发时间（峰值后 5 秒窗口）。
- 进入下次 RECORDING：闭斗稳定边沿后出现起升上升沿且重量达标时，结算上一周期并开启下一周期（要求已出现过开斗稳定）。

去极值均值法（高精度计重）
- 在 RECORDING 阶段持续采样并追踪峰值。
- DISCHARGING 触发后，从峰值时刻到 5 秒窗口内的样本中：
  - 去除最高 15% 和最低 15% 样本
  - 对剩余 70% 求平均，作为 Final_Weight

消抖机制
- 使用时间窗判定稳定性：开斗/闭斗默认 3 秒（可在初始化参数中调整）；起升信号不做时间稳定，直接使用上升沿。

信号互锁
- 开斗与闭斗信号不能同时为 True，若同时为 True 则视为无效干扰并忽略本次信号。
- 上升信号与开斗信号同时为 True 时，不参与起升触发。

时长阈值
- 若本次作业循环时长小于 10s 或大于 3000s，则不计入次数。

持久化数据（`load_CT7.json`）
- `cycle_count`：累计作业次数
- `last_cycle_weight`：本次重量
- `last_cycle_duration`：本次周期时长
- `last_cycle_full_load_ratio`：本次满斗率（本次重量 / 额定重量 5t）

total.json 输出
- 每次作业循环结算后写入 `total.json`（与 `load_CT7.json` 同级目录），以数组形式追加历史记录，包含本次作业循环时间、重量、满斗率与循环次数。

Modbus 写入（结算后）
- 总循环次数写入地址 13960，字节数 8（uint）
- 本次作业循环重量写入地址 13968，字节数 2（int，重量*100）
- 本次作业循环满斗率写入地址 13970，字节数 2（uint，满斗率*100）
- 本次作业循环时间写入地址 13972，字节数 2（uint，秒）

调试输出
- 当前版本全部使用 `print` 输出，便于直接在控制台观察。
- `debug=True` 时，仅输出状态与信号稳定/互锁信息（不输出原始读取数据）。
- 周期结算会打印次数、重量、满斗率、周期时长。

运行方式
```
python weighing_state_machine.py
```
默认连接 `192.162.22.55:502`，可在 `weighing_state_machine.py` 的入口或初始化参数中修改。

调试建议（PowerShell）
1) 终端 A 运行程序：
```
python -u weighing_state_machine.py
```
2) 终端 B 进行 Modbus 测试或信号写入。
3) 如需保存日志：
```
python -u weighing_state_machine.py 2>&1 | Tee-Object -FilePath .\run.log
Get-Content .\run.log -Wait
```
