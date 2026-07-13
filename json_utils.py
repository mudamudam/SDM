import json
import os
import threading
import time
import tempfile
import shutil

# 导入数据重载备份模块
try:
    from data_reload_utils import backup_all_data
    _backup_available = True
except ImportError:
    _backup_available = False

# 全局线程锁，确保文件访问的线程安全
_file_lock = threading.Lock()

# 全局缓存变量，存储当前数据状态，键为文件路径，值为对应的缓存数据
_data_cache = {}


def load_load_json(file_path):
    """线程安全的读取函数，支持热更新和指定文件路径"""
    global _data_cache

    # 根据文件路径提供不同的默认结构
    if file_path.endswith("load_CT1-2.json"):
        # CT2只需要time字段
        default_data = {
            "time": {
                "fPOWERt": 9095052,
                "tPOWERt": 742324,
                "HOIST1": 879683,
                "HOIST2": 1168459,
                "LUFF": 612060,
                "SLEW": 612060,
                "MOVE": 5543,
                "WORKt": 1641020
            }
        }
    else:
        # 其他文件使用空默认结构
        default_data = {}

    # 如果有缓存，优先使用缓存
    if file_path in _data_cache:
        return _data_cache[file_path].copy()

    # 获取文件锁
    with _file_lock:
        # 文件不存在时返回默认值并更新缓存
        if not os.path.exists(file_path):
            print(f"[信息] {file_path}文件不存在，使用默认值")
            _data_cache[file_path] = default_data.copy()
            return _data_cache[file_path]

        max_retries = 3
        for i in range(max_retries):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                # 合并默认结构（处理新增字段或结构变化）
                if file_path.endswith("load_CT1-2.json"):
                    # CT2确保time字段存在
                    if "time" not in data:
                        data["time"] = default_data["time"]
                    else:
                        # 确保time下的所有必要字段存在
                        for key in default_data["time"]:
                            if key not in data["time"]:
                                data["time"][key] = default_data["time"][key]

                # 更新缓存
                _data_cache[file_path] = data.copy()
                return _data_cache[file_path]
            except (json.JSONDecodeError, Exception) as e:
                if i == max_retries - 1:
                    print(f"[警告] 读取{file_path}失败，使用默认值: {e}")

                    # 使用默认值
                    _data_cache[file_path] = default_data.copy()
                    return _data_cache[file_path].copy()
                else:
                    print(f"[警告] 读取{file_path}失败，{i + 1}秒后重试: {e}")
                    time.sleep(1)


def save_to_load_json(updated_data, file_path):
    """线程安全的写入函数，使用原子操作和指定文件路径"""
    global _data_cache

    # 获取文件锁
    with _file_lock:
        try:
            # 获取当前数据（优先使用缓存）
            if file_path not in _data_cache:
                current_data = load_load_json(file_path)  # 初始化缓存
            else:
                current_data = _data_cache[file_path].copy()

            # 合并更新数据
            current_data.update(updated_data)

            # 使用原子写入操作，避免文件写入过程中的损坏
            temp_path = None
            try:
                # 在与目标文件相同的目录中创建临时文件，避免跨磁盘驱动器问题
                file_dir = os.path.dirname(file_path)
                if not os.path.exists(file_dir):
                    os.makedirs(file_dir, exist_ok=True)

                # 使用NamedTemporaryFile在相同目录创建临时文件
                temp_file = tempfile.NamedTemporaryFile(
                    mode='w',
                    suffix='.tmp',
                    prefix='load_',
                    dir=file_dir,
                    delete=False,
                    encoding='utf-8'
                )
                temp_path = temp_file.name

                json.dump(current_data, temp_file, ensure_ascii=False, indent=2)

                temp_file.close()

                # 原子替换原文件
                if os.path.exists(file_path):
                    os.remove(file_path)
                os.rename(temp_path, file_path)
                temp_path = None  # 标记临时文件已成功处理

                # 更新缓存
                _data_cache[file_path] = current_data.copy()
                print(f"[数据保存] 成功更新{file_path}，缓存已同步")

                # 触发自动备份（根据文件类型）
                if _backup_available:
                    try:
                        if file_path.endswith("load_CT4.json"):
                            backup_all_data()
                        elif file_path.endswith("load_CT7.json"):
                            backup_all_data()
                    except Exception as e:
                        print(f"[警告] 自动备份失败: {e}")

                return True
            finally:
                # 清理临时文件
                if temp_path and os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except:
                        pass

        except Exception as e:
            print(f"[错误] 写入{file_path}失败，但缓存已更新: {e}")

            # 即使写入失败，也要更新缓存
            if file_path not in _data_cache:
                _data_cache[file_path] = load_load_json(file_path)
            _data_cache[file_path].update(updated_data)

            return False


def reload_load_json(file_path):
    """强制重新加载指定的文件，用于热更新"""
    global _data_cache

    # 获取文件锁
    with _file_lock:
        # 清除缓存
        if file_path in _data_cache:
            del _data_cache[file_path]

        # 重新加载
        return load_load_json(file_path)
# 初始化时不再自动加载数据，由调用方根据需要加载