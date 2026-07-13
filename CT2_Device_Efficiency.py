#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CT2设备效率计算服务 - 整合CT3和CT5功能
功能：
1. CT3: 计算总时间稼动率（设备利用率）和总性能稼动率（设备效率）
2. CT5: 计算单吨能耗、台时产量
3. CT6: 累计用电量计算
4. 将计算结果存入SMD_DATA.db数据库
5. 将计算结果写入Modbus内存区
"""

import time
import threading
import logging
import logging.handlers
import os
import json
from datetime import datetime, timedelta
from Modbus_edge_communication import EdgeModbusTCP
from database_utils import db_manager

# ============================================================================
# 配置加载函数
# ============================================================================

def load_ct2_config(config_file="config/CT2-1_config.json"):
    """加载CT2配置文件"""
    import os
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)

        # 加载共用设备配置
        try:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            device_config_path = os.path.join(base_dir, 'config', 'device_config.json')
            if os.path.exists(device_config_path):
                with open(device_config_path, 'r', encoding='utf-8') as f:
                    device_config = json.load(f)
                if 'modbus_connection' not in config:
                    config['modbus_connection'] = {}
                config['modbus_connection']['device_ip'] = device_config.get('device_ip', '')
                config['modbus_connection']['device_port'] = device_config.get('modbus_port', 502)
                print(f"[CT2 load_ct2_config] 已从 device_config.json 加载 IP: {device_config.get('device_ip', '未设置')}")
            else:
                print(f"[CT2 load_ct2_config] device_config.json 文件不存在: {device_config_path}")
        except Exception as e:
            print(f"加载共用设备配置失败，使用文件内配置: {e}")

        return config
    except Exception as e:
        print(f"加载CT3配置文件失败: {e}")
        # 返回默认配置
        return {
            "modbus_connection": {
                "device_ip": "192.162.22.55",
                "device_port": 502,
                "timeout": 5
            },
            "logging": {
                "log_file": "log/CT3_log.txt",
                "log_level": "INFO",
                "max_age_seconds": 360,
                "console_output": True
            },
            "rate_calculation": {
                "work_t_addr": 13828,
                "power_t_addr": 13800,
                "total_weight_addr": 13900,
                "total_t_rate_addr": 13840,
                "total_perf_rate_addr": 13844,
                "planned_output_per_hour": 100,
                "check_interval": 5,
                "write_interval": 3600
            },
            "error_handling": {
                "max_errors": 10,
                "error_sleep_time": 10,
                "update_interval": 5
            }
        }

def load_ct5_config(config_file="config/CT2-2_config.json"):
    """加载CT5配置文件"""
    import os
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)

        # 加载共用设备配置
        try:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            device_config_path = os.path.join(base_dir, 'config', 'device_config.json')
            if os.path.exists(device_config_path):
                with open(device_config_path, 'r', encoding='utf-8') as f:
                    device_config = json.load(f)
                if 'modbus_connection' not in config:
                    config['modbus_connection'] = {}
                config['modbus_connection']['device_ip'] = device_config.get('device_ip', '')
                config['modbus_connection']['device_port'] = device_config.get('modbus_port', 502)
        except Exception as e:
            print(f"加载共用设备配置失败，使用文件内配置: {e}")

        return config
    except Exception as e:
        print(f"加载CT5配置文件失败: {e}")
        # 返回默认配置
        return {
            "modbus_connection": {
                "device_ip": "192.162.22.55",
                "device_port": 502,
                "timeout": 5
            },
            "logging": {
                "log_file": "log/CT2_energy.log",
                "log_level": "INFO",
                "max_bytes": 512000,
                "flush_interval": 60,
                "backup_count": 0
            },
            "energy_calculator": {
                "total_electricity_addr": 10192,
                "total_workload_addr": 13900,
                "work_hours_addr": 13828,
                "energy_per_ton_addr": 13848,
                "output_per_hour_addr": 13852,
                "total_electricity_output_addr": 13856,
                "base_electricity": 23419.182,
                "update_interval": 60,
                "thread_sleep_time": 1,
                "electricity_byte_order": "big",
                "electricity_float_format": "standard",
                "energy_byte_order": "big",
                "energy_float_format": "standard",
                "output_byte_order": "big"
            }
        }

# 加载配置
CT2_CONFIG = load_ct2_config()
CT5_CONFIG = load_ct5_config()

# ============================================================================
# 日志配置
# ============================================================================

class Rotating6MinuteFileHandler(logging.FileHandler):
    """自定义日志处理器，只保存最新指定时间的日志"""

    def __init__(self, filename, mode='a', encoding='utf-8'):
        super().__init__(filename, mode, encoding)
        self.filename = filename
        # 从配置读取日志保留时间
        self.max_age = CT2_CONFIG.get("logging", {}).get("max_age_seconds", 360)  # 默认6分钟 = 360秒
        self._cleanup_old_logs()

    def _cleanup_old_logs(self):
        """清理超过6分钟的日志"""
        try:
            if os.path.exists(self.filename):
                with open(self.filename, 'r', encoding='utf-8') as f:
                    lines = f.readlines()

                # 保留最后6分钟的日志
                cutoff_time = datetime.now() - timedelta(seconds=self.max_age)
                filtered_lines = []

                for line in lines:
                    try:
                        # 解析时间戳
                        timestamp_str = line.split(' - ')[0]
                        log_time = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S,%f')
                        if log_time >= cutoff_time:
                            filtered_lines.append(line)
                    except (ValueError, IndexError):
                        # 如果无法解析时间戳，保留该行
                        filtered_lines.append(line)

                # 写回文件
                with open(self.filename, 'w', encoding='utf-8') as f:
                    f.writelines(filtered_lines)

        except Exception as e:
            print(f"日志清理失败: {e}")

    def emit(self, record):
        """每次写入日志时检查是否需要清理"""
        self._cleanup_old_logs()
        super().emit(record)

def setup_ct3_logger():
    """设置CT3专用日志"""
    logger = logging.getLogger('ct3_efficiency_logger')

    # 从配置文件读取日志级别
    log_level_str = CT2_CONFIG.get("logging", {}).get("log_level", "INFO")
    log_level = getattr(logging, log_level_str.upper(), logging.INFO)
    logger.setLevel(log_level)

    logger.propagate = False

    # 从配置文件读取日志文件路径
    log_file_path = CT2_CONFIG.get("logging", {}).get("log_file", "log/CT3_log.txt")

    # 文件处理器 - 保存最新6分钟日志
    file_handler = Rotating6MinuteFileHandler(log_file_path, mode='a', encoding='utf-8')
    file_handler.setLevel(log_level)

    formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    file_handler.setFormatter(formatter)

    logger.handlers.clear()
    logger.addHandler(file_handler)

    # 从配置读取是否启用控制台输出
    console_output = CT2_CONFIG.get("logging", {}).get("console_output", True)
    if console_output:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(log_level)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    return logger

def setup_ct5_logger():
    """设置CT5专用日志"""
    logger = logging.getLogger('ct5_energy_logger')

    # 从CT5配置文件读取日志级别
    log_level_str = CT5_CONFIG.get("logging", {}).get("log_level", "INFO")
    log_level = getattr(logging, log_level_str.upper(), logging.INFO)
    logger.setLevel(log_level)

    logger.propagate = False

    # 从CT5配置文件读取日志文件路径
    log_file_path = CT5_CONFIG.get("logging", {}).get("log_file", "log/CT2_energy.log")

    # 文件处理器 - 使用标准的RotatingFileHandler
    file_handler = logging.handlers.RotatingFileHandler(
        log_file_path,
        mode='a',
        encoding='utf-8',
        maxBytes=CT5_CONFIG.get("logging", {}).get("max_bytes", 512000),
        backupCount=CT5_CONFIG.get("logging", {}).get("backup_count", 0)
    )
    file_handler.setLevel(log_level)

    formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    file_handler.setFormatter(formatter)

    logger.handlers.clear()
    logger.addHandler(file_handler)

    return logger

# 初始化CT3专用日志
ct3_logger = setup_ct3_logger()

# 初始化CT5专用日志
ct5_logger = setup_ct5_logger()

# ============================================================================
# CT3: 设备稼动率计算类
# ============================================================================

class DeviceEfficiencyCalculator:
    """设备效率计算器 - 整合CT3和CT5功能"""

    def __init__(self):
        # 从配置读取Modbus连接参数
        modbus_config = CT2_CONFIG.get("modbus_connection", {})
        modbus_ip = modbus_config.get("device_ip", "192.162.22.55")
        modbus_port = modbus_config.get("device_port", 502)

        # 初始化Modbus TCP客户端
        self.modbus_client = EdgeModbusTCP(modbus_ip, modbus_port)
        if not self.modbus_client.connect():
            ct3_logger.error("无法连接到Modbus TCP设备")
            raise ConnectionError("无法连接到Modbus TCP设备")

        # 从CT3配置读取稼动率计算参数
        rate_config = CT2_CONFIG.get("rate_calculation", {})
        self.work_t_addr = rate_config.get("work_t_addr", 13828)  # 作业台时
        self.power_t_addr = rate_config.get("power_t_addr", 13800)  # 非工作通电时间
        self.total_weight_addr = rate_config.get("total_weight_addr", 13900)  # 累计作业量
        self.total_t_rate_addr = rate_config.get("total_t_rate_addr", 13840)  # 总时间稼动率写入地址
        self.total_perf_rate_addr = rate_config.get("total_perf_rate_addr", 13844)  # 总性能稼动率写入地址
        self.planned_output_per_hour = rate_config.get("planned_output_per_hour", 100)  # 计划台时产量
        self.check_interval = rate_config.get("check_interval", 5)  # 检测间隔
        self.write_interval = rate_config.get("write_interval", 3600)  # 写入间隔

        # 从CT5配置读取能耗计算参数
        energy_config = CT5_CONFIG.get("energy_calculator", {})
        self.total_electricity_addr = energy_config.get("total_electricity_addr", 10192)  # 总电量读取地址
        self.energy_per_ton_addr = energy_config.get("energy_per_ton_addr", 13848)  # 单吨能耗写入地址
        self.output_per_hour_addr = energy_config.get("output_per_hour_addr", 13852)  # 台时产量写入地址
        self.total_electricity_output_addr = energy_config.get("total_electricity_output_addr", 13856)  # 累计用电量写入地址
        self.base_electricity = energy_config.get("base_electricity", 23419.182)  # 基础电量值
        self.electricity_update_interval = energy_config.get("update_interval", 5)  # 累计用电量更新间隔（秒）

        # 数据格式参数
        self.electricity_byte_order = energy_config.get("electricity_byte_order", "big")
        self.electricity_data_type = energy_config.get("electricity_data_type", "int")  # 读取数据类型：int或float
        self.electricity_float_format = energy_config.get("electricity_float_format", "standard")
        self.energy_byte_order = energy_config.get("energy_byte_order", "big")
        self.energy_float_format = energy_config.get("energy_float_format", "standard")
        self.output_byte_order = energy_config.get("output_byte_order", "big")
        self.output_data_type = energy_config.get("output_data_type", "int")  # 写入数据类型：int或float

        # 电表相关初始化
        self.initial_electricity = 0  # 电表初始基准值
        self.total_electricity = 0  # 累计用电量
        self.last_valid_electricity = 0  # 上一次有效电表读数

        # 时间记录
        self.last_write_time = time.time()
        self.last_check_time = time.time()
        self.last_electricity_update_time = time.time()  # 累计用电量上次更新时间

        # 线程控制
        self.stop_flag = False

        ct3_logger.info("设备效率计算器初始化完成")
        ct3_logger.info(f"CT3配置: 作业台时地址={self.work_t_addr}, 累计作业量地址={self.total_weight_addr}")
        ct3_logger.info(f"CT5配置: 总电量地址={self.total_electricity_addr}, 单吨能耗地址={self.energy_per_ton_addr}")
        ct5_logger.info(f"CT5配置: 总电量地址={self.total_electricity_addr}, 单吨能耗地址={self.energy_per_ton_addr}, 累计用电量地址={self.total_electricity_output_addr}, base_electricity={self.base_electricity}")

    def _read_modbus_float(self, address, byte_order=None, float_format=None):
        """读取Modbus浮点数（4字节）"""
        try:
            if byte_order is None:
                byte_order = self.electricity_byte_order
            if float_format is None:
                float_format = self.electricity_float_format

            values = self.modbus_client.read_multi_memory(
                address,
                value_count=1,
                byte_count_per_value=4,
                byte_order=byte_order,
                dtype='float',
                float_format=float_format
            )
            return values[0] if values else 0.0
        except Exception as e:
            ct3_logger.error(f"[Modbus浮点数读取错误] 地址{address}: {e}")
            return 0.0

    def _read_modbus_int(self, address, length, byte_order='big'):
        """读取Modbus整数"""
        try:
            values = self.modbus_client.read_multi_memory(
                address,
                value_count=1,
                byte_count_per_value=length,
                byte_order=byte_order,
                dtype='int' if length <= 4 else 'uint'
            )
            return values[0] if values else 0
        except Exception as e:
            ct3_logger.error(f"[Modbus整数读取错误] 地址{address}: {e}")
            return 0

    def _write_modbus_float(self, address, value, byte_order=None, float_format=None):
        """写入Modbus浮点数（4字节）"""
        try:
            if byte_order is None:
                byte_order = self.energy_byte_order
            if float_format is None:
                float_format = self.energy_float_format

            success = self.modbus_client.write_multi_memory(
                address,
                [value],
                byte_count_per_value=4,
                byte_order=byte_order,
                dtype='float',
                float_format=float_format
            )

            if success:
                ct3_logger.info(f"[Modbus写入] 地址{address}: 值={value}")
                # 如果是累计用电量地址，也记录到CT5日志
                if address == self.total_electricity_output_addr:
                    ct5_logger.info(f"累计用电量写入: {value:.2f}度 -> 地址{address}")
            else:
                ct3_logger.error(f"[Modbus写入失败] 地址{address}")
                if address == self.total_electricity_output_addr:
                    ct5_logger.error(f"累计用电量写入失败: 地址{address}")

            return success
        except Exception as e:
            ct3_logger.error(f"[Modbus浮点数写入错误] 地址{address}: {e}")
            if address == self.total_electricity_output_addr:
                ct5_logger.error(f"累计用电量写入错误: 地址{address}: {e}")
            return False

    def _write_modbus_int(self, address, value, length, byte_order='big'):
        """写入Modbus整数"""
        try:
            success = self.modbus_client.write_multi_memory(
                address,
                [value],
                byte_count_per_value=length,
                byte_order=byte_order,
                dtype='int' if length <= 4 else 'uint'
            )

            if success:
                ct3_logger.info(f"[Modbus写入] 地址{address}: 值={value}")
            else:
                ct3_logger.error(f"[Modbus写入失败] 地址{address}")

            return success
        except Exception as e:
            ct3_logger.error(f"[Modbus整数写入错误] 地址{address}: {e}")
            return False

    def calculate_ct3_rates(self):
        """计算CT3的稼动率"""
        try:
            # 读取基础数据
            work_t = self._read_modbus_int(self.work_t_addr, 4)  # 作业台时（小时）
            power_t = self._read_modbus_int(self.power_t_addr, 4)  # 非工作通电时间
            total_weight = self._read_modbus_int(self.total_weight_addr, 8)  # 累计作业量（吨）

            ct3_logger.debug(f"读取数据: 作业台时={work_t}, 通电时间={power_t}, 累计作业量={total_weight}")

            # 计算总时间稼动率（设备利用率）
            total_t_rate = 0
            if power_t > 0:
                total_t_rate = (work_t / power_t) * 100

            # 计算总性能稼动率（设备效率）
            total_perf_rate = 0
            denominator = work_t * self.planned_output_per_hour
            if denominator > 0:
                total_perf_rate = (total_weight / denominator) * 100

            # 限制下限（不得为负），上限不限
            total_t_rate = max(0, total_t_rate)
            total_perf_rate = max(0, total_perf_rate)

            ct3_logger.info(f"[CT3计算] 总时间稼动率: {total_t_rate:.2f}%, 总性能稼动率: {total_perf_rate:.2f}%")

            return total_t_rate, total_perf_rate

        except Exception as e:
            ct3_logger.error(f"[CT3计算错误] {e}")
            return 0, 0

    def calculate_ct5_energy(self):
        """计算CT5的能耗指标"""
        try:
            # 根据electricity_data_type选择读取方法
            if self.electricity_data_type == "int":
                current_meter_reading = self._read_modbus_int(self.total_electricity_addr, 4)  # 当前电表读数（int）
            else:
                current_meter_reading = self._read_modbus_float(self.total_electricity_addr)  # 当前电表读数（float）

            total_weight = self._read_modbus_int(self.total_weight_addr, 8)  # 累计作业量（吨）
            work_t = self._read_modbus_int(self.work_t_addr, 4)  # 作业台时（小时）

            # 计算累计用电量 = 当前电表读数 - base_electricity
            total_electricity = current_meter_reading - self.base_electricity

            # 防止用电量为负
            if total_electricity < 0:
                ct3_logger.warning(f"[警告] 计算用电量为负{total_electricity}，设为0")
                total_electricity = 0

            ct3_logger.debug(f"读取数据: 当前电表读数={current_meter_reading}, base_electricity={self.base_electricity}, 累计用电量={total_electricity}, 累计作业量={total_weight}, 作业台时={work_t}")
            ct5_logger.debug(f"电表读数: {current_meter_reading}, 基准值: {self.base_electricity}, 累计用电量: {total_electricity:.2f}度")

            # 计算单吨能耗（度/吨）
            energy_per_ton = 0
            if total_weight > 0:
                energy_per_ton = total_electricity / total_weight

            # 计算台时产量（吨/小时）
            output_per_hour = 0
            if work_t > 0:
                output_per_hour = total_weight / work_t

            # 计算单小时能耗（度/小时）
            electricity_per_hour = 0
            if work_t > 0:
                electricity_per_hour = total_electricity / work_t

            ct3_logger.info(f"[CT5计算] 累计用电量: {total_electricity:.2f}度, 单吨能耗: {energy_per_ton:.2f}度/吨, 台时产量: {output_per_hour:.2f}吨/小时")
            ct5_logger.info(f"累计用电量: {total_electricity:.2f}度, 单吨能耗: {energy_per_ton:.2f}度/吨, 台时产量: {output_per_hour:.2f}吨/小时")

            return energy_per_ton, output_per_hour, total_electricity

        except Exception as e:
            ct3_logger.error(f"[CT5计算错误] {e}")
            ct5_logger.error(f"计算错误: {e}")
            return 0, 0, 0

    def update_electricity_only(self):
        """仅更新累计用电量到地址14332"""
        try:
            # 根据electricity_data_type选择读取方法
            if self.electricity_data_type == "int":
                current_meter_reading = self._read_modbus_int(self.total_electricity_addr, 4)
            else:
                current_meter_reading = self._read_modbus_float(self.total_electricity_addr)

            # 计算累计用电量
            total_electricity = current_meter_reading - self.base_electricity

            # 防止用电量为负
            if total_electricity < 0:
                total_electricity = 0

            # 写入累计用电量（根据output_data_type选择int或float）
            if self.output_data_type == "float":
                success = self._write_modbus_float(self.total_electricity_output_addr, float(total_electricity))
            else:
                success = self._write_modbus_int(self.total_electricity_output_addr, int(total_electricity), 4, self.output_byte_order)

            if success:
                ct3_logger.debug(f"[累计用电量更新] 地址{self.total_electricity_output_addr}: 值={total_electricity:.2f}度")
                ct5_logger.debug(f"累计用电量更新: {total_electricity:.2f}度 -> 地址{self.total_electricity_output_addr}")
                return True
            else:
                ct3_logger.error(f"[累计用电量更新失败] 地址{self.total_electricity_output_addr}")
                ct5_logger.error(f"累计用电量更新失败: 地址{self.total_electricity_output_addr}")
                return False

        except Exception as e:
            ct3_logger.error(f"[累计用电量更新错误] {e}")
            return False

    def save_to_database(self, total_t_rate, total_perf_rate, energy_per_ton, output_per_hour, total_electricity):
        """保存计算结果到数据库"""
        try:
            # 保存CT3计算结果
            db_manager.save_calculation_result(
                service_id="CT3",
                data_type="SAS_CT3",
                name="总时间稼动率",
                device_type="设备",
                result=total_t_rate
            )

            db_manager.save_calculation_result(
                service_id="CT3",
                data_type="SAS_CT3",
                name="总性能稼动率",
                device_type="设备",
                result=total_perf_rate
            )

            # 保存CT5计算结果
            db_manager.save_calculation_result(
                service_id="CT5",
                data_type="SAS_CT5",
                name="单吨能耗",
                device_type="设备",
                result=energy_per_ton
            )

            db_manager.save_calculation_result(
                service_id="CT5",
                data_type="SAS_CT5",
                name="台时产量",
                device_type="设备",
                result=output_per_hour
            )

            # 保存CT6计算结果（累计用电量）
            db_manager.save_calculation_result(
                service_id="CT6",
                data_type="SAS_CT6",
                name="累计用电量",
                device_type="设备",
                result=total_electricity
            )

            ct3_logger.info("[数据库] 所有计算结果已保存到数据库")
            ct5_logger.info(f"能耗数据保存到数据库: 累计用电量={total_electricity:.2f}度, 单吨能耗={energy_per_ton:.2f}度/吨, 台时产量={output_per_hour:.2f}吨/小时")
            return True

        except Exception as e:
            ct3_logger.error(f"[数据库保存错误] {e}")
            ct5_logger.error(f"数据库保存错误: {e}")
            return False

    def write_to_modbus(self, total_t_rate, total_perf_rate, energy_per_ton, output_per_hour, total_electricity):
        """将计算结果写入Modbus内存区"""
        try:
            # 写入CT3结果
            self._write_modbus_int(self.total_t_rate_addr, int(total_t_rate), 4)
            self._write_modbus_int(self.total_perf_rate_addr, int(total_perf_rate), 4)

            # 写入CT5结果
            self._write_modbus_float(self.energy_per_ton_addr, energy_per_ton)
            # 台时产量写入为整数类型（地址13852），使用配置的字节序
            self._write_modbus_int(self.output_per_hour_addr, int(round(output_per_hour)), 4, self.output_byte_order)
            # 写入累计用电量（根据output_data_type选择int或float）
            if self.output_data_type == "float":
                self._write_modbus_float(self.total_electricity_output_addr, float(total_electricity))
            else:
                self._write_modbus_int(self.total_electricity_output_addr, int(total_electricity), 4, self.output_byte_order)

            ct3_logger.info("[Modbus] 所有计算结果已写入内存区")
            return True

        except Exception as e:
            ct3_logger.error(f"[Modbus写入错误] {e}")
            return False

    def perform_calculation(self):
        """执行完整的计算流程"""
        try:
            # 计算CT3稼动率
            total_t_rate, total_perf_rate = self.calculate_ct3_rates()

            # 计算CT5能耗指标
            energy_per_ton, output_per_hour, total_electricity = self.calculate_ct5_energy()


            # 先保存到数据库
            db_success = self.save_to_database(total_t_rate, total_perf_rate, energy_per_ton, output_per_hour, total_electricity)

            # 数据库保存成功后再写入Modbus
            if db_success:
                modbus_success = self.write_to_modbus(total_t_rate, total_perf_rate, energy_per_ton, output_per_hour, total_electricity)
                if modbus_success:
                    ct3_logger.info("[流程完成] 计算->数据库->Modbus 流程成功")
                else:
                    ct3_logger.warning("[流程警告] 数据库保存成功，但Modbus写入失败")
            else:
                ct3_logger.error("[流程错误] 数据库保存失败，跳过Modbus写入")

            return True

        except Exception as e:
            ct3_logger.error(f"[计算流程错误] {e}")
            return False

    def run(self):
        """主运行循环"""
        ct3_logger.info("设备效率计算服务启动")

        # 启动后立即执行一次计算
        try:
            ct3_logger.info("启动后立即执行首次计算...")
            self.perform_calculation()
            self.last_write_time = time.time()
            ct3_logger.info("首次计算完成")
        except Exception as e:
            ct3_logger.error(f"[首次计算错误] {e}")

        while not self.stop_flag:
            try:
                current_time = time.time()

                # 执行读写检测
                if current_time - self.last_check_time >= self.check_interval:
                    ct3_logger.debug(f"执行{self.check_interval}秒检测")
                    self.last_check_time = current_time

                # 执行累计用电量独立更新（每5秒）
                if current_time - self.last_electricity_update_time >= self.electricity_update_interval:
                    ct3_logger.debug(f"执行累计用电量更新（间隔{self.electricity_update_interval}秒）")
                    self.update_electricity_only()
                    self.last_electricity_update_time = current_time

                # 执行完整计算和写入（每小时）
                if current_time - self.last_write_time >= self.write_interval:
                    ct3_logger.info(f"执行完整计算和写入（间隔{self.write_interval}秒）")
                    self.perform_calculation()
                    self.last_write_time = current_time

                time.sleep(1)

            except Exception as e:
                ct3_logger.error(f"[运行循环错误] {e}")
                time.sleep(10)

        ct3_logger.info("设备效率计算服务停止")

# ============================================================================
# 主函数
# ============================================================================

def main():
    """主函数"""
    try:
        # 创建设备效率计算器
        calculator = DeviceEfficiencyCalculator()

        # 创建并启动线程
        calculator_thread = threading.Thread(target=calculator.run)
        calculator_thread.daemon = True
        calculator_thread.start()

        ct3_logger.info("CT3设备效率计算服务已启动")

        # 主线程等待
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        ct3_logger.info("程序被用户中断")
    except Exception as e:
        ct3_logger.error(f"[主函数错误] {e}")

if __name__ == "__main__":
    main()