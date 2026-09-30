#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SDM服务器 - 新版
管理以下服务：
1. CT1_Device_Health.py - 设备健康监控
2. CT2_Device_Efficiency.py - 设备效率计算（整合CT3和CT5）
3. CT4_daily_energy.py - 日能耗统计
4. CYCLE - 抓斗作业循环统计（包含累计作业量计算）
"""

import os
import json
import time
import signal
import subprocess
import importlib.util
import sys
import threading
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import stat
import logging
import glob

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('SDM_Server')

# 日志文件目录配置
LOG_DIRS = ["log", "CYCLE"]
LOG_PATTERNS = [
    "log/sdm.log",
    "log/CT1.log",
    "log/CT2.log",
    "log/CT2_energy.log",
    "log/CT4.log",
    "log/CT6_daily_energy.log",
    "CYCLE/cycle.log",
]

CONFIG_FILE = "config/sdm_config_new.json"

# 加载共用设备配置
def load_device_config():
    try:
        base_dir = Path(__file__).parent
        device_config_path = base_dir / "config" / "device_config.json"
        if device_config_path.exists():
            with open(device_config_path, 'r', encoding='utf-8') as f:
                device_config = json.load(f)
            print(f"[sdm_server] 已从 device_config.json 加载 IP: {device_config.get('device_ip', '未设置')}")
            return device_config.get('device_ip', '192.162.22.55'), device_config.get('modbus_port', 502)
        else:
            print(f"[sdm_server] device_config.json 文件不存在: {device_config_path}")
    except Exception as e:
        print(f"加载共用设备配置失败: {e}")
    return '192.162.22.55', 502

DEFAULT_DEVICE_IP, DEFAULT_MODBUS_PORT = load_device_config()

DEFAULT_CONFIG = {
    "CT1_Device_Health": 1,          # 设备健康监控
    "CT2_Device_Efficiency": 1,      # 设备效率计算（整合CT3和CT5）
    "CT4_daily_energy": 1,           # 日能耗统计
    "CYCLE": 1,                      # 抓斗作业循环统计（包含累计作业量计算）
    "db_web_viewer": 0,              # 数据库实时监控网页服务（0=关闭，1=开启）
    "clear_log": 0,                  # 日志清除功能开关（0=关闭，1=开启）
    "start_order": ["CT1_Device_Health", "CYCLE", "CT2_Device_Efficiency", "CT4_daily_energy", "db_web_viewer"],
    "modbus": {
        "ip": DEFAULT_DEVICE_IP,
        "port": DEFAULT_MODBUS_PORT
    }
}

class ConfigManager:
    """配置管理类"""
    def __init__(self, config_file):
        self.config_file = Path(config_file)
        self.config = DEFAULT_CONFIG.copy()
        self.last_modified_time = 0
        self._initialize_config()

    def _initialize_config(self):
        if not self.config_file.exists():
            self.save_config(DEFAULT_CONFIG)
        self.config = self.load_config()
        self.last_modified_time = self._get_file_mtime()

    def _get_file_mtime(self):
        try:
            return os.stat(self.config_file)[stat.ST_MTIME]
        except Exception as e:
            logger.error(f"获取配置文件修改时间失败: {str(e)}")
            return 0

    def has_changed(self):
        return self._get_file_mtime() != self.last_modified_time

    def load_config(self):
        try:
            with open(self.config_file, "r", encoding="utf-8") as f:
                config = json.load(f)

            # 保证 start_order 存在且包含所有程序
            if "start_order" not in config:
                config["start_order"] = [k for k in DEFAULT_CONFIG if k not in ["start_order", "modbus"]]

            # 保证所有程序配置存在
            for prog in DEFAULT_CONFIG:
                if prog not in config and prog not in ["start_order", "modbus"]:
                    config[prog] = DEFAULT_CONFIG[prog]

            # 保证modbus配置存在
            if "modbus" not in config:
                config["modbus"] = DEFAULT_CONFIG["modbus"]

            return config
        except Exception as e:
            logger.error(f"配置文件 {self.config_file} 无效，使用默认配置: {e}")
            return DEFAULT_CONFIG.copy()

    def save_config(self, config):
        try:
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            self.last_modified_time = self._get_file_mtime()
            logger.info(f"配置文件已保存: {self.config_file}")
            return True
        except Exception as e:
            logger.error(f"保存配置失败: {e}")
            return False

    def update_config(self):
        if not self.has_changed():
            return False
        new_config = self.load_config()
        if new_config != self.config:
            self.config = new_config
            self.last_modified_time = self._get_file_mtime()
            logger.info("配置文件已更新")
            return True
        return False


class ProgramHandler:
    """单程序管理"""
    def __init__(self, program_name, terminate_timeout=5):
        self.name = program_name
        self.process = None
        self.running = False
        self.module = self._load_module()
        self.terminate_timeout = terminate_timeout
        logger.info(f"程序处理器初始化: {program_name}")

    def _load_module(self):
        """检查模块文件是否存在（不实际加载模块）"""
        # 需要与 start() 中的 path_mapping 保持一致
        _path_mapping_check = {
            "CYCLE": "CYCLE/weighing_state_machine.py",
            "db_web_viewer": "db_web_viewer/app.py",
        }
        path = _path_mapping_check.get(self.name, f"{self.name}.py")
        if not Path(path).exists():
            logger.warning(f"未找到程序文件: {path}")
            return None
        logger.info(f"成功加载模块: {self.name}")
        # 返回一个标记对象，表示模块文件存在
        # 实际模块加载在子进程中完成
        return object()

    def start(self):
        if self.running:
            logger.warning(f"程序 {self.name} 已经在运行")
            return False

        # 检查文件是否存在（CYCLE在子目录下）
        # 定义不同服务的路径映射
        # 支持两种格式：
        #   - 字符串：仅指定脚本路径，使用系统 Python 解释器
        #   - 字典：指定 path（脚本路径）和 python（自定义解释器路径）
        path_mapping = {
            "CYCLE": "CYCLE/weighing_state_machine.py",
            "db_web_viewer": "db_web_viewer/app.py",
        }

        # 获取实际路径和执行器
        if self.name in path_mapping:
            entry = path_mapping[self.name]
            if isinstance(entry, dict):
                # 字典格式：使用自定义 Python 解释器（如 venv 中的 python）
                path = entry["path"]
                python_exe = entry.get("python", sys.executable)
            else:
                # 字符串格式：直接使用系统 Python 解释器
                path = entry
                python_exe = sys.executable
        else:
            path = f"{self.name}.py"
            python_exe = sys.executable

        if not Path(path).exists():
            logger.error(f"无法启动 {self.name}，文件不存在: {path}")
            return False

        try:
            # 使用 subprocess 启动 Python 脚本
            # 对于 db_web_viewer 使用其独立的 venv 解释器，避免依赖冲突
            # 设置环境变量，确保子进程使用 UTF-8 编码
            env = os.environ.copy()
            env['PYTHONIOENCODING'] = 'utf-8'
            # 设置控制台编码为 UTF-8（Windows）
            env['PYTHONUTF8'] = '1'

            self.process = subprocess.Popen(
                [python_exe, '-X', 'utf8', path],  # 强制使用 UTF-8 模式
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                universal_newlines=True,  # 自动解码文本
                encoding='utf-8',         # 使用UTF-8编码
                errors='replace'          # 替换无法解码的字符
            )
            self.running = True
            logger.info(f"已启动 {self.name} (PID: {self.process.pid})")

            # 启动线程读取输出
            self.output_thread = threading.Thread(
                target=self._read_output,
                daemon=True
            )
            self.output_thread.start()

            return True
        except Exception as e:
            logger.error(f"启动 {self.name} 失败: {e}")
            return False


    def _read_output(self):
        """读取子进程的输出"""
        # 创建两个线程分别读取stdout和stderr
        def read_stream(stream, stream_name, is_error_stream=False):
            """读取流数据的线程函数"""
            try:
                for line in iter(stream.readline, ''):
                    if line:
                        line = line.rstrip()
                        if is_error_stream:
                            # 解析日志级别
                            if ' - ERROR - ' in line:
                                logger.error(f"[{self.name}] {line}")
                            elif ' - WARNING - ' in line:
                                logger.warning(f"[{self.name}] {line}")
                            elif ' - INFO - ' in line:
                                logger.info(f"[{self.name}] {line}")
                            elif ' - DEBUG - ' in line:
                                logger.debug(f"[{self.name}] {line}")
                            else:
                                logger.info(f"[{self.name}] {line}")
                        else:
                            logger.info(f"[{self.name}] {line}")
            except Exception as e:
                logger.error(f"读取 {self.name} 的{stream_name}失败: {e}")
            finally:
                logger.debug(f"{self.name} 的{stream_name}读取线程结束")

        # 启动读取线程
        threads = []
        if self.process.stderr:
            stderr_thread = threading.Thread(
                target=read_stream,
                args=(self.process.stderr, "stderr", True),
                daemon=True
            )
            stderr_thread.start()
            threads.append(stderr_thread)

        if self.process.stdout:
            stdout_thread = threading.Thread(
                target=read_stream,
                args=(self.process.stdout, "stdout", False),
                daemon=True
            )
            stdout_thread.start()
            threads.append(stdout_thread)

        # 等待进程结束
        try:
            # 等待进程退出
            self.process.wait()
            logger.info(f"进程 {self.name} 已退出，返回码: {self.process.returncode}")
        except Exception as e:
            logger.error(f"等待进程 {self.name} 失败: {e}")
        finally:
            # 标记为不再运行
            self.running = False
            logger.info(f"进程 {self.name} 监控结束")

    def stop(self):
        if not self.running:
            logger.warning(f"程序 {self.name} 未在运行")
            return False

        try:
            if self.process and self.process.poll() is None:
                logger.info(f"正在停止 {self.name}...")

                # 先尝试优雅终止
                self.process.terminate()

                # 等待进程结束
                try:
                    self.process.wait(timeout=self.terminate_timeout)
                    logger.info(f"{self.name} 正常终止")
                except subprocess.TimeoutExpired:
                    logger.warning(f"{self.name} 未响应，强制终止")
                    self.process.kill()
                    self.process.wait(timeout=1)
            else:
                logger.info(f"{self.name} 已停止")

            self.running = False
            self.process = None
            return True
        except Exception as e:
            logger.error(f"停止 {self.name} 出错: {e}")
            return False


class SDMManager:
    """SDM主管理器"""
    def __init__(self):
        self.config_mgr = ConfigManager(CONFIG_FILE)
        self.programs = {
            name: ProgramHandler(name)
            for name in DEFAULT_CONFIG
            if name not in ["start_order", "modbus", "clear_log"]
        }
        self.running = True
        self.check_interval = 10  # 配置检查间隔（秒）
        self.first_run = True
        self.log_cleared = False  # 标记日志是否已清除

        # 设置信号处理
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        logger.info("SDM管理器初始化完成")

    def _signal_handler(self, signum, frame):
        if not self.running:
            return
        logger.info(f"接收到信号 {signum}，正在停止所有程序...")
        self.running = False

    def apply_config(self, force=False):
        """应用配置"""
        if force:
            self.config_mgr.config = self.config_mgr.load_config()
            changed = True
        else:
            changed = self.config_mgr.update_config()

        if not changed and not self.first_run:
            return False

        cfg = self.config_mgr.config
        logger.info("应用配置更新...")

        # 检查并执行日志清除功能
        clear_log_enabled = cfg.get("clear_log", 0)
        if clear_log_enabled == 1 and not self.log_cleared:
            logger.info("日志清除功能已开启，正在清除日志...")
            cleared_files, errors = clear_logs()
            if cleared_files:
                logger.info(f"已清除 {len(cleared_files)} 个日志文件")
            if errors:
                for err in errors:
                    logger.error(f"清除日志失败: {err}")
            self.log_cleared = True
        elif clear_log_enabled == 0:
            # 如果功能被关闭，重置标记
            self.log_cleared = False

        # 停止需要关闭的程序
        for name, handler in self.programs.items():
            if not cfg.get(name, 1) and handler.running:
                logger.info(f"停止程序: {name}")
                handler.stop()

        # 启动需要启动的程序
        start_order = cfg.get("start_order", list(self.programs.keys()))
        for name in start_order:
            handler = self.programs.get(name)
            if handler and cfg.get(name, 1) and not handler.running:
                logger.info(f"启动程序: {name}")
                handler.start()

        self.first_run = False
        return True

    def stop_all(self):
        """停止所有程序"""
        logger.info("正在停止所有程序...")

        # 按启动顺序的逆序停止程序
        cfg = self.config_mgr.config
        stop_order = list(reversed(cfg.get("start_order", list(self.programs.keys()))))

        for name in stop_order:
            handler = self.programs.get(name)
            if handler:
                handler.stop()

        logger.info("所有程序已停止")

    def check_programs(self):
        """检查程序状态"""
        for name, handler in self.programs.items():
            if handler.running and handler.process and handler.process.poll() is not None:
                logger.warning(f"程序 {name} 意外退出，正在重启...")
                handler.running = False
                handler.process = None

                # 如果配置允许运行，则重启
                cfg = self.config_mgr.config
                if cfg.get(name, 1):
                    handler.start()

    def run(self):
        """主运行循环"""
        logger.info("SDM服务器启动")

        # 首次应用配置
        self.apply_config(force=True)

        try:
            while self.running:
                # 检查配置更新
                self.apply_config()

                # 检查程序状态
                self.check_programs()

                # 等待下一次检查
                for _ in range(self.check_interval):
                    if not self.running:
                        break
                    time.sleep(1)

        except KeyboardInterrupt:
            logger.info("接收到键盘中断")
        except Exception as e:
            logger.error(f"运行循环出错: {e}")
        finally:
            self.stop_all()
            logger.info("SDM服务器已停止")


def clear_logs():
    """清除所有日志文件"""
    cleared_files = []
    errors = []

    for pattern in LOG_PATTERNS:
        # 支持通配符匹配
        if '*' in pattern:
            files = glob.glob(pattern)
        else:
            files = [pattern] if Path(pattern).exists() else []

        for file_path in files:
            try:
                if Path(file_path).exists():
                    # 清空文件内容而不是删除文件
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write('')
                    cleared_files.append(file_path)
                    logger.info(f"已清除日志: {file_path}")
            except Exception as e:
                errors.append(f"{file_path}: {str(e)}")

    return cleared_files, errors


def main():
    """主函数"""
    print("=" * 60)
    print("SDM服务器 - 新版")
    print("管理以下服务：")
    print("  1. CT1_Device_Health.py - 设备健康监控")
    print("  2. CYCLE/weighing_state_machine.py - 抓斗作业循环统计（包含累计作业量）")
    print("  3. CT2_Device_Efficiency.py - 设备效率计算（整合CT3和CT5）")
    print("  4. CT4_daily_energy.py - 日能耗统计")
    print("  5. db_web_viewer/app.py - 数据库实时监控网页服务")
    print("  6. 日志清除功能 (clear_log: 0=关闭, 1=开启)")
    print("=" * 60)

    # 创建配置文件（如果不存在）
    config_file = Path(CONFIG_FILE)
    if not config_file.exists():
        logger.info(f"创建默认配置文件: {CONFIG_FILE}")
        config_mgr = ConfigManager(CONFIG_FILE)
        config_mgr.save_config(DEFAULT_CONFIG)

    # ===== 数据重载（设备重启时恢复数据）=====
    try:
        from data_reload_utils import reload_all_data, init_backup_dirs, DataReloadError
        logger.info("[启动] 初始化备份目录...")
        init_backup_dirs()
        logger.info("[启动] 开始重载数据...")
        reload_results = reload_all_data()
        logger.info(f"[启动] 数据重载结果: {reload_results}")
    except DataReloadError as e:
        # 数据重载失败，停止整个服务
        logger.critical(f"[启动] 数据重载失败，停止服务: {e}")
        print(f"[致命错误] 数据重载失败，服务无法启动: {e}")
        sys.exit(1)
    except ImportError as e:
        logger.warning(f"[启动] 数据重载模块未找到，跳过重载: {e}")
    except Exception as e:
        logger.warning(f"[启动] 数据重载失败，继续启动: {e}")

    # ===== PLC 连接检测（连不上就自杀，让看门狗反复拉）=====
    plc_ip = DEFAULT_CONFIG.get("modbus", {}).get("ip", DEFAULT_DEVICE_IP)
    plc_port = DEFAULT_CONFIG.get("modbus", {}).get("port", DEFAULT_MODBUS_PORT)
    logger.info(f"[启动] 检测PLC连接 {plc_ip}:{plc_port} ...")

    connected = False
    for attempt in range(1, 4):  # 重试3次
        try:
            from Modbus_edge_communication import EdgeModbusTCP
            test_client = EdgeModbusTCP(plc_ip, plc_port, timeout=3)
            if test_client.connect():
                # 尝试读一个寄存器验证通信
                test_result = test_client.read_multi_memory(0, 1, 2, dtype='int')
                if test_result is not None:
                    test_client.disconnect()
                    connected = True
                    logger.info(f"[启动] PLC连接成功 ({plc_ip}:{plc_port})")
                    break
                test_client.disconnect()
        except Exception:
            pass
        logger.warning(f"[启动] PLC连接失败 (第{attempt}次)，{'2秒后重试...' if attempt < 3 else '已放弃'}")
        if attempt < 3:
            time.sleep(2)

    if not connected:
        logger.critical(f"[启动] PLC {plc_ip}:{plc_port} 无法连接，服务退出，等待看门狗重启")
        print(f"[致命错误] PLC {plc_ip}:{plc_port} 无法连接，服务已退出")
        sys.exit(1)

    # 启动SDM管理器
    manager = SDMManager()
    manager.run()


if __name__ == "__main__":
    main()