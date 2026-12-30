from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import zipfile
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
WORKBOOK_PATH = ROOT / "TMSnowsuitReservationRecord.xlsx"


def get_oplog_path(now: datetime) -> Path:
    """业务操作日志按月分文件，存放在项目根目录（与 TMrecord.html 同级）。"""
    return ROOT / f"tmrecord_operations_{now:%Y-%m}.log"


HOST = "127.0.0.1"
PORT = int(os.environ.get("TMRECORD_PORT", "18765"))
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_LOG_BYTES = 16 * 1024
_OPLOG_LOCK = threading.Lock()
_OPLOG_FIELDS = (
    ("action", "动作"),
    ("result", "结果"),
    ("customer", "客户"),
    ("phone", "手机"),
    ("orderType", "类型"),
    ("sales", "销售"),
    ("booked", "预订"),
    ("returned", "归还"),
    ("quantity", "套数"),
    ("received", "分销付款"),
    ("customerPayment", "客户付款"),
    ("commission", "返佣"),
    ("message", "说明"),
)


class TMRecordHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        # 所有响应（含静态 HTML）都禁止缓存，避免浏览器继续使用修复前的 TMrecord.html
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_workbook(self) -> None:
        if not WORKBOOK_PATH.exists():
            self._send_json(404, {"error": f"找不到 {WORKBOOK_PATH.name}"})
            return
        body = WORKBOOK_PATH.read_bytes()
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.send_header("Content-Disposition", f'inline; filename="{WORKBOOK_PATH.name}"')
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        if urlsplit(self.path).path not in ("/api/excel", "/api/log"):
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        if urlsplit(self.path).path == "/api/excel":
            self._send_workbook()
            return
        super().do_GET()

    def _handle_op_log(self) -> None:
        """接收前端业务操作记录，按月追加写入项目根目录的 tmrecord_operations_YYYY-MM.log。"""
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "无效的请求内容长度"})
            return
        if content_length <= 0 or content_length > MAX_LOG_BYTES:
            self._send_json(400, {"error": "日志内容为空或过长"})
            return
        try:
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "日志格式无效"})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": "日志格式无效"})
            return

        def clean(value) -> str:
            if value is None:
                return ""
            return str(value).replace("\r", " ").replace("\n", " ").replace("|", "/").strip()

        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        parts = []
        for key, label in _OPLOG_FIELDS:
            value = clean(payload.get(key))
            if value:
                parts.append(f"{label}={value}")
        line = f"[{stamp}] " + " | ".join(parts) + "\n"
        try:
            with _OPLOG_LOCK:
                with get_oplog_path(now).open("a", encoding="utf-8") as log_file:
                    log_file.write(line)
        except OSError as error:
            self._send_json(500, {"error": f"写入操作日志失败：{error}"})
            return
        self._send_json(200, {"ok": True})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/log":
            self._handle_op_log()
            return
        if path != "/api/excel":
            self._send_json(404, {"error": "接口不存在"})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "无效的请求内容长度"})
            return

        if content_length <= 0 or content_length > MAX_UPLOAD_BYTES:
            self._send_json(400, {"error": "Excel 内容为空或超过大小限制"})
            return

        body = self.rfile.read(content_length)
        if not zipfile.is_zipfile(io.BytesIO(body)):
            self._send_json(400, {"error": "收到的内容不是有效的 Excel 工作簿"})
            return

        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{WORKBOOK_PATH.stem}.",
                suffix=".tmp",
                dir=ROOT,
                delete=False,
            ) as temporary_file:
                temporary_file.write(body)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
                temporary_path = Path(temporary_file.name)
            os.replace(temporary_path, WORKBOOK_PATH)
        except OSError as error:
            if temporary_path:
                temporary_path.unlink(missing_ok=True)
            self._send_json(500, {"error": f"写入 Excel 失败：{error}"})
            return

        self._send_json(200, {"ok": True, "fileName": WORKBOOK_PATH.name})

    def log_message(self, format: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {format % args}")


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), TMRecordHandler)
    print(f"TMrecord 已启动：http://{HOST}:{PORT}/TMrecord.html")
    print(f"默认回写：{WORKBOOK_PATH}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("TMrecord 已停止")
    finally:
        server.server_close()
