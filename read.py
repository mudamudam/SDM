#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import os
from SDK_edge_communication import MemoryReaderWriter
from Modbus_edge_communication import EdgeModbusTCP
from Reg_Address_Trans import convert_8bit_to_16bit_addr, convert_bit_position


def convert_modbus_bit_address(address, bit_pos):
    """
    转换Modbus位地址：将8位地址转换为16位地址
    Args:
        address: 8位地址（如3000, 3001等）
        bit_pos: 8位地址中的位位置(0-7)
    Returns:
        tuple: (转换后的16位地址, 转换后的位位置)
    """
    # 检查是否需要转换（地址>=3000通常是8位地址）
    if address >= 3000:
        # 转换地址
        addr_16bit, bit_offset = convert_8bit_to_16bit_addr(address)
        # 转换位位置
        bit_16bit = convert_bit_position(bit_pos, address)
        print(f"地址转换: {address}.{bit_pos} -> {addr_16bit}.{bit_16bit}")
        return addr_16bit, bit_16bit
    else:
        # 已经是16位地址，直接返回
        return address, bit_pos


def read_modbus_bits_with_conversion(modbus_client, address, bit_count):
    """
    支持地址转换的多位读取
    Args:
        modbus_client: EdgeModbusTCP实例
        address: 起始8位地址
        bit_count: 要读取的位数
    Returns:
        list: 位值列表
    """
    if address < 3000:
        # 已经是16位地址，直接读取
        return modbus_client.read_bits(address, bit_count)

    # 8位地址需要转换
    bit_values = []

    for i in range(bit_count):
        # 计算当前位的地址和位置
        current_addr = address + (i // 8)  # 每8位增加一个地址
        current_bit = i % 8  # 在当前地址中的位位置

        # 转换地址
        converted_addr, converted_bit = convert_modbus_bit_address(current_addr, current_bit)

        # 读取单个位
        bit_value = modbus_client.read_bit(converted_addr, converted_bit)
        if bit_value is not None:
            bit_values.append(bit_value)
        else:
            bit_values.append(0)  # 读取失败时返回0

    return bit_values


def write_modbus_bits_with_conversion(modbus_client, address, bit_values):
    """
    支持地址转换的多位写入
    Args:
        modbus_client: EdgeModbusTCP实例
        address: 起始8位地址
        bit_values: 位值列表
    Returns:
        bool: 是否成功
    """
    if address < 3000:
        # 已经是16位地址，直接写入
        return modbus_client.write_bits(address, bit_values)

    # 8位地址需要转换
    success = True

    for i, bit_value in enumerate(bit_values):
        # 计算当前位的地址和位置
        current_addr = address + (i // 8)  # 每8位增加一个地址
        current_bit = i % 8  # 在当前地址中的位位置

        # 转换地址
        converted_addr, converted_bit = convert_modbus_bit_address(current_addr, current_bit)

        # 写入单个位
        if not modbus_client.write_bit(converted_addr, converted_bit, bool(bit_value)):
            success = False

    return success


# Configuration file path
CONFIG_FILE = "config/read_config.json"


def load_config():
    """Load configuration file"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Failed to load configuration file: {e}, using default configuration")
    return {
        "sdk": {
            "lib_path": "./libpmitmsapi.so"
        },
        "modbus": {
            "ip": "127.0.0.1",
            "port": 502,
            "byte_order": "big",
            "float_format": "standard"
        },
        "defaults": {
            "address": 3003,
            "length": 4,
            "bit_position": 0,
            "bit_count": 8
        }
    }


def save_config(config):
    """Save configuration file"""
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
        print(f"Configuration file saved to: {CONFIG_FILE}")
    except Exception as e:
        print(f"Failed to save configuration file: {e}")


def get_user_choice(prompt, options):
    """Get user's numerical choice"""
    while True:
        print(f"\n{prompt}")
        for i, option in enumerate(options, 1):
            print(f"{i}. {option}")

        try:
            choice = int(input("\nPlease enter option number: "))
            if 1 <= choice <= len(options):
                return choice - 1  # Return index value
            else:
                print(f"Invalid choice, please enter a number between 1-{len(options)}")
        except ValueError:
            print("Invalid input, please enter a number")


def get_int_input(prompt, default=None):
    """Get integer input"""
    while True:
        try:
            value = input(prompt)
            if not value and default is not None:
                return default
            return int(value)
        except ValueError:
            print("Invalid input, please enter an integer")


def get_float_input(prompt, default=None):
    """Get float input"""
    while True:
        try:
            value = input(prompt)
            if not value and default is not None:
                return default
            return float(value)
        except ValueError:
            print("Invalid input, please enter a number")


def get_string_input(prompt, default=None):
    """Get string input"""
    value = input(prompt)
    if not value and default is not None:
        return default
    return value


def get_bool_input(prompt, default=None):
    """Get boolean input"""
    while True:
        value = input(prompt).lower()
        if not value and default is not None:
            return default
        if value in ['true', 't', '1', 'yes', 'y']:
            return True
        elif value in ['false', 'f', '0', 'no', 'n']:
            return False
        else:
            print("Invalid input, please enter true/false, yes/no, or 1/0")


def main():
    print("=" * 60)
    print("Edge Controller Memory Read/Write Test Tool")
    print("=" * 60)

    # Load configuration
    config = load_config()
    print(f"Configuration file loaded: {CONFIG_FILE}")

    while True:
        # Protocol selection
        protocol_options = ["SDK Protocol", "Modbus TCP Protocol"]
        protocol_choice = get_user_choice("Please select communication protocol:", protocol_options)

        protocol = "sdk" if protocol_choice == 0 else "modbus"

        # Operation type selection
        operation_options = ["Read Operation", "Write Operation"]
        operation_choice = get_user_choice("Please select operation type:", operation_options)

        operation = "read" if operation_choice == 0 else "write"

        # Address input with default from config
        default_address = config["defaults"]["address"]
        address = get_int_input(f"Please enter memory address (default {default_address}): ", default_address)

        # Data type selection
        if protocol == "sdk":
            data_type_options = ["raw(Raw data)", "int(Integer)", "float(Big-endian float)",
                                 "xfloat(Little-endian float)", "bit(Specific bit)", "bits(All bits)"]
            data_type_mapping = ["raw", "int", "float", "xfloat", "bit", "bits"]
        else:
            data_type_options = ["modbus_float(Modbus float)", "modbus_int(Modbus integer)",
                                 "modbus_bit(Single bit)", "modbus_bits(Multiple bits)"]
            data_type_mapping = ["modbus_float", "modbus_int", "modbus_bit", "modbus_bits"]

        data_type_choice = get_user_choice("Please select data type:", data_type_options)
        data_type = data_type_mapping[data_type_choice]

        # Common parameters with defaults from config
        default_length = config["defaults"]["length"]
        length = get_int_input(f"Please enter read length(bytes), default {default_length}: ", default_length)

        # SDK specific parameters
        lib_path = config["sdk"]["lib_path"]
        if protocol == "sdk":
            lib_path = get_string_input(f"Please enter SDK library path, default {lib_path}: ", lib_path)

            if data_type == "bit":
                default_bit_pos = config["defaults"]["bit_position"]
                bit_pos = get_int_input(f"Please enter bit position(0-7), default {default_bit_pos}: ", default_bit_pos)
                if bit_pos < 0 or bit_pos > 7:
                    print("Bit position must be between 0-7, using default value 0")
                    bit_pos = 0

        # Modbus specific parameters
        if protocol == "modbus":
            ip = get_string_input(f"Please enter Modbus device IP address, default {config['modbus']['ip']}: ",
                                  config['modbus']['ip'])
            port = get_int_input(f"Please enter Modbus device port, default {config['modbus']['port']}: ",
                                 config['modbus']['port'])

            byte_order_options = ["Big-endian", "Little-endian"]
            byte_order_choice = get_user_choice("Please select byte order:", byte_order_options)
            byte_order = "big" if byte_order_choice == 0 else "little"

            if data_type == "modbus_float":
                float_format_options = ["standard(Standard)", "byte_swap(Byte swap)",
                                        "word_swap(Word swap)", "reverse(Full reverse)"]
                float_format_mapping = ["standard", "byte_swap", "word_swap", "reverse"]
                float_format_choice = get_user_choice("Please select float format:", float_format_options)
                float_format = float_format_mapping[float_format_choice]
            elif data_type in ["modbus_bit", "modbus_bits"]:
                if data_type == "modbus_bit":
                    default_bit_pos = config["defaults"]["bit_position"]
                    bit_pos = get_int_input(f"Please enter bit position(0-15), default {default_bit_pos}: ",
                                            default_bit_pos)
                    if bit_pos < 0 or bit_pos > 15:
                        print("Bit position must be between 0-15, using default value 0")
                        bit_pos = 0
                else:
                    default_bit_count = config["defaults"]["bit_count"]
                    bit_count = get_int_input(f"Please enter number of bits to read, default {default_bit_count}: ",
                                              default_bit_count)
                    if bit_count < 1 or bit_count > 16:
                        print("Bit count must be between 1-16, using default value 8")
                        bit_count = 8

        # Write operation parameters
        value = None
        if operation == "write":
            if data_type in ["modbus_bit", "bit"]:
                value = get_bool_input("Please enter boolean value to write (true/false): ")
            else:
                value = get_float_input("Please enter value to write: ")

        try:
            print("\n" + "-" * 60)
            print("Starting operation...")

            if protocol == "sdk":
                # Initialize SDK memory reader/writer
                memory_rw = MemoryReaderWriter(lib_path)

                if operation == "read":
                    if data_type == "raw":
                        value = memory_rw.read_memory(address, length)
                        print(f"Address {address} (raw data, length {length} bytes): {value}")
                    elif data_type == "int":
                        value = memory_rw.read_int(address, length)
                        print(f"Address {address} (integer, length {length} bytes): {value}")
                    elif data_type == "float":
                        value = memory_rw.read_float32(address)
                        print(f"Address {address} (big-endian 32-bit float): {value}")
                    elif data_type == "xfloat":
                        value = memory_rw.read_xfloat32(address)
                        print(f"Address {address} (little-endian 32-bit float): {value}")
                    elif data_type == "bit":
                        value = memory_rw.read_bit(address, bit_pos)
                        print(f"Address {address} bit {bit_pos}: {value}")
                    elif data_type == "bits":
                        values = memory_rw.read_all_bits(address)
                        print(f"Address {address} all bits (0-7): {values}")
                else:  # write
                    if data_type == "raw":
                        print("Error: Raw data type does not support write operation")
                    elif data_type == "int":
                        memory_rw.write_int(address, int(value), length)
                        print(f"Successfully wrote integer {int(value)} to address {address}")
                    elif data_type in ["float", "xfloat"]:
                        is_little = data_type == "xfloat"
                        memory_rw.write_float32(address, value, is_little)
                        print(f"Successfully wrote float {value} to address {address}")
                    elif data_type == "bit":
                        memory_rw.write_bit(address, bit_pos, bool(value))
                        print(f"Successfully wrote bit {bit_pos} to address {address}: {bool(value)}")
                    else:
                        print(f"Error: Data type {data_type} does not support write operation")

            elif protocol == "modbus":
                # Initialize Modbus TCP client
                modbus_client = EdgeModbusTCP(ip, port)

                if not modbus_client.connect():
                    print(f"Failed to connect to Modbus TCP device {ip}:{port}")
                    continue

                try:
                    if operation == "read":
                        if data_type == "modbus_float":
                            values = modbus_client.read_multi_memory(
                                address,
                                value_count=1,
                                byte_count_per_value=4,
                                byte_order=byte_order,
                                dtype='float',
                                float_format=float_format
                            )
                            if values:
                                format_name = {
                                    'standard': 'standard',
                                    'byte_swap': 'byte swap',
                                    'word_swap': 'word swap',
                                    'reverse': 'full reverse'
                                }[float_format]
                                print(
                                    f"Modbus address {address} ({byte_order}-endian {format_name} 32-bit float): {values[0]}")
                            else:
                                print("Read failed")
                        elif data_type == "modbus_int":
                            values = modbus_client.read_multi_memory(
                                address,
                                value_count=1,
                                byte_count_per_value=length,
                                byte_order=byte_order,
                                dtype='int' if length <= 4 else 'uint'
                            )
                            if values:
                                print(
                                    f"Modbus address {address} ({byte_order}-endian {length * 8}-bit integer): {values[0]}")
                            else:
                                print("Read failed")
                        elif data_type == "modbus_bit":
                            # Add connection status check
                            if modbus_client.socket is None:
                                print("Connection lost, attempting to reconnect...")
                                if not modbus_client.connect():
                                    print("Reconnection failed")
                                    continue

                            # 转换地址（8位->16位）
                            converted_addr, converted_bit = convert_modbus_bit_address(address, bit_pos)

                            value = modbus_client.read_bit(converted_addr, converted_bit)
                            if value is not None:
                                print(f"Modbus address {address}.{bit_pos} (转换后: {converted_addr}.{converted_bit}): {value}")
                            else:
                                print("Read failed")
                        elif data_type == "modbus_bits":
                            values = read_modbus_bits_with_conversion(modbus_client, address, bit_count)
                            if values:
                                print(f"Modbus address {address} bits 0-{bit_count - 1}: {values}")
                            else:
                                print("Read failed")
                    else:  # write
                        if data_type == "modbus_float":
                            success = modbus_client.write_multi_memory(
                                address,
                                [value],
                                byte_count_per_value=4,
                                byte_order=byte_order,
                                dtype='float',
                                float_format=float_format
                            )
                            if success:
                                format_name = {
                                    'standard': 'standard',
                                    'byte_swap': 'byte swap',
                                    'word_swap': 'word swap',
                                    'reverse': 'full reverse'
                                }[float_format]
                                print(
                                    f"Successfully wrote float {value} to Modbus address {address} ({byte_order}-endian {format_name})")
                            else:
                                print("Write failed")
                        elif data_type == "modbus_int":
                            success = modbus_client.write_multi_memory(
                                address,
                                [int(value)],
                                byte_count_per_value=length,
                                byte_order=byte_order,
                                dtype='int' if length <= 4 else 'uint'
                            )
                            if success:
                                print(
                                    f"Successfully wrote integer {int(value)} to Modbus address {address} ({byte_order}-endian {length * 8}-bit)")
                            else:
                                print("Write failed")
                        elif data_type == "modbus_bit":
                            # 转换地址（8位->16位）
                            converted_addr, converted_bit = convert_modbus_bit_address(address, bit_pos)

                            success = modbus_client.write_bit(converted_addr, converted_bit, bool(value))
                            if success:
                                print(f"Successfully wrote bit {bit_pos} to Modbus address {address}.{bit_pos} (转换后: {converted_addr}.{converted_bit}): {bool(value)}")
                            else:
                                print("Write failed")
                        elif data_type == "modbus_bits":
                            # For multiple bits write, need to provide boolean list
                            if isinstance(value, list):
                                bit_values = [bool(v) for v in value]
                            else:
                                # If input is single value, create list with corresponding length
                                bit_values = [bool(value)] * bit_count
                            success = write_modbus_bits_with_conversion(modbus_client, address, bit_values)
                            if success:
                                print(f"Successfully wrote {bit_count} bits to Modbus address {address}: {bit_values}")
                            else:
                                print("Write failed")
                finally:
                    modbus_client.disconnect()

            print("-" * 60)

            # Ask if save configuration
            save_config_choice = input("\nSave current settings as default? (y/n): ").lower()
            if save_config_choice == 'y':
                # Update configuration
                config["sdk"]["lib_path"] = lib_path
                if protocol == "modbus":
                    config["modbus"]["ip"] = ip
                    config["modbus"]["port"] = port
                    config["modbus"]["byte_order"] = byte_order
                    if data_type == "modbus_float":
                        config["modbus"]["float_format"] = float_format

                config["defaults"]["address"] = address
                config["defaults"]["length"] = length
                if data_type in ["bit", "modbus_bit"]:
                    config["defaults"]["bit_position"] = bit_pos
                if data_type == "modbus_bits":
                    config["defaults"]["bit_count"] = bit_count

                save_config(config)

            # Continue operation
            continue_choice = input("\nContinue operation? (y/n): ").lower()
            if continue_choice != 'y':
                break

        except Exception as e:
            print(f"\nOperation failed: {e}")
            import traceback
            traceback.print_exc()

            continue_choice = input("\nContinue operation? (y/n): ").lower()
            if continue_choice != 'y':
                break

    print("\nProgram exited")


if __name__ == "__main__":
    main()