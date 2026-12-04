from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .engine import audit_batch, validate_policy

ROOT = Path(__file__).resolve().parents[2]
MAX_BODY_BYTES = 2 * 1024 * 1024


class AuditHandler(BaseHTTPRequestHandler):
    server_version = "YubiSafetyDemo/1.0"

    def _send(self, status: int, payload: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, status: int, value: Any) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            page = (ROOT / "web" / "index.html").read_bytes()
            self._send(200, page, "text/html; charset=utf-8")
            return
        if self.path == "/api/sample":
            self._json(200, json.loads((ROOT / "data" / "sample_calls.json").read_text(encoding="utf-8")))
            return
        if self.path == "/api/policy":
            self._json(200, json.loads((ROOT / "config" / "policy.json").read_text(encoding="utf-8")))
            return
        self._json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        if self.path != "/api/audit":
            self._json(404, {"error": "Not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                raise ValueError("Request must be between 1 byte and 2 MiB")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or payload.get("schema_version") != 1 or not isinstance(payload.get("calls"), list):
                raise ValueError("Input must contain schema_version 1 and a calls array")
            policy = json.loads((ROOT / "config" / "policy.json").read_text(encoding="utf-8"))
            validate_policy(policy)
            self._json(200, {"verdicts": audit_batch(payload["calls"], policy)})
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve the local voice-safety audit dashboard.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; defaults to loopback only")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), AuditHandler)
    print(f"Dashboard ready at http://{args.host}:{args.port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping dashboard")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
