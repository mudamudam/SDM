# -*- coding: utf-8 -*-
"""
SDM 数据重载与备份工具模块

功能：
1. 设备重启时自动重载数据
2. 自动备份持久化数据（保留最新5份）
3. 多级恢复机制

使用方式：
    from data_reload_utils import reload_all_data, backup_all_data
    # 服务启动时调用
    reload_all_data()
    # 数据保存后调用
    backup_all_data()
"""

import json
import os
import shutil
import sqlite3
import logging
import time
from datetime import datetime
from pathlib import Path

# ============== 配置 ==============

# 基础路径（根据部署环境调整）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(BASE_DIR, "config")
STORE_DIR = os.path.join(CONFIG_DIR, "store")

# 备份目录
BACKUP_DIRS = {
    "SDM_DB": os.path.join(STORE_DIR, "SDM_DB"),  # CT1+CT2共用数据库
    "CT4_JSON": os.path.join(STORE_DIR, "CT4_JSON"),
    "CYCLE_JSON": os.path.join(STORE_DIR, "CYCLE_JSON"),
    "logs": os.path.join(STORE_DIR, "logs"),
}

# 数据文件路径
DATA_FILES = {
    "SDM_DB": "SDM_DATA.db",  # CT1+CT2共用数据库
    "CT4_JSON": os.path.join(CONFIG_DIR, "load_CT4.json"),
    "CYCLE_JSON": os.path.join(CONFIG_DIR, "load_CT7.json"),
}

# 备份参数
BACKUP_INTERVAL = 5 * 60  # 5分钟（秒）
MAX_BACKUP_COUNT = 5  # 最多保留5个备份
_last_backup_time = {}  # 上次备份时间记录

# 日志配置
LOG_FILE = os.path.join(BACKUP_DIRS["logs"], "data_reload.log")

# 创建日志记录器
_logger = None


def _get_logger():
    """获取日志记录器（单例）"""
    global _logger
    if _logger is None:
        _logger = logging.getLogger("SDM_DataReload")
        _logger.setLevel(logging.INFO)

        # 确保日志目录存在
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

        # 文件处理器
        file_handler = logging.FileHandler(LOG_FILE, encoding='utf-8')
        file_handler.setLevel(logging.INFO)

        # 控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)

        # 格式化
        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)

        _logger.addHandler(file_handler)
        _logger.addHandler(console_handler)

    return _logger


# ============== 目录初始化 ==============

def init_backup_dirs():
    """初始化备份目录"""
    for name, path in BACKUP_DIRS.items():
        os.makedirs(path, exist_ok=True)
    _get_logger().info("[初始化] 备份目录已创建")


# ============== 备份功能 ==============

def _get_timestamp():
    """获取当前时间戳字符串"""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _clean_old_backups(backup_dir, max_count=MAX_BACKUP_COUNT):
    """清理多余的旧备份"""
    if not os.path.exists(backup_dir):
        return

    # 获取所有备份文件（按修改时间排序）
    files = [f for f in os.listdir(backup_dir) if f.startswith("backup_")]
    files.sort(key=lambda x: os.path.getmtime(os.path.join(backup_dir, x)))

    # 删除多余的旧备份
    while len(files) > max_count:
        old_file = files.pop(0)
        old_path = os.path.join(backup_dir, old_file)
        try:
            os.remove(old_path)
            _get_logger().info(f"[备份清理] 删除旧备份: {old_file}")
        except Exception as e:
            _get_logger().warning(f"[备份清理] 删除失败: {old_file}, 错误: {e}")


def _backup_file(source_path, backup_dir, suffix=""):
    """
    备份单个文件

    Args:
        source_path: 源文件路径
        backup_dir: 备份目录
        suffix: 文件后缀名（如 .db, .json）

    Returns:
        bool: 备份是否成功
    """
    if not os.path.exists(source_path):
        return False

    os.makedirs(backup_dir, exist_ok=True)

    # 生成备份文件名
    timestamp = _get_timestamp()
    ext = suffix or os.path.splitext(source_path)[1]
    backup_file = os.path.join(backup_dir, f"backup_{timestamp}{ext}")

    try:
        shutil.copy2(source_path, backup_file)
        _get_logger().info(f"[备份成功] {source_path} -> {backup_file}")
        return True
    except Exception as e:
        _get_logger().error(f"[备份失败] {source_path}, 错误: {e}")
        return False


