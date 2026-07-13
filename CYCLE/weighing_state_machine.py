import json
import os
import time
import datetime
import logging
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Deque, Dict, Optional, Callable, Any, Tuple
from logging.handlers import RotatingFileHandler

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from Modbus_edge_communication import EdgeModbusTCP
from Reg_Address_Trans import read_bit_with_conversion


def setup_logger(name: str = "CYCLE", log_file: str = "CYCLE/cycle.log") -> logging.Logger:
    """配置日志记录器"""
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    # 避免重复添加handler
    if logger.handlers:
        return logger

    # 创建目录
    log_dir = os.path.dirname(log_file)
    if log_dir and not os.path.exists(log_dir):
        os.makedirs(log_dir, exist_ok=True)

    # 文件Handler - 保留历史日志，最大10MB，备份3个
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10*1024*1024,
        backupCount=3,
        encoding='utf-8'
    )
    file_handler.setLevel(logging.DEBUG)
    file_formatter = logging.Formatter('[%(asctime)s] [%(levelname)s] %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
    file_handler.setFormatter(file_formatter)

    # 控制台Handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG)
    console_formatter = logging.Formatter('[%(asctime)s] %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
    console_handler.setFormatter(console_formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


# 创建logger实例
logger = setup_logger()


class WeighingState(Enum):
    IDLE = 0
    RECORDING = 1
    DISCHARGING = 2
    COMPLETED = 3


@dataclass
class RegisterSpec:
    address: int
    byte_count: int = 4
    dtype: str = "uint"
    scale: float = 1.0
    use_float: bool = False


class WeighingStateMachine:
    """
    抓斗作业循环检测与计重状态机
    """

    def __init__(
        self,
        modbus_client: EdgeModbusTCP,
        persistence_path: str = None,
        poll_interval: float = 0.2,
        open_debounce_sec: float = 1.5,
        close_debounce_sec: float = 1.5,
        tare_weight: float = 0.0,
        recording_timeout_sec: float = 600.0,
        signal_register_addr: int = 3233,
        close_register_addr: int = 3233,
        open_bit: int = 3,
        close_bit: int = 4,
        rise_register_addr: int = 3233,
        rise_bit: int = 5,
        weight_register_addr: int = 6600,
        weight_byte_count: int = 2,
        weight_byte_order: str = "big",
        peak_window_sec: float = 5.0,
        total_output_path: Optional[str] = None,
        min_cycle_duration_sec: float = 30.0,
        max_cycle_duration_sec: float = 300.0,
        rated_weight_t: float = 25.0,
        min_record_weight_t: float = 2.5,
        register_map: Optional[Dict[str, RegisterSpec]] = None,
        on_cycle_complete: Optional[Callable[[Dict[str, Any]], None]] = None,
        debug: bool = True,
        log_interval: int = 2,
        # 写入寄存器配置（从CT7_config.json读取）
        write_registers_config: Optional[Dict[str, Any]] = None,
    ):
        self.modbus = modbus_client
        # 如果未指定persistence_path，则使用基于__file__的绝对路径
        if persistence_path is None:
            module_dir = os.path.dirname(os.path.abspath(__file__))
            self.persistence_path = os.path.join(module_dir, "..", "config", "load_CT7.json")
            self.persistence_path = os.path.normpath(self.persistence_path)
        else:
            self.persistence_path = persistence_path
        self.min_record_weight_t = min_record_weight_t  # 最小记录重量阈值
        self.log_interval = log_interval  # 日志记录间隔
        self.last_log_time = 0  # 上次日志时间
        self.poll_interval = poll_interval
        self.open_debounce_sec = open_debounce_sec
        self.close_debounce_sec = close_debounce_sec
        self.tare_weight = tare_weight
        self.recording_timeout_sec = recording_timeout_sec
        self.signal_register_addr = signal_register_addr
        self.close_register_addr = close_register_addr
        self.open_bit = open_bit
        self.close_bit = close_bit
        self.rise_register_addr = rise_register_addr
        self.rise_bit = rise_bit
        self.weight_register_addr = weight_register_addr
        self.weight_byte_count = weight_byte_count
        self.weight_byte_order = weight_byte_order
        self.weight_byte_swap = False
        # 写入寄存器配置
        self.write_registers_config = write_registers_config or {
            "total_weight_addr": {"value": 13900, "byte_count": 8},
            "cycle_weight_addr": {"value": 13960, "byte_count": 8},
            "cycle_duration_addr": {"value": 13968, "byte_count": 2},
            "cycle_count_addr": {"value": 13970, "byte_count": 2},
            "full_load_ratio_addr": {"value": 13972, "byte_count": 2},
        }
        self.peak_window_sec = peak_window_sec
        persistence_dir = os.path.dirname(self.persistence_path) or "."
        if not total_output_path:
            total_output_path = "../config/total.json"
        if not os.path.isabs(total_output_path):
            total_output_path = os.path.join(persistence_dir, total_output_path)
        self.total_output_path = total_output_path
        self.min_cycle_duration_sec = min_cycle_duration_sec
        self.max_cycle_duration_sec = max_cycle_duration_sec
        self.rated_weight_t = rated_weight_t
        self._total_history = self._load_total_history()
        self.register_map = register_map or {}
        self.on_cycle_complete = on_cycle_complete
        self.debug = debug
        self.state = WeighingState.IDLE
        self.buffer: Deque[Tuple[float, float]] = deque(maxlen=100)
        self.peak_weight: Optional[float] = None
        self.peak_time: Optional[float] = None
        self.peak_window: Deque[Tuple[float, float]] = deque()
        self.peak_window_end: Optional[float] = None
        self.final_weight: Optional[float] = None
        self.trigger_time: Optional[float] = None
        self.cycle_start_time: Optional[float] = None
        self.anchor_start_time: Optional[float] = None
        self.last_cycle_trigger_time: Optional[float] = None
        self.trigger_lock = False
        self._settled = False
        self.armed_for_rise = False
        self.saw_open_in_cycle = False
        self._last_close_stable = False
        self._last_rise_raw = False

        self._debounce_state = {
            "open": False,
            "close": False,
        }
        self._debounce_since: Dict[str, Optional[float]] = {
            "open": None,
            "close": None,
        }
        self._stats = self._load_stats()
        self.last_cycle_trigger_time = None

        # 启动时初始化累计总量到Modbus地址13900
        self._init_total_weight_to_modbus()

    def _init_total_weight_to_modbus(self) -> None:
        """启动时从文件加载累计总量，然后写入Modbus地址"""
        # 优先从js文件读取（可信来源）
        total_weight = self._stats.get("total_weight", 0.0)
        logger.info(f"[初始化] 从文件加载累计总量: {total_weight:.2f} 吨")

        # 将值写入Modbus地址（单位：吨）
        try:
            total_weight_int = int(round(total_weight))
            wrc = self.write_registers_config
            self.modbus.write_multi_memory(
                start_byte_address=wrc.get("total_weight_addr", {}).get("value", 13900),
                values=[total_weight_int],
                byte_count_per_value=wrc.get("total_weight_addr", {}).get("byte_count", 8),
                byte_order=self.weight_byte_order,
                dtype="uint",
            )
            logger.info(f"[初始化] 累计总重量已同步到地址{wrc.get('total_weight_addr', {}).get('value', 13900)}: {total_weight:.2f} 吨")
        except Exception as exc:
            logger.error(f"[初始化] 写入累计总重量寄存器失败: {exc}")

    def _load_stats(self) -> Dict[str, Any]:
        if not os.path.exists(self.persistence_path):
            return {
                "cycle_count": 0,
                "last_cycle_weight": 0.0,
                "last_cycle_duration": 0.0,
                "last_cycle_full_load_ratio": 0.0,
                "total_weight": 0.0,  # 新增：累计总重量
            }
        try:
            with open(self.persistence_path, "r", encoding="utf-8") as file:
                data = json.load(file)
            if "cycle_count" not in data:
                data["cycle_count"] = 0
            # 兼容旧版本数据，添加 total_weight 字段
            if "total_weight" not in data:
                data["total_weight"] = 0.0
            if "last_cycle_full_load_ratio" not in data:
                data["last_cycle_full_load_ratio"] = 0.0
            data.pop("last_cycle_trigger_time", None)
            return data
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(f"读取持久化数据失败，使用默认值: {exc}")
            return {
                "cycle_count": 0,
                "last_cycle_weight": 0.0,
                "last_cycle_duration": 0.0,
                "last_cycle_full_load_ratio": 0.0,
                "total_weight": 0.0,  # 新增：累计总重量
            }

    def get_total_weight(self) -> float:
        """获取累计总重量"""
        return self._stats.get("total_weight", 0.0)

    def _save_stats(self) -> None:
        try:
            with open(self.persistence_path, "w", encoding="utf-8") as file:
                json.dump(self._stats, file, ensure_ascii=False, indent=2)

            # 触发自动备份（每5分钟自动备份，由 backup_all_data 控制间隔）
            try:
                from data_reload_utils import backup_all_data
                backup_all_data()
            except Exception:
                pass  # 备份失败不影响正常功能
        except OSError as exc:
            logger.error(f"写入持久化数据失败: {exc}")

    def _reset_cycle_data(self) -> None:
        self.buffer.clear()
        self.peak_weight = None
        self.peak_time = None
        self.peak_window.clear()
        self.peak_window_end = None
        self.final_weight = None
        self.trigger_time = None
        self.cycle_start_time = None
        self._settled = False
        self.saw_open_in_cycle = False
        self.armed_for_rise = False

    def _update_debounce(self, name: str, condition: bool, now: float, required_sec: float) -> bool:
        last_state = self._debounce_state.get(name, False)
        last_since = self._debounce_since.get(name)
        if condition != last_state:
            self._debounce_state[name] = condition
            self._debounce_since[name] = now
            return False
        if condition and last_since is not None:
            return (now - last_since) >= required_sec
        return False

    def _read_signals(self) -> Tuple[Optional[bool], Optional[bool], Optional[bool], Optional[float]]:
        # 使用地址转换函数读取信号（8位地址转换为16位地址）
        open_signal = read_bit_with_conversion(self.modbus, self.signal_register_addr, self.open_bit)
        close_signal = read_bit_with_conversion(self.modbus, self.close_register_addr, self.close_bit)
        rise_signal = read_bit_with_conversion(self.modbus, self.rise_register_addr, self.rise_bit)
        raw_weight_list = self.modbus.read_multi_memory(
            self.weight_register_addr,
            value_count=1,
            byte_count_per_value=self.weight_byte_count,
            byte_order=self.weight_byte_order,
            dtype="int",
        )
        raw_weight = raw_weight_list[0] if raw_weight_list else None
        weight = None if raw_weight is None else raw_weight 
        return open_signal, close_signal, rise_signal, weight

    def _update_peak(self, weight: float, timestamp: float) -> None:
        if self.peak_weight is None or weight > self.peak_weight:
            self.peak_weight = weight
            self.peak_time = timestamp
            self.peak_window.clear()
            self.peak_window.append((timestamp, weight))
            self.peak_window_end = timestamp + self.peak_window_sec
            return
        if self.peak_window_end is not None and timestamp <= self.peak_window_end:
            self.peak_window.append((timestamp, weight))

    def _compute_final_weight(self) -> Optional[float]:
        if not self.peak_window:
            return None
        samples = [w for _, w in self.peak_window]
        samples.sort()
        trim_count = int(len(samples) * 0.15)
        if len(samples) - 2 * trim_count < 1:
            return sum(samples) / len(samples)
        trimmed = samples[trim_count:len(samples) - trim_count]
        if not trimmed:
            return sum(samples) / len(samples)
        return sum(trimmed) / len(trimmed)

    def _log_transition(self, new_state: WeighingState, reason: str) -> None:
        if new_state != self.state:
            logger.info(f"[状态转换] {self.state.name} -> {new_state.name}, 原因: {reason}")
            self.state = new_state

    def _write_registers(self, summary: Dict[str, Any]) -> None:
        return

    def _write_total_output(self, summary: Dict[str, Any]) -> None:
        try:
            dir_path = os.path.dirname(self.total_output_path)
            if dir_path:
                os.makedirs(dir_path, exist_ok=True)
            self._total_history.append(summary)
            with open(self.total_output_path, "w", encoding="utf-8") as file:
                json.dump(self._total_history, file, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.error(f"写入 total.json 失败: {exc}")

    def _load_total_history(self) -> list:
        if not os.path.exists(self.total_output_path):
            return []
        try:
            with open(self.total_output_path, "r", encoding="utf-8") as file:
                existing = json.load(file)
            if isinstance(existing, list):
                return existing
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _settle_cycle(self, end_time: Optional[float] = None) -> None:
        if self._settled:
            return
        self._settled = True

        if end_time is None:
            end_time = time.time()
        if self.cycle_start_time is None:
            cycle_duration = 0.0
        else:
            cycle_duration = end_time - self.cycle_start_time

        self._stats["last_cycle_duration"] = cycle_duration
        self._stats["last_cycle_weight"] = self.final_weight or 0.0
        if self.rated_weight_t > 0:
            self._stats["last_cycle_full_load_ratio"] = (self.final_weight or 0.0) / self.rated_weight_t
        else:
            self._stats["last_cycle_full_load_ratio"] = 0.0

        summary = {
            "cycle_count": self._stats.get("cycle_count", 0),
            "last_cycle_duration": cycle_duration,
            "last_cycle_weight": self.final_weight or 0.0,
            "last_cycle_full_load_ratio": self._stats["last_cycle_full_load_ratio"],
        }

        if cycle_duration < self.min_cycle_duration_sec or cycle_duration > self.max_cycle_duration_sec:
            logger.info(
                "周期 %.2fs 不在范围 %.2fs~%.2fs，不计入次数。"
                % (cycle_duration, self.min_cycle_duration_sec, self.max_cycle_duration_sec)
            )
            self._save_stats()
            self._write_total_output(summary)
            self._save_stats()
            return

        # 检查本次重量是否达到最小记录阈值
        current_weight = self.final_weight or 0.0
        if current_weight < self.min_record_weight_t:
            logger.info(
                "本次重量 %.2f 吨小于最小记录阈值 %.2f 吨，不计入次数。"
                % (current_weight, self.min_record_weight_t)
            )
            self._save_stats()
            self._write_total_output(summary)
            self._save_stats()
            return

        self._stats["cycle_count"] = int(self._stats.get("cycle_count", 0)) + 1

        # 累加累计总重量
        current_weight = self.final_weight or 0.0
        self._stats["total_weight"] = self._stats.get("total_weight", 0.0) + current_weight

        self._save_stats()
        summary.update(
            {
                "cycle_count": self._stats["cycle_count"],
                "total_weight": self._stats["total_weight"],  # 包含累计总重量
            }
        )
        logger.info(
            "循环结算: 次数=%s, 本次重量=%.2f, 满斗率=%.2f, 周期=%.2fs, 累计总量=%.2f"
            % (
                summary["cycle_count"],
                summary["last_cycle_weight"] or 0.0,
                summary["last_cycle_full_load_ratio"],
                summary["last_cycle_duration"],
                summary["total_weight"],
            )
        )
        self._write_total_output(summary)
        self._write_result_registers(summary)
        self._write_total_weight_register(summary)  # 新增：写入累计总量到地址13900
        if self.on_cycle_complete:
            self.on_cycle_complete(summary)

    def _write_result_registers(self, summary: Dict[str, Any]) -> None:
        try:
            wrc = self.write_registers_config

            # 1. 当次循环重量(kg) -> cycle_weight_addr
            last_weight_kg = int(round((summary.get("last_cycle_weight") or 0.0) * 100))
            self.modbus.write_multi_memory(
                start_byte_address=wrc.get("cycle_weight_addr", {}).get("value", 13960),
                values=[last_weight_kg],
                byte_count_per_value=wrc.get("cycle_weight_addr", {}).get("byte_count", 8),
                byte_order=self.weight_byte_order,
                dtype="uint",
            )

            # 2. 循环时长(秒) -> cycle_duration_addr
            duration = int(round(summary.get("last_cycle_duration") or 0.0))
            self.modbus.write_multi_memory(
                start_byte_address=wrc.get("cycle_duration_addr", {}).get("value", 13968),
                values=[duration],
                byte_count_per_value=wrc.get("cycle_duration_addr", {}).get("byte_count", 2),
                byte_order=self.weight_byte_order,
                dtype="uint",
            )

            # 3. 循环总次数 -> cycle_count_addr
            cycle_count = int(summary.get("cycle_count", 0))
            self.modbus.write_multi_memory(
                start_byte_address=wrc.get("cycle_count_addr", {}).get("value", 13970),
                values=[cycle_count],
                byte_count_per_value=wrc.get("cycle_count_addr", {}).get("byte_count", 2),
                byte_order=self.weight_byte_order,
                dtype="uint",
            )

            # 4. 满载率*100 -> full_load_ratio_addr
            full_load_ratio = int(round((summary.get("last_cycle_full_load_ratio") or 0.0) * 100))
            self.modbus.write_multi_memory(
                start_byte_address=wrc.get("full_load_ratio_addr", {}).get("value", 13972),
                values=[full_load_ratio],
                byte_count_per_value=wrc.get("full_load_ratio_addr", {}).get("byte_count", 2),
                byte_order=self.weight_byte_order,
                dtype="uint",
            )
        except Exception as exc:
            logger.error(f"写入 Modbus 结果寄存器失败: {exc}")

    def _write_total_weight_register(self, summary: Dict[str, Any]) -> None:
        """
        写入累计总重量到Modbus地址

        用于CT3使用：累计作业总量（单位：吨）
        """
        try:
            total_weight = summary.get("total_weight", 0.0)
            total_weight_int = int(round(total_weight))
            wrc = self.write_registers_config
            self.modbus.write_multi_memory(
                start_byte_address=wrc.get("total_weight_addr", {}).get("value", 13900),
                values=[total_weight_int],
                byte_count_per_value=wrc.get("total_weight_addr", {}).get("byte_count", 8),
                byte_order=self.weight_byte_order,
                dtype="uint",
            )
            logger.info(f"累计总重量已写入地址{wrc.get('total_weight_addr', {}).get('value', 13900)}: {total_weight:.2f} 吨")
        except Exception as exc:
            logger.error(f"写入累计总重量寄存器失败: {exc}")

    def _log_status(self, weight: float) -> None:
        """每2秒记录一次状态日志"""
        now = time.time()
        if now - self.last_log_time < self.log_interval:
            return

        try:
            # 获取当前时间
            current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # 获取当前状态名称
            state_name = self.state.name

            # 获取累计总量
            total_weight = self._stats.get("total_weight", 0.0)

            # 打印日志
            logger.info(f"[LOG] {current_time} | 重量={weight:.3f}吨 | 累计总量={total_weight:.2f}吨 | 状态={state_name} | 循环次数={self._stats.get('cycle_count', 0)}")

            self.last_log_time = now
        except Exception as e:
            logger.error(f"[LOG] 日志记录失败: {e}")

    def run_once(self) -> None:
        now = time.time()
        open_signal, close_signal, rise_signal, weight = self._read_signals()
        if weight is None:
            logger.warning("重量读取失败，跳过本次循环。")
            return

        # 记录状态日志
        self._log_status(weight)

        open_raw = bool(open_signal)
        close_raw = bool(close_signal)
        rise_raw = bool(rise_signal)
        signal_conflict = open_raw and close_raw
        valid_open = open_raw and not close_raw
        valid_close = close_raw and not open_raw

        open_stable = self._update_debounce("open", valid_open, now, self.open_debounce_sec)
        close_stable = self._update_debounce("close", valid_close, now, self.close_debounce_sec)
        if self.debug:
            if signal_conflict:
                logger.debug("[DEBUG] 信号互锁触发: open/close 同时为 True，忽略本次信号。")
            if open_raw and rise_raw:
                logger.debug("[DEBUG] 信号互锁触发: open/rise 同时为 True，忽略上升触发。")
            logger.debug(
                "[DEBUG] 状态=%s, open_raw=%s, close_raw=%s, open_stable=%s, close_stable=%s, rise_raw=%s, armed_for_rise=%s, cycles=%s, weight=%.2f"
                % (
                    self.state.name,
                    int(open_raw),
                    int(close_raw),
                    int(open_stable),
                    int(close_stable),
                    int(rise_raw),
                    int(self.armed_for_rise),
                    self._stats.get("cycle_count", 0),
                    weight,
                )
            )

        close_edge = close_stable and not self._last_close_stable
        rise_edge = rise_raw and not self._last_rise_raw
        self._last_close_stable = close_stable
        self._last_rise_raw = rise_raw
        if close_edge and self.state in (WeighingState.IDLE, WeighingState.DISCHARGING):
            self.armed_for_rise = True
            if self.debug:
                logger.debug("[DEBUG] 闭斗稳定边沿，开始等待起升边沿。")

        if rise_edge and self.armed_for_rise and not open_raw and not signal_conflict:
            if self.state == WeighingState.DISCHARGING:
                if self.saw_open_in_cycle:
                    self._settle_cycle(end_time=now)
                else:
                    logger.info("未检测到开斗信号，丢弃本次记录。")
            self._reset_cycle_data()
            self.cycle_start_time = now
            if self.anchor_start_time is None:
                self.anchor_start_time = now
            self.buffer.append((now, weight))
            self._update_peak(weight, now)
            self.armed_for_rise = False
            self.saw_open_in_cycle = False
            self._log_transition(WeighingState.RECORDING, "闭斗后起升边沿触发")
            return

        if self.state == WeighingState.RECORDING:
            self.buffer.append((now, weight))
            self._update_peak(weight, now)
            if self.cycle_start_time and now - self.cycle_start_time > self.recording_timeout_sec:
                logger.info("记录超时，强制回到 IDLE。")
                self._reset_cycle_data()
                self._log_transition(WeighingState.IDLE, "超时重置")
                return
            if open_stable:
                self.final_weight = self._compute_final_weight()
                self.trigger_time = now
                self.saw_open_in_cycle = True
                self._log_transition(WeighingState.DISCHARGING, "开斗信号稳定触发卸料")
            return

        if self.state == WeighingState.DISCHARGING:
            return

    def _log_write_monitor(self) -> None:
        """记录PLC通讯状态、文件累计重量、Modbus 14300地址重量到监控日志"""
        try:
            now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # 1. 检查PLC通讯状态
            plc_ok = False
            addr14300_val = None
            try:
                addr14300_val = self.modbus.read_multi_memory(14300, 1, 8, dtype="uint")
                addr14300_val = addr14300_val[0] if addr14300_val else None
                plc_ok = True
            except Exception:
                plc_ok = False

            # 2. 读取 load_CT7.json 中的累计重量
            file_weight = self._stats.get("total_weight", 0.0)

            # 3. 构造日志行
            status = "OK" if plc_ok else "DOWN"
            addr14300_str = f"{addr14300_val}" if addr14300_val is not None else "N/A"
            log_line = (f"[{now}] PLC={status} | "
                        f"load_CT7_total_weight={file_weight:.2f} | "
                        f"MODBUS_14300={addr14300_str}")

            # 4. 写入专用日志文件
            log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "log")
            os.makedirs(log_dir, exist_ok=True)
            log_path = os.path.join(log_dir, "CYCLE_write.log")
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(log_line + "\n")
            try:
                if os.path.getsize(log_path) > 10 * 1024 * 1024:
                    os.rename(log_path, log_path + ".1")
            except Exception:
                pass
        except Exception as e:
            logger.error(f"[监控日志] 写入失败: {e}")

    def run(self, stop_event: Optional[Any] = None) -> None:
        last_monitor_time = 0
        monitor_interval = 60
        while True:
            try:
                self.run_once()
            except Exception as e:
                logger.error(f"[CYCLE] run_once 异常: {e}", exc_info=True)
            if stop_event is not None and stop_event.is_set():
                break
            now = time.time()
            if now - last_monitor_time >= monitor_interval:
                self._log_write_monitor()
                last_monitor_time = now
            time.sleep(self.poll_interval)


if __name__ == "__main__":
    # 读取配置文件
    config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "CT7_config.json")
    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)

    # Modbus连接配置
    modbus_config = config.get('modbus_connection', {})
    ip_address = modbus_config.get('device_ip', '192.162.22.55')
    port = modbus_config.get('device_port', 502)

    # 称重状态机配置
    weighing_config = config.get('weighing_state_machine', {})
    signal_register_addr = weighing_config.get('signal_register_addr', {}).get('value', 3233)
    close_register_addr = weighing_config.get('close_register_addr', {}).get('value', 3233)
    open_bit = weighing_config.get('open_bit', {}).get('value', 3)
    close_bit = weighing_config.get('close_bit', {}).get('value', 4)
    rise_register_addr = weighing_config.get('rise_register_addr', {}).get('value', 3233)
    rise_bit = weighing_config.get('rise_bit', {}).get('value', 5)
    weight_register_addr = weighing_config.get('weight_register_addr', {}).get('value', 6600)
    weight_byte_count = weighing_config.get('weight_register_addr', {}).get('byte_count', 2)
    weight_byte_order = weighing_config.get('weight_byte_order', {}).get('value', 'big')
    poll_interval = weighing_config.get('poll_interval', {}).get('value', 0.1)

    # 写入寄存器配置
    write_config = config.get('write_registers', {})

    client = EdgeModbusTCP(ip_address=ip_address, port=port)
    machine = WeighingStateMachine(
        modbus_client=client,
        poll_interval=poll_interval,
        signal_register_addr=signal_register_addr,
        close_register_addr=close_register_addr,
        open_bit=open_bit,
        close_bit=close_bit,
        rise_register_addr=rise_register_addr,
        rise_bit=rise_bit,
        weight_register_addr=weight_register_addr,
        weight_byte_count=weight_byte_count,
        weight_byte_order=weight_byte_order,
        write_registers_config=write_config
    )
    machine.run()
