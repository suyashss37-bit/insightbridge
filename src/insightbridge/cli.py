"""CLI entrypoint for InsightBridge."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from insightbridge.api import run_server
from insightbridge.data_loader import BusinessDataStore
from insightbridge.query_engine import answer_business_query


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="InsightBridge Business Data & AI Query CLI")
    parser.add_argument("--db", default="insightbridge.db", help="Path to SQLite database")
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest = subparsers.add_parser("ingest", help="Ingest a CSV file into SQLite")
    ingest.add_argument("--csv-file", required=True)

    query = subparsers.add_parser("query", help="Ask a natural-language business question")
    query.add_argument("--question", required=True)
    query.add_argument("--no-external-ai", action="store_true")

    srv = subparsers.add_parser("serve", help="Start REST API server")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8002)

    args = parser.parse_args(argv)
    store = BusinessDataStore(args.db)

    if args.command == "ingest":
        csv_text = Path(args.csv_file).read_text(encoding="utf-8")
        report = store.ingest_csv_text(csv_text)
        print(json.dumps(report.to_dict(), indent=2))
        return 0

    if args.command == "query":
        result = answer_business_query(store, args.question, use_external_ai=not args.no_external_ai)
        print(json.dumps(result.to_dict(), indent=2))
        return 0

    if args.command == "serve":
        server = run_server(host=args.host, port=args.port, db_path=args.db)
        print(f"InsightBridge listening on http://{args.host}:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.server_close()
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
