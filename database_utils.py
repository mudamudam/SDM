#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据库工具模块 - 用于处理SMD_DATA.db数据库操作
修复版：使用单例模式和线程安全连接
"""

import sqlite3
import threading
import time
import os
from datetime import datetime, timedelta


class DatabaseManager:
    """数据库管理器 - 单例模式"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls, db_path="SDM_DATA.db"):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, db_path="SDM_DATA.db"):
        # 避免重复初始化
        if hasattr(self, '_initialized') and self._initialized:
            # 如果db_path不同，更新路径
            if self._db_path != db_path:
                self._db_path = db_path
            return

        self._db_path = db_path
        self._conn = None
        self._conn_lock = threading.Lock()
        self._init_timeout = 30.0  # 初始化超时时间（秒）
        self._query_timeout = 10.0  # 查询超时时间（秒）
        self._last_error = None
        self._error_count = 0
        self._max_errors = 5  # 最大连续错误次数，超过后重置连接

        self._init_database()
        self._initialized = True

    def _get_connection(self):
        """获取数据库连接，如果连接无效则重新创建"""
        with self._conn_lock:
            # 检查连接是否有效
            if self._conn is not None:
                try:
                    # 测试连接是否可用
                    self._conn.execute("SELECT 1")
                    return self._conn
                except Exception as e:
                    self._last_error = str(e)
                    print(f"[数据库] 连接无效，重新创建: {e}")
                    try:
                        if self._conn:
                            self._conn.close()
                    except:
                        pass
                    self._conn = None

            # 创建新连接
            try:
                # 确保数据库文件存在
                if not os.path.exists(self._db_path):
                    # 创建空数据库文件
                    conn = sqlite3.connect(self._db_path, timeout=self._init_timeout)
                    conn.close()

                # 创建新连接，启用超时和WAL模式提高并发性能
                self._conn = sqlite3.connect(
                    self._db_path,
                    timeout=self._init_timeout,
                    check_same_thread=False
                )
                # 启用WAL模式，提高并发读取性能
                self._conn.execute("PRAGMA journal_mode=WAL")
                # 设置 busy_timeout，处理锁等待
                self._conn.execute("PRAGMA busy_timeout=5000")
                self._error_count = 0
                print(f"[数据库] 新连接创建成功: {self._db_path}")
                return self._conn
            except Exception as e:
                self._last_error = str(e)
                self._error_count += 1
                print(f"[数据库] 连接创建失败: {e}")
                raise

    def _reset_connection(self):
        """重置数据库连接"""
        with self._conn_lock:
            if self._conn:
                try:
                    self._conn.close()
                except:
                    pass
            self._conn = None
            self._error_count = 0
            print("[数据库] 连接已重置")

    def _init_database(self):
        """初始化数据库表结构"""
        conn = self._get_connection()
        cursor = conn.cursor()

        # 检查表是否已存在
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='calculation_results'")
        table_exists = cursor.fetchone() is not None

        if table_exists:
            # 表已存在，检查是否有timestamp列
            cursor.execute("PRAGMA table_info(calculation_results)")
            columns = cursor.fetchall()
            has_timestamp = any(col[1] == 'timestamp' for col in columns)

            if has_timestamp:
                print("[数据库] 检测到timestamp列，重建表...")
                # 备份旧数据
                cursor.execute("SELECT * FROM calculation_results")
                old_data = cursor.fetchall()

                # 删除旧表
                cursor.execute("DROP TABLE calculation_results")

                # 创建新表（不带timestamp列）
                cursor.execute('''
                CREATE TABLE calculation_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service_id TEXT NOT NULL,
                    data_type TEXT NOT NULL,
                    name TEXT NOT NULL,
                    device_type TEXT,
                    result REAL,
                    UNIQUE(service_id, data_type, name)
                )
                ''')

                # 创建索引
                cursor.execute('CREATE INDEX idx_service_data_type ON calculation_results (service_id, data_type)')

                # 恢复数据（排除timestamp列）
                for row in old_data:
                    if len(row) >= 6:
                        cursor.execute('''
                        INSERT INTO calculation_results (id, service_id, data_type, name, device_type, result)
                        VALUES (?, ?, ?, ?, ?, ?)
                        ''', (row[0], row[1], row[2], row[3], row[4], row[5]))

                conn.commit()
                print(f"[数据库] 表重建完成，恢复了 {len(old_data)} 条数据")
            else:
                print("[数据库] 表已存在且无timestamp列")
        else:
            # 表不存在，创建新表
            cursor.execute('''
            CREATE TABLE calculation_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                service_id TEXT NOT NULL,
                data_type TEXT NOT NULL,
                name TEXT NOT NULL,
                device_type TEXT,
                result REAL,
                UNIQUE(service_id, data_type, name)
            )
            ''')

            cursor.execute('CREATE INDEX idx_service_data_type ON calculation_results (service_id, data_type)')
            print("[数据库] 创建新表: calculation_results")

        # 检查CT3累计作业量记录
        cursor.execute('''
        SELECT id FROM calculation_results
        WHERE service_id = ? AND data_type = ? AND name = ?
        ''', ("CT3", "SAS_CT3_WEIGHT", "累计作业量"))

        ct3_weight_exists = cursor.fetchone() is not None

        if not ct3_weight_exists:
            print("[数据库] CT3累计作业量记录不存在，创建初始记录...")
            try:
                cursor.execute('''
                INSERT INTO calculation_results (service_id, data_type, name, device_type, result)
                VALUES (?, ?, ?, ?, ?)
                ''', ("CT3", "SAS_CT3_WEIGHT", "累计作业量", "重量传感器", 0.0))
                conn.commit()
                print("[数据库] 创建CT3累计作业量初始记录: 0.0")
            except Exception as e:
                print(f"[数据库] 创建CT3累计作业量记录失败: {e}")
                conn.rollback()
        else:
            print("[数据库] CT3累计作业量记录已存在")

    def save_calculation_result(self, service_id, data_type, name, device_type, result):
        """
        保存计算结果到数据库（带超时和重试机制）
        """
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            conn = None
            try:
                conn = self._get_connection()
                with self._conn_lock:
                    cursor = conn.cursor()
                    cursor.execute('''
                    INSERT OR REPLACE INTO calculation_results (service_id, data_type, name, device_type, result)
                    VALUES (?, ?, ?, ?, ?)
                    ''', (service_id, data_type, name, device_type, result))
                    conn.commit()
                    self._error_count = 0
                    return True
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    print(f"[数据库] 数据库锁定，尝试重试 ({attempt + 1}/{max_retries})...")
                    time.sleep(retry_delay)
                    retry_delay *= 2  # 指数退避
                    continue
                self._last_error = str(e)
                self._error_count += 1
                print(f"[数据库] 保存失败: {e}")
            except Exception as e:
                self._last_error = str(e)
                self._error_count += 1
                print(f"[数据库] 保存失败: {e}")
            finally:
                # 检查错误次数，必要时重置连接
                if self._error_count >= self._max_errors:
                    print(f"[数据库] 连续错误次数过多，重置连接")
                    self._reset_connection()

            return False

        return False

    def get_latest_result(self, service_id, data_type, name=None):
        """
        获取指定服务和数据类型的最新计算结果
        """
        conn = None
        try:
            conn = self._get_connection()
            with self._conn_lock:
                cursor = conn.cursor()

                if name:
                    cursor.execute('''
                    SELECT result FROM calculation_results
                    WHERE service_id = ? AND data_type = ? AND name = ?
                    ''', (service_id, data_type, name))
                else:
                    cursor.execute('''
                    SELECT result FROM calculation_results
                    WHERE service_id = ? AND data_type = ?
                    LIMIT 1
                    ''', (service_id, data_type))

                result = cursor.fetchone()
                self._error_count = 0
                return result[0] if result else None
        except Exception as e:
            self._last_error = str(e)
            self._error_count += 1
            print(f"[数据库] 查询失败: {e}")
            if self._error_count >= self._max_errors:
                self._reset_connection()
            return None

    def get_results_by_time_range(self, service_id, data_type, start_time, end_time):
        """获取指定时间范围内的计算结果"""
        conn = None
        try:
            conn = self._get_connection()
            with self._conn_lock:
                cursor = conn.cursor()
                cursor.execute('''
                SELECT timestamp, result FROM calculation_results
                WHERE service_id = ? AND data_type = ?
                AND timestamp BETWEEN ? AND ?
                ORDER BY timestamp
                ''', (service_id, data_type, start_time, end_time))
                return cursor.fetchall()
        except Exception as e:
            self._last_error = str(e)
            self._error_count += 1
            print(f"[数据库] 查询失败: {e}")
            return []
        finally:
            if self._error_count >= self._max_errors:
                self._reset_connection()

    def clear_old_data(self, days_to_keep=30):
        """清理指定天数前的旧数据（注：由于表结构无timestamp列，此功能暂不可用）"""
        # 注意：当前表结构没有timestamp列，无法按时间清理
        # 如需此功能，需要在表结构中添加timestamp列
        print("[数据库] 警告：当前表结构不支持按时间清理（缺少timestamp列）")
        return 0

    def close(self):
        """关闭数据库连接"""
        with self._conn_lock:
            if self._conn:
                try:
                    self._conn.close()
                    print("[数据库] 连接已关闭")
                except:
                    pass
                self._conn = None

    def get_status(self):
        """获取数据库连接状态"""
        return {
            "db_path": self._db_path,
            "connected": self._conn is not None,
            "error_count": self._error_count,
            "last_error": self._last_error
        }


