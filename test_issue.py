import json
import time
from Reg_Address_Trans import convert_8bit_to_16bit_addr, convert_bit_position

# 加载配置
with open('config/CT1-2_config.json', 'r', encoding='utf-8') as f:
    config = json.load(f)

print('1. 测试地址转换:')
addr = 3010
bit = 2
addr_16bit, bit_offset = convert_8bit_to_16bit_addr(addr)
bit_16bit = convert_bit_position(bit, addr)
print(f'   {addr}.{bit} -> {addr_16bit}.{bit_16bit}')

print()
print('2. 测试逻辑表达式计算:')
# 模拟_create_expression_function的逻辑
def test_expression(expression, signals):
    py_expr = expression.replace(' AND ', ' and ').replace(' OR ', ' or ').replace(' NOT ', ' not ')
    try:
        local_vars = {}
        for signal_name in signals.keys():
            local_vars[signal_name] = signals.get(signal_name, False)

        allowed_names = {'and', 'or', 'not', 'True', 'False', 'true', 'false'}
        cleaned_expr = py_expr.replace('(', ' ').replace(')', ' ')
        for token in cleaned_expr.split():
            if token and token not in allowed_names and token not in signals:
                print(f'警告: 表达式包含未知变量: {token}')
                return False

        result = eval(py_expr, {"__builtins__": {}}, local_vars)
        return bool(result)
    except Exception as e:
        print(f'评估逻辑表达式失败: {expression}, 错误: {e}')
        return False

# 测试信号字典
signals_dict = {
    'power_cb': True,  # 假设读取到的值为1
    'power_km': False,
    'hoist1_run': False,
    'hoist2_run': False,
    'luff_run': False,
    'slew_run1': False,
    'slew_run2': False,
    'travel_op': False,
    'travel_km': False
}

print(f'信号字典: {signals_dict}')

# 测试非工作通电时间的表达式
for mechanism in config['mechanisms']:
    if mechanism['name'] == '非工作通电时间':
        expr = mechanism['logic_expression']
        result = test_expression(expr, signals_dict)
        print(f'  非工作通电时间表达式: "{expr}" -> {result}')
        break

print()
print('3. 测试机构状态机:')
class TestMechanism:
    def __init__(self, name):
        self.name = name
        self.start_time = None
        self.total_time = 0
        self.last_written_hour = 0

    def update(self, active, current_time):
        changed = False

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

        return changed

# 模拟时间线
mech = TestMechanism('非工作通电时间')
current_time = int(time.time())

print('模拟时间线:')
print('t=0: 信号为1，机构激活')
changed1 = mech.update(True, current_time)
print(f'  changed={changed1}')
print()

print('t=10: 信号保持为1，机构保持激活')
changed2 = mech.update(True, current_time + 10)
print(f'  changed={changed2}')
print()

print('t=20: 信号保持为1，机构保持激活')
changed3 = mech.update(True, current_time + 20)
print(f'  changed={changed3}')
print()

print('关键发现:')
print('只有当changed为True时，才会保存到数据库和内存区')
print('如果机构一直处于激活状态，changed只在开始时为True')
print('这意味着时间虽然在实际累加，但不会保存到数据库和内存区')

print()
print('4. 测试get_current_total_time逻辑:')
class TestMechanism2:
    def __init__(self, name):
        self.name = name
        self.start_time = None
        self.total_time = 0

    def get_current_total_time(self):
        current_time = int(time.time())
        if self.start_time is not None:
            return self.total_time + (current_time - self.start_time)
        else:
            return self.total_time

mech2 = TestMechanism2('非工作通电时间')
mech2.start_time = current_time
mech2.total_time = 1000

print(f'开始时间: {current_time}')
print(f'累计时间: {mech2.total_time}')
print(f'当前总时间(实时计算): {mech2.get_current_total_time()}')

time.sleep(2)
print(f'2秒后当前总时间: {mech2.get_current_total_time()}')

print()
print('5. 问题总结:')
print('   - 时间在get_current_total_time()中实时计算')
print('   - 但只有changed为True时才会保存到数据库和内存区')
print('   - 如果机构一直激活，changed只在开始时为True')
print('   - 因此时间不会保存，只有每小时推送逻辑会检查并写入Modbus')