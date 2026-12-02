# InsightBridge – Business Data Processing & AI Query Assistant

InsightBridge is a Python software solution that cleans and validates structured business datasets into SQLite, translates natural-language business questions into safe read-only SQL queries, and generates concise analytical summaries through a REST API and CLI.

## Key Features
- **Automated Data Cleaning & Validation**: Validates required columns, strips formatting noise, enforces positive numeric constraints, deduplicates order IDs, and reports rejected rows cleanly.
- **Read-Only SQL Safety Guardrails**: Blocks DDL/DML mutations (`DROP`, `DELETE`, `UPDATE`, `INSERT`, multi-statement queries) before executing against SQLite.
- **AI-Powered Business Summaries**: Supports optional external LLM narrative synthesis (`OPENAI_API_KEY`) with deterministic local analytical summarization.
- **REST API & CLI**: Provides `/api/v1/ingest`, `/api/v1/query`, `/api/v1/schema`, and `/api/v1/health` endpoints alongside a command-line workflow.

## Quick Start
```bash
# Run automated tests
python tests/test_insightbridge.py

# Ingest sample business data and run a query
PYTHONPATH=src python -m insightbridge.cli ingest --csv-file data/sample_sales.csv
PYTHONPATH=src python -m insightbridge.cli query --question "What is total revenue by region?" --no-external-ai
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for system design and API specifications.
