"""
====================================================================
 SDM 数据库实时监控 - Web 展示服务（纯标准库版）
====================================================================
 依赖：仅使用 Python 标准库，无需安装任何第三方包！
       - http.server  → HTTP 服务
       - sqlite3      → 数据库读取
       - json         → JSON 序列化
       - os / pathlib → 路径处理

 功能：读取 SDM_DATA.db 中所有表的数据，通过 Web 页面实时展示。
       支持自动刷新，便于在项目所在网段内随时监控数据库变化。
====================================================================
"""

import json
import os
import socket
import sqlite3
import sys
from http.server import HTTPServer, ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

# ================================================================
# 第一步：加载配置文件
# ================================================================
# 以本文件所在目录为基准，定位配置文件和数据库
BASE_DIR = Path(__file__).resolve().parent

# 加载 db_viewer_config.json（IP、端口、刷新间隔等配置）
# 此文件是网页服务专用的独立配置文件，与 device_config.json 无关
CONFIG_PATH = BASE_DIR.parent / "config" / "db_viewer_config.json"
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

# 解析配置项
HOST = config["host"]                     # 监听地址（来自 db_viewer_config.json）
PORT = config["port"]                     # 服务端口号
DB_PATH = (BASE_DIR.parent / config["db_path"]).resolve()  # 数据库绝对路径
REFRESH_INTERVAL = config.get("refresh_interval", 3)       # 前端刷新间隔（秒）
PAGE_SIZE = config.get("page_size", 100)                   # 每表最多行数

# ================================================================
# 第二步：核心函数 —— 读取数据库所有表信息
# ================================================================
def get_all_table_data():
    """
    连接 SDM_DATA.db，依次读取每张表的结构和数据。
    使用 WAL 模式避免与写入进程的锁冲突。
    返回格式：
    [
        {
            "name": "表名",
            "columns": ["列1", "列2", ...],
            "rows": [ [值1, 值2, ...], ... ],
            "total_rows": N,
            "display_rows": N
        },
        ...
    ]
    """
    result = []
    try:
        conn = sqlite3.connect(str(DB_PATH))
        conn.execute("PRAGMA journal_mode=WAL;")   # 启用 WAL，读写不互斥
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # 获取所有用户表（排除 sqlite_sequence 等系统表）
        cursor.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        )
        tables = cursor.fetchall()

        for tbl in tables:
            table_name = tbl["name"]

            # 获取列信息（前面加 _rowid 隐藏列用于编辑定位）
            cursor.execute(f'PRAGMA table_info("{table_name}")')
            columns = ["_rowid"] + [col["name"] for col in cursor.fetchall()]

            # 获取行数据（rowid 作为首列，限制最多 PAGE_SIZE 行）
            cursor.execute(f'SELECT rowid, * FROM "{table_name}" LIMIT {PAGE_SIZE}')
            rows = [list(row) for row in cursor.fetchall()]

            # 获取总行数
            cursor.execute(f'SELECT COUNT(*) FROM "{table_name}"')
            total_rows = cursor.fetchone()[0]

            result.append({
                "name": table_name,
                "columns": columns,
                "rows": rows,
                "total_rows": total_rows,
                "display_rows": len(rows),
            })

        conn.close()
    except Exception as e:
        result.append({"name": "__error__", "error": str(e)})
    return result


# ================================================================
# 第三步：自定义 HTTP 请求处理器
# ================================================================
class DBViewerHandler(BaseHTTPRequestHandler):
    """处理所有 HTTP 请求，根据路径分发到不同处理函数"""

    # ---- 请求超时（秒），防止 handler 无限阻塞 ----
    timeout = 30

    # ---- 禁止输出访问日志到控制台 ----
    def log_message(self, format, *args):
        pass  # 关闭默认的日志输出，避免刷屏

    # ---- 统一处理所有 GET 请求 ----
    def do_GET(self):
        """根据请求路径分发"""
        if self.path == "/api/data":
            self._handle_api_data()
        elif self.path == "/" or self.path == "/index.html":
            self._handle_index()
        else:
            # 其他路径返回 404
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"404 Not Found")

    # ---- 处理 /api/data ----
    def _handle_api_data(self):
        """返回所有表的最新数据（JSON），供前端 Ajax 轮询"""
        data = get_all_table_data()
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")  # 允许跨域
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---- 处理 / ----
    def _handle_index(self):
        """返回主页面 HTML，同时注入刷新间隔配置"""
        html_path = BASE_DIR / "templates" / "dashboard.html"
        try:
            with open(html_path, "r", encoding="utf-8") as f:
                html = f.read()
            # 将占位符替换为实际的刷新间隔值
            html = html.replace("__REFRESH_INTERVAL__", str(REFRESH_INTERVAL))
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except FileNotFoundError:
            self.send_response(500)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"HTML template not found")

    # ---- 处理 POST 请求 ----
    def do_POST(self):
        """处理 POST 请求，用于前端提交数据修改"""
        if self.path == "/api/data/update":
            self._handle_update()
        else:
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"404 Not Found")

    # ---- 处理 OPTIONS 请求（CORS 预检） ----
    def do_OPTIONS(self):
        """处理浏览器发送的 CORS 预检请求"""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---- 处理 /api/data/update ----
    def _handle_update(self):
        """
        接收前端提交的字段修改，执行 UPDATE。
        请求体 JSON 格式：
        { "table": "表名", "rowid": N, "field": "字段名", "value": 新值 }
        """
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length)
            params = json.loads(body)

            table = params.get("table")
            rowid = params.get("rowid")
            field = params.get("field")
            value = params.get("value")

            # 校验：只允许修改指定表的指定字段
            allowed_tables = {"device_status", "analysis_status"}
            allowed_fields = {"total_count", "total_time"}
            if table not in allowed_tables:
                self._send_json(400, {"status": "error", "message": f"不允许修改表 {table}"})
                return
            if field not in allowed_fields:
                self._send_json(400, {"status": "error", "message": f"不允许修改字段 {field}"})
                return

            conn = sqlite3.connect(str(DB_PATH))
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                f'UPDATE "{table}" SET "{field}" = ? WHERE rowid = ?',
                (value, rowid)
            )
            conn.commit()
            conn.close()

            self._send_json(200, {"status": "ok", "message": "修改成功"})
        except Exception as e:
            self._send_json(500, {"status": "error", "message": str(e)})

    def _send_json(self, status_code, data):
        """辅助方法：发送 JSON 响应"""
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


# ================================================================
# 第四步：应用入口
# ================================================================
def main():
    print("=" * 50)
    print(" SDM 数据库实时监控服务（纯标准库版）")
    print(" 零外部依赖，无需安装任何第三方包")
    print("-" * 50)
    print(f" 数据库文件: {DB_PATH}")
    print(f" 监听地址:   {HOST}:{PORT}")
    print(f" 本机访问:   http://localhost:{PORT}")
    print(f" 网段访问:   http://<本机IP>:{PORT}")
    print(f" 刷新间隔:   {REFRESH_INTERVAL} 秒")
    print(f" 每表显示:   最多 {PAGE_SIZE} 行")
    print("=" * 50)

    # 创建并启动 HTTP 服务（多线程版）
    # ThreadingHTTPServer 为每个请求创建独立线程，
    # 避免单个请求卡死影响其他访问
    server = ThreadingHTTPServer((HOST, PORT), DBViewerHandler)
    server.socket.settimeout(None)  # 保持监听 socket 无超时
    print(f" 服务已启动，按 Ctrl+C 停止")
    print("=" * 50)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n 正在停止服务...")
        server.server_close()
        print(" 服务已停止")


if __name__ == "__main__":
    main()
