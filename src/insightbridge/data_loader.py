"""CSV/JSON business data validation, cleaning, and SQLite ingestion."""

from __future__ import annotations

import contextlib
import csv
import io
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator


REQUIRED_COLUMNS = ("order_id", "order_date", "region", "product", "category", "quantity", "revenue")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sales_records (
    order_id TEXT PRIMARY KEY,
    order_date TEXT NOT NULL,
    region TEXT NOT NULL,
    product TEXT NOT NULL,
    category TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    revenue REAL NOT NULL
);
"""


@dataclass(frozen=True)
class IngestionReport:
    """Summary of validated, cleaned, and skipped records during ingestion."""

    inserted_rows: int
    skipped_rows: int
    errors: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "inserted_rows": self.inserted_rows,
            "skipped_rows": self.skipped_rows,
            "errors": self.errors,
        }


class BusinessDataStore:
    """Manages cleaned business records in SQLite."""

    def __init__(self, db_path: str | Path = "insightbridge.db") -> None:
        self.db_path = str(db_path)
        self._init_db()

    @contextlib.contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def ingest_rows(self, rows: list[dict[str, Any]]) -> IngestionReport:
        """Validate, normalize, deduplicate, and upsert rows into SQLite."""
        cleaned: list[tuple[str, str, str, str, str, int, float]] = []
        errors: list[str] = []
        seen_ids: set[str] = set()

        for idx, row in enumerate(rows, start=1):
            missing = [col for col in REQUIRED_COLUMNS if col not in row or str(row[col]).strip() == ""]
            if missing:
                errors.append(f"Row {idx}: missing values for {', '.join(missing)}")
                continue

            order_id = str(row["order_id"]).strip().upper()
            if order_id in seen_ids:
                errors.append(f"Row {idx}: duplicate order_id '{order_id}' skipped")
                continue

            try:
                quantity = int(float(str(row["quantity"]).strip()))
                revenue = round(float(str(row["revenue"]).replace(",", "").strip()), 2)
            except ValueError:
                errors.append(f"Row {idx}: invalid numeric value for quantity/revenue")
                continue

            if quantity <= 0 or revenue < 0:
                errors.append(f"Row {idx}: quantity must be > 0 and revenue >= 0")
                continue

            seen_ids.add(order_id)
            cleaned.append(
                (
                    order_id,
                    str(row["order_date"]).strip(),
                    str(row["region"]).strip().title(),
                    str(row["product"]).strip(),
                    str(row["category"]).strip().title(),
                    quantity,
                    revenue,
                )
            )

        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO sales_records (order_id, order_date, region, product, category, quantity, revenue)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    order_date = excluded.order_date,
                    region = excluded.region,
                    product = excluded.product,
                    category = excluded.category,
                    quantity = excluded.quantity,
                    revenue = excluded.revenue
                """,
                cleaned,
            )

        return IngestionReport(
            inserted_rows=len(cleaned),
            skipped_rows=len(errors),
            errors=errors,
        )

    def ingest_csv_text(self, csv_text: str) -> IngestionReport:
        """Parse CSV text and ingest normalized rows."""
        reader = csv.DictReader(io.StringIO(csv_text.strip()))
        if not reader.fieldnames:
            raise ValueError("CSV payload has no header row.")
        missing_headers = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing_headers:
            raise ValueError(f"CSV missing required columns: {', '.join(missing_headers)}")
        return self.ingest_rows(list(reader))

    def get_schema_summary(self) -> dict[str, Any]:
        with self.connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM sales_records").fetchone()[0]
            cols = conn.execute("PRAGMA table_info(sales_records)").fetchall()
        return {
            "table": "sales_records",
            "row_count": int(count),
            "columns": [{"name": c["name"], "type": c["type"]} for c in cols],
        }
