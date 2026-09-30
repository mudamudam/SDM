import json
import os
import socket
import struct
import threading
import traceback
from typing import Union

import socket
import struct
import threading
from typing import Union


# --- EdgeModbusTCP 类 ---
# 无需修改其他部分，只需要将这个类替换你原来的即可。

class EdgeModbusTCP:
    """
    Modbus TCP 内存读写客户端，支持无符号整型的多字节读写
    功能特性：
    - 支持读写 1/2/4/8 字节的无符号整数和有符号整数
    - 支持大端序（Big-Endian）和小端序（Little-Endian）
    - 自动处理寄存器地址对齐和字节拆分
    """

    def __init__(self, ip_address, port, timeout=5):
        """
        初始化 ModbusTCP 客户端
        :param ip_address: 设备 IP 地址
        :param port: 默认 Modbus TCP 端口为 502
        :param timeout: 套接字超时时间（秒）
        """
        self.ip_address = ip_address
        self.port = port
        self.timeout = timeout
        self.socket = None
        self.transaction_id = 0
        self.lock = threading.Lock()

        # 【新增修改 1/3】: 增加一个关闭状态标志
        # 这个标志用于防止在关机过程中发起新的连接。
        self._is_shutting_down = False

    def connect(self):
        """公开的connect方法，允许外部调用，但受锁保护"""
        with self.lock:
            # 当用户显式调用 connect 时，我们重置关闭标志，允许重新连接。
            # 这使得对象可以被复用。
            self._is_shutting_down = False
            return self._connect()

    def _connect(self):
        """内部连接方法，必须在锁中调用"""
        # 【新增修改 2/3】: 连接前检查关闭标志
        # 如果已标记为正在关闭，则拒绝任何新的连接尝试，直接返回失败。
        if self._is_shutting_down:
            print("连接被中止：客户端正在关闭中。")
            return False

        try:
            if self.socket is None:
                self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.socket.settimeout(self.timeout)
                self.socket.connect((self.ip_address, self.port))
            return True
        except (socket.error, ConnectionRefusedError, TimeoutError) as e:
            if self.socket:
                self.socket.close()
            self.socket = None
            return False
        except Exception as e:
            if self.socket:
                self.socket.close()
            self.socket = None
            return False

    def disconnect(self):
        """
        断开与设备的 TCP 连接，并标记为关闭状态。
        """
        with self.lock:
            # 【新增修改 3/3】: 修改 disconnect 逻辑
            # 1. 首先，立即设置关闭标志，阻止后续任何连接尝试。
            self._is_shutting_down = True

            if self.socket:
                try:
                    # 2. 尝试安全地关闭socket的读写。
                    # 这会立即中断任何阻塞在 recv() 的线程，使其抛出异常并返回。
                    self.socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    # 如果socket已经关闭或处于无效状态，shutdown会报错，可以安全地忽略。
                    pass
                finally:
                    # 3. 最后关闭并清理socket资源。
                    self.socket.close()
                    self.socket = None
                    print("连接已关闭并标记为不可重连状态。")

    def read_single_memory(self, start_register_address: int, byte_count: int = 2,
                           byte_order: str = 'big', dtype: str = 'int'):
        """
        读取内存数据（无符号整型）
        :param start_register_address: 起始寄存器地址
        """
        with self.lock:
            if not self._connect():
                # 注意：如果因为正在关闭而连接失败，这里会直接返回，不会继续执行。
                return None  # 或者可以 raise ConnectionError("Failed to connect to device")

            self._validate_params(byte_count, dtype)
            data_bytes = self._read_data_bytes(start_register_address, byte_count)
            if not data_bytes:
                return None
            fmt = self._get_struct_format(byte_count, dtype, byte_order)
            try:
                return struct.unpack(fmt, data_bytes[:byte_count])[0]
            except struct.error as e:
                print(f"字节解析错误: {e}")
                return None

    def read_multi_memory(self, start_register_address: int, value_count: int,
                          byte_count_per_value: Union[int, list] = 2,
                          byte_order: str = 'big',
                          dtype: Union[str, list] = 'int'):
        """
        一次性读取连续内存区的多个值（支持每个值自定义 byte_count 和 dtype）
        :param start_register_address: 起始寄存器地址
        :param value_count: 要读取的值的数量
        :param byte_count_per_value: 单个 int 或列表，表示每个值的字节数（1/2/4/8）
        :param byte_order: 字节序 ('big'/'little')
        :param dtype: 单个 str 或列表，表示每个值的数据类型 ('int'/'uint')
        :return: 数值列表 或 None（失败时）
        """
        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to device")

            if value_count < 1:
                raise ValueError("value_count 必须大于 0")

            # 参数展开
            if isinstance(byte_count_per_value, int):
                byte_counts = [byte_count_per_value] * value_count
            else:
                if len(byte_count_per_value) != value_count:
                    raise ValueError("byte_count_per_value 长度必须等于 value_count")
                byte_counts = byte_count_per_value

            if isinstance(dtype, str):
                dtypes = [dtype] * value_count
            else:
                if len(dtype) != value_count:
                    raise ValueError("dtype 长度必须等于 value_count")
                dtypes = dtype

            for bc, dt in zip(byte_counts, dtypes):
                self._validate_params(bc, dt)

            total_byte_count = sum(byte_counts)
            raw_bytes = self._read_data_bytes(start_register_address, total_byte_count)
            if not raw_bytes:
                return None

            values = []
            offset = 0
            for i in range(value_count):
                bc = byte_counts[i]
                dt = dtypes[i]
                value_bytes = raw_bytes[offset:offset + bc]

                if byte_order == 'little' and bc > 1:
                    chunks = [value_bytes[j:j + 2] for j in range(0, len(value_bytes), 2)]
                    value_bytes = b''.join(chunk[::-1] for chunk in chunks)[:bc]

                fmt = self._get_struct_format(bc, dt, byte_order)
                try:
                    value = struct.unpack(fmt, value_bytes)[0]
                    values.append(value)
                except struct.error as e:
                    print(f"解析第 {i + 1} 个值时出错: {e}")
                    return None

                offset += bc

            return values

    def read_float32(self, start_register_address: int, byte_order: str = 'big', byte_swap: bool = False):
        """
        读取 32-bit 浮点数
        :param start_register_address: 起始寄存器地址
        :param byte_order: 'big' 或 'little'
        :param byte_swap: 是否进行 16-bit 字节序交换（常见于 Modbus Float32）
        :return: float 或 None
        """
        with self.lock:
            if not self._connect():
                return None
            data_bytes = self._read_data_bytes(start_register_address, 4)
            if not data_bytes or len(data_bytes) < 4:
                return None
            if byte_swap:
                data_bytes = data_bytes[2:4] + data_bytes[0:2]
            fmt = ('>' if byte_order == 'big' else '<') + 'f'
            try:
                return struct.unpack(fmt, data_bytes[:4])[0]
            except struct.error as e:
                print(f"浮点解析错误: {e}")
                return None

    def write_float32(self, start_register_address: int, value: float,
                      byte_order: str = 'big', byte_swap: bool = False) -> bool:
        """
        写入 32-bit 浮点数
        :param start_register_address: 起始寄存器地址
        :param value: 浮点数值
        :param byte_order: 'big' 或 'little'
        :param byte_swap: 是否进行 16-bit 字节序交换（常见于 Modbus Float32）
        :return: 是否成功
        """
        with self.lock:
            if not self._connect():
                return False

            fmt = ('>' if byte_order == 'big' else '<') + 'f'
            try:
                data_bytes = struct.pack(fmt, value)
            except struct.error as e:
                print(f"浮点打包错误: {e}")
                return False

            if byte_swap:
                data_bytes = data_bytes[2:4] + data_bytes[0:2]

            register_address = start_register_address
            register_count = 2

            transaction_id = self._generate_transaction_id()
            request = struct.pack(
                ">HHHBBHHB",
                transaction_id,
                0,  # 协议ID
                7 + 2 * register_count,  # 后续字节数
                1,  # 单元ID
                0x10,  # 功能码：写多个寄存器
                register_address,
                register_count,
                2 * register_count  # 字节数
            ) + data_bytes

            response = self._send_receive(request, transaction_id)
            expected_response = struct.pack(
                ">HHHBBHH",
                transaction_id,
                0,  # 协议ID
                6,  # 后续字节数
                1,  # 单元ID
                0x10,  # 功能码
                register_address,
                register_count
            )
            return response == expected_response

    def write_single_memory(self, start_register_address, value, byte_count=2,
                            byte_order='big', dtype='int'):
        """
        写入内存数据（支持有符号/无符号整型）
        :param start_register_address: 起始寄存器地址
        :param value: 要写入的整数值
        :param byte_count: 数据字节数（1/2/4/8）
        :param byte_order: 字节序 ('big'/'little')
        :param dtype: 数据类型 ('int'/'uint')
        :return: 是否成功
        """
        # 连接设备
        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to device")

            # 参数校验
            self._validate_params(byte_count, dtype)
            self._check_value_range(value, byte_count, dtype)

            # 将整数转换为字节
            data_bytes = self._int_to_bytes(value, byte_count, byte_order, dtype)

            # 计算寄存器地址和数量
            register_address = start_register_address
            register_count = (byte_count + 1) // 2

            # 构建写请求
            transaction_id = self._generate_transaction_id()
            request = struct.pack(
                ">HHHBBHHB",
                transaction_id,
                0,  # 协议ID
                7 + 2 * register_count,  # 后续字节数
                1,  # 单元ID
                0x10,  # 功能码：写多个寄存器
                register_address,
                register_count,
                2 * register_count  # 字节数
            ) + data_bytes.ljust(2 * register_count, b'\x00')  # 对齐填充

            # 发送请求并验证响应
            response = self._send_receive(request, transaction_id)
            expected_response = struct.pack(
                ">HHHBBHH",
                transaction_id,
                0,  # 协议ID
                6,  # 后续字节数
                1,  # 单元ID
                0x10,  # 功能码
                register_address,
                register_count
            )
            return response == expected_response

    def _generate_transaction_id(self):
        self.transaction_id = (self.transaction_id + 1) % 65536
        return self.transaction_id

    def _read_data_bytes(self, start_register_address: int, total_byte_counts: int):
        register_address = start_register_address
        register_count = (total_byte_counts + 1) // 2

        transaction_id = self._generate_transaction_id()
        protocol_id = 0x0000
        data_length = 0x0006
        unit_id = 1
        function_code = 0x03
        mbap = struct.pack(">HHH BB", transaction_id, protocol_id, data_length, unit_id, function_code)
        data = struct.pack(">HH", register_address, register_count)
        request = mbap + data

        response = self._send_receive(request, transaction_id)
        if not response or len(response) < 9:
            return None

        # 验证响应头
        header = response[:9]
        resp_tid, resp_pid, resp_len, resp_uid, resp_fc, byte_len = struct.unpack(">HHHBBB", header)

        if resp_tid != transaction_id:
            print("响应事务ID不匹配（内部读取）")
            return None
        if resp_fc >= 0x80:
            print(f"Modbus异常响应，功能码: {resp_fc}, 异常码: {byte_len}")
            return None

        return response[9:9 + 2 * register_count][:total_byte_counts]

    def _send_receive(self, request, expected_transaction_id):
        # 增加一个重试循环
        for attempt in range(2):  # 尝试最多2次 (即原始尝试 + 1次重连)
            if self.socket is None:
                # 如果 socket 不存在，尝试连接。
                # 注意：这里我们不能调用公开的 connect，因为它会重置关闭标志。
                # 我们需要在锁内直接调用 _connect。
                if not self._connect():
                    # 如果在循环开始时就连接失败，直接放弃
                    return None

            try:
                self.socket.sendall(request)
                response = self.socket.recv(1024)

                if not response:  # 服务器正常关闭连接会收到空字节串
                    raise ConnectionResetError("服务器关闭了连接")

                if len(response) >= 2:
                    received_tid = struct.unpack(">H", response[:2])[0]
                    if received_tid != expected_transaction_id:
                        print(f"事务ID不匹配！期望: {expected_transaction_id}, 收到: {received_tid}")
                        # ID不匹配是严重错误，不应重试
                        return None
                else:
                    raise IOError("响应过短")  # 响应不完整，可以视为IO错误

                return response  # 成功接收到响应，返回

            except (socket.error, OSError, IOError, ConnectionResetError) as e:
                print(f"第 {attempt + 1} 次尝试失败，Socket 通信错误: {e}")

                # 清理掉坏掉的 socket
                if self.socket:
                    self.socket.close()
                self.socket = None

                # 如果这是最后一次尝试，则不再重连，直接退出循环
                if attempt == 1:
                    break

                # 否则，在下一次循环开始时，self.socket is None 会触发 _connect()
                print("尝试重新连接...")

        # 如果循环结束仍未成功，返回 None
        print("通信失败，已放弃。")
        return None

    def _check_value_range(self, value, byte_count, data_type):
        min_val, max_val = self._get_type_range(byte_count, data_type)
        if not (min_val <= value <= max_val):
            raise ValueError(f"数值 {value} 超出 {data_type} {byte_count}字节范围 ({min_val}~{max_val})")

    def _int_to_bytes(self, value, byte_count, byte_order, data_type):
        fmt = self._get_struct_format(byte_count, data_type, byte_order)
        try:
            return struct.pack(fmt, value)
        except struct.error as e:
            raise ValueError(f"数值 {value} 无法转换为 {data_type} {byte_count}字节: {e}")

    @staticmethod
    def _get_type_range(byte_count, data_type) -> tuple:
        if data_type == 'uint':
            return 0, (1 << (8 * byte_count)) - 1
        else:
            bits = 8 * byte_count - 1
            return -(1 << bits), (1 << bits) - 1

    @staticmethod
    def _validate_params(byte_count, data_type):
        if byte_count not in {1, 2, 4, 8}:
            raise ValueError("byte_count 必须为 1/2/4/8")
        if data_type not in {'int', 'uint'}:
            raise ValueError("dtype 必须为 'int' 或 'uint'")

    @staticmethod
    def _get_struct_format(byte_count, data_type, byte_order):
        order_char = '>' if byte_order == 'big' else '<'
        type_char_map = {'int': 'b', 'uint': 'B'}
        size_map = {1: 'b', 2: 'h', 4: 'l', 8: 'q'}
        type_char = size_map[byte_count]
        if data_type == 'uint':
            type_char = type_char.upper()
        return order_char + type_char

    @staticmethod
    def to_bit(result, bit_count, bit_pos):
        if bit_pos >= bit_count * 8:
            raise ValueError("bit_pos 超出范围")
        return bool((result >> bit_pos) & 1)

    def write_bit(self, start_register_address: int, bit_pos: int, bit_value: bool, byte_order: str = 'big') -> bool:
        if not (0 <= bit_pos < 16):
            raise ValueError("bit_pos 必须在 0 到 15 之间")
        current_val = self.read_single_memory(
            start_register_address=start_register_address, byte_count=2, byte_order=byte_order, dtype='uint')
        if current_val is None:
            return False
        if bit_value:
            updated_val = current_val | (1 << bit_pos)
        else:
            updated_val = current_val & ~(1 << bit_pos)
        return self.write_single_memory(
            start_register_address=start_register_address,
            value=updated_val,
            byte_count=2,
            byte_order=byte_order,
            dtype='uint')

    def read_bit(self, start_register_address: int, bit_pos: int, bit_count: int = 2, byte_order: str = 'big') -> bool:
        if not (0 <= bit_pos < 16):
            raise ValueError("bit_pos 必须在 0 到 15 之间")
        current_val = self.read_single_memory(
            start_register_address=start_register_address,
            byte_count=2,
            byte_order=byte_order,
            dtype='uint')
        if current_val is None:
            # 如果读取失败，可能需要决定是返回False还是抛出异常
            return False
        if bit_pos >= bit_count * 8:
            raise ValueError("bit_pos 超出范围")
        return bool((current_val >> bit_pos) & 1)

