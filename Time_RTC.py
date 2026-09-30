#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
时钟系统方法 - 用于校准设备时间并判断当前时段
该模块在连接上对应机器IP后调用，用于校准设备时间并返回当前实际时间所处的时段键
"""

import json
import os
import time
import datetime
from typing import Optional, Dict, Any


class TimeRTC:
    """时钟系统类，用于时间校准和时段判断"""

    def __init__(self, config_path: str = "config/CT4_config.json"):
        """
        初始化时钟系统

        Args:
            config_path: 配置文件路径，默认为 config/CT4_config.json
        """
        self.config_path = config_path
        self.config_data = None
        self.time_offset_seconds = 0
        self.periods_config = []  # 存储时段配置

        # 加载配置文件
        self._load_config()

    def _load_config(self) -> None:
        """加载配置文件"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config_data = json.load(f)

            # 获取时差配置
            time_calibration = self.config_data.get("time_calibration", {})
            self.time_offset_seconds = time_calibration.get("time_offset_seconds", 0)

            # 获取时段配置
            time_periods = self.config_data.get("time_periods", {})
            self.periods_config = time_periods.get("periods", [])

            print(f"配置文件加载成功: {self.config_path}")
            print(f"时差配置: {self.time_offset_seconds} 秒")
            print(f"时段配置加载: {len(self.periods_config)} 个时段")

            # 打印时段配置
            for period in self.periods_config:
                print(f"  时段{period.get('index')}: {period.get('name')} ({period.get('start_time')} ~ {period.get('end_time')})")

        except FileNotFoundError:
            print(f"错误: 配置文件未找到: {self.config_path}")
            raise
        except json.JSONDecodeError:
            print(f"错误: 配置文件格式错误: {self.config_path}")
            raise
        except Exception as e:
            print(f"错误: 加载配置文件时发生异常: {e}")
            raise

    def get_period_by_time(self, time_obj: datetime.datetime) -> str:
        """
        根据时间判断所属时段

        Args:
            time_obj: 时间对象

        Returns:
            str: 时段类型 "peak", "normal" 或 "valley"
        """
        if not self.periods_config:
            print("警告: 时段配置为空，使用默认时段判断")
            # 如果没有配置，使用默认的硬编码逻辑
            current_hour = time_obj.hour
            if 0 <= current_hour < 8:
                return "valley"
            elif 8 <= current_hour < 16:
                return "normal"
            else:
                return "peak"

        # 将时间转换为分钟数（从00:00开始的分钟数）
        current_minutes = time_obj.hour * 60 + time_obj.minute

        # 遍历时段配置，找到匹配的时段
        for period in self.periods_config:
            start_time = period.get("start_time", "00:00")
            end_time = period.get("end_time", "24:00")
            period_type = period.get("type", "normal")

            # 解析开始时间和结束时间
            start_hour, start_minute = map(int, start_time.split(":"))
            end_hour, end_minute = map(int, end_time.split(":"))

            start_minutes_total = start_hour * 60 + start_minute
            end_minutes_total = end_hour * 60 + end_minute

            # 判断时间是否在时段内
            # 注意：结束时间通常是下一个时段的开始时间
            if start_minutes_total <= current_minutes < end_minutes_total:
                return period_type

        # 如果没有找到匹配的时段，返回默认时段
        print(f"警告: 时间 {time_obj.strftime('%H:%M')} 未匹配到任何时段，返回默认时段")
        return "normal"

    def get_current_period_key(self, device_time: Optional[datetime.datetime] = None) -> str:
        """
        获取当前实际时间所处的时段键

        步骤:
        1. 获取经过时差补偿校准的实际时间
        2. 根据实际时间判断所属时段

        Args:
            device_time: 设备时间，如果不提供则使用当前系统时间

        Returns:
            str: 当前时段对应的类型 "peak", "normal" 或 "valley"
        """
        try:
            # 1. 获取经过时差补偿校准的实际时间
            actual_time = self.get_calibrated_time(device_time)

            # 打印调试信息
            if device_time is None:
                print(f"使用系统时间作为设备时间，校准后的实际时间: {actual_time}")
            else:
                print(f"设备时间: {device_time}, 校准后的实际时间: {actual_time}")

            # 2. 根据实际时间判断所属时段
            period_key = self.get_period_by_time(actual_time)

            # 获取时段信息用于显示
            period_info = self.get_period_info_by_type(period_key)
            period_name = period_info.get("name", "未知时段") if period_info else "未知时段"

            print(f"当前时段: {period_name} (类型: {period_key})")
            return period_key

        except Exception as e:
            print(f"错误: 获取当前时段时发生异常: {e}")
            # 发生错误时返回默认值 "0"
            return "0"

    def get_period_info(self, period_index: str) -> Dict[str, Any]:
        """
        根据时段索引获取时段详细信息

        Args:
            period_index: 时段索引 "0", "1" 或 "2"

        Returns:
            Dict: 时段详细信息，如果未找到则返回空字典
        """
        if self.config_data is None:
            return {}

        try:
            periods = self.config_data.get("time_periods", {}).get("periods", [])
            for period in periods:
                if str(period.get("index", -1)) == period_index:
                    return period
            return {}
        except Exception as e:
            print(f"错误: 获取时段信息时发生异常: {e}")
            return {}

    def get_period_info_by_type(self, period_type: str) -> Dict[str, Any]:
        """
        根据时段类型获取时段详细信息

        Args:
            period_type: 时段类型 "peak", "normal" 或 "valley"

        Returns:
            Dict: 时段详细信息，如果未找到则返回空字典
        """
        if self.config_data is None:
            return {}

        try:
            periods = self.config_data.get("time_periods", {}).get("periods", [])
            for period in periods:
                if period.get("type", "") == period_type:
                    return period
            return {}
        except Exception as e:
            print(f"错误: 根据类型获取时段信息时发生异常: {e}")
            return {}

    def calibrate_time(self, device_time: datetime.datetime) -> datetime.datetime:
        """
        校准时间

        Args:
            device_time: 设备时间

        Returns:
            datetime.datetime: 校准后的实际时间
        """
        actual_time = device_time + datetime.timedelta(seconds=self.time_offset_seconds)
        return actual_time

    def get_calibrated_time(self, device_time: Optional[datetime.datetime] = None) -> datetime.datetime:
        """
        获取经过时差补偿校准的实际时间

        Args:
            device_time: 设备时间，如果不提供则使用当前系统时间

        Returns:
            datetime.datetime: 校准后的实际时间
        """
        if device_time is None:
            device_time = datetime.datetime.now()

        return self.calibrate_time(device_time)

    def get_current_actual_time(self, device_time: Optional[datetime.datetime] = None) -> datetime.datetime:
        """
        获取当前实际时间（get_calibrated_time的别名，保持向后兼容性）

        Args:
            device_time: 设备时间，如果不提供则使用当前系统时间

        Returns:
            datetime.datetime: 校准后的实际时间
        """
        return self.get_calibrated_time(device_time)


