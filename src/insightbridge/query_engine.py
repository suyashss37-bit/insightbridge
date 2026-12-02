"""Natural-language business query engine with read-only SQL guardrails."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from insightbridge.data_loader import BusinessDataStore


FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|ATTACH|DETACH|PRAGMA|CREATE|REPLACE|TRUNCATE)\b",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class QueryResult:
    """Structured analytical response returned for a natural-language query."""

    question: str
    intent: str
    sql: str
    rows: list[dict[str, Any]]
    summary: str
    ai_mode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "intent": self.intent,
            "sql": self.sql,
            "rows": self.rows,
            "summary": self.summary,
            "ai_mode": self.ai_mode,
        }


def validate_read_only_sql(sql: str) -> str:
    """Ensure SQL statements are strictly read-only SELECT queries."""
    stripped = sql.strip().rstrip(";")
    if ";" in stripped:
        raise ValueError("Multiple SQL statements are not permitted.")
    if not stripped.upper().startswith("SELECT "):
        raise ValueError("Only SELECT queries are permitted.")
    if FORBIDDEN_SQL_PATTERN.search(stripped):
        raise ValueError("Unsafe SQL keyword detected.")
    return stripped


def map_question_to_sql(question: str) -> tuple[str, str]:
    """Translate a natural-language business question into a safe SQL query."""
    if not question or not question.strip():
        raise ValueError("Query question cannot be empty.")

    q = question.lower().strip()

    if "region" in q:
        return (
            "revenue_by_region",
            "SELECT region, COUNT(*) AS orders, SUM(quantity) AS units_sold, "
            "ROUND(SUM(revenue), 2) AS total_revenue "
            "FROM sales_records GROUP BY region ORDER BY total_revenue DESC",
        )
    if "product" in q or "top" in q:
        return (
            "top_products",
            "SELECT product, category, SUM(quantity) AS units_sold, "
            "ROUND(SUM(revenue), 2) AS total_revenue "
            "FROM sales_records GROUP BY product, category ORDER BY total_revenue DESC LIMIT 10",
        )
    if "category" in q:
        return (
            "revenue_by_category",
            "SELECT category, COUNT(*) AS orders, ROUND(SUM(revenue), 2) AS total_revenue, "
            "ROUND(AVG(revenue), 2) AS avg_order_value "
            "FROM sales_records GROUP BY category ORDER BY total_revenue DESC",
        )
    if "month" in q or "trend" in q or "date" in q:
        return (
            "monthly_trend",
            "SELECT SUBSTR(order_date, 1, 7) AS month, COUNT(*) AS orders, "
            "ROUND(SUM(revenue), 2) AS total_revenue "
            "FROM sales_records GROUP BY SUBSTR(order_date, 1, 7) ORDER BY month ASC",
        )

    return (
        "overall_kpi_summary",
        "SELECT COUNT(*) AS total_orders, COALESCE(SUM(quantity), 0) AS total_units, "
        "ROUND(COALESCE(SUM(revenue), 0), 2) AS total_revenue, "
        "ROUND(COALESCE(AVG(revenue), 0), 2) AS avg_order_value FROM sales_records",
    )


def _try_external_ai_narrator(question: str, rows: list[dict[str, Any]]) -> str | None:
    """Optional external LLM API summary when OPENAI_API_KEY is configured."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key or not rows:
        return None

    payload = {
        "model": os.environ.get("INSIGHTBRIDGE_AI_MODEL", "gpt-4o-mini"),
        "messages": [
            {
                "role": "system",
                "content": "Write a concise 2-sentence business summary strictly using the provided SQL result rows.",
            },
            {
                "role": "user",
                "content": json.dumps({"question": question, "rows": rows[:10]}),
            },
        ],
        "temperature": 0.1,
    }
    req = urllib.request.Request(
        os.environ.get("INSIGHTBRIDGE_AI_ENDPOINT", "https://api.openai.com/v1/chat/completions"),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text = str(body["choices"][0]["message"]["content"]).strip()
        return text or None
    except (urllib.error.URLError, KeyError, ValueError, TimeoutError):
        return None


def _build_local_summary(intent: str, rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "No matching records found in the database."

    if intent == "overall_kpi_summary":
        r = rows[0]
        return (
            f"Processed {r['total_orders']} orders totaling {r['total_units']} units "
            f"with total revenue of {r['total_revenue']:.2f} and average order value {r['avg_order_value']:.2f}."
        )
    top = rows[0]
    if "region" in top:
        return f"Top performing region is {top['region']} with revenue {top['total_revenue']:.2f} across {top['orders']} orders."
    if "product" in top:
        return f"Top product is {top['product']} ({top['category']}) generating {top['total_revenue']:.2f} across {top['units_sold']} units."
    if "category" in top:
        return f"Leading category is {top['category']} with {top['total_revenue']:.2f} in total revenue."
    if "month" in top:
        latest = rows[-1]
        return f"Tracked {len(rows)} monthly periods; latest month {latest['month']} recorded {latest['total_revenue']:.2f} across {latest['orders']} orders."
    return f"Returned {len(rows)} analytical rows."


def answer_business_query(
    store: BusinessDataStore,
    question: str,
    use_external_ai: bool = True,
) -> QueryResult:
    """Translate question, validate read-only SQL, execute on SQLite, and summarize results."""
    intent, raw_sql = map_question_to_sql(question)
    safe_sql = validate_read_only_sql(raw_sql)

    with store.connect() as conn:
        db_rows = conn.execute(safe_sql).fetchall()
    rows = [dict(r) for r in db_rows]

    ai_summary = _try_external_ai_narrator(question, rows) if use_external_ai else None
    if ai_summary:
        summary = ai_summary
        mode = "external_ai_api"
    else:
        summary = _build_local_summary(intent, rows)
        mode = "local_analytics"

    return QueryResult(
        question=question.strip(),
        intent=intent,
        sql=safe_sql,
        rows=rows,
        summary=summary,
        ai_mode=mode,
    )
