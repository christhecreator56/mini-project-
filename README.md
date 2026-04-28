# Prescriptive I/O Performance Analyzer

End-to-end stack: Python **FastAPI** backend (synthetic or `iostat` telemetry, **XGBoost** risk, **SHAP**, optional **PostgreSQL** or **MySQL** for live sessions + `EXPLAIN` JSON, rule-based prescriptions per `rules.md`) and **Next.js** brutalist **War Room** UI.

## Quick start

### Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Windows / no `iostat`:** telemetry uses a built-in synthetic spike generator.
- **Linux:** install `sysstat` for real `iostat -x` samples.
- Copy `.env.example` to `.env`.
  - **PostgreSQL:** set `POSTGRES_ENABLED=true` and `POSTGRES_*` credentials. The backend reads **`pg_stat_activity`** (active backends, duration from `query_start`) and runs **`EXPLAIN (FORMAT JSON)`** on slow queries. Use a read-only user with `SELECT` on your schema; monitoring role `pg_read_all_stats` (or superuser) is required for `pg_stat_activity` on all databases.
  - **MySQL:** set `MYSQL_ENABLED=true` and `MYSQL_*`. If both DB flags were on, PostgreSQL is used first.

Retrain the bundled XGBoost model: set `IO_ANALYZER_RETRAIN=1` once, or delete `backend/data/io_risk_xgb.joblib`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). Set `NEXT_PUBLIC_API_URL` if the API is not on `http://127.0.0.1:8000`.

## API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Liveness |
| GET | `/api/telemetry/latest?n=120` | Recent samples |
| GET | `/api/war-room` | Risk, SHAP, query, plan, prescription |
| POST | `/api/prescribe` | Body: `shap`, `explain_json`, `query`, `dbms` |

## Prescriptive rules

Runtime logic follows `rules.md`: no prescription without SHAP + JSON plan; output sections **[DIAGNOSIS]**, **[PRESCRIPTION]**, **[CODE]**, **[PROJECTED IMPACT]**; scenarios A/B/C from `prd.md` (full scan → index, filesort/temp → composite index, deep OFFSET → keyset pagination).
