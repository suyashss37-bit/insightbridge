"""REST API server for InsightBridge."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from insightbridge.data_loader import BusinessDataStore
from insightbridge.query_engine import answer_business_query


def create_handler(store: BusinessDataStore) -> type[BaseHTTPRequestHandler]:
    class InsightBridgeHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status.value)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/v1/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "service": "insightbridge"})
            elif path == "/api/v1/schema":
                self._send_json(HTTPStatus.OK, store.get_schema_summary())
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON payload: {exc}"})
                return

            if path == "/api/v1/ingest":
                try:
                    if "csv" in payload:
                        report = store.ingest_csv_text(str(payload["csv"]))
                    elif isinstance(payload.get("rows"), list):
                        report = store.ingest_rows(payload["rows"])
                    else:
                        raise ValueError("Provide either 'csv' string or 'rows' list.")
                    self._send_json(HTTPStatus.OK, report.to_dict())
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            elif path == "/api/v1/query":
                try:
                    question = str(payload.get("question", ""))
                    use_external_ai = bool(payload.get("use_external_ai", True))
                    result = answer_business_query(store, question, use_external_ai=use_external_ai)
                    self._send_json(HTTPStatus.OK, result.to_dict())
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

    return InsightBridgeHandler


def run_server(host: str = "127.0.0.1", port: int = 8002, db_path: str = "insightbridge.db") -> ThreadingHTTPServer:
    store = BusinessDataStore(db_path=db_path)
    return ThreadingHTTPServer((host, port), create_handler(store))
