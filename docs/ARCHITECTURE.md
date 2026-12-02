# InsightBridge – Architecture & API Reference

## Data Flow
1. **Ingestion (`data_loader.py`)**: Accepts CSV text or JSON row arrays, validates required fields, normalizes casing/numbers, deduplicates `order_id`, and upserts into SQLite (`sales_records`).
2. **Query Translation & Guardrails (`query_engine.py`)**: Maps business intents (`revenue_by_region`, `top_products`, `revenue_by_category`, `monthly_trend`, `overall_kpi_summary`) to read-only `SELECT` SQL statements validated against unsafe keywords.
3. **API Layer (`api.py`)**:
   - `GET /api/v1/health` – Service status check
   - `GET /api/v1/schema` – Current row count and column schema
   - `POST /api/v1/ingest` – Bulk CSV/JSON ingestion with validation report
   - `POST /api/v1/query` – Natural-language analytical query & summary
