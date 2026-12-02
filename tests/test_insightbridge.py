"""Automated tests for InsightBridge."""

from __future__ import annotations

import http.client
import json
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from insightbridge.api import create_handler  # noqa: E402
from insightbridge.cli import main as cli_main  # noqa: E402
from insightbridge.data_loader import BusinessDataStore  # noqa: E402
from insightbridge.query_engine import answer_business_query, validate_read_only_sql  # noqa: E402


def test_sql_guardrails() -> None:
    assert validate_read_only_sql("SELECT COUNT(*) FROM sales_records;").startswith("SELECT")
    for bad_sql in (
        "DROP TABLE sales_records",
        "DELETE FROM sales_records",
        "SELECT * FROM sales_records; DROP TABLE sales_records",
    ):
        try:
            validate_read_only_sql(bad_sql)
            raise AssertionError(f"Unsafe SQL allowed: {bad_sql}")
        except ValueError:
            pass


def test_csv_cleaning_and_analytics() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        store = BusinessDataStore(Path(tmpdir) / "test.db")
        csv_payload = (
            "order_id,order_date,region,product,category,quantity,revenue\n"
            "ORD-1,2026-05-01,west,AI Agent,AI,2,1000.50\n"
            "ORD-1,2026-05-01,west,AI Agent,AI,2,1000.50\n"
            "ORD-2,2026-05-02,east,Workflow API,Automation,-1,500\n"
            "ORD-3,2026-06-03,east,Workflow API,Automation,3,1500.00\n"
        )
        report = store.ingest_csv_text(csv_payload)
        assert report.inserted_rows == 2
        assert report.skipped_rows == 2

        res = answer_business_query(store, "What is total revenue by region?", use_external_ai=False)
        assert res.intent == "revenue_by_region"
        assert res.rows[0]["region"] == "East"
        assert res.rows[0]["total_revenue"] == 1500.0

        trend = answer_business_query(store, "Show monthly revenue trend", use_external_ai=False)
        assert trend.intent == "monthly_trend"
        assert len(trend.rows) == 2


def test_rest_api_and_cli() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "api.db"
        store = BusinessDataStore(db_path)
        server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(store))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/api/v1/health")
            resp = conn.getresponse()
            assert resp.status == 200
            assert json.loads(resp.read().decode())["service"] == "insightbridge"

            sample_csv = (ROOT / "data" / "sample_sales.csv").read_text(encoding="utf-8")
            conn.request(
                "POST",
                "/api/v1/ingest",
                body=json.dumps({"csv": sample_csv}),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            assert resp.status == 200
            assert json.loads(resp.read().decode())["inserted_rows"] == 5

            conn.request(
                "POST",
                "/api/v1/query",
                body=json.dumps({"question": "Show top products by revenue", "use_external_ai": False}),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            assert resp.status == 200
            q_body = json.loads(resp.read().decode())
            assert q_body["intent"] == "top_products"
            assert q_body["rows"][0]["product"] == "AI Ticket Router"
            conn.close()
        finally:
            server.shutdown()
            server.server_close()

        cli_db = str(Path(tmpdir) / "cli.db")
        assert cli_main(["--db", cli_db, "ingest", "--csv-file", str(ROOT / "data" / "sample_sales.csv")]) == 0
        assert cli_main(["--db", cli_db, "query", "--question", "overall KPI summary", "--no-external-ai"]) == 0


def run_all() -> None:
    for fn in (test_sql_guardrails, test_csv_cleaning_and_analytics, test_rest_api_and_cli):
        fn()
        print(f"PASS: {fn.__name__}")


if __name__ == "__main__":
    run_all()