def _backup_database(db_name="SDM_DATA.db"):
    """
    备份数据库文件（CT1+CT2共用）

    Args:
        db_name: 数据库文件名
    """
    # 获取数据库完整路径
    db_path = os.path.join(BASE_DIR, db_name)
    if not os.path.exists(db_path):
        _get_logger().warning(f"[备份] 数据库文件不存在: {db_path}")
        return False

    # 备份到 SDM_DB 目录（CT1+CT2共用）
    return _backup_file(db_path, BACKUP_DIRS["SDM_DB"], ".db")


def backup_all_data(force=False):
    """
    备份所有持久化数据

    Args:
        force: 是否强制立即备份（忽略时间间隔）

    Returns:
        bool: 备份是否成功
    """
    logger = _get_logger()
    current_time = time.time()

    # 检查备份间隔
    if not force:
        last_time = _last_backup_time.get("all", 0)
        if current_time - last_time < BACKUP_INTERVAL:
            return False  # 距离上次备份时间不足

    _last_backup_time["all"] = current_time

    logger.info("[备份] ===== 开始备份所有数据 =====")

    success = True

    # 备份数据库
    if not _backup_database():
        success = False

    # 备份 CT4 JSON
    ct4_path = DATA_FILES["CT4_JSON"]
    if os.path.exists(ct4_path):
        if not _backup_file(ct4_path, BACKUP_DIRS["CT4_JSON"], ".json"):
            success = False

    # 备份 CYCLE JSON
    cycle_path = DATA_FILES["CYCLE_JSON"]
    if os.path.exists(cycle_path):
        if not _backup_file(cycle_path, BACKUP_DIRS["CYCLE_JSON"], ".json"):
            success = False

    # 清理旧备份
    for backup_dir in BACKUP_DIRS.values():
        if os.path.isdir(backup_dir):
            _clean_old_backups(backup_dir)

    if success:
        logger.info("[备份] ===== 备份完成 =====")
    else:
        logger.warning("[备份] ===== 部分备份失败 =====")

    return success


# ============== 恢复功能 ==============

def _find_latest_backup(backup_dir, extensions=None):
    """
    查找最新的备份文件

    Args:
        backup_dir: 备份目录
        extensions: 文件扩展名列表，如 ['.db', '.json']

    Returns:
        str: 最新备份文件路径，如果不存在返回None
    """
    if not os.path.exists(backup_dir):
        return None

    # 获取所有备份文件
    files = []
    for f in os.listdir(backup_dir):
        if f.startswith("backup_"):
            if extensions:
                if any(f.endswith(ext) for ext in extensions):
                    files.append(f)
            else:
                files.append(f)

    if not files:
        return None

    # 按修改时间排序，返回最新的
    files.sort(key=lambda x: os.path.getmtime(os.path.join(backup_dir, x)), reverse=True)
    return os.path.join(backup_dir, files[0])


def _restore_file(backup_path, target_path):
    """
    从备份恢复文件

    Args:
        backup_path: 备份文件路径
        target_path: 目标文件路径

    Returns:
        bool: 恢复是否成功
    """
    logger = _get_logger()

    if not os.path.exists(backup_path):
        logger.warning(f"[恢复] 备份文件不存在: {backup_path}")
        return False

    try:
        # 确保目标目录存在
        os.makedirs(os.path.dirname(target_path), exist_ok=True)

        # 复制备份文件到目标路径
        shutil.copy2(backup_path, target_path)
        logger.info(f"[恢复成功] {backup_path} -> {target_path}")
        return True
    except Exception as e:
        logger.error(f"[恢复失败] {backup_path} -> {target_path}, 错误: {e}")
        return False


