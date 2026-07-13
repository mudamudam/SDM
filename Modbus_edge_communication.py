# -*- coding: utf-8 -*-
import socket
import struct
import threading
import traceback
import time
from typing import Union, List


class EdgeModbusTCP:
    """
    Modbus TCP client for reading and writing memory, supporting integers, float32, and bool bits.
    """

    def __init__(self, ip_address: str, port: int = 502, timeout: int = 5):
        self.ip_address = ip_address
        self.port = port
        self.timeout = timeout
        self.socket = None
        self.transaction_id = 0
        self.lock = threading.Lock()

    def connect(self) -> bool:
        with self.lock:
            return self._connect()

    def _connect(self) -> bool:
        try:
            if self.socket is None:
                self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.socket.settimeout(self.timeout)
                self.socket.connect((self.ip_address, self.port))
                # Test connection with a simple request
                self.socket.settimeout(2)  # Set shorter timeout for test
                test_request = struct.pack(">HHHBBHH", 1, 0, 6, 1, 0x03, 0, 1)
                self.socket.sendall(test_request)
                response = self.socket.recv(1024)
                if len(response) < 9:
                    raise ConnectionError("Test connection failed")
                self.socket.settimeout(self.timeout)  # Restore original timeout
            return True
        except (socket.error, ConnectionRefusedError, TimeoutError):
            if self.socket:
                self.socket.close()
            self.socket = None
            return False

    def disconnect(self):
        with self.lock:
            if self.socket:
                self.socket.close()
                self.socket = None
                print("Connection closed.")

    # --- Bit read/write methods ---
    def read_bit(self, register_address: int, bit_position: int) -> Union[int, None]:
        """
        Read single bit value
        :param register_address: Register address
        :param bit_position: Bit position (0-15)
        :return: Bit value (0 or 1), None if failed
        """
        if not (0 <= bit_position <= 15):
            raise ValueError("bit_position must be between 0 and 15")

        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to device.")

            # Read entire register
            transaction_id = self._generate_transaction_id()
            header = struct.pack(">HHHBB", transaction_id, 0, 6, 1, 0x03)
            data = struct.pack(">HH", register_address, 1)
            request = header + data

            response = self._send_receive(request, transaction_id)
            if not response or len(response) < 9:
                return None

            # Parse response data
            byte_count = response[8]
            if byte_count < 2:
                return None

            register_value = struct.unpack(">H", response[9:11])[0]
            # Extract specified bit value
            return (register_value >> bit_position) & 1

    def write_bit(self, register_address: int, bit_position: int, value: bool) -> bool:
        """
        Write single bit value
        :param register_address: Register address
        :param bit_position: Bit position (0-15)
        :param value: Value to write (True/False)
        :return: Write success status
        """
        if not (0 <= bit_position <= 15):
            raise ValueError("bit_position must be between 0 and 15")

        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to device.")

            # Read current register value first
            current_value = self.read_register(register_address)
            if current_value is None:
                return False

            # Set or clear specified bit
            if value:
                new_value = current_value | (1 << bit_position)
            else:
                new_value = current_value & ~(1 << bit_position)

            # Write new register value
            return self.write_register(register_address, new_value)

    def read_register(self, register_address: int) -> Union[int, None]:
        """
        Read single register value
        :param register_address: Register address
        :return: Register value, None if failed
        """
        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to device.")

            transaction_id = self._generate_transaction_id()
            header = struct.pack(">HHHBB", transaction_id, 0, 6, 1, 0x03)
            data = struct.pack(">HH", register_address, 1)
            request = header + data

            response = self._send_receive(request, transaction_id)
            if not response or len(response) < 9:
                return None

            byte_count = response[8]
            if byte_count < 2:
                return None

            return struct.unpack(">H", response[9:11])[0]

    def write_register(self, register_address: int, value: int) -> bool:
        """
        Write single register value
        :param register_address: Register address
        :param value: Value to write (0-65535)
        :return: Write success status
        """
        if not (0 <= value <= 65535):
            raise ValueError("Register value must be between 0 and 65535")

        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to device.")

            transaction_id = self._generate_transaction_id()
            length = 6
            request = struct.pack(
                ">HHHBBHH",
                transaction_id, 0, length, 1, 0x06,
                register_address, value
            )

            response = self._send_receive(request, transaction_id)
            if not response:
                return False

            expected_response = struct.pack(
                ">HHHBBHH",
                transaction_id, 0, 6, 1, 0x06,
                register_address, value
            )
            return response == expected_response

    def read_bits(self, register_address: int, bit_count: int) -> Union[List[int], None]:
        """
        Read multiple bits
        :param register_address: Starting register address
        :param bit_count: Number of bits to read
        :return: List of bit values, None if failed
        """
        if bit_count <= 0 or bit_count > 16:
            raise ValueError("bit_count must be between 1 and 16")

        register_value = self.read_register(register_address)
        if register_value is None:
            return None

        bits = []
        for i in range(bit_count):
            bits.append((register_value >> i) & 1)
        return bits

    def write_bits(self, register_address: int, bit_values: List[bool]) -> bool:
        """
        Write multiple bits
        :param register_address: Register address
        :param bit_values: List of bit values (True/False)
        :return: Write success status
        """
        if not bit_values or len(bit_values) > 16:
            raise ValueError("bit_values must have 1-16 elements")

        # Read current register value first
        current_value = self.read_register(register_address)
        if current_value is None:
            return False

        # Set new register value
        new_value = current_value
        for i, bit_value in enumerate(bit_values):
            if bit_value:
                new_value |= (1 << i)
            else:
                new_value &= ~(1 << i)

        # Write new register value
        return self.write_register(register_address, new_value)

    # --- Read methods (support float32) ---
    def read_multi_memory(self, start_byte_address: int, value_count: int,
                          byte_count_per_value: Union[int, list] = 2,
                          byte_order: str = 'big',
                          dtype: Union[str, list] = 'int',
                          float_format: str = 'standard') -> Union[List[Union[int, float]], None]:
        """
        Read multiple values (support int/uint/float32)
        :param dtype: Data type, can be 'int'/'uint'/'float' (float only supports 4 bytes)
        :param float_format: Float format, 'standard'(Standard), 'byte_swap'(Byte swap),
                            'word_swap'(Word swap), 'reverse'(Full reverse)
        """
        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to device.")

            # Process parameter list
            byte_counts = [byte_count_per_value] * value_count if isinstance(byte_count_per_value,
                                                                             int) else byte_count_per_value
            dtypes = [dtype] * value_count if isinstance(dtype, str) else dtype
            float_formats = [float_format] * value_count if isinstance(float_format, str) else float_format

            # Validate float32 must use 4 bytes
            for bc, dt in zip(byte_counts, dtypes):
                if dt == 'float' and bc != 4:
                    raise ValueError("float type must use 4 bytes (float32)")

            total_byte_count = sum(byte_counts)
            raw_bytes = self._read_data_bytes(start_byte_address, total_byte_count)
            if raw_bytes is None:
                return None

            values, offset = [], 0
            for i in range(value_count):
                bc, dt = byte_counts[i], dtypes[i]
                ff = float_formats[i]
                value_bytes = raw_bytes[offset:offset + bc]

                # Process float byte order conversion
                if dt == 'float' and bc == 4:
                    value_bytes = self._convert_float_bytes(value_bytes, ff, byte_order)

                fmt = self._get_struct_format(bc, dt, byte_order)
                # Parse data (integer or float)
                values.append(struct.unpack(fmt, value_bytes)[0])
                offset += bc
            return values

    # --- Write methods (support float32) ---
    def write_multi_memory(self, start_byte_address: int, values: list,
                           byte_count_per_value: Union[int, list] = 2,
                           byte_order: str = 'big',
                           dtype: Union[str, list] = 'int',
                           float_format: str = 'standard') -> bool:
        """
        Write multiple values (support int/uint/float32)
        :param dtype: Data type, can be 'int'/'uint'/'float' (float only supports 4 bytes)
        :param float_format: Float format, 'standard'(Standard), 'byte_swap'(Byte swap),
                            'word_swap'(Word swap), 'reverse'(Full reverse)
        """
        with self.lock:
            if not self._connect():
                raise ConnectionError("Failed to connect to the device.")

            if not isinstance(values, list):
                raise ValueError("`values` must be a list.")

            # Process parameter list
            byte_counts = [byte_count_per_value] * len(values) if isinstance(byte_count_per_value,
                                                                             int) else byte_count_per_value
            dtypes = [dtype] * len(values) if isinstance(dtype, str) else dtype
            float_formats = [float_format] * len(values) if isinstance(float_format, str) else float_format

            # Validate parameter length match
            if len(byte_counts) != len(values) or len(dtypes) != len(values) or len(float_formats) != len(values):
                raise ValueError("Parameter lengths do not match value count")

            # Validate float32 must use 4 bytes
            for bc, dt in zip(byte_counts, dtypes):
                if dt == 'float' and bc != 4:
                    raise ValueError("float type must use 4 bytes (float32)")

            # Prepare data byte stream
            data_bytes = b''
            for i, value in enumerate(values):
                bc, dt = byte_counts[i], dtypes[i]
                ff = float_formats[i]
                self._check_value_range(value, bc, dt)  # Extended range check support float
                value_bytes = self._value_to_bytes(value, bc, byte_order, dt)  # Renamed method more generic

                # Apply format conversion for float
                if dt == 'float' and bc == 4:
                    value_bytes = self._convert_float_bytes(value_bytes, ff, byte_order)

                data_bytes += value_bytes

            total_byte_count = len(data_bytes)
            register_address = start_byte_address // 2
            register_count = (total_byte_count + 1) // 2

            # Build Modbus write request (keep original logic)
            transaction_id = self._generate_transaction_id()
            length = 7 + (register_count * 2)
            padded_data = data_bytes.ljust(register_count * 2, b'\x00')

            request = struct.pack(
                ">HHHBBHHB",
                transaction_id, 0, length, 1, 0x10,
                register_address, register_count, register_count * 2
            ) + padded_data

            response = self._send_receive(request, transaction_id)
            if not response:
                return False

            expected_response = struct.pack(
                ">HHHBBHH",
                transaction_id, 0, 6, 1, 0x10,
                register_address, register_count
            )
            return response == expected_response

    # --- Helper methods ---
    def _read_data_bytes(self, start_byte_address: int, total_byte_count: int) -> Union[bytes, None]:
        # Keep original implementation
        register_address = start_byte_address // 2
        register_count = (total_byte_count + 1) // 2
        transaction_id = self._generate_transaction_id()
        header = struct.pack(">HHHBB", transaction_id, 0, 6, 1, 0x03)
        data = struct.pack(">HH", register_address, register_count)
        request = header + data
        response = self._send_receive(request, transaction_id)
        if not response or len(response) < 9:
            return None
        return response[9:9 + (register_count * 2)][:total_byte_count]

    def _generate_transaction_id(self) -> int:
        self.transaction_id = (self.transaction_id + 1) % 65536
        return self.transaction_id

    def _send_receive(self, request: bytes, expected_tid: int) -> Union[bytes, None]:
        try:
            # Ensure connection is normal
            if not self._connect():
                return None

            self.socket.sendall(request)
            response = self.socket.recv(1024)
            if len(response) >= 2 and struct.unpack(">H", response[:2])[0] == expected_tid:
                return response
            return None
        except socket.error:
            # Close connection and try to reconnect when error occurs
            if self.socket:
                self.socket.close()
                self.socket = None
            # Try to reconnect
            if self._connect():
                try:
                    self.socket.sendall(request)
                    response = self.socket.recv(1024)
                    if len(response) >= 2 and struct.unpack(">H", response[:2])[0] == expected_tid:
                        return response
                except socket.error:
                    pass
            return None

    def _check_value_range(self, value, byte_count, data_type):
        """Extended support for float32 range check"""
        if data_type == 'float':
            # float32 value range
            if not (-3.4028235e38 <= value <= 3.4028235e38):
                raise ValueError(f"Value {value} is out of float32 range")
        else:
            # Original integer range check
            min_val, max_val = self._get_type_range(byte_count, data_type)
            if not (min_val <= value <= max_val):
                raise ValueError(
                    f"Value {value} is out of range for {data_type} with {byte_count} bytes ({min_val} to {max_val}).")

    def _value_to_bytes(self, value, byte_count, byte_order, data_type) -> bytes:
        """Renamed and extended support for float conversion"""
        fmt = self._get_struct_format(byte_count, data_type, byte_order)
        return struct.pack(fmt, value)

    @staticmethod
    def _get_type_range(byte_count, data_type) -> tuple:
        # Keep original integer range calculation
        if data_type == 'uint':
            return 0, (1 << (8 * byte_count)) - 1
        else:  # 'int'
            bits = 8 * byte_count - 1
            return -(1 << bits), (1 << bits) - 1

    @staticmethod
    def _get_struct_format(byte_count: int, data_type: str, byte_order: str) -> str:
        """Update format mapping to support float32"""
        order_char = '>' if byte_order == 'big' else '<'
        type_map = {
            (1, 'uint'): 'B', (1, 'int'): 'b',
            (2, 'uint'): 'H', (2, 'int'): 'h',
            (4, 'uint'): 'L', (4, 'int'): 'l',
            (8, 'uint'): 'Q', (8, 'int'): 'q',
            (4, 'float'): 'f'  # Add float32 support
        }
        if (byte_count, data_type) not in type_map:
            raise ValueError(f"Unsupported combination: {byte_count} bytes for type {data_type}")
        return order_char + type_map[(byte_count, data_type)]

    def _convert_float_bytes(self, value_bytes: bytes, float_format: str, byte_order: str) -> bytes:
        """Convert float byte order"""
        if len(value_bytes) != 4:
            return value_bytes

        if float_format == 'standard':
            # Standard format: ABCD (big-endian) or CDAB (little-endian)
            return value_bytes
        elif float_format == 'byte_swap':
            # Byte swap: BADC
            return bytes([value_bytes[1], value_bytes[0], value_bytes[3], value_bytes[2]])
        elif float_format == 'word_swap':
            # Word swap: CDAB
            return bytes([value_bytes[2], value_bytes[3], value_bytes[0], value_bytes[1]])
        elif float_format == 'reverse':
            # Full reverse: DCBA
            return bytes([value_bytes[3], value_bytes[2], value_bytes[1], value_bytes[0]])
        else:
            raise ValueError(f"Unsupported float format: {float_format}")

    def read_float(self, address: int, byte_order: str = 'big', float_format: str = 'standard') -> Union[float, None]:
        """
        读取单个浮点数
        :param address: 寄存器地址
        :param byte_order: 字节顺序 'big' 或 'little'
        :param float_format: 浮点数格式 'standard', 'byte_swap', 'word_swap', 'reverse'
        :return: 浮点数值，失败返回None
        """
        try:
            result = self.read_multi_memory(
                start_byte_address=address,
                value_count=1,
                byte_count_per_value=4,
                byte_order=byte_order,
                dtype='float',
                float_format=float_format
            )
            if result and len(result) > 0:
                return result[0]
            return None
        except Exception as e:
            print(f"读取浮点数异常: {e}")
            return None

    def write_float(self, address: int, value: float, byte_order: str = 'big', float_format: str = 'standard') -> bool:
        """
        写入单个浮点数
        :param address: 寄存器地址
        :param value: 浮点数值
        :param byte_order: 字节顺序 'big' 或 'little'
        :param float_format: 浮点数格式 'standard', 'byte_swap', 'word_swap', 'reverse'
        :return: 写入成功返回True，失败返回False
        """
        try:
            return self.write_multi_memory(
                start_byte_address=address,
                values=[value],
                byte_count_per_value=4,
                byte_order=byte_order,
                dtype='float',
                float_format=float_format
            )
        except Exception as e:
            print(f"写入浮点数异常: {e}")
            return False