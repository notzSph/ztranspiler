from __future__ import annotations

import csv
import json
import logging
import os
import uuid
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from engine.models import Diagnostic, EngineError
from engine.service import execute_strategy

ROOT = Path(__file__).resolve().parents[1]

WEB_ROOT = ROOT / "web"
SAMPLE_ROOT = ROOT / "data" / "samples"
MANIFEST_PATH = SAMPLE_ROOT / "manifest.json"
EXAMPLE_PATH = ROOT / "examples" / "dual_sma_cross.pine"
MAX_REQUEST_BYTES = 128 * 1024
STATIC_FILES = {
    "/": (WEB_ROOT / "index.html", "text/html; charset=utf-8"),
    "/app.js": (WEB_ROOT / "app.js", "text/javascript; charset=utf-8"),
    "/styles.css": (WEB_ROOT / "styles.css", "text/css; charset=utf-8"),
}
LOG = logging.getLogger("ztranspile.server")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _read_manifest() -> dict[str, dict[str, Any]]:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    instruments = payload.get("instruments")
    if not isinstance(instruments, list):
        raise RuntimeError("Sample manifest has no instruments list")
    result: dict[str, dict[str, Any]] = {}
    for instrument in instruments:
        symbol = instrument.get("symbol")
        filename = instrument.get("file")
        if not isinstance(symbol, str) or not isinstance(filename, str):
            raise RuntimeError("Sample manifest contains an invalid instrument")
        if Path(filename).name != filename or not filename.endswith(".csv"):
            raise RuntimeError("Sample manifest file must be a local CSV filename")
        result[symbol] = instrument
    return result


INSTRUMENTS = _read_manifest()


