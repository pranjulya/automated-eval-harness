"""Reference HTTP target for ``evaluation/configs/http-example.json`` (stdlib only).

Implements the contract the harness expects from ``adapter: http`` targets, and answers every
``golden-v1`` case from ``evaluation/fixtures/fake-target-v1.json``. Replace ``answer()`` with a
call to your own model or pipeline to evaluate it.

    TARGET_API_KEY=dev-key uv run python scripts/example_http_target.py --port 9000
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parents[1] / "evaluation" / "fixtures" / "fake-target-v1.json"


def answer(request: dict[str, Any], fixtures: dict[str, Any]) -> dict[str, Any] | None:
    """Return a NormalizedOutcome body (without ``status``) for ``request['case_id']``."""

    fixture = fixtures.get(request.get("case_id", ""))
    if fixture is None:
        return None
    return {key: value for key, value in fixture.items() if key != "status"}


def make_server(host: str, port: int, api_key: str | None) -> ThreadingHTTPServer:
    fixtures: dict[str, Any] = json.loads(FIXTURES.read_text(encoding="utf-8"))

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            if self.path != "/invoke":
                self._send(404, {"error": "unknown path"})
                return
            if api_key is not None:
                expected = f"Bearer {api_key}"
                if not hmac.compare_digest(self.headers.get("authorization", ""), expected):
                    self._send(401, {"error": "bad or missing bearer token"})
                    return
            length = int(self.headers.get("content-length", "0"))
            try:
                request = json.loads(self.rfile.read(length))
            except ValueError:
                self._send(400, {"error": "body must be JSON"})
                return
            outcome = answer(request, fixtures)
            if outcome is None:
                self._send(404, {"error": "unknown case_id"})
                return
            self._send(200, outcome)

        def log_message(self, format: str, *args: object) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    args = parser.parse_args()
    api_key = os.environ.get("TARGET_API_KEY") or None
    server = make_server(args.host, args.port, api_key)
    auth = "bearer auth required" if api_key else "no auth (TARGET_API_KEY unset)"
    print(f"example target on http://{args.host}:{args.port}/invoke ({auth})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
