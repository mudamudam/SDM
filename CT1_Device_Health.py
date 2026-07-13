# -*- coding: utf-8 -*-
"""
CT1设备健康评估模块 - 合并CT1和CT2服务
CT1: 设备计时计数服务
CT2: 机构运行时间监测服务
"""

import time
import json
import threading
import os
import logging
from datetime import datetime
from logging.handlers import RotatingFileHandler
from Reg_Address_Trans import convert_8bit_to_16bit_addr, convert_bit_position, create_conversion_wrapper
from Modbus_edge_communication import EdgeModbusTCP
from log_config import logger as global_logger
from db_writer import SQLiteWriter

# ========== CT1相关类和函数 ==========

class CTLogManager:
    """CT1日志管理器，负责写入log/CT1.log文件并控制文件大小"""

    def __init__(self, log_file='log/CT1.log', max_size_mb=10):
        self.log_file = log_file
        self.max_size_bytes = max_size_mb * 1024 * 1024  # 转换为字节
        self.lock = threading.Lock()
        with self.lock:
            self._check_file_size()

    def _check_file_size(self):
        """检查日志文件大小，如果超过限制则清空"""
        # 注意：这个方法应该在持有锁的情况下调用
        try:
            # 确保日志目录存在
            log_dir = os.path.dirname(self.log_file)
            if log_dir and not os.path.exists(log_dir):
                os.makedirs(log_dir)

            if os.path.exists(self.log_file):
                file_size = os.path.getsize(self.log_file)
                if file_size > self.max_size_bytes:
                    with open(self.log_file, 'w', encoding='utf-8') as f:
                        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 日志文件超过{self.max_size_bytes//(1024*1024)}MB，已清空\n")
            else:
                # 如果文件不存在，创建空文件
                with open(self.log_file, 'w', encoding='utf-8') as f:
                    f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] CT1日志文件已创建\n")
        except Exception as e:
            global_logger.error(f"检查/创建日志文件失败: {e}")

    def _write_log_message(self, log_message):
        """内部方法：写入日志消息到文件"""
        try:
            with open(self.log_file, 'a', encoding='utf-8') as f:
                f.write(log_message + '\n')
        except Exception as e:
            global_logger.error(f"写入日志文件失败: {e}")

    def write_connection_log(self, device_name, ip, port, status, message):
        """写入连接状态日志"""
        status_str = "成功" if status else "失败"
        log_message = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {device_name} 连接 {ip}:{port} {status_str} - {message}"
        with self.lock:
            self._write_log_message(log_message)

    def write_log(self, device_name, address_type, address, value):
        """
        写入日志
        :param device_name: 设备名称
        :param address_type: 地址类型 ('w_caddr' 或 'w_taddr')
        :param address: 实际地址
        :param value: 写入的值
        """
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        if address_type == 'w_caddr':
            log_type = "计数"
        elif address_type == 'w_taddr':
            log_type = "计时"
        else:
            log_type = "未知"

        log_message = f"[{timestamp}] 传感器{device_name}, 出现{address_type}->{log_type}新值写入，地址={address}，数值={value}"
        with self.lock:
            self._write_log_message(log_message)

    def write_read_success_log(self, device_name, register_value, r_addr_16bit):
        """
        写入读取成功的日志
        :param device_name: 设备名称
        :param register_value: 读取到的寄存器值
        :param r_addr_16bit: 转换后的16位地址
        """
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        log_message = f"[{timestamp}] 已成功读取到传感器{device_name}的值{register_value}，地址={r_addr_16bit}"
        with self.lock:
            self._write_log_message(log_message)


