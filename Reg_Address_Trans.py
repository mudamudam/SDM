# -*- coding: utf-8 -*-
"""
寄存器地址转换模块
专门处理8位地址向16位地址的转换关系
"""

import logging

# 设置日志
logger = logging.getLogger('address_trans')


def convert_8bit_to_16bit_addr(addr_8bit: int) -> tuple:
    """
    将8位地址转换为对应的16位地址和位位置

    转换规则：
    - 16位地址 = 8位地址 / 2（整数除法）
    - 位映射：
        * 如果 8位地址 % 2 == 0（偶数地址，如3000） → 对应16位地址的高位（.8~.15）
        * 如果 8位地址 % 2 == 1（奇数地址，如3001） → 对应16位地址的低位（.0~.7）

    Args:
        addr_8bit: 8位寄存器地址（如3000, 3001, 3002, 3003等）

    Returns:
        tuple: (16位地址, 位偏移量)

    Examples:
        >>> convert_8bit_to_16bit_addr(3000)
        (1500, 8)  # 3000对应1500地址的.8~.15位

        >>> convert_8bit_to_16bit_addr(3001)
        (1500, 0)  # 3001对应1500地址的.0~.7位

        >>> convert_8bit_to_16bit_addr(3002)
        (1501, 8)  # 3002对应1501地址的.8~.15位

        >>> convert_8bit_to_16bit_addr(3003)
        (1501, 0)  # 3003对应1501地址的.0~.7位
    """
    if not isinstance(addr_8bit, int) or addr_8bit < 0:
        raise ValueError(f"8位地址必须是正整数: {addr_8bit}")

    # 计算16位地址：整数除法
    addr_16bit = addr_8bit // 2

    # 计算位偏移量：根据余数决定是高位还是低位
    remainder = addr_8bit % 2
    bit_offset = 8 if remainder == 0 else 0

    logger.debug(f"地址转换: 8位地址{addr_8bit} -> 16位地址{addr_16bit}, 位偏移{bit_offset}")

    return addr_16bit, bit_offset


def convert_bit_position(bit_8bit: int, addr_8bit: int) -> int:
    """
    将8位地址的位位置转换为16位地址的位位置

    Args:
        bit_8bit: 8位地址中的位位置(0-7)
        addr_8bit: 8位寄存器地址

    Returns:
        int: 16位地址中的位位置(0-15)

    Examples:
        >>> convert_bit_position(3, 3000)  # 3000.3 -> 1500.11
        11

        >>> convert_bit_position(3, 3001)  # 3001.3 -> 1500.3
        3
    """
    if not (0 <= bit_8bit <= 7):
        raise ValueError(f"8位地址的位位置必须在0-7范围内: {bit_8bit}")

    _, bit_offset = convert_8bit_to_16bit_addr(addr_8bit)
    bit_16bit = bit_offset + bit_8bit

    logger.debug(f"位转换: 8位地址{addr_8bit}.{bit_8bit} -> 16位地址位{bit_16bit}")

    return bit_16bit


def read_bit_with_conversion(modbus_client, addr: int, bit: int, use_conversion: bool = True) -> int:
    """
    支持地址转换的位读取函数

    Args:
        modbus_client: EdgeModbusTCP实例
        addr: 寄存器地址（可能是8位地址）
        bit: 位位置(0-7或0-15)
        use_conversion: 是否使用地址转换（默认开启）

    Returns:
        int: 位值(0或1)
    """
    try:
        if use_conversion and addr >= 3000:  # 假设3000以上是8位地址
            # 转换地址和位位置
            addr_16bit, bit_offset = convert_8bit_to_16bit_addr(addr)
            bit_16bit = convert_bit_position(bit, addr)

            logger.info(f"地址转换读取: {addr}.{bit} -> {addr_16bit}.{bit_16bit}")

            # 使用原有的read_bit方法读取转换后的地址
            result = modbus_client.read_bit(addr_16bit, bit_16bit)
            return result if result is not None else 0
        else:
            # 直接使用原有方法（16位地址或禁用转换）
            result = modbus_client.read_bit(addr, bit)
            return result if result is not None else 0

    except Exception as e:
        logger.error(f"读取地址{addr}位{bit}失败: {e}")
        return 0


def create_conversion_wrapper(modbus_client):
    """
    创建地址转换包装器，返回与原有read_bit函数签名相同的函数

    Args:
        modbus_client: EdgeModbusTCP实例

    Returns:
        function: 包装后的read_bit函数
    """

    def read_bit_wrapper(addr: int, bit: int) -> int:
        """
        地址转换包装的read_bit函数
        保持与原有read_bit函数相同的接口
        """
        return read_bit_with_conversion(modbus_client, addr, bit, use_conversion=True)

    return read_bit_wrapper


# 测试函数
def test_conversion():
    """测试地址转换功能"""
    print("=== 地址转换测试 ===")

    # 测试地址转换
    test_cases = [
        (3000, "3000 -> 1500, 位偏移8"),
        (3001, "3001 -> 1500, 位偏移0"),
        (3002, "3002 -> 1501, 位偏移8"),
        (3003, "3003 -> 1501, 位偏移0"),
        (3004, "3004 -> 1502, 位偏移8"),
        (3005, "3005 -> 1502, 位偏移0"),
    ]

    for addr_8bit, desc in test_cases:
        addr_16bit, bit_offset = convert_8bit_to_16bit_addr(addr_8bit)
        print(f"{desc}: 16位地址={addr_16bit}, 位偏移={bit_offset}")

    print("\n=== 位位置转换测试 ===")
    # 测试位位置转换
    bit_test_cases = [
        (3000, 0, "3000.0 -> 1500.8"),
        (3000, 3, "3000.3 -> 1500.11"),
        (3000, 7, "3000.7 -> 1500.15"),
        (3001, 0, "3001.0 -> 1500.0"),
        (3001, 3, "3001.3 -> 1500.3"),
        (3001, 7, "3001.7 -> 1500.7"),
    ]

    for addr_8bit, bit_8bit, desc in bit_test_cases:
        bit_16bit = convert_bit_position(bit_8bit, addr_8bit)
        print(f"{desc}: 16位地址位={bit_16bit}")


if __name__ == "__main__":
    # 模块自测试
    test_conversion()
    print("\n地址转换模块加载成功")