# 全局数据库管理器实例 - 使用单例模式
_db_manager_instance = None
_db_manager_lock = threading.Lock()


def get_db_manager(db_path="SDM_DATA.db"):
    """获取全局数据库管理器单例"""
    global _db_manager_instance
    if _db_manager_instance is None:
        with _db_manager_lock:
            if _db_manager_instance is None:
                _db_manager_instance = DatabaseManager(db_path)
    return _db_manager_instance


# 保持向后兼容 - 使用 get_db_manager 获取单例
db_manager = get_db_manager()


if __name__ == "__main__":
    print("=== 测试数据库功能 ===")

    # 测试保存数据
    test_data = [
        ("CT3", "SAS_CT3", "总时间稼动率", "设备A", 85.5),
        ("CT3", "SAS_CT3", "总性能稼动率", "设备A", 92.3),
        ("CT5", "SAS_CT5", "单吨能耗", "设备A", 15.8),
        ("CT5", "SAS_CT5", "台时产量", "设备A", 120.5),
        ("CT6", "SAS_CT6", "累计用电量", "设备A", 2560.75),
    ]

    for data in test_data:
        db_manager.save_calculation_result(*data)

    # 测试查询数据
    print("\n=== 测试查询功能 ===")
    latest_ct3 = db_manager.get_latest_result("CT3", "SAS_CT3", "总时间稼动率")
    print(f"CT3总时间稼动率: {latest_ct3}")

    # 测试清理功能
    print("\n=== 测试清理功能 ===")
    db_manager.clear_old_data(30)

    # 打印状态
    print("\n=== 数据库状态 ===")
    print(db_manager.get_status())
