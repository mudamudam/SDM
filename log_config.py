# -*- coding: utf-8 -*-
import logging
from logging.handlers import RotatingFileHandler
import os
import time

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
        super().emit(record,)

        # 定时 flush
        if time.time() - self.lastFlush >= self.flushInterval:
            try:
                self.flush()
            except Exception:
                pass
            self.lastFlush = time.time()


def setup_logger():
    logger = logging.getLogger('sdm_logger')
    logger.setLevel(logging.INFO)  # 修改为INFO级别，以便记录INFO级别的日志
    logger.propagate = False

    log_dir = os.path.dirname(os.path.abspath(__file__))
    log_file = os.path.join(log_dir, 'sdm.log')

    file_handler = TimedBufferedTruncateHandler(
        log_file,
        maxBytes=300 * 1024,        # 300KB
        backupCount=0,              # 不保留历史
        encoding='utf-8',
        flushInterval=180           # 3分钟 flush 一次
    )

    formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    file_handler.setFormatter(formatter)

    logger.handlers.clear()
    logger.addHandler(file_handler)

    return logger


logger = setup_logger()
