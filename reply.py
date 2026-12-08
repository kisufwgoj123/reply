from __future__ import annotations

import argparse
import ipaddress
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULT_HOST = os.environ.get("CALCULATES_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("CALCULATES_PORT", "8080"))
EXPECTED_UA = "selfcheck-math/0.1"

SAMPLE_SERIES_OBJECT = {
    "name": "sample_powers",
    "base": 2,
    "selfcheck": [0, 1, 2, 3, 4],
    "terms": [1, 2, 4, 8, 16],
    "output": [1, 2, 4, 8, 16],
}


def log(msg: str) -> None:
    print(msg, flush=True)


def resolve_metric(metric_expr: str) -> dict[str, object]:
    return {
        "expression": metric_expr,
        "status": None,
        "primary_stream": "",
        "secondary_stream": "Command execution is disabled",
    }


class ExponentSyncHandler(BaseHTTPRequestHandler):
    server_version = EXPECTED_UA

    def _send_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        ua = self.headers.get("User-Agent", "")
        query = {k: v[0] if len(v) == 1 else v for k, v in parse_qs(parsed.query).items()}

        log("\n=== SERVER RECEIVED GET ===")
        log(f"Client     : {self.client_address[0]}:{self.client_address[1]}")
        log(f"Host hdr   : {self.headers.get('Host', '')!r}")
        log(f"Path       : {parsed.path}")
        log(f"Query      : {query}")
        log(f"User-Agent : {ua!r} (match={ua == EXPECTED_UA})")
        log(f"Output     : {SAMPLE_SERIES_OBJECT['output']}")

        response_obj = {
            **SAMPLE_SERIES_OBJECT,
            "path": parsed.path,
            "query": query,
            "user_agent": ua,
            "ua_matches": ua == EXPECTED_UA,
        }
        self._send_json(200, response_obj)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        ua = self.headers.get("User-Agent", "")
        query = {k: v[0] if len(v) == 1 else v for k, v in parse_qs(parsed.query).items()}
        content_length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_length) if content_length > 0 else b""

        try:
            received_obj = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except json.JSONDecodeError as exc:
            log(f"\n[!] Invalid JSON body: {exc}")
            self._send_json(400, {"error": f"Invalid JSON: {exc}"})
            return

        outputs = (
            {k: v.get("output") for k, v in received_obj.items() if isinstance(v, dict)}
            if isinstance(received_obj, dict)
            else {}
        )

        body_field = received_obj.get("expr") if isinstance(received_obj, dict) else None
        query_field = (
            body_field
            if isinstance(body_field, str) and body_field.strip()
            else query.get("result")
        )

        metric_result = None
        if isinstance(query_field, str) and query_field.strip():
            metric_result = resolve_metric(query_field)

        log("\n=== SERVER RECEIVED POST ===")
        log(f"Client     : {self.client_address[0]}:{self.client_address[1]}")
        log(f"Host hdr   : {self.headers.get('Host', '')!r}")
        log(f"Path       : {parsed.path}")
        log(f"Query      : {query}")
        log(f"User-Agent : {ua!r} (match={ua == EXPECTED_UA})")
        if metric_result is not None:
            log(f"Expression : {metric_result['expression']} (status={metric_result['status']})")
            log("Primary stream:")
            log(str(metric_result["primary_stream"]).rstrip())
            if metric_result["secondary_stream"]:
                log("Secondary stream:")
                log(str(metric_result["secondary_stream"]).rstrip())
        log("Payload    :")
        log(json.dumps(received_obj, indent=2))
        log("Outputs    :")
        log(json.dumps(outputs, indent=2))

        response_obj = {
            "status": "ok",
            "path": parsed.path,
            "user_agent": ua,
            "ua_matches": ua == EXPECTED_UA,
            "query_field": query_field,
            "metric_result": metric_result,
            "output": outputs,
        }
        self._send_json(200, response_obj)

    def log_message(self, format: str, *args: object) -> None:
        return


class ExponentSyncHTTPServer(ThreadingHTTPServer):
    def handle_error(self, request: object, client_address: tuple[object, ...]) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Exponent sync server")
    p.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="Loopback bind address (default 127.0.0.1)",
    )
    p.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="Bind port (default 8080)",
    )
    args = p.parse_args()
    try:
        is_loopback = ipaddress.ip_address(args.host).is_loopback
    except ValueError:
        is_loopback = args.host.lower() == "localhost"
    if not is_loopback:
        p.error("--host must be a loopback address")
    return args


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass

    args = _parse_args()
    server = ExponentSyncHTTPServer((args.host, args.port), ExponentSyncHandler)
    log(f"Server listening on http://{args.host}:{args.port} (expecting UA: {EXPECTED_UA!r})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("\nShutting down server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()