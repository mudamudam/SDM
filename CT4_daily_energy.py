#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CT4每日用电量统计模块
用于统计不同时段下的用电量情况

Systemd服务版本 - 适合作为后台服务运行
"""

import json
import os
import sys
import time
import datetime
import threading
import signal
from typing import Dict, List, Optional, Tuple, Any
from Modbus_edge_communication import EdgeModbusTCP
from Time_RTC import TimeRTC


class CT4DailyEnergy:
    """CT4每日用电量统计类"""

    def __init__(self, config_path: str = "config/CT4_config.json",
                 data_path: str = "config/load_CT4.json"):
        """
        初始化CT4每日用电量统计

        Args:
            config_path: 配置文件路径，默认为 config/CT4_config.json
            data_path: 数据文件路径，默认为 config/load_CT4.json
        """
        self.config_path = config_path
        self.data_path = data_path
        self.config_data = None
        self.modbus_client = None
        self.time_rtc = None

        # 三个统计时段的数据存储结构
        # 统计时段键: "peak" (高峰), "normal" (平段), "valley" (低谷)
        self.electricity_values = {"peak": 0.0, "normal": 0.0, "valley": 0.0}  # 累计统计用电量

        # 物理时段到统计时段的映射关系
        self.period_type_mapping = {}  # 物理时段索引 -> 统计时段类型

        # 用电量统计相关属性
        self.current_period_key = None  # 当前时段键
        self.period_start_electricity = 0.0  # 当前时段开始时的用电量初值
        self.last_electricity_reading = 0.0  # 上次读取的用电量
        self.running = False  # 统计线程是否运行
        self.stat_thread = None  # 统计线程
        self.check_interval = 5  # 检查间隔，单位秒（从配置文件读取）

        # 日志相关属性
        self.log_file = None  # 日志文件路径
        self.log_interval = 10  # 日志输出间隔，单位秒（从配置文件读取，默认10秒）
        self.last_log_time = 0  # 上次日志输出时间

        # 加载配置文件
        self._load_config()

        # 初始化Modbus连接
        self._init_modbus_connection()

        # 初始化时间RTC模块
        self._init_time_rtc()

        # 初始化时段类型映射
        self._init_period_type_mapping()

    def _load_config(self) -> None:
        """加载配置文件"""
        import os
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config_data = json.load(f)
            print(f"配置文件加载成功: {self.config_path}")

            # 加载共用设备配置，覆盖文件中的IP
            try:
                base_dir = os.path.dirname(os.path.abspath(__file__))
                device_config_path = os.path.join(base_dir, 'config', 'device_config.json')
                if os.path.exists(device_config_path):
                    with open(device_config_path, 'r', encoding='utf-8') as f:
                        device_config = json.load(f)
                    if 'modbus_connection' not in self.config_data:
                        self.config_data['modbus_connection'] = {}
                    self.config_data['modbus_connection']['device_ip'] = device_config.get('device_ip', '')
                    self.config_data['modbus_connection']['device_port'] = device_config.get('modbus_port', 502)
                    print(f"已加载共用设备配置: {device_config.get('device_ip', '')}")
            except Exception as e:
                print(f"加载共用设备配置失败，使用文件内配置: {e}")

            # 读取检查间隔配置
            energy_config = self.config_data.get("energy_monitoring", {})
            self.check_interval = energy_config.get("check_interval_seconds", 5)
            print(f"检查间隔配置: {self.check_interval}秒")

            # 读取日志配置
            logging_config = self.config_data.get("logging", {})
            self.log_file = logging_config.get("log_file", "log/CT6_daily_energy.log")
            self.log_interval = logging_config.get("log_interval_seconds", 10)
            print(f"日志文件: {self.log_file}")
            print(f"日志输出间隔: {self.log_interval}秒")

        except FileNotFoundError:
            print(f"错误: 配置文件未找到: {self.config_path}")
            raise
        except json.JSONDecodeError:
            print(f"错误: 配置文件格式错误: {self.config_path}")
            raise
        except Exception as e:
            print(f"错误: 加载配置文件时发生异常: {e}")
            raise

    def _write_log(self, message: str, log_type: str = "INFO") -> None:
        """
        写入日志到文件

        Args:
            message: 日志消息
            log_type: 日志类型，如 "INFO", "PERIOD_CHANGE", "ERROR"
        """
        try:
            # 确保日志目录存在
            log_dir = os.path.dirname(self.log_file)
            if log_dir and not os.path.exists(log_dir):
                os.makedirs(log_dir, exist_ok=True)

            # 获取当前时间（经过时钟系统换算过的实际时间）
            current_time = datetime.datetime.now()
            if self.time_rtc:
                try:
                    # 使用TimeRTC模块获取校准后的时间
                    calibrated_time = self.time_rtc.get_calibrated_time()
                    if calibrated_time:
                        current_time = calibrated_time
                except Exception:
                    pass  # 如果获取校准时间失败，使用系统时间

            # 格式化时间
            time_str = current_time.strftime("%Y-%m-%d %H:%M:%S")

            # 构建日志行
            log_line = f"[{time_str}] [{log_type}] {message}\n"

            # 写入文件
            with open(self.log_file, 'a', encoding='utf-8') as f:
                f.write(log_line)

        except Exception as e:
            print(f"错误: 写入日志时发生异常: {e}")

    def _log_period_info(self) -> None:
        """
        记录当前时段信息到日志
        包含：当前实际时间、当前电表读取的值、当前该时段是什么时段、当前时段的累积用电量
        """
        try:
            # 获取当前时间
            current_time = datetime.datetime.now()
            if self.time_rtc:
                try:
                    calibrated_time = self.time_rtc.get_calibrated_time()
                    if calibrated_time:
                        current_time = calibrated_time
                except Exception:
                    pass

            time_str = current_time.strftime("%Y-%m-%d %H:%M:%S")

            # 获取当前电表读取的值
            current_electricity = self._read_total_electricity()
            electricity_str = f"{current_electricity:.2f} kWh" if current_electricity is not None else "N/A"

            # 获取当前时段信息
            period_name = "未知"
            if self.current_period_key is not None and self.time_rtc:
                period_info = self.time_rtc.get_period_info_by_type(self.current_period_key)
                if period_info:
                    period_name = period_info.get('name', f"时段{self.current_period_key}")

            # 获取当前时段的累积用电量
            period_accumulated = "N/A"
            if self.current_period_key is not None:
                accumulated = self.electricity_values.get(self.current_period_key, 0)
                period_accumulated = f"{accumulated:.2f} kWh"

            # 构建日志消息
            message = f"时间: {time_str}, 电表值: {electricity_str}, 当前时段: {period_name}, 时段累积用电量: {period_accumulated}"

            # 写入日志
            self._write_log(message, "INFO")

        except Exception as e:
            print(f"错误: 记录时段信息时发生异常: {e}")

    def _init_time_rtc(self) -> None:
        """初始化时间RTC模块"""
        try:
            self.time_rtc = TimeRTC(self.config_path)
            print("时间RTC模块初始化成功")
        except Exception as e:
            print(f"错误: 初始化时间RTC模块时发生异常: {e}")
            self.time_rtc = None

    def _init_period_type_mapping(self) -> None:
        """初始化时段类型映射关系"""
        try:
            if self.config_data and "time_periods" in self.config_data:
                periods = self.config_data["time_periods"].get("periods", [])
                for period in periods:
                    period_index = period.get("index")
                    period_type = period.get("type", "normal")
                    if period_index is not None:
                        self.period_type_mapping[str(period_index)] = period_type
                print(f"时段类型映射初始化成功: {self.period_type_mapping}")
            else:
                print("警告: 配置文件中没有时段配置，使用默认映射")
                # 默认映射：0->valley, 1->normal, 2->peak
                self.period_type_mapping = {"0": "valley", "1": "normal", "2": "peak"}
        except Exception as e:
            print(f"错误: 初始化时段类型映射时发生异常: {e}")
            # 使用默认映射
            self.period_type_mapping = {"0": "valley", "1": "normal", "2": "peak"}

    def _read_total_electricity(self) -> Optional[float]:
        """
        读取总用电量

        Returns:
            float: 总用电量值，如果读取失败返回None
        """
        if self.modbus_client is None:
            print("错误: Modbus客户端未初始化")
            return None

        try:
            # 从配置文件中获取总用电量地址和参数
            energy_config = self.config_data.get("energy_monitoring", {})
            total_electricity_addr = energy_config.get("total_electricity_addr", 10192)
            byte_order = energy_config.get("total_electricity_byte_order", "big")
            data_type = energy_config.get("total_electricity_data_type", "float")
            byte_count = energy_config.get("total_electricity_byte_count", 4)
            float_format = energy_config.get("total_electricity_float_format", "standard")

            # 根据配置的数据类型读取（float 或 int）
            if data_type == "int" or data_type == "uint":
                values = self.modbus_client.read_multi_memory(
                    total_electricity_addr,
                    value_count=1,
                    byte_count_per_value=byte_count,
                    byte_order=byte_order,
                    dtype=data_type,
                )
                total_electricity = float(values[0]) if values else None
            else:
                total_electricity = self.modbus_client.read_float(
                    total_electricity_addr, byte_order, float_format
                )

            if total_electricity is not None:
                return total_electricity
            else:
                print(f"警告: 无法读取总用电量地址: {total_electricity_addr}")
                return None

        except Exception as e:
            print(f"错误: 读取总用电量时发生异常: {e}")
            return None

    def _init_modbus_connection(self) -> None:
        """初始化Modbus连接"""
        try:
            modbus_config = self.config_data.get("modbus_connection", {})
            device_ip = modbus_config.get("device_ip", "192.162.22.55")
            device_port = modbus_config.get("device_port", 502)
            timeout = modbus_config.get("timeout", 5)

            self.modbus_client = EdgeModbusTCP(device_ip, device_port, timeout)
            print(f"Modbus连接初始化完成: {device_ip}:{device_port}")
        except Exception as e:
            print(f"错误: 初始化Modbus连接时发生异常: {e}")
            self.modbus_client = None

    def _get_period_config(self, period_key: str) -> Dict[str, Any]:
        """
        根据时段键获取时段配置信息

        Args:
            period_key: 时段键 "0", "1" 或 "2"

        Returns:
            Dict: 时段配置信息，如果未找到则返回空字典
        """
        if self.config_data is None:
            return {}

        try:
            periods = self.config_data.get("time_periods", {}).get("periods", [])
            for period in periods:
                if str(period.get("index", -1)) == period_key:
                    return period
            return {}
        except Exception as e:
            print(f"错误: 获取时段配置时发生异常: {e}")
            return {}

    def _load_data_from_file(self) -> bool:
        """
        从load_CT6.json文件加载数据

        注意：只从字典结构加载数据，不再支持数组结构
        旧版本的数组结构字段（period_electricity, period_avg_electricity, period_count）将被忽略

        Returns:
            bool: 是否成功加载数据
        """
        try:
            if not os.path.exists(self.data_path):
                print(f"数据文件不存在: {self.data_path}")
                return False

            with open(self.data_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # 加载累计统计用电量（从字典结构）
            electricity_values = data.get("electricity_values", {})
            # 兼容旧版本数据格式转换
            if "0" in electricity_values or "1" in electricity_values or "2" in electricity_values:
                # 旧版本数据，需要转换为新版本格式
                print("检测到旧版本数据格式，进行转换...")
                self.electricity_values["peak"] = float(electricity_values.get("2", 0.0))
                self.electricity_values["normal"] = float(electricity_values.get("1", 0.0))
                self.electricity_values["valley"] = float(electricity_values.get("0", 0.0))
            else:
                # 新版本数据格式
                for key in ["peak", "normal", "valley"]:
                    value = electricity_values.get(key, 0.0)
                    self.electricity_values[key] = float(value) if value is not None else 0.0

            print(f"从文件加载数据成功: {self.data_path}")
            print(f"累计用电量: {self.electricity_values}")
            return True

        except FileNotFoundError:
            print(f"错误: 数据文件未找到: {self.data_path}")
            return False
        except json.JSONDecodeError:
            print(f"错误: 数据文件格式错误: {self.data_path}")
            return False
        except Exception as e:
            print(f"错误: 从文件加载数据时发生异常: {e}")
            return False

    def _load_data_from_modbus(self) -> bool:
        """
        从ModbusTCP设备加载数据

        Returns:
            bool: 是否成功加载数据
        """
        if self.modbus_client is None:
            print("错误: Modbus客户端未初始化")
            return False

        try:
            # 尝试连接设备
            if not self.modbus_client.connect():
                print("错误: 无法连接到Modbus设备")
                return False

            success = True

            # 从配置文件中获取字节顺序和浮点数格式
            energy_config = self.config_data.get("energy_monitoring", {})
            byte_order = energy_config.get("total_electricity_byte_order", "big")
            float_format = energy_config.get("total_electricity_float_format", "standard")

            # 为每个时段加载数据（使用type作为键）
            for period_type in ["peak", "normal", "valley"]:
                # 找到对应类型的时段配置
                period_config = None
                if self.config_data and "time_periods" in self.config_data:
                    periods = self.config_data["time_periods"].get("periods", [])
                    for period in periods:
                        if period.get("type") == period_type:
                            period_config = period
                            break

                if not period_config:
                    print(f"警告: 未找到时段类型 {period_type} 的配置")
                    continue

                # 获取地址
                electricity_addr = period_config.get("electricity_addr")

                # 读取累计统计用电量
                if electricity_addr is not None:
                    try:
                        value = self.modbus_client.read_float(
                            electricity_addr, byte_order, float_format
                        )
                        if value is not None:
                            self.electricity_values[period_type] = value
                            print(f"时段 {period_type} 累计用电量: {value}")
                        else:
                            print(f"警告: 无法读取时段 {period_type} 的累计用电量")
                            success = False
                    except Exception as e:
                        print(f"错误: 读取时段 {period_type} 累计用电量时发生异常: {e}")
                        success = False


            if success:
                print("从Modbus设备加载数据成功")
            else:
                print("从Modbus设备加载数据部分失败")

            return success

        except Exception as e:
            print(f"错误: 从Modbus设备加载数据时发生异常: {e}")
            return False

    def _write_data_to_modbus(self) -> bool:
        """
        将数据写入ModbusTCP设备

        Returns:
            bool: 是否成功写入数据
        """
        if self.modbus_client is None:
            print("错误: Modbus客户端未初始化")
            return False

        try:
            # 尝试连接设备
            if not self.modbus_client.connect():
                print("错误: 无法连接到Modbus设备")
                return False

            success = True

            # 从配置文件中获取字节顺序和浮点数格式
            energy_config = self.config_data.get("energy_monitoring", {})
            byte_order = energy_config.get("total_electricity_byte_order", "big")
            float_format = energy_config.get("total_electricity_float_format", "standard")

            # 为每个统计时段写入数据
            for period_type in ["peak", "normal", "valley"]:
                # 找到对应类型的第一个时段配置
                period_config = None
                if self.config_data and "time_periods" in self.config_data:
                    periods = self.config_data["time_periods"].get("periods", [])
                    for period in periods:
                        if period.get("type") == period_type:
                            period_config = period
                            break

                if not period_config:
                    print(f"警告: 未找到时段类型 {period_type} 的配置")
                    continue

                # 获取地址
                electricity_addr = period_config.get("electricity_addr")

                # 写入累计统计用电量
                if electricity_addr is not None:
                    try:
                        value = self.electricity_values[period_type]
                        result = self.modbus_client.write_float(
                            electricity_addr, value, byte_order, float_format
                        )
                        if result:
                            print(f"时段 {period_type} 累计用电量写入成功: {value}")
                        else:
                            print(f"警告: 无法写入时段 {period_type} 的累计用电量")
                            success = False
                    except Exception as e:
                        print(f"错误: 写入时段 {period_type} 累计用电量时发生异常: {e}")
                        success = False

            if success:
                print("数据写入Modbus设备成功")
            else:
                print("数据写入Modbus设备部分失败")

            return success

        except Exception as e:
            print(f"错误: 写入数据到Modbus设备时发生异常: {e}")
            return False

    def _verify_modbus_data(self) -> bool:
        """
        验证ModbusTCP中的数据是否与本地数据一致

        步骤:
        1. 读取9个地址中的数据（3个时段 × 3种数据）
        2. 与本地load_CT6.json中的对应值进行比较
        3. 如果所有值都相等，返回True，否则返回False

        Returns:
            bool: 数据验证是否通过
        """
        if self.modbus_client is None:
            print("错误: Modbus客户端未初始化")
            return False

        try:
            # 尝试连接设备
            if not self.modbus_client.connect():
                print("错误: 无法连接到Modbus设备")
                return False

            # 从配置文件中获取字节顺序和浮点数格式
            energy_config = self.config_data.get("energy_monitoring", {})
            byte_order = energy_config.get("total_electricity_byte_order", "big")
            float_format = energy_config.get("total_electricity_float_format", "standard")

            verification_passed = True
            mismatch_count = 0

            print("\n开始验证Modbus数据...")

            # 为每个时段验证数据
            for period_key in ["peak", "normal", "valley"]:
                # 找到对应类型的第一个时段配置（与写入函数逻辑一致）
                period_config = None
                if self.config_data and "time_periods" in self.config_data:
                    periods = self.config_data["time_periods"].get("periods", [])
                    for period in periods:
                        if period.get("type") == period_key:
                            period_config = period
                            break

                if not period_config:
                    print(f"警告: 未找到时段类型 {period_key} 的配置")
                    continue

                # 获取地址
                electricity_addr = period_config.get("electricity_addr")
                avg_electricity_addr = period_config.get("avg_electricity_addr")
                period_count_addr = period_config.get("period_count_addr")

                # 本地数据
                local_electricity = self.electricity_values[period_key]

                print(f"\n验证时段 {period_key} 数据:")
                print(f"本地数据 - 累计用电量: {local_electricity}")

                # 验证累计统计用电量
                if electricity_addr is not None:
                    try:
                        modbus_electricity = self.modbus_client.read_float(
                            electricity_addr, byte_order, float_format
                        )
                        if modbus_electricity is not None:
                            # 浮点数比较，允许微小误差
                            if abs(modbus_electricity - local_electricity) < 0.001:
                                print(f"✓ 累计用电量验证通过: {modbus_electricity}")
                            else:
                                print(f"✗ 累计用电量不匹配: Modbus={modbus_electricity}, 本地={local_electricity}")
                                verification_passed = False
                                mismatch_count += 1
                        else:
                            print(f"✗ 无法读取累计用电量地址: {electricity_addr}")
                            verification_passed = False
                            mismatch_count += 1
                    except Exception as e:
                        print(f"✗ 读取累计用电量时发生异常: {e}")
                        verification_passed = False
                        mismatch_count += 1


            # 输出验证结果
            print(f"\n验证结果: 共验证9个地址，{mismatch_count}个不匹配")
            if verification_passed:
                print("✓ 所有数据验证通过")
            else:
                print(f"✗ 数据验证失败，有{mismatch_count}个地址数据不匹配")

            return verification_passed

        except Exception as e:
            print(f"错误: 验证Modbus数据时发生异常: {e}")
            return False

    def initialize_load(self) -> bool:
        """
        初始化装载方法
        用于在初始化阶段调用，获取三个时段下的数据

        步骤:
        1. 先从本地config文件夹中的load_CT6.json获取数据
        2. 如果文件数据获取失败，则从ModbusTCP的对应地址中获取
        3. 如果都获取失败，则将数据初始化为0
        4. 获取数据成功后，将所有数据写入对应的ModbusTCP地址
        5. 写入后读取9个地址中的数据，与本地数据比较验证

        Returns:
            bool: 初始化是否成功
        """
        print("开始初始化装载...")

        # 步骤1: 尝试从文件加载数据
        file_success = self._load_data_from_file()

        if not file_success:
            print("文件加载失败，尝试从Modbus设备加载数据...")
            # 步骤2: 尝试从Modbus设备加载数据
            modbus_success = self._load_data_from_modbus()

            if not modbus_success:
                print("Modbus设备加载失败，将数据初始化为0...")
                # 步骤3: 将数据初始化为0
                self._initialize_to_zero()

        # 步骤4: 将数据写入Modbus设备
        print("将数据写入Modbus设备...")
        write_success = self._write_data_to_modbus()

        if write_success:
            # 步骤5: 验证写入的数据
            print("开始验证写入的数据...")
            verification_success = self._verify_modbus_data()

            if verification_success:
                print("✓ 初始化装载成功")
                # 保存数据到文件
                self._save_data_to_file()
                return True
            else:
                print("✗ 初始化装载失败 - 数据验证不通过")
                return False
        else:
            print("✗ 初始化装载失败 - 数据写入失败")
            return False

    def _initialize_to_zero(self) -> None:
        """将所有数据初始化为0"""
        print("将所有数据初始化为0...")

        for key in ["peak", "normal", "valley"]:
            self.electricity_values[key] = 0.0

        print(f"累计用电量: {self.electricity_values}")

    def _save_data_to_file(self) -> bool:
        """
        保存数据到文件

        Returns:
            bool: 是否成功保存数据
        """
        try:
            data = {
                "electricity_values": self.electricity_values,
                "last_update": datetime.datetime.now().isoformat()
            }

            # 确保目录存在
            os.makedirs(os.path.dirname(self.data_path), exist_ok=True)

            with open(self.data_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            print(f"数据保存到文件: {self.data_path}")

            # 触发自动备份（每5分钟自动备份，由 backup_all_data 控制间隔）
            try:
                from data_reload_utils import backup_all_data
                backup_all_data()
            except Exception:
                pass  # 备份失败不影响正常功能

            return True

        except Exception as e:
            print(f"错误: 保存数据到文件时发生异常: {e}")
            return False

    def get_data_summary(self) -> Dict[str, Any]:
        """
        获取数据摘要

        Returns:
            Dict: 包含所有数据的摘要信息
        """
        return {
            "electricity_values": self.electricity_values,
            "total_electricity": sum(self.electricity_values.values())
        }

    def update_period_data(self, period_type: str, electricity: float) -> bool:
        """
        更新时段数据

        Args:
            period_type: 时段类型 "peak", "normal" 或 "valley"
            electricity: 用电量

        Returns:
            bool: 更新是否成功
        """
        if period_type not in ["peak", "normal", "valley"]:
            print(f"错误: 无效的时段类型: {period_type}")
            return False

        try:
            # 更新累计用电量
            self.electricity_values[period_type] += electricity

            print(f"时段 {period_type} 数据更新:")
            print(f"  累计用电量: {self.electricity_values[period_type]:.2f} kWh")

            # 保存数据到文件
            self._save_data_to_file()

            return True

        except Exception as e:
            print(f"错误: 更新时段数据时发生异常: {e}")
            return False

    def _calculate_and_save_current_period_electricity(self) -> bool:
        """
        计算并保存当前时段的用电量

        步骤:
        1. 读取当前总用电量
        2. 计算增量 = 当前总用电量 - 上次读取的用电量
        3. 将增量累加到当前时段的electricity_values中
        4. 保存到文件和Modbus设备

        Returns:
            bool: 操作是否成功
        """
        if self.current_period_key is None:
            print("错误: 当前时段键未设置")
            return False

        try:
            # 1. 读取当前总用电量
            current_electricity = self._read_total_electricity()
            if current_electricity is None:
                print("错误: 无法读取当前总用电量")
                return False

            # 2. 计算增量（与上次读取的差值）
            if self.last_electricity_reading == 0:
                # 第一次读取，增量为0
                electricity_increment = 0
            else:
                electricity_increment = current_electricity - self.last_electricity_reading

            if electricity_increment < 0:
                print(f"警告: 用电量增量为负: {electricity_increment}，可能电表重置或读数异常")
                # 电表重置时，不累加负值
                electricity_increment = 0

            # 3. 累加到当前时段的electricity_values中
            self.electricity_values[self.current_period_key] += electricity_increment

            # 4. 保存到文件
            if not self._save_data_to_file():
                print("错误: 保存数据到文件失败")
                return False

            # 5. 写入到Modbus设备（写入所有三个时段的用电量）
            energy_config = self.config_data.get("energy_monitoring", {})
            byte_order = energy_config.get("total_electricity_byte_order", "big")
            float_format = energy_config.get("total_electricity_float_format", "standard")

            # 为所有三个时段写入数据
            for period_type in ["peak", "normal", "valley"]:
                # 找到对应类型的时段配置
                period_config = None
                if self.config_data and "time_periods" in self.config_data:
                    periods = self.config_data["time_periods"].get("periods", [])
                    for period in periods:
                        if period.get("type") == period_type:
                            period_config = period
                            break

                if period_config:
                    electricity_addr = period_config.get("electricity_addr")
                    if electricity_addr is not None:
                        value = self.electricity_values.get(period_type, 0.0)
                        success = self.modbus_client.write_float(
                            electricity_addr,
                            value,
                            byte_order,
                            float_format
                        )
                        if not success:
                            print(f"警告: 写入{period_type}时段用电量到Modbus设备失败，地址: {electricity_addr}")
                        else:
                            print(f"  {period_type}时段用电量已写入: 地址{electricity_addr} = {value:.2f} kWh")

            print(f"当前时段 {self.current_period_key} 用电量统计:")
            print(f"  当前总用电量: {current_electricity:.2f} kWh")
            print(f"  上次读取用电量: {self.last_electricity_reading:.2f} kWh")
            print(f"  时段初始用电量: {self.period_start_electricity:.2f} kWh")
            print(f"  时段累计用电量: {self.electricity_values[self.current_period_key]:.2f} kWh")

            # 6. 更新上次读取的用电量
            self.last_electricity_reading = current_electricity

            return True

        except Exception as e:
            print(f"错误: 计算并保存当前时段用电量时发生异常: {e}")
            return False

    def _update_period_statistics(self) -> bool:
        """
        更新时段统计信息（在时段结束时调用）

        新版本：不再更新统计次数和平均用电量，只保存用电量数据

        Returns:
            bool: 操作是否成功
        """
        if self.current_period_key is None:
            print("错误: 当前时段键未设置")
            return False

        try:
            print(f"时段 {self.current_period_key} 统计信息更新:")
            print(f"  累计用电量: {self.electricity_values[self.current_period_key]:.2f} kWh")

            # 保存到文件
            if not self._save_data_to_file():
                print("错误: 保存数据到文件失败")
                return False

            return True

        except Exception as e:
            print(f"错误: 更新时段统计信息时发生异常: {e}")
            return False

    def start_program_statistics(self) -> bool:
        """
        程序启动时的统计功能

        步骤:
        1. 调用Time_RTC.py中的方法，获取当前所处时段的键
        2. 根据键，选择初始化后获取到的当前时段的三种数据
        3. 读取当前电表统计的总用电量的ModbusTCP地址中的数据
        4. 记录该时段第一次读取的值，计为当前时段用电量记录初值
        5. 启动定时统计线程

        Returns:
            bool: 启动是否成功
        """
        print("启动程序统计功能...")

        # 1. 获取当前所处时段的键
        if self.time_rtc is None:
            print("错误: 时间RTC模块未初始化")
            return False

        try:
            self.current_period_key = self.time_rtc.get_current_period_key()
            print(f"当前时段键: {self.current_period_key}")

            # 2. 获取当前时段的用电量数据（已通过initialize_load加载）
            print(f"当前时段数据:")
            print(f"  累计用电量: {self.electricity_values[self.current_period_key]:.2f} kWh")

            # 3. 读取当前总用电量
            current_electricity = self._read_total_electricity()
            if current_electricity is None:
                print("错误: 无法读取当前总用电量")
                return False

            # 4. 记录为当前时段用电量记录初值
            self.period_start_electricity = current_electricity
            self.last_electricity_reading = current_electricity
            print(f"当前时段用电量记录初值: {self.period_start_electricity}")

            # 5. 启动定时统计线程
            self.running = True
            self.stat_thread = threading.Thread(target=self._statistics_thread)
            self.stat_thread.daemon = True
            self.stat_thread.start()

            print("程序统计功能启动成功")
            return True

        except Exception as e:
            print(f"错误: 启动程序统计功能时发生异常: {e}")
            return False

    def _statistics_thread(self) -> None:
        """
        统计线程，每5秒执行一次用电量统计，每10秒记录一次日志
        """
        print(f"统计线程启动，检查间隔: {self.check_interval}秒，日志间隔: {self.log_interval}秒")

        # 初始化上次日志时间
        self.last_log_time = time.time()

        while self.running:
            try:
                # 检查当前时段是否发生变化
                current_period_key = self.time_rtc.get_current_period_key()
                if current_period_key != self.current_period_key:
                    print(f"时段切换: {self.current_period_key} -> {current_period_key}")
                    self._handle_period_change(current_period_key)

                # 执行用电量统计
                self._calculate_and_save_current_period_electricity()

                # 检查是否需要记录日志（每10秒）
                current_time = time.time()
                if current_time - self.last_log_time >= self.log_interval:
                    self._log_period_info()
                    self.last_log_time = current_time

                # 等待检查间隔
                time.sleep(self.check_interval)

            except Exception as e:
                print(f"错误: 统计线程执行时发生异常: {e}")
                time.sleep(self.check_interval)  # 发生异常时也等待

        print("统计线程停止")

    def _handle_period_change(self, new_period_key: str) -> bool:
        """
        处理时段切换

        步骤:
        1. 立即保存当前时段的electricity_values值
        2. 更新当前时段的统计信息（period_count+1，计算平均用电量）
        3. 切换到新时段，重置用电量记录初值

        Args:
            new_period_key: 新时段键

        Returns:
            bool: 处理是否成功
        """
        print(f"处理时段切换: {self.current_period_key} -> {new_period_key}")

        try:
            # 记录时段切换日志
            old_period_name = "未知"
            new_period_name = "未知"

            if self.time_rtc:
                # 获取旧时段名称
                if self.current_period_key is not None:
                    old_period_info = self.time_rtc.get_period_info_by_type(self.current_period_key)
                    if old_period_info:
                        old_period_name = old_period_info.get('name', f"时段{self.current_period_key}")

                # 获取新时段名称
                new_period_info = self.time_rtc.get_period_info_by_type(new_period_key)
                if new_period_info:
                    new_period_name = new_period_info.get('name', f"时段{new_period_key}")

            # 记录时段切换日志
            switch_message = f"检测到时段切换，从{old_period_name}切换到{new_period_name}"
            self._write_log(switch_message, "PERIOD_CHANGE")
            print(f"时段切换日志已记录: {switch_message}")
            # 1. 立即保存当前时段的electricity_values值
            if not self._calculate_and_save_current_period_electricity():
                print("警告: 保存当前时段用电量失败")

            # 2. 更新当前时段的统计信息
            if not self._update_period_statistics():
                print("警告: 更新当前时段统计信息失败")

            # 3. 切换到新时段
            old_period_key = self.current_period_key
            self.current_period_key = new_period_key

            # 4. 读取新时段的初始用电量
            current_electricity = self._read_total_electricity()
            if current_electricity is not None:
                self.period_start_electricity = current_electricity
                self.last_electricity_reading = current_electricity
                print(f"新时段 {new_period_key} 用电量记录初值: {self.period_start_electricity}")
            else:
                print("错误: 无法读取新时段初始用电量")
                return False

            print(f"时段切换完成: {old_period_key} -> {new_period_key}")
            return True

        except Exception as e:
            print(f"错误: 处理时段切换时发生异常: {e}")
            return False

    def stop_program_statistics(self) -> bool:
        """
        程序停止时的统计功能

        步骤:
        1. 停止统计线程
        2. 执行最后一次用电量统计（确保最新数据被保存）
        3. 保存到文件和Modbus设备

        Returns:
            bool: 停止是否成功
        """
        print("停止程序统计功能...")

        try:
            # 1. 停止统计线程
            self.running = False
            if self.stat_thread is not None:
                self.stat_thread.join(timeout=5)
                print("统计线程已停止")

            # 2. 执行最后一次用电量统计（确保最新数据被保存）
            if self.current_period_key is not None:
                # 读取当前总用电量
                current_electricity = self._read_total_electricity()
                if current_electricity is None:
                    print("警告: 无法读取当前总用电量，使用上次读取值")
                    current_electricity = self.last_electricity_reading

                if current_electricity is not None:
                    # 计算最后一次增量
                    if self.last_electricity_reading == 0:
                        # 第一次读取，增量为0
                        last_increment = 0
                    else:
                        last_increment = current_electricity - self.last_electricity_reading

                    if last_increment < 0:
                        print(f"警告: 最后用电量增量为负: {last_increment}，可能电表重置或读数异常")
                        last_increment = 0

                    # 累加最后一次增量
                    if last_increment > 0:
                        self.electricity_values[self.current_period_key] += last_increment
                        print(f"程序停止时用电量统计:")
                        print(f"  当前总用电量: {current_electricity:.2f} kWh")
                        print(f"  上次读取用电量: {self.last_electricity_reading:.2f} kWh")
                        print(f"  时段初始用电量: {self.period_start_electricity:.2f} kWh")
                        print(f"  时段累计用电量: {self.electricity_values[self.current_period_key]:.2f} kWh")

                        # 更新最后一次读取值
                        self.last_electricity_reading = current_electricity

                # 3. 保存到文件和Modbus设备
                if not self._save_data_to_file():
                    print("错误: 保存数据到文件失败")
                    return False

                # 写入到Modbus设备（写入所有三个时段的用电量）
                energy_config = self.config_data.get("energy_monitoring", {})
                byte_order = energy_config.get("total_electricity_byte_order", "big")
                float_format = energy_config.get("total_electricity_float_format", "standard")

                for period_type in ["peak", "normal", "valley"]:
                    period_config = None
                    if self.config_data and "time_periods" in self.config_data:
                        periods = self.config_data["time_periods"].get("periods", [])
                        for period in periods:
                            if period.get("type") == period_type:
                                period_config = period
                                break

                    if period_config:
                        electricity_addr = period_config.get("electricity_addr")
                        if electricity_addr is not None:
                            value = self.electricity_values.get(period_type, 0.0)
                            success = self.modbus_client.write_float(
                                electricity_addr,
                                value,
                                byte_order,
                                float_format
                            )
                            if not success:
                                print(f"警告: 写入{period_type}时段用电量到Modbus设备失败，地址: {electricity_addr}")

            print("程序统计功能停止成功")
            return True

        except Exception as e:
            print(f"错误: 停止程序统计功能时发生异常: {e}")
            return False


class CT6EnergyService:
    """CT6用电量统计服务类，用于systemd服务运行"""

    def __init__(self):
        self.ct4_energy = None
        self.running = False
        self.start_time = None
        self.last_status_time = None
        self.error_count = 0
        self.last_error_time = None
        self.period_change_count = 0
        self.last_period_change_time = None
        self.shutdown_requested = False  # 标记是否收到关闭信号

    def start_service(self) -> bool:
        """启动服务（systemd兼容版本）"""
        print("启动CT6用电量统计服务...")

        try:
            # 1. 创建CT6每日用电量统计实例
            print("创建CT6每日用电量统计实例...")
            self.ct4_energy = CT4DailyEnergy()
            print("实例创建成功")

            # 2. 执行初始化装载
            print("执行初始化装载...")
            init_success = self.ct4_energy.initialize_load()
            if not init_success:
                print("初始化装载失败")
                return False
            print("初始化装载成功")

            # 3. 显示简要初始化数据
            summary = self.ct4_energy.get_data_summary()
            print(f"初始化数据:")
            print(f"  累计用电量: {summary['electricity_values']}")
            print(f"  总用电量: {summary['total_electricity']:.2f} kWh")

            # 4. 启动程序统计功能
            print("启动程序统计功能...")
            start_success = self.ct4_energy.start_program_statistics()
            if not start_success:
                print("程序统计功能启动失败")
                return False

            self.running = True
            self.start_time = datetime.datetime.now()
            print("程序统计功能启动成功")

            return True

        except Exception as e:
            print(f"服务启动失败: {e}")
            import traceback
            traceback.print_exc()
            return False

    def stop_service(self) -> bool:
        """停止服务（systemd兼容版本）"""
        print("停止CT6用电量统计服务...")

        try:
            if not self.running or self.ct4_energy is None:
                print("服务未运行或实例不存在")
                return False

            self.running = False

            # 停止程序统计功能
            print("停止程序统计功能...")
            stop_success = self.ct4_energy.stop_program_statistics()
            if not stop_success:
                print("程序统计功能停止失败")
            else:
                print("程序统计功能停止成功")

            # 显示简要最终数据
            final_summary = self.ct4_energy.get_data_summary()
            print(f"最终统计数据:")
            print(f"  累计用电量: {final_summary['electricity_values']}")
            print(f"  总用电量: {final_summary['total_electricity']:.2f} kWh")

            # 显示运行时间
            if self.start_time:
                run_time = datetime.datetime.now() - self.start_time
                days = run_time.days
                hours = run_time.seconds // 3600
                minutes = (run_time.seconds % 3600) // 60
                seconds = run_time.seconds % 60

                if days > 0:
                    print(f"服务运行时间: {days}天 {hours}小时 {minutes}分钟 {seconds}秒")
                else:
                    print(f"服务运行时间: {hours}小时 {minutes}分钟 {seconds}秒")

            print("服务已安全停止")
            return True

        except Exception as e:
            print(f"服务停止失败: {e}")
            import traceback
            traceback.print_exc()
            return False

    def _setup_signal_handlers(self):
        """设置信号处理器"""
        signal.signal(signal.SIGTERM, self._handle_shutdown_signal)
        signal.signal(signal.SIGINT, self._handle_shutdown_signal)
        print("信号处理器已设置 (SIGTERM, SIGINT)")

    def _handle_shutdown_signal(self, signum, frame):
        """处理关闭信号"""
        print(f"\n收到关闭信号 {signum}，正在停止服务...")
        self.shutdown_requested = True
        self.running = False

    def run_service(self):
        """运行服务（systemd兼容版本）"""
        # 设置信号处理器
        self._setup_signal_handlers()

        if not self.start_service():
            print("服务启动失败，退出")
            sys.exit(1)

        try:
            # 初始化监控变量
            self.last_status_time = datetime.datetime.now()
            status_interval = 300  # 每5分钟输出一次详细状态
            heartbeat_interval = 60  # 每1分钟输出一次心跳

            print("\nCT6用电量统计服务已启动")
            print(f"启动时间: {self.start_time.strftime('%Y-%m-%d %H:%M:%S')}")
            print("服务运行中...")

            last_heartbeat_time = datetime.datetime.now()

            while self.running and not self.shutdown_requested:
                try:
                    current_time = datetime.datetime.now()

                    # 检查是否需要输出心跳
                    if (current_time - last_heartbeat_time).seconds >= heartbeat_interval:
                        self._print_heartbeat()
                        last_heartbeat_time = current_time

                    # 检查是否需要输出详细状态
                    if (current_time - self.last_status_time).seconds >= status_interval:
                        self._print_service_status()
                        self.last_status_time = current_time

                    # 监控时段变化（如果可用）
                    self._monitor_period_changes()

                    # 短暂睡眠，减少CPU占用
                    time.sleep(1)

                except Exception as e:
                    self._handle_service_error(e)
                    # 继续运行，不退出
                    time.sleep(5)

        except Exception as e:
            print(f"服务运行异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            # 确保服务被停止
            print("正在停止服务...")
            self.stop_service()
            print("服务已停止")

    def _print_heartbeat(self):
        """打印心跳信息"""
        if self.ct4_energy is None:
            return

        try:
            current_time = datetime.datetime.now().strftime("%H:%M:%S")

            # 获取当前时段
            period_info = "未知"
            if self.ct4_energy.time_rtc:
                period_key = self.ct4_energy.time_rtc.get_current_period_key()
                period_data = self.ct4_energy.time_rtc.get_period_info_by_type(period_key)
                if period_data:
                    period_info = period_data.get('name', '未知')

            # 获取当前用电量
            current_electricity = "N/A"
            if self.ct4_energy.current_period_key is not None:
                electricity = self.ct4_energy._read_total_electricity()
                if electricity is not None:
                    period_diff = electricity - self.ct4_energy.period_start_electricity
                    current_electricity = f"{period_diff:.2f} kWh"

            # 获取累计用电量
            period_accumulated = "N/A"
            if self.ct4_energy.current_period_key is not None:
                period_accumulated = f"{self.ct4_energy.electricity_values.get(self.ct4_energy.current_period_key, 0):.2f} kWh"

            print(f"[{current_time}] 心跳 | 时段: {period_info} | 当前用电: {current_electricity} | 累计: {period_accumulated} | 错误: {self.error_count}")

        except Exception as e:
            print(f"[心跳错误] {e}")

    def _monitor_period_changes(self):
        """监控时段变化"""
        if self.ct4_energy is None or self.ct4_energy.time_rtc is None:
            return

        try:
            current_period_key = self.ct4_energy.time_rtc.get_current_period_key()

            # 检查时段是否变化
            if (self.ct4_energy.current_period_key is not None and
                current_period_key != self.ct4_energy.current_period_key):

                self.period_change_count += 1
                self.last_period_change_time = datetime.datetime.now()

                print(f"\n[时段变化检测] {self.ct4_energy.current_period_key} -> {current_period_key}")
                print(f"  变化次数: {self.period_change_count}")
                print(f"  上次变化: {self.last_period_change_time.strftime('%H:%M:%S')}")

        except Exception as e:
            # 静默处理监控错误，不影响主流程
            pass

    def _handle_service_error(self, error: Exception):
        """处理服务错误"""
        self.error_count += 1
        self.last_error_time = datetime.datetime.now()

        error_time = self.last_error_time.strftime("%H:%M:%S")
        print(f"[{error_time}] 服务错误 #{self.error_count}: {error}")

        # 如果错误过多，考虑重启或报警
        if self.error_count >= 10:
            print(f"警告: 错误次数过多 ({self.error_count})，考虑检查系统状态")

    def _print_service_status(self):
        """打印详细服务状态"""
        if self.ct4_energy is None:
            return

        try:
            print("\n" + "=" * 60)
            print("详细服务状态报告")
            print("=" * 60)

            # 1. 基本运行信息
            current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"\n[1] 运行信息:")
            print(f"   当前时间: {current_time}")

            if self.start_time:
                run_time = datetime.datetime.now() - self.start_time
                days = run_time.days
                hours = run_time.seconds // 3600
                minutes = (run_time.seconds % 3600) // 60
                seconds = run_time.seconds % 60
                print(f"   运行时间: {days}天 {hours}小时 {minutes}分钟 {seconds}秒")

            # 2. 监控统计
            print(f"\n[2] 监控统计:")
            print(f"   错误次数: {self.error_count}")
            if self.last_error_time:
                print(f"   最后错误: {self.last_error_time.strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"   时段变化次数: {self.period_change_count}")
            if self.last_period_change_time:
                print(f"   最后时段变化: {self.last_period_change_time.strftime('%H:%M:%S')}")

            # 3. 当前时段信息
            print(f"\n[3] 当前时段信息:")
            if self.ct4_energy.time_rtc:
                period_key = self.ct4_energy.time_rtc.get_current_period_key()
                period_info = self.ct4_energy.time_rtc.get_period_info_by_type(period_key)
                if period_info:
                    print(f"   时段名称: {period_info.get('name', '未知')}")
                    print(f"   时段键值: {period_key}")
                    print(f"   开始时间: {period_info.get('start_time', '未知')}")
                    print(f"   结束时间: {period_info.get('end_time', '未知')}")
                    print(f"   时间节点: {period_info.get('time_node', '未知')}")

            # 4. 用电量统计
            print(f"\n[4] 用电量统计:")
            summary = self.ct4_energy.get_data_summary()
            print(f"   高峰时段: {summary['electricity_values']['peak']:.2f} kWh")
            print(f"   平段时段: {summary['electricity_values']['normal']:.2f} kWh")
            print(f"   低谷时段: {summary['electricity_values']['valley']:.2f} kWh")
            print(f"   总用电量: {summary['total_electricity']:.2f} kWh")

            # 6. 当前时段实时数据
            print(f"\n[6] 当前时段实时数据:")
            if self.ct4_energy.current_period_key is not None:
                current_electricity = self.ct4_energy._read_total_electricity()
                if current_electricity is not None:
                    period_diff = current_electricity - self.ct4_energy.period_start_electricity
                    print(f"   当前总用电量: {current_electricity:.2f} kWh")
                    print(f"   上次读取用电量: {self.ct4_energy.last_electricity_reading:.2f} kWh")
                    print(f"   时段初始用电量: {self.ct4_energy.period_start_electricity:.2f} kWh")
                    print(f"   当前时段用电量: {period_diff:.2f} kWh")
                else:
                    print(f"   无法读取当前用电量")

            # 7. 系统状态
            print(f"\n[7] 系统状态:")
            print(f"   服务运行: {'是' if self.running else '否'}")
            print(f"   Modbus连接: {'正常' if self.ct4_energy.modbus_client else '异常'}")
            print(f"   时间RTC模块: {'正常' if self.ct4_energy.time_rtc else '异常'}")

            print("\n" + "=" * 60)
            print("状态报告结束")
            print("=" * 60)

        except Exception as e:
            print(f"打印详细服务状态时出错: {e}")
            import traceback
            traceback.print_exc()


def main():
    """主函数 - 持续运行的服务"""
    service = CT6EnergyService()
    service.run_service()


def run():
    """供sdm_server.py调用的运行函数"""
    service = CT6EnergyService()
    service.run_service()


if __name__ == "__main__":
    main()