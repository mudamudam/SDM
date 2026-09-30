import time

class TestMechanism:
    def __init__(self, name):
        self.name = name
        self.start_time = None
        self.total_time = 1000  # 假设已有1000秒累计时间
        self.last_written_hour = 0

    def get_current_total_time(self):
        current_time = int(time.time())
        if self.start_time is not None:
            return self.total_time + (current_time - self.start_time)
        else:
            return self.total_time

# 模拟场景：机构已经激活了一段时间
mech = TestMechanism('非工作通电时间')
current_time = int(time.time())

# 模拟机构已经激活了10秒
mech.start_time = current_time - 10
mech.total_time = 1000

print(f'初始状态:')
print(f'  start_time: {mech.start_time}')
print(f'  total_time: {mech.total_time}')
print(f'  get_current_total_time(): {mech.get_current_total_time()}')

# 模拟update()调用
previous_total_time = mech.total_time  # 1000
current_total_time = mech.get_current_total_time()  # 1010 (因为已经激活了10秒)

print(f'\n模拟update()调用:')
print(f'  previous_total_time: {previous_total_time}')
print(f'  current_total_time: {current_total_time}')
print(f'  时间差: {abs(current_total_time - previous_total_time)}秒')

# 检查修复逻辑
if abs(current_total_time - previous_total_time) > 1:
    print(f'  -> 时间变化超过1秒，changed应该被设置为True')
    print(f'  -> 这将触发保存到数据库和JSON')
else:
    print(f'  -> 时间变化不超过1秒，changed保持为False')

print(f'\n结论:')
print(f'修复后的逻辑应该能检测到时间累计并触发保存')

print(f'\n实际运行验证:')
print(f'1. 重启CT2服务: python CT1_Device_Health.py --service ct2')
print(f'2. 确认power_cb信号为1 (使用read.py读取3010.2)')
print(f'3. 观察日志中是否有"检测到时间累计"记录')
print(f'4. 检查数据库SDM_DATA.db中的mechanism_time表')
print(f'5. 检查内存区地址13800的值是否更新')

print(f'\n预期结果:')
print(f'当power_cb信号为1时，非工作通电时间应该开始累加')
print(f'数据库和内存区中的数据应该实时更新')
print(f'日志中应该频繁出现"检测到时间累计"记录')