## 使用示例
# def main():
#     """主函数，演示使用方法"""
#     try:
#         # 创建时钟系统实例
#         time_rtc = TimeRTC()
#
#         # 示例1: 使用当前系统时间
#         print("\n=== 示例1: 使用当前系统时间 ===")
#         period_key = time_rtc.get_current_period_key()
#         print(f"当前时段键: {period_key}")
#
#         # 获取时段详细信息
#         period_info = time_rtc.get_period_info(period_key)
#         if period_info:
#             print(f"时段信息: {period_info.get('name')} ({period_info.get('start_time')} ~ {period_info.get('end_time')})")
#
#         # 示例2: 使用指定的设备时间
#         print("\n=== 示例2: 使用指定的设备时间 ===")
#         # 假设设备时间比实际时间慢2小时
#         device_time = datetime.datetime(2024, 1, 1, 10, 30, 0)  # 设备时间: 10:30
#         period_key = time_rtc.get_current_period_key(device_time)
#         print(f"设备时间 {device_time} 对应的时段键: {period_key}")
#
#         # 获取实际时间
#         actual_time = time_rtc.get_current_actual_time(device_time)
#         print(f"校准后的实际时间: {actual_time}")
#
#     except Exception as e:
#         print(f"程序执行出错: {e}")
#
#
# if __name__ == "__main__":
#     main()