class CTDevice:
    """CT1设备类，负责单个设备的计时计数"""

    def __init__(self, config):
        self.name = config.get('name', 'Unknown')
        self.id = config.get('id', 'unknown')
        self.type = config.get('type', 'Unknown')  # 设备类型（CB, KM等）
        self.r_addr = config.get('r_addr', 0)  # 读取地址
        self.w_caddr = config.get('w_caddr', 0)  # 计数写入地址
        self.w_taddr = config.get('w_taddr', 0)  # 时间写入地址
        self.bit = config.get('bit', 0)  # 读取位
        self.count = 0  # 计数
        self.time = 0  # 时间（秒）
        self.last_state = False
        self.last_change_time = time.time()
        self.start_time = None  # 新增：记录计时开始时间
        self.last_write_time = 0  # 上次写入内存的时间
        self.logger = CTLogManager()

        # Modbus连接
        self.memory = EdgeModbusTCP(
            config.get('modbus_ip', '192.162.22.55'),
            config.get('modbus_port', 502)
        )

        # 数据库写入器
        self.db_writer = None
        db_path = config.get('db_path', 'SDM_DATA.db')
        try:
            self.db_writer = SQLiteWriter(db_path)
        except Exception as e:
            global_logger.error(f"设备 {self.name} 数据库连接失败: {e}")

        # 从数据库加载历史数据
        self._load_from_db()

        # 服务启动时，将数据库中的数据同步写入内存区
        self._sync_to_memory()

    def _sync_to_memory(self):
        """服务启动时，将数据库中的数据同步写入内存区"""
        try:
            hours = int(self.time // 3600)
            if self.memory.connect():
                # 写入计数
                self.memory.write_multi_memory(
                    start_byte_address=self.w_caddr,
                    values=[self.count],
                    byte_count_per_value=4,
                    dtype='uint',
                    byte_order='big'
                )
                # 写入时间
                self.memory.write_multi_memory(
                    start_byte_address=self.w_taddr,
                    values=[hours],
                    byte_count_per_value=4,
                    dtype='uint',
                    byte_order='big'
                )
                self.memory.disconnect()
                global_logger.info(f"设备 {self.name} 启动同步: count={self.count}, hours={hours}")
        except Exception as e:
            global_logger.warning(f"设备 {self.name} 启动同步失败: {e}")

    def _load_from_db(self):
        """从数据库加载历史数据"""
        if self.db_writer:
            try:
                # 使用配置中的type作为device_type
                device_type = getattr(self, 'type', 'Unknown')

                # 尝试从数据库加载现有数据
                # 注意：这里使用原来的逻辑，只通过service_id查询，不检查name和device_type的匹配
                data = self.db_writer.initialize_device_if_not_exists(self.id, self.name, device_type)

                # 注意：返回的是total_count和total_time，不是count和time
                self.count = int(data['total_count'])
                self.time = float(data['total_time'])  # 保持为浮点数用于计算

                global_logger.info(f"设备 {self.name} (ID: {self.id}) 从数据库加载: count={self.count}, time={self.time}")

                # 如果数据库中的名称与配置不匹配，记录警告
                # 注意：initialize_device_if_not_exists可能会更新数据库中的name字段
                # 但我们不依赖这个，只关心计数和时间数据

            except Exception as e:
                global_logger.warning(f"设备 {self.name} 从数据库加载失败: {e}")
                # 加载失败时，保持count和time为0，但记录错误

    def update(self):
        """更新设备状态"""
        try:
            # 转换读取地址为16位地址
            addr_16bit, bit_offset = convert_8bit_to_16bit_addr(self.r_addr)
            bit_16bit = convert_bit_position(self.bit, self.r_addr)

            # 读取信号状态
            if self.memory.connect():
                current_state = bool(self.memory.read_bit(addr_16bit, bit_16bit))

                # 记录读取成功日志
                self.logger.write_read_success_log(self.name, int(current_state), addr_16bit)

                current_time = time.time()
                if current_state != self.last_state:
                    # 状态变化
                    if current_state:  # 从低到高
                        self.count += 1
                        self._write_count_to_memory()
                        global_logger.info(f"设备 {self.name} 计数增加: {self.count}")
                        # 记录计数写入日志
                        self.logger.write_log(self.name, 'w_caddr', self.w_caddr, self.count)

                        # 开始计时
                        self.start_time = current_time

                    else:  # 从高到低
                        # 停止计时，累加时间
                        if self.start_time is not None:
                            elapsed = current_time - self.start_time
                            self.time += elapsed
                            self.start_time = None
                            self._write_time_to_memory()
                            # 记录时间写入日志
                            hours = int(self.time // 3600)
                            self.logger.write_log(self.name, 'w_taddr', self.w_taddr, hours)

                    self.last_state = current_state
                    self.last_change_time = current_time

                    # 状态变化时保存到数据库
                    self._save_to_db()

                # 注意：移除原来的持续计时逻辑
                # 只在状态变化时累加时间，信号保持高电平时不累加时间

                # 实时写入：如果信号为1且正在计时，每60秒写入一次当前累计时间到内存
                if current_state and self.start_time is not None:
                    # 检查是否距离上次写入超过60秒
                    if current_time - self.last_write_time >= 60:
                        # 计算当前累计时间（包括正在运行的时间）
                        current_elapsed = current_time - self.start_time
                        total_elapsed = self.time + current_elapsed
                        hours = int(total_elapsed // 3600)
                        try:
                            if self.memory.connect():
                                self.memory.write_multi_memory(
                                    start_byte_address=self.w_taddr,
                                    values=[hours],
                                    byte_count_per_value=4,
                                    dtype='uint',
                                    byte_order='big'
                                )
                                self.memory.disconnect()
                                self.last_write_time = current_time  # 更新上次写入时间
                        except Exception as e:
                            global_logger.debug(f"设备 {self.name} 实时写入时间失败: {e}")
                else:
                    # 信号为0时，每300秒检查一次数据库和内存的值是否一致
                    if current_time - self.last_write_time >= 300:
                        try:
                            if self.memory.connect():
                                # 读取内存中的计数值和时间值
                                mem_count_list = self.memory.read_multi_memory(
                                    start_byte_address=self.w_caddr,
                                    count=1,
                                    byte_count_per_value=4,
                                    dtype='uint',
                                    byte_order='big'
                                )
                                mem_time_list = self.memory.read_multi_memory(
                                    start_byte_address=self.w_taddr,
                                    count=1,
                                    byte_count_per_value=4,
                                    dtype='uint',
                                    byte_order='big'
                                )
                                self.memory.disconnect()

                                mem_count = mem_count_list[0] if mem_count_list else 0
                                mem_time = mem_time_list[0] if mem_time_list else 0
                                db_time_hours = int(self.time // 3600)

                                # 比较数据库值和内存值是否一致
                                if mem_count != self.count or mem_time != db_time_hours:
                                    # 不一致，写入覆盖
                                    self.memory.connect()
                                    self.memory.write_multi_memory(
                                        start_byte_address=self.w_caddr,
                                        values=[self.count],
                                        byte_count_per_value=4,
                                        dtype='uint',
                                        byte_order='big'
                                    )
                                    self.memory.write_multi_memory(
                                        start_byte_address=self.w_taddr,
                                        values=[db_time_hours],
                                        byte_count_per_value=4,
                                        dtype='uint',
                                        byte_order='big'
                                    )
                                    self.memory.disconnect()
                                    global_logger.info(f"设备 {self.name} 信号为0时校验并同步: count={self.count}, hours={db_time_hours}")
                                self.last_write_time = current_time
                        except Exception as e:
                            global_logger.debug(f"设备 {self.name} 信号为0时校验失败: {e}")

                self.memory.disconnect()

        except Exception as e:
            error_msg = f"设备 {self.name} 更新失败: {e}"
            global_logger.error(f"[错误] {error_msg}")
            self.logger.write_connection_log(self.name, self.memory.ip_address, self.memory.port, False, error_msg)

    def _write_count_to_memory(self):
        """将计数写入Modbus内存"""
        try:
            if self.memory.connect():
                self.memory.write_multi_memory(
                    start_byte_address=self.w_caddr,
                    values=[self.count],
                    byte_count_per_value=4,
                    dtype='uint',
                    byte_order='big'
                )
                self.memory.disconnect()
        except Exception as e:
            global_logger.error(f"设备 {self.name} 写入计数失败: {e}")

    def _write_time_to_memory(self):
        """将时间写入Modbus内存"""
        try:
            if self.memory.connect():
                hours = int(self.time // 3600)
                self.memory.write_multi_memory(
                    start_byte_address=self.w_taddr,
                    values=[hours],
                    byte_count_per_value=4,
                    dtype='uint',
                    byte_order='big'
                )
                self.memory.disconnect()
        except Exception as e:
            global_logger.error(f"设备 {self.name} 写入时间失败: {e}")

    def _save_to_db(self):
        """保存数据到数据库"""
        if self.db_writer:
            try:
                # 将时间转换为整数（秒）
                time_int = int(self.time)
                self.db_writer.update_device_counters(self.id, self.count, time_int)

                # 触发自动备份（每5分钟自动备份，由 backup_all_data 控制间隔）
                try:
                    from data_reload_utils import backup_all_data
                    backup_all_data()
                except Exception:
                    pass  # 备份失败不影响正常功能
            except Exception as e:
                global_logger.error(f"设备 {self.name} 保存到数据库失败: {e}")


def load_ct1_config(config_path='config/CT1-1_config.json'):
    """加载CT1配置文件"""
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config_data = json.load(f)
        return config_data
    except Exception as e:
        global_logger.error(f"加载CT1配置文件失败: {e}")
        return {'config': {}, 'services': {}}


def run_ct1_service():
    """运行CT1服务"""
    # 创建全局日志管理器，确保日志文件存在
    global_logger_manager = CTLogManager()

    # 加载配置
    config_data = load_ct1_config()
    global_config = config_data['config']
    services_config = config_data['services']

    # 从全局配置中获取设置
    modbus_ip = global_config.get('modbus_ip', '192.162.22.55')
    modbus_port = global_config.get('modbus_port', 502)
    db_path = global_config.get('db_path', 'SDM_DATA.db')

    devices = []
    for sid, cfg in services_config.items():
        cfg['id'] = sid
        # 将全局配置添加到设备配置中
        cfg['modbus_ip'] = modbus_ip
        cfg['modbus_port'] = modbus_port
        cfg['db_path'] = db_path
        devices.append(CTDevice(cfg))

    print(f"[CT1] 已加载 {len(devices)} 个设备进行计时计数")
    global_logger_manager.write_connection_log("CT1系统", modbus_ip, modbus_port, True, "CT1系统启动")

    while True:
        start = time.time()
        for d in devices:
            try:
                d.update()
            except Exception as e:
                error_msg = f"更新设备 {d.name} 失败: {e}"
                global_logger.error(f"[错误] {error_msg}")
                d.logger.write_connection_log(d.name, d.memory.ip_address, d.memory.port, False, error_msg)

        cost = time.time() - start
        time.sleep(max(0.2, 1.0 - cost))


# ========== CT2相关类和函数 ==========

class TruncateRotatingFileHandler(RotatingFileHandler):
    """超过 maxBytes 时不保留备份，直接清空文件"""

    def doRollover(self):
        if self.stream:
            self.stream.close()
        # 覆盖清空原文件
        self.stream = open(self.baseFilename, 'w', buffering=1024 * 1024, encoding=self.encoding)  # 1MB 缓冲
        self.mode = 'a'


class TimedBufferedTruncateHandler(TruncateRotatingFileHandler):
    """3 分钟批量写入 + 文件超限直接清空"""

    def __init__(self, filename, mode='a', maxBytes=0, backupCount=0, encoding=None, delay=False, flushInterval=180):
        super().__init__(filename, mode, maxBytes, backupCount, encoding, delay=True)
        self.flushInterval = flushInterval
        self.lastFlush = time.time()

        # 手动以带缓冲方式打开文件（1KB）
        self.stream = open(self.baseFilename, mode, buffering=100 * 1024, encoding=self.encoding)

    def emit(self, record):
        # 使用父类 emit 进行日志格式化和写入，但不自动 flush
        super().emit(record, )

        # 定时 flush
        if time.time() - self.lastFlush >= self.flushInterval:
            try:
                self.flush()
            except Exception:
                pass
            self.lastFlush = time.time()


def setup_ct2_logger(config):
    """设置CT2日志系统"""
    log_config = config.get("logging", {})
    log_file = log_config.get("log_file", "log/CT2.log")
    log_level = log_config.get("log_level", "INFO")
    max_bytes = log_config.get("max_bytes", 10 * 1024 * 1024)  # 10MB

    # 确保日志目录存在
    log_dir = os.path.dirname(log_file)
    if log_dir and not os.path.exists(log_dir):
        os.makedirs(log_dir)

    logger = logging.getLogger("CT2")
    logger.setLevel(getattr(logging, log_level.upper()))

    # 移除现有处理器
    logger.handlers.clear()

    # 添加文件处理器
    file_handler = TimedBufferedTruncateHandler(
        filename=log_file,
        maxBytes=max_bytes,
        backupCount=0,
        encoding='utf-8',
        flushInterval=180  # 3分钟
    )
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    ))
    logger.addHandler(file_handler)

    return logger


def load_ct2_config(config_file="config/CT1-2_config.json", logger=None):
    """加载CT2配置文件"""
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        if logger:
            logger.info(f"配置文件加载成功: {config_file}")
        return config
    except FileNotFoundError:
        if logger:
            logger.error(f"配置文件不存在: {config_file}")
        raise
    except json.JSONDecodeError as e:
        if logger:
            logger.error(f"配置文件JSON格式错误: {e}")
        raise
    except Exception as e:
        if logger:
            logger.error(f"加载配置文件失败: {e}")
        raise


class GenericMechanism:
    """CT2通用机构类"""

    def __init__(self, service_id, name, device_type, w_addr, logic_func, memory_rw, config, logger, db_writer=None):
        self.service_id = service_id
        self.name = name
        self.device_type = device_type
        self.w_addr = w_addr  # 内存写入地址
        self.logic_func = logic_func
        self.memory_rw = memory_rw
        self.config = config
        self.logger = logger
        self.db_writer = db_writer

        self.start_time = None
        self.total_time = 0  # 总秒数
        self.last_written_hour = 0  # 上次写入内存的小时数

        # 加载初始状态并写入内存
        self._load_initial_state()
        self._write_initial_to_memory()

    def _load_initial_state(self):
        """从数据库加载历史数据，如果数据库没有则从Modbus读取"""
        try:
            # 如果提供了数据库写入器，优先从数据库加载
            if self.db_writer:
                try:
                    # 从数据库加载机构数据
                    data = self.db_writer.initialize_mechanism_if_not_exists(
                        self.service_id, self.name, self.device_type
                    )
                    self.total_time = float(data['total_time'])  # 保持为浮点数用于计算
                    self.last_written_hour = int(self.total_time // 3600)
                    self.logger.info(f"[初始化] 从数据库加载{self.name}历史时间: {self.total_time}秒")
                    return
                except Exception as db_error:
                    self.logger.warning(f"[警告] 从数据库加载{self.name}失败: {db_error}")

        except Exception as e:
            self.logger.warning(f"[警告] 加载{self.name}历史数据失败: {e}")

        # 如果所有加载方式都失败，尝试从Modbus读取
        if self.memory_rw.connect():
            try:
                read_result = self.memory_rw.read_multi_memory(
                    start_byte_address=self.w_addr,
                    value_count=1,
                    byte_count_per_value=4,
                    dtype='uint',
                    byte_order='big'
                )
                if read_result and len(read_result) > 0:
                    hours_from_memory = read_result[0]
                    self.total_time = hours_from_memory * 3600
                    self.last_written_hour = hours_from_memory
                    self.logger.info(f"[初始化] 从Modbus地址{self.w_addr}读取{self.name}历史时间: {self.total_time}秒")
            except Exception as e:
                self.logger.warning(f"[警告] 从Modbus读取{self.name}历史时间失败: {e}")
            finally:
                self.memory_rw.disconnect()

    def _write_initial_to_memory(self):
        """将初始时间写入Modbus内存"""
        current_hour = int(self.total_time // 3600)
        if self.memory_rw.connect():
            try:
                self.memory_rw.write_multi_memory(
                    start_byte_address=self.w_addr,
                    values=[current_hour],
                    byte_count_per_value=4,
                    dtype='uint',
                    byte_order='big'
                )
                self.logger.info(f"[初始化] 将{self.name}初始时间写入Modbus地址{self.w_addr}: {current_hour}小时")
            except Exception as e:
                self.logger.error(f"[错误] 写入{self.name}初始时间到Modbus失败: {e}")
            finally:
                self.memory_rw.disconnect()

    def should_activate(self, signals_dict):
        """判断机构是否应该激活"""
        try:
            return self.logic_func(signals_dict)
        except Exception as e:
            self.logger.error(f"[错误] 判断{self.name}激活状态失败: {e}")
            return False

    def get_current_total_time(self):
        """获取当前总时间（包括当前正在运行的时间）"""
        current_time = int(time.time())
        if self.start_time is not None:
            # 如果正在计时，加上当前已经运行的时间
            return self.total_time + (current_time - self.start_time)
        else:
            # 如果没有正在计时，返回累计的总时间
            return self.total_time

    def update(self, signals_dict):
        """更新机构状态"""
        current_time = int(time.time())
        active = self.should_activate(signals_dict)

        changed = False
        previous_total_time = self.total_time  # 记录更新前的时间用于比较

        if active:
            if self.start_time is None:
                self.start_time = current_time
                changed = True
                self.logger.debug(f"[{self.name}] 开始计时，当前时间: {current_time}")
            else:
                # 机构保持激活状态，不进行任何操作
                # 时间会在get_current_total_time()中实时计算
                pass
        else:
            if self.start_time is not None:
                elapsed = current_time - self.start_time
                self.total_time += elapsed
                self.start_time = None
                changed = True
                self.logger.debug(f"[{self.name}] 停止计时，本次累计 {elapsed} 秒，总时间: {self.total_time}秒")

        # 获取当前总时间（包括当前正在运行的时间）
        current_total_time = self.get_current_total_time()

        # 检测时间是否累计（即使状态没有变化）
        # 如果当前总时间与之前的总时间不同，说明时间在累计
        if abs(current_total_time - previous_total_time) > 1:  # 时间变化超过1秒
            if not changed:  # 如果状态没有变化，但时间累计了
                changed = True
                self.logger.debug(f"[{self.name}] 检测到时间累计: {previous_total_time} -> {current_total_time}秒")

        if changed:
            # 新增：检测到时间累计日志
            self.logger.info(f"[检测到时间累计] {self.name} 当前累计时间: {current_total_time}秒")

            current_hour = int(current_total_time // 3600)
            hours_decimal = current_total_time / 3600  # 带小数的小时数
            self.logger.info(
                f"[{self.name}] 时间更新: 总秒数={current_total_time}，总小时数={hours_decimal:.2f}，写入地址值={current_hour}")

            # 保存到数据库（如果数据库写入器可用）
            if self.db_writer:
                try:
                    # 将时间转换为整数（秒）
                    time_int = int(current_total_time)
                    self.db_writer.update_mechanism_time(self.service_id, time_int)
                    self.logger.info(f"[数据库保存] {self.name} 数据已保存到数据库")
                except Exception as db_error:
                    self.logger.error(f"[错误] 保存{self.name}数据到数据库失败: {db_error}")

            # 1h推送一次
            if current_total_time - self.last_written_hour * 3600 >= 3600:
                self.logger.info(f"[{self.name}] 满足每小时更新条件，准备写入Modbus地址{self.w_addr}，写入值={current_hour}")
                try:
                    # 使用Modbus写入4字节无符号整数
                    write_result = self.memory_rw.write_multi_memory(
                        start_byte_address=self.w_addr,
                        values=[current_hour],
                        byte_count_per_value=4,
                        dtype='uint',
                        byte_order='big'
                    )
                    if write_result:
                        self.last_written_hour = current_hour
                        self.logger.info(f"[{self.name}] 成功写入Modbus地址{self.w_addr}，写入值={current_hour}")
                    else:
                        self.logger.error(f"[错误] 写入Modbus地址{self.w_addr}失败")
                except Exception as e:
                    self.logger.error(f"[错误] 写入Modbus地址{self.w_addr}失败: {e}")


class MechanismManager:
    """CT2机构管理器"""

    def __init__(self, memory_rw, config, logger, db_writer=None):
        self.memory_rw = memory_rw
        self.config = config
        self.logger = logger
        self.db_writer = db_writer
        self.mechanisms = []

        self._initialize_mechanisms()

    def _initialize_mechanisms(self):
        """初始化所有机构"""
        mechanisms_config = self.config.get("mechanisms", [])
        for mech_config in mechanisms_config:
            try:
                service_id = mech_config.get("service_id")
                name = mech_config.get("name")
                device_type = mech_config.get("device_type")
                w_addr = mech_config.get("w_addr")

                # 动态创建逻辑函数 - 使用logic_expression字段
                logic_expression = mech_config.get("logic_expression", "")
                if logic_expression:
                    logic_func = self._create_expression_function(logic_expression)
                    self.logger.info(f"[初始化] 机构 {name} 使用表达式: {logic_expression}")
                else:
                    # 如果没有logic_expression，使用旧的logic字段
                    logic_config = mech_config.get("logic", {})
                    logic_func = self._create_logic_function(logic_config)
                    self.logger.warning(f"[初始化] 机构 {name} 没有配置 logic_expression，使用旧的logic配置")

                mechanism = GenericMechanism(
                    service_id=service_id,
                    name=name,
                    device_type=device_type,
                    w_addr=w_addr,
                    logic_func=logic_func,
                    memory_rw=self.memory_rw,
                    config=self.config,
                    logger=self.logger,
                    db_writer=self.db_writer
                )
                self.mechanisms.append(mechanism)
                self.logger.info(f"[初始化] 创建机构: {name} (ID: {service_id})")
            except Exception as e:
                self.logger.error(f"[错误] 初始化机构失败: {e}")

    def _create_logic_function(self, logic_config):
        """根据配置创建逻辑函数"""
        logic_type = logic_config.get("type", "and")
        signals = logic_config.get("signals", [])

        if logic_type == "and":
            def and_logic(signals_dict):
                for signal in signals:
                    if not signals_dict.get(signal, False):
                        return False
                return True
            return and_logic

        elif logic_type == "or":
            def or_logic(signals_dict):
                for signal in signals:
                    if signals_dict.get(signal, False):
                        return True
                return False
            return or_logic

        elif logic_type == "single":
            signal_name = signals[0] if signals else ""
            def single_logic(signals_dict):
                return signals_dict.get(signal_name, False)
            return single_logic

        else:
            # 默认返回False
            def default_logic(signals_dict):
                return False
            return default_logic

    def _create_expression_function(self, expression):
        """根据表达式字符串创建逻辑函数"""
        try:
            # 将表达式转换为Python可执行的表达式
            # 替换操作符: AND -> and, OR -> or, NOT -> not
            py_expr = expression.replace(" AND ", " and ").replace(" OR ", " or ").replace(" NOT ", " not ")

            # 创建函数
            def logic_func(signals):
                try:
                    # 为表达式中的每个信号变量创建局部变量
                    local_vars = {}
                    for signal_name in signals.keys():
                        local_vars[signal_name] = signals.get(signal_name, False)

                    # 安全地评估表达式
                    # 只允许使用布尔操作符和已定义的信号
                    allowed_names = {'and', 'or', 'not', 'True', 'False', 'true', 'false'}
                    # 清理表达式中的特殊字符，然后分割
                    cleaned_expr = py_expr.replace('(', ' ').replace(')', ' ')
                    for token in cleaned_expr.split():
                        if token and token not in allowed_names and token not in signals:
                            self.logger.warning(f"表达式包含未知变量: {token}")
                            return False

                    # 使用安全的eval
                    result = eval(py_expr, {"__builtins__": {}}, local_vars)
                    return bool(result)
                except Exception as e:
                    self.logger.error(f"评估逻辑表达式失败: {expression}, 错误: {e}")
                    return False

            return logic_func
        except Exception as e:
            self.logger.error(f"创建逻辑函数失败: {expression}, 错误: {e}")
            return lambda signals: False

    def update_all(self, signals_dict):
        """更新所有机构"""
        for mechanism in self.mechanisms:
            try:
                mechanism.update(signals_dict)
            except Exception as e:
                self.logger.error(f"[错误] 更新机构 {mechanism.name} 失败: {e}")


def run_ct2_service():
    """运行CT2服务"""
    print("[CT2] 开始初始化...")

    # 第一步：加载配置（使用print，因为logger还未初始化）
    config = load_ct2_config()

    # 第二步：初始化日志系统
    logger = setup_ct2_logger(config)
    logger.info("CT2日志系统初始化完成")

    # 第三步：从配置文件读取Modbus连接参数
    modbus_config = config.get("modbus_connection", {})
    device_ip = modbus_config.get("device_ip", "192.162.22.55")
    device_port = modbus_config.get("device_port", 502)
    timeout = modbus_config.get("timeout", 5)

    logger.info(f"Modbus连接参数: IP={device_ip}, Port={device_port}, Timeout={timeout}")

    # 初始化Modbus TCP客户端
    mem = EdgeModbusTCP(device_ip, device_port, timeout)

    # 创建带有地址转换功能的read_bit函数
    read_bit = create_conversion_wrapper(mem)

    # 初始化数据库写入器
    db_writer = None
    database_config = config.get("database", {})
    use_database = database_config.get("use_database", True)

    if use_database:
        db_path = database_config.get("db_path", "SDM_DATA.db")
        try:
            db_writer = SQLiteWriter(db_path)
            logger.info(f"数据库连接初始化成功，使用数据库: {db_path}")
        except Exception as e:
            logger.error(f"数据库连接初始化失败: {e}")
            db_writer = None
    else:
        logger.warning("数据库功能已禁用，数据无法持久化")

    # 初始化机构管理器（会自动加载数据并写入Modbus）
    manager = MechanismManager(mem, config, logger, db_writer)

    # 从配置文件加载信号配置
    signal_configs = config.get("signal_configs", {})
    logger.info(f"加载信号配置: {len(signal_configs)} 个信号")

    logger.info(f"机构运行监测启动，共监测 {len(manager.mechanisms)} 个机制项")
    last_log_time = time.time()  # 初始化定期日志输出计时器

    # 从配置文件获取数据持久化配置
    persistence_config = config.get("data_persistence", {})
    save_interval = persistence_config.get("save_interval", 1)
    status_log_interval = persistence_config.get("status_log_interval", 60)

    logger.info(f"数据持久化配置: 使用数据库存储, 保存间隔={save_interval}秒, 状态日志间隔={status_log_interval}秒")

    print("[CT2] 初始化完成，开始主循环...")

    while True:
        try:
            signals_dict = {}
            for signal_name, signal_config in signal_configs.items():
                try:
                    # 读取原始地址的数据
                    bit_value = read_bit(signal_config['addr'], signal_config['bit'])
                    signals_dict[signal_name] = bool(bit_value)

                    # 计算转换后的地址和位位置，并记录日志
                    addr_16bit, bit_offset = convert_8bit_to_16bit_addr(signal_config['addr'])
                    bit_16bit = convert_bit_position(signal_config['bit'], signal_config['addr'])
                    logger.info(
                        f"[信号读取] {signal_name}: 原地址={signal_config['addr']}.{signal_config['bit']} -> 转换后地址={addr_16bit}.{bit_16bit}，值={bit_value}")

                except Exception as e:
                    logger.error(f"[错误] 读取信号 {signal_name} 失败: {e}")
                    signals_dict[signal_name] = False

            # 记录当前信号状态
            signals_str = ", ".join([f"{name}={value}" for name, value in signals_dict.items()])
            logger.debug(f"当前信号状态: {signals_str}")

            manager.update_all(signals_dict)

            # 实时将时间更新保存到数据库（如果数据库连接正常）
            if db_writer:
                try:
                    # 记录数据库保存状态
                    saved_count = 0
                    for mech in manager.mechanisms:
                        # 每个机构的数据已经在update()方法中保存到数据库
                        saved_count += 1
                    logger.info(f"[数据库状态] 共{saved_count}个机构数据已实时保存到数据库")
                except Exception as e:
                    logger.error(f"[错误] 数据库保存状态检查失败: {e}")
            else:
                # 如果没有数据库连接，记录警告
                logger.warning("[警告] 数据库连接不可用，数据无法持久化")

            # 定期输出所有机构的当前时间状态
            current_time = time.time()
            if current_time - last_log_time >= status_log_interval:
                logger.info("=" * 60)
                logger.info("所有机构当前时间状态:")
                for mech in manager.mechanisms:
                    current_total_time = mech.get_current_total_time()
                    hours_decimal = current_total_time / 3600
                    logger.info(
                        f"  {mech.name}: 总秒数={current_total_time}，总小时数={hours_decimal:.2f}，写入地址值={int(current_total_time // 3600)}")
                logger.info("=" * 60)
                last_log_time = current_time

            time.sleep(save_interval)

        except KeyboardInterrupt:
            logger.info("CT2服务被用户中断")
            break
        except Exception as e:
            logger.error(f"CT2主循环发生未预期错误: {e}")
            time.sleep(5)  # 错误后等待5秒再继续


# ========== 主入口函数 ==========

def main():
    """主函数 - 可以选择运行CT1或CT2服务"""
    import argparse

    parser = argparse.ArgumentParser(description='CT设备健康评估服务')
    parser.add_argument('--service', choices=['ct1', 'ct2', 'both'], default='both',
                       help='选择运行的服务: ct1, ct2, 或 both (默认)')

    args = parser.parse_args()

    if args.service == 'ct1':
        print("启动CT1设备计时计数服务...")
        run_ct1_service()
    elif args.service == 'ct2':
        print("启动CT2机构运行时间监测服务...")
        run_ct2_service()
    elif args.service == 'both':
        print("同时启动CT1和CT2服务...")
        # 这里可以添加多线程/多进程逻辑来同时运行两个服务
        # 目前先运行CT1，然后CT2（实际使用时需要修改为并发执行）
        import threading
        import time

        ct1_thread = threading.Thread(target=run_ct1_service, daemon=True)
        ct2_thread = threading.Thread(target=run_ct2_service, daemon=True)

        ct1_thread.start()
        ct2_thread.start()

        # 不等待线程结束，让它们作为守护线程运行
        # 主线程需要保持运行，否则守护线程会被终止
        while True:
            try:
                # 主线程保持运行，定期检查线程状态
                if not ct1_thread.is_alive():
                    print("警告: CT1线程已停止，尝试重启...")
                    ct1_thread = threading.Thread(target=run_ct1_service, daemon=True)
                    ct1_thread.start()

                if not ct2_thread.is_alive():
                    print("警告: CT2线程已停止，尝试重启...")
                    ct2_thread = threading.Thread(target=run_ct2_service, daemon=True)
                    ct2_thread.start()

                time.sleep(10)  # 每10秒检查一次

            except KeyboardInterrupt:
                print("收到中断信号，停止服务...")
                break
            except Exception as e:
                print(f"主线程监控错误: {e}")
                time.sleep(10)


if __name__ == "__main__":
    main()