@lru_cache(maxsize=8)
def _load_bars(symbol: str) -> tuple[dict[str, Any], ...]:
    instrument = INSTRUMENTS.get(symbol)
    if instrument is None:
        raise KeyError(symbol)
    file_path = SAMPLE_ROOT / instrument["file"]
    bars: list[dict[str, Any]] = []
    with file_path.open("r", newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        for row_number, row in enumerate(reader, start=2):
            try:
                bar = {
                    "timestamp": row["timestamp"],
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            except (KeyError, TypeError, ValueError) as error:
                raise RuntimeError(f"Invalid bundled sample row {row_number}") from error
            bars.append(bar)
    return tuple(bars)


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "zTranspiler/0.1"
    sys_version = ""

    def do_GET(self) -> None:
        request_id = str(uuid.uuid4())
        parsed = urlparse(self.path)
        if parsed.path in STATIC_FILES:
            file_path, content_type = STATIC_FILES[parsed.path]
            self._send_bytes(200, file_path.read_bytes(), content_type, request_id)
            return
        if parsed.path == "/api/health":
            self._send_json(200, {"status": "ok", "engine": "python-reference-0.1.0"}, request_id)
            return
        if parsed.path == "/api/symbols":
            public = [
                {
                    key: value
                    for key, value in instrument.items()
                    if key != "file"
                }
                for instrument in INSTRUMENTS.values()
            ]
            self._send_json(200, {"instruments": public}, request_id)
            return
        if parsed.path == "/api/data":
            symbol = parse_qs(parsed.query).get("symbol", ["EURUSD"])[0]
            try:
                bars = _load_bars(symbol)
            except KeyError:
                self._send_error(
                    404,
                    Diagnostic("UNKNOWN_INSTRUMENT", "Select an instrument from the sample data list."),
                    request_id,
                )
                return
            self._send_json(
                200,
                {
                    "instrument": self._public_instrument(INSTRUMENTS[symbol]),
                    "bars": bars,
                    "provenance": "Synthetic local sample data generated for zTranspiler.",
                },
                request_id,
            )
            return
        if parsed.path == "/api/example":
            self._send_json(200, {"source": EXAMPLE_PATH.read_text(encoding="utf-8")}, request_id)
            return
        self._send_error(404, Diagnostic("NOT_FOUND", "The requested route does not exist."), request_id)

    def do_POST(self) -> None:
        request_id = str(uuid.uuid4())
        if self.path != "/api/run":
            self._send_error(404, Diagnostic("NOT_FOUND", "The requested route does not exist."), request_id)
            return
        if not self._valid_local_request_origin():
            self._send_error(
                403,
                Diagnostic("ORIGIN_REJECTED", "Requests must come from the local dashboard."),
                request_id,
            )
            return
        content_type = self.headers.get("Content-Type", "").split(";", maxsplit=1)[0].strip().lower()
        if content_type != "application/json":
            self._send_error(
                415,
                Diagnostic("JSON_REQUIRED", "Send the request as application/json."),
                request_id,
            )
            return
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_error(
                400,
                Diagnostic("INVALID_LENGTH", "Content-Length must be an integer."),
                request_id,
            )
            return
        if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
            self._send_error(
                413,
                Diagnostic("REQUEST_TOO_LARGE", "Request body must be between 1 byte and 128 KiB."),
                request_id,
            )
            return
        try:
            payload = json.loads(self.rfile.read(content_length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_error(
                400,
                Diagnostic("INVALID_JSON", "Request body is not valid UTF-8 JSON."),
                request_id,
            )
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("source"), str):
            self._send_error(
                400,
                Diagnostic("INVALID_REQUEST", "Request must include strategy source text."),
                request_id,
            )
            return
        try:
            source_size = len(payload["source"].encode("utf-8"))
        except UnicodeEncodeError:
            self._send_error(
                400,
                Diagnostic("SOURCE_ENCODING", "Strategy source must contain valid Unicode text."),
                request_id,
            )
            return
        if source_size > 64 * 1024:
            self._send_error(
                413,
                Diagnostic("SOURCE_TOO_LARGE", "Strategy source exceeds the 64 KiB limit."),
                request_id,
            )
            return

        symbol = payload.get("symbol", "EURUSD")
        if not isinstance(symbol, str) or symbol not in INSTRUMENTS:
            self._send_error(
                404,
                Diagnostic("UNKNOWN_INSTRUMENT", "Select an instrument from the sample data list."),
                request_id,
            )
            return
        config = payload.get("config", {})
        if not isinstance(config, dict):
            self._send_error(
                400,
                Diagnostic("INVALID_CONFIG", "Backtest config must be an object."),
                request_id,
            )
            return
        try:
            result = execute_strategy(
                payload["source"],
                list(_load_bars(symbol)),
                config,
                self._public_instrument(INSTRUMENTS[symbol]),
            )
        except EngineError as error:
            self._send_error(422, error.diagnostic, request_id)
            return
        except Exception as error:
            LOG.error("request_id=%s engine_failure=%s", request_id, type(error).__name__)
            self._send_error(
                500,
                Diagnostic(
                    "ENGINE_INTERNAL_ERROR",
                    f"The engine failed. Reference request {request_id} in the local server log.",
                    phase="infrastructure",
                ),
                request_id,
            )
            return
        self._send_json(200, result, request_id)

    def log_message(self, format_string: str, *args: Any) -> None:
        LOG.info("client=%s message=%s", self.client_address[0], format_string % args)

    def _valid_local_request_origin(self) -> bool:
        host = self.headers.get("Host", "")
        expected_hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if host not in expected_hosts:
            return False
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        return origin in {
            f"http://127.0.0.1:{self.server.server_port}",
            f"http://localhost:{self.server.server_port}",
        }

    @staticmethod
    def _public_instrument(instrument: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in instrument.items() if key != "file"}

    def _send_json(self, status: int, payload: Any, request_id: str) -> None:
        body = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8", request_id)

    def _send_error(self, status: int, diagnostic: Diagnostic, request_id: str) -> None:
        self._send_json(status, {"error": diagnostic.as_dict()}, request_id)

    def _send_bytes(self, status: int, body: bytes, content_type: str, request_id: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        content_security_policy = "; ".join(
            [
                "default-src 'self'",
                "script-src 'self'",
                "style-src 'self'",
                "connect-src 'self'",
                "img-src 'self' data:",
                "object-src 'none'",
                "base-uri 'none'",
                "frame-ancestors 'none'",
            ]
        )
        self.send_header("Content-Security-Policy", content_security_policy)
        self.send_header("X-Request-ID", request_id)
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    port = int(os.environ.get("ZSTRAT_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    LOG.info("dashboard_url=http://127.0.0.1:%s", port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        LOG.info("shutdown_requested=true")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
