# -*- coding: utf-8 -*-
"""
数据库写入器 - 用于CT1和CT2的数据持久化存储
支持区分不同类型的数据：SAS_CT1（设备数据）和SAS_CT2（机构数据）
修复版：使用单例模式和线程安全连接
"""

import sqlite3
import threading
import time
import os


class SQLiteWriter:
    """SQLite数据库写入器 - 单例模式"""

    _instance = None
    _instance_lock = threading.Lock()

    def __new__(cls, db_path='SDM_DATA.db'):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, db_path='SDM_DATA.db'):
        # 避免重复初始化
        if hasattr(self, '_initialized') and self._initialized:
            # 如果db_path不同，更新路径
            if self._db_path != db_path:
                self._db_path = db_path
                # 更新连接路径
                self._close_connection()
                self._create_connection()
            return

        self._db_path = db_path
        self._conn = None
        self._lock = threading.Lock()
        self._init_timeout = 30.0
        self._error_count = 0
        self._max_errors = 5
        self._last_error = None

        self._create_connection()
        self._create_tables()
        self._initialized = True

    def _create_connection(self):
        """创建数据库连接"""
        try:
            # 确保数据库文件存在
            if not os.path.exists(self._db_path):
                conn = sqlite3.connect(self._db_path, timeout=self._init_timeout)
                conn.close()

            # 创建新连接
            self._conn = sqlite3.connect(
                self._db_path,
                timeout=self._init_timeout,
                check_same_thread=False
            )
            # 启用WAL模式，提高并发读取性能
            self._conn.execute("PRAGMA journal_mode=WAL")
            # 设置busy_timeout
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._error_count = 0
            print(f"[SQLiteWriter] 连接创建成功: {self._db_path}")
        except Exception as e:
            self._last_error = str(e)
            print(f"[SQLiteWriter] 连接创建失败: {e}")
            raise

    def _close_connection(self):
        """关闭数据库连接"""
        if self._conn:
            try:
                self._conn.close()
            except:
                pass
            self._conn = None

    def _get_connection(self):
        """获取数据库连接，如果无效则重新创建"""
        if self._conn is None:
            self._create_connection()
            return self._conn

        try:
            # 测试连接
            self._conn.execute("SELECT 1")
            return self._conn
        except Exception as e:
            self._last_error = str(e)
            print(f"[SQLiteWriter] 连接无效，重新创建: {e}")
            self._close_connection()
            self._create_connection()
            return self._conn

    def _reset_connection(self):
        """重置连接"""
        with self._lock:
            self._close_connection()
            self._create_connection()
            self._error_count = 0

    def _create_tables(self):
        """创建数据库表"""
        with self._lock:
            conn = self._get_connection()
            with conn:
                conn.execute('''
                    CREATE TABLE IF NOT EXISTS device_status (
                        service_id TEXT,
                        data_type TEXT,
                        name TEXT,
                        device_type TEXT,
                        total_count INTEGER,
                        total_time INTEGER,
                        PRIMARY KEY (service_id, data_type)
                    )
                ''')

    def initialize_device_if_not_exists(self, service_id, name, device_type, data_type='SAS_CT1'):
        """初始化设备记录（如果不存在）"""
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self._lock:
                    conn = self._get_connection()
                    cursor = conn.execute(
                        'SELECT total_count, total_time FROM device_status WHERE service_id=? AND data_type=?',
                        (service_id, data_type)
                    )
                    row = cursor.fetchone()
                    if row:
                        return {'total_count': row[0], 'total_time': row[1]}
                    else:
                        conn.execute('''
                            INSERT INTO device_status (service_id, data_type, name, device_type, total_count, total_time)
                            VALUES (?, ?, ?, ?, ?, ?)
                        ''', (service_id, data_type, name, device_type, 0, 0))
                        conn.commit()
                        self._error_count = 0
                        return {'total_count': 0, 'total_time': 0}
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    print(f"[SQLiteWriter] 数据库锁定，尝试重试 ({attempt + 1}/{max_retries})...")
                    time.sleep(retry_delay)
                    retry_delay *= 2
                    continue
                self._last_error = str(e)
                self._error_count += 1
                print(f"[SQLiteWriter] 初始化设备失败: {e}")
                if self._error_count >= self._max_errors:
                    self._reset_connection()
                break
            except Exception as e:
                self._last_error = str(e)
                self._error_count += 1
                print(f"[SQLiteWriter] 初始化设备失败: {e}")
                if self._error_count >= self._max_errors:
                    self._reset_connection()
                break

        return {'total_count': 0, 'total_time': 0}

    def update_device_counters(self, service_id, total_count, total_time, data_type='SAS_CT1'):
        """更新设备计数器（计数和时间）"""
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self._lock:
                    conn = self._get_connection()
                    conn.execute('''
                        UPDATE device_status
                        SET total_count=?, total_time=?
                        WHERE service_id=? AND data_type=?
                    ''', (total_count, total_time, service_id, data_type))
                    conn.commit()
                    self._error_count = 0
                    return True
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    print(f"[SQLiteWriter] 数据库锁定，尝试重试 ({attempt + 1}/{max_retries})...")
                    time.sleep(retry_delay)
                    retry_delay *= 2
                    continue
                self._last_error = str(e)
                self._error_count += 1
                print(f"[SQLiteWriter] 更新计数器失败: {e}")
                if self._error_count >= self._max_errors:
                    self._reset_connection()
                break
            except Exception as e:
                self._last_error = str(e)
                self._error_count += 1
                print(f"[SQLiteWriter] 更新计数器失败: {e}")
                if self._error_count >= self._max_errors:
                    self._reset_connection()
                break

        return False

    def get_all_devices_status(self, data_type=None):
        """获取所有设备状态"""
        try:
            with self._lock:
                conn = self._get_connection()
                if data_type:
                    cursor = conn.execute(
                        'SELECT service_id, data_type, name, device_type, total_count, total_time FROM device_status WHERE data_type=?',
                        (data_type,)
                    )
                else:
                    cursor = conn.execute(
                        'SELECT service_id, data_type, name, device_type, total_count, total_time FROM device_status'
                    )
                return [dict(zip(['service_id', 'data_type', 'name', 'device_type', 'total_count', 'total_time'], row))
                        for row in cursor.fetchall()]
        except Exception as e:
            self._last_error = str(e)
            self._error_count += 1
            print(f"[SQLiteWriter] 获取设备状态失败: {e}")
            if self._error_count >= self._max_errors:
                self._reset_connection()
            return []

    def initialize_mechanism_if_not_exists(self, service_id, name, device_type):
        """为CT2机构初始化数据库记录"""
        return self.initialize_device_if_not_exists(service_id, name, device_type, data_type='SAS_CT2')

    def update_mechanism_time(self, service_id, total_time):
        """更新CT2机构的时间数据（只有时间，没有计数）"""
        max_retries = 3
        retry_delay = 0.5

        for attempt in range(max_retries):
            try:
                with self._lock:
                    conn = self._get_connection()
                    conn.execute('''
                        UPDATE device_status
                        SET total_time=?
                        WHERE service_id=? AND data_type='SAS_CT2'
                    ''', (total_time, service_id))
                    conn.commit()
                    self._error_count = 0
                    return True
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    print(f"[SQLiteWriter] 数据库锁定，尝试重试 ({attempt + 1}/{max_retries})...")
                    time.sleep(retry_delay)
                    retry_delay *= 2
                    continue
                self._last_error = str(e)
                self._error_count += 1
                print(f"[SQLiteWriter] 更新时间失败: {e}")
                if self._error_count >= self._max_errors:
                    self._reset_connection()
                break
            except Exception as e:
                self._last_error = str(e)
                self._error_count += 1
                print(f"[SQLiteWriter] 更新时间失败: {e}")
                if self._error_count >= self._max_errors:
                    self._reset_connection()
                break

        return False

    def get_mechanism_status(self, service_id):
        """获取CT2机构状态"""
        try:
            with self._lock:
                conn = self._get_connection()
                cursor = conn.execute(
                    'SELECT service_id, name, device_type, total_time FROM device_status WHERE service_id=? AND data_type="SAS_CT2"',
                    (service_id,)
                )
                row = cursor.fetchone()
                if row:
                    return dict(zip(['service_id', 'name', 'device_type', 'total_time'], row))
                return None
        except Exception as e:
            self._last_error = str(e)
            self._error_count += 1
            print(f"[SQLiteWriter] 获取机构状态失败: {e}")
            if self._error_count >= self._max_errors:
                self._reset_connection()
            return None

    def get_all_mechanisms_status(self):
        """获取所有CT2机构状态"""
        return self.get_all_devices_status(data_type='SAS_CT2')

    def close(self):
        """关闭数据库连接"""
        with self._lock:
            if self._conn:
                try:
                    self._conn.close()
                    print("[SQLiteWriter] 连接已关闭")
                except:
                    pass
                self._conn = None

    @classmethod
    def reset_instance(cls):
        """重置单例实例（用于测试或重新初始化）"""
        with cls._instance_lock:
            if cls._instance:
                try:
                    cls._instance.close()
                except:
                    pass
            cls._instance = None

    def get_status(self):
        """获取连接状态"""
        return {
            "db_path": self._db_path,
            "connected": self._conn is not None,
            "error_count": self._error_count,
            "last_error": self._last_error
        }
