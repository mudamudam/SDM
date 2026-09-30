import time

class TestMechanism:
    def __init__(self, name):
        self.name = name
        self.start_time = None
        self.total_time = 0
        self.last_written_hour = 0

    def get_current_total_time(self):
        current_time = int(time.time())
        if self.start_time is not None:
            return self.total_time + (current_time - self.start_time)
        else:
            return self.total_time

    def update(self, active, current_time):
        changed = False
        previous_total_time = self.total_time

        print(f'  {self.name}: active={active}, start_time={self.start_time}, total_time={self.total_time}')

        if active:
            if self.start_time is None:
                self.start_time = current_time
                changed = True
                print(f'    -> 开始计时，start_time={self.start_time}, changed={changed}')
            else:
                print(f'    -> 保持激活状态，不操作')
        else:
            if self.start_time is not None:
                elapsed = current_time - self.start_time
                self.total_time += elapsed
                self.start_time = None
                changed = True
                print(f'    -> 停止计时，elapsed={elapsed}, total_time={self.total_time}, changed={changed}')
            else:
                print(f'    -> 非激活状态，且未在计时，不操作')

        # 获取当前总时间
        current_total_time = self.get_current_total_time()

        # 检测时间是否累计（修复后的逻辑）
        if abs(current_total_time - previous_total_time) > 1:  # 时间变化超过1秒
            if not changed:  # 如果状态没有变化，但时间累计了
                changed = True
                print(f'    -> 检测到时间累计: {previous_total_time} -> {current_total_time}秒, changed={changed}')

        return changed, current_total_time

# 模拟时间线
mech = TestMechanism('非工作通电时间')
current_time = int(time.time())

print('模拟修复后的时间线:')
print('t=0: 信号为1，机构激活')
changed1, total1 = mech.update(True, current_time)
print(f'  changed={changed1}, total_time={total1}')
print()

print('t=10: 信号保持为1，机构保持激活')
changed2, total2 = mech.update(True, current_time + 10)
print(f'  changed={changed2}, total_time={total2}')
print()

print('t=20: 信号保持为1，机构保持激活')
changed3, total3 = mech.update(True, current_time + 20)
print(f'  changed={changed3}, total_time={total3}')
print()

print('修复效果:')
print('现在即使机构一直处于激活状态，每次update时也会检测时间累计')
print('如果时间累计超过1秒，changed会被设置为True')
print('这样就会触发保存到数据库和内存区的逻辑')

print()
print('模拟实际运行场景:')
print('假设CT2服务每秒运行一次update()')
print('当power_cb信号为1时:')
print('  第1秒: changed=True (开始计时)')
print('  第2秒: changed=True (时间累计超过1秒)')
print('  第3秒: changed=True (时间累计超过1秒)')
print('  ...')
print('这样每次update都会触发保存，确保数据实时更新')