def _restore_database():
    """
    从备份恢复数据库（CT1+CT2共用）

    Returns:
        bool: 恢复是否成功
    """
    logger = _get_logger()
    db_name = "SDM_DATA.db"
    target_path = os.path.join(BASE_DIR, db_name)

    # 从 SDM_DB 目录恢复
    backup_path = _find_latest_backup(BACKUP_DIRS["SDM_DB"], [".db"])
    if backup_path:
        if _restore_file(backup_path, target_path):
            return True

    logger.warning("[恢复] 未找到数据库备份")
    return False


class DataReloadError(Exception):
    """数据重载失败异常"""
    pass


def reload_all_data():
    """
    重载所有持久化数据（设备重启时调用）

    Returns:
        dict: 各数据的重载结果

    Raises:
        DataReloadError: 所有数据重载都失败时抛出，停止整个服务
    """
    logger = _get_logger()
    logger.info("[重载] ===== 开始重载数据 =====")

    results = {
        "database": False,
        "CT4_JSON": False,
        "CYCLE_JSON": False,
    }

    # 确保备份目录存在
    init_backup_dirs()

    # 1. 尝试加载/恢复数据库
    db_path = os.path.join(BASE_DIR, "SDM_DATA.db")
    if os.path.exists(db_path):
        logger.info("[重载] 数据库文件存在，加载成功")
        results["database"] = True
    else:
        logger.warning("[重载] 数据库文件不存在，尝试从备份恢复...")
        if _restore_database():
            results["database"] = True
        else:
            logger.warning("[重载] 数据库恢复失败，将创建新数据库")

    # 2. 尝试加载/恢复 CT4 JSON
    ct4_path = DATA_FILES["CT4_JSON"]
    if os.path.exists(ct4_path):
        logger.info("[重载] CT4 JSON文件存在，加载成功")
        results["CT4_JSON"] = True
    else:
        logger.warning("[重载] CT4 JSON文件不存在，尝试从备份恢复...")
        backup_path = _find_latest_backup(BACKUP_DIRS["CT4_JSON"], [".json"])
        if backup_path:
            if _restore_file(backup_path, ct4_path):
                results["CT4_JSON"] = True

    # 3. 尝试加载/恢复 CYCLE JSON
    cycle_path = DATA_FILES["CYCLE_JSON"]
    if os.path.exists(cycle_path):
        logger.info("[重载] CYCLE JSON文件存在，加载成功")
        results["CYCLE_JSON"] = True
    else:
        logger.warning("[重载] CYCLE JSON文件不存在，尝试从备份恢复...")
        backup_path = _find_latest_backup(BACKUP_DIRS["CYCLE_JSON"], [".json"])
        if backup_path:
            if _restore_file(backup_path, cycle_path):
                results["CYCLE_JSON"] = True

    # 总结
    success_count = sum(results.values())
    total_count = len(results)

    if success_count == 0:
        # 所有数据都重载失败，抛出异常停止服务
        error_msg = "所有数据重载失败: 数据库、CT4 JSON、CYCLE JSON 均无法加载或恢复"
        logger.error(f"[重载] ===== 重载失败，停止服务 =====")
        logger.error(f"[重载] {error_msg}")
        raise DataReloadError(error_msg)
    elif success_count < total_count:
        # 部分数据重载失败，也抛出异常
        failed = [k for k, v in results.items() if not v]
        error_msg = f"部分数据重载失败: {', '.join(failed)}"
        logger.error(f"[重载] ===== 重载失败，停止服务 =====")
        logger.error(f"[重载] {error_msg}")
        raise DataReloadError(error_msg)

    logger.info(f"[重载] ===== 重载完成 ({success_count}/{total_count}) =====")
    return results


# ============== 集成到现有模块 ==============

def integrate_with_json_utils():
    """
    集成到 json_utils.py，在保存数据后自动备份

    此函数需要在 json_utils.py 的 save_to_load_json 函数末尾调用
    """
    # 这个函数用于文档说明，实际集成需要在 json_utils.py 中手动添加
    pass


# ============== 主函数（测试用） ==============

if __name__ == "__main__":
    # 初始化目录
    init_backup_dirs()

    # 测试重载功能
    print("===== 测试数据重载功能 =====")
    results = reload_all_data()
    print(f"重载结果: {results}")

    # 测试备份功能
    print("\n===== 测试数据备份功能 =====")
    backup_all_data(force=True)
    print("备份完成")
