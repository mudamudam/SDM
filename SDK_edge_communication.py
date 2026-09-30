# -*- coding: utf-8 -*-
import ctypes
import threading  # 新增：导入线程锁模块

class MemoryReaderWriter:
    def __init__(self, lib_path='./libpmitmsapi.so', memory_size=0):
        self.lock = threading.RLock()  # 修复：使用可重入锁替代普通锁
        try:
            self.lib = ctypes.CDLL(lib_path)
            self.lib.initData(memory_size)
            self.initialized = True
        except OSError as e:
            print(f"Failed to load lib: {e}")
            self.initialized = False

    def connect(self):
        with self.lock:  # 新增：加锁保护连接检查
            if self.initialized:
                try:
                    # 尝试读取某个寄存器
                    self.read_memory(0x0000, 2)  # 示例地址
                    return True
                except Exception as e:
                    print(f"Failed to connect: {e}")
                    return False
            else:
                return False

    def read_memory(self, address, length):
        with self.lock:  # 新增：加锁保护读取操作
            # 设置参数类型
            self.lib.read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint8 * length]
            bytes_array = (ctypes.c_uint8 * length)()
            size = ctypes.c_int(length)
            addr = ctypes.c_int(address)
            # 读取内存
            self.lib.read(addr, size, bytes_array)
            # 组合字节为整数（大端模式）
            combined_value = 0
            for i in range(length):
                combined_value |= bytes_array[length - 1 - i] << (8 * i)
            return combined_value

    def write_memory(self, address, value):
        with self.lock:  # 新增：加锁保护写入操作
            # 不放大数值，直接写入
            scaled_value = int(value)
            # 将整数分成两个字节（大端模式）
            high_byte = (scaled_value >> 8) & 0xFF
            low_byte = scaled_value & 0xFF
            # 准备字节数组（大端模式）
            bytes_array = (ctypes.c_uint8 * 2)()
            bytes_array[0] = high_byte
            bytes_array[1] = low_byte
            # 设置参数类型
            self.lib.write.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint8 * 2]
            size = ctypes.c_int(len(bytes_array))
            addr = ctypes.c_int(address)
            # 写入内存
            self.lib.write(addr, size, bytes_array)

    def write_memory_length(self, address, value, length):
        with self.lock:  # 新增：加锁保护写入操作
            # 准备字节数组（大端模式）
            bytes_array = (ctypes.c_uint8 * length)()
            for i in range(length):
                bytes_array[length - 1 - i] = (value >> (8 * i)) & 0xFF
            # 设置参数类型
            self.lib.write.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint8 * length]
            size = ctypes.c_int(len(bytes_array))
            addr = ctypes.c_int(address)
            # 写入内存
            self.lib.write(addr, size, bytes_array)

    def read_int(self, address, length):
        with self.lock:  # 新增：加锁保护读取操作
            self.lib.read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_uint8)]
            # 创建数组
            bytes_array = (ctypes.c_uint8 * length)()
            size = ctypes.c_int(length)
            addr = ctypes.c_int(address)
            # 调用 C 库函数进行读取
            self.lib.read(addr, size, bytes_array)
            # 将字节数组转换为 32 位有符号整数
            int_value = int.from_bytes(bytes_array, byteorder='big', signed=True)
            return int_value

    def read_bit(self, address, bit_position):
        with self.lock:  # 新增：加锁保护读取操作
            # 读取整个寄存器的值
            combined_value = self.read_memory(address, 1)
            # 计算位掩码
            bit_mask = 1 << bit_position
            # 提取特定位的值
            bit_value = (combined_value & bit_mask) >> bit_position
            return bit_value

    def read_all_bits(self, address):
        with self.lock:  # 新增：加锁保护读取操作
            # 读取整个字节的值（假设 read_memory 返回一个字节，即 0-255 的整数）
            byte_value = self.read_memory(address, 1)
            # 初始化位值列表（索引 0 对应第0位，索引7对应第7位）
            bit_list = []
            # 遍历第0位到第7位（共8位）
            for bit_position in range(8):
                # 提取当前位的值：将字节右移 bit_position 位后，与 1 按位与（仅保留最低位）
                bit_value = (byte_value >> bit_position) & 1
                bit_list.append(bit_value)
            return bit_list

    def read_float32(self, address):
        with self.lock:  # 新增：加锁保护读取操作
            # 设置参数类型,大端ABCD读取4个字节单精度浮点数
            self.lib.read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint8 * 4]
            bytes_array = (ctypes.c_uint8 * 4)()
            size = ctypes.c_int(4)
            addr = ctypes.c_int(address)
            # 读取内存
            self.lib.read(addr, size, bytes_array)
            # 将4个字节组合成32位整数（大端模式）
            uint32_value = (bytes_array[0] << 24) | (bytes_array[1] << 16) | (bytes_array[2] << 8) | bytes_array[3]
            # 将32位整数转换为float
            float_value = ctypes.c_float.from_buffer(ctypes.c_uint32(uint32_value)).value
            return round(float_value, 3)

    def read_xfloat32(self, address):
        with self.lock:  # 新增：加锁保护读取操作
            # 设置参数类型,小端CDAB读取4个字节单精度浮点数
            self.lib.read.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint8 * 4]
            bytes_array = (ctypes.c_uint8 * 4)()
            size = ctypes.c_int(4)
            addr = ctypes.c_int(address)
            # 读取内存
            self.lib.read(addr, size, bytes_array)
            # 将4个字节按CDAB模式组合成32位整数（小端模式）
            # 原顺序为A B C D，按CDAB重新排列
            uint32_value = (bytes_array[2] << 24) | (bytes_array[3] << 16) | (bytes_array[0] << 8) | bytes_array[1]
            # 将32位整数转换为float
            float_value = ctypes.c_float.from_buffer(ctypes.c_uint32(uint32_value)).value
            return round(float_value, 3)

    def write_float32(self, address, value):
        with self.lock:  # 新增：加锁保护写入操作
            # 限制小数最多保留小数点后3位
            rounded_value = round(float(value), 3)
            # 将float转换为32位无符号整数表示（大端模式）
            uint32_val = ctypes.c_uint32.from_buffer(ctypes.c_float(rounded_value)).value
            # 准备4字节数组（大端模式）
            bytes_array = (ctypes.c_uint8 * 4)()
            bytes_array[0] = (uint32_val >> 24) & 0xFF  # 最高位字节
            bytes_array[1] = (uint32_val >> 16) & 0xFF
            bytes_array[2] = (uint32_val >> 8) & 0xFF
            bytes_array[3] = uint32_val & 0xFF  # 最低位字节
            # 设置参数类型
            self.lib.write.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint8 * 4]
            size = ctypes.c_int(4)
            addr = ctypes.c_int(address)
            # 写入内存
            self.lib.write(addr, size, bytes_array)