"""
Optional DB connectors (read-only intent):
- MySQL: information_schema.processlist + EXPLAIN FORMAT=JSON
- PostgreSQL: pg_stat_activity + EXPLAIN (FORMAT JSON)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.config import settings


@dataclass
class SlowQueryInfo:
    id: str
    user: str
    host: str
    db: str | None
    command: str
    time_sec: float
    state: str | None
    info: str | None


def _postgres_conn_kwargs() -> dict[str, Any]:
    return {
        "host": settings.postgres_host,
        "port": settings.postgres_port,
        "user": settings.postgres_user,
        "password": settings.postgres_password or None,
        "dbname": settings.postgres_database,
        "sslmode": settings.postgres_sslmode,
        "connect_timeout": 5,
    }


def fetch_processlist_postgres() -> list[SlowQueryInfo]:
    if not settings.postgres_enabled:
        return []
    try:
        import psycopg2
        import psycopg2.extras

        conn = psycopg2.connect(**_postgres_conn_kwargs())
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT pid,
                           usename AS user_name,
                           COALESCE(client_addr::text, '') AS client_host,
                           datname AS db_name,
                           state AS command,
                           GREATEST(
                               0.0,
                               EXTRACT(EPOCH FROM (clock_timestamp() - query_start))::double precision
                           ) AS time_sec,
                           COALESCE(wait_event_type || ':' || wait_event, '') AS wait_state,
                           query AS info
                    FROM pg_stat_activity
                    WHERE pid <> pg_backend_pid()
                      AND datname IS NOT NULL
                      AND state = 'active'
                      AND query IS NOT NULL
                      AND strpos(lower(query), 'pg_stat_activity') = 0
                    """
                )
                rows = cur.fetchall()
        finally:
            conn.close()
        out: list[SlowQueryInfo] = []
        for r in rows:
            out.append(
                SlowQueryInfo(
                    id=str(r["pid"]),
                    user=str(r["user_name"] or ""),
                    host=str(r["client_host"] or ""),
                    db=r.get("db_name"),
                    command=str(r["command"] or ""),
                    time_sec=float(r["time_sec"] or 0),
                    state=(r.get("wait_state") or None) or None,
                    info=r.get("info"),
                )
            )
        return out
    except Exception:
        return []


def fetch_processlist_mysql() -> list[SlowQueryInfo]:
    if not settings.mysql_enabled:
        return []
    try:
        import pymysql

        conn = pymysql.connect(
            host=settings.mysql_host,
            port=settings.mysql_port,
            user=settings.mysql_user,
            password=settings.mysql_password,
            database=settings.mysql_database or None,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
        )
        with conn.cursor() as cur:
            cur.execute(
                "SELECT ID, USER, HOST, DB, COMMAND, TIME, STATE, INFO "
                "FROM information_schema.processlist WHERE INFO IS NOT NULL"
            )
            rows = cur.fetchall()
        conn.close()
        out: list[SlowQueryInfo] = []
        for r in rows:
            out.append(
                SlowQueryInfo(
                    id=str(r["ID"]),
                    user=str(r["USER"]),
                    host=str(r["HOST"]),
                    db=r.get("DB"),
                    command=str(r["COMMAND"]),
                    time_sec=float(r["TIME"] or 0),
                    state=r.get("STATE"),
                    info=r.get("INFO"),
                )
            )
        return out
    except Exception:
        return []


def fetch_processlist() -> list[SlowQueryInfo]:
    """PostgreSQL takes precedence if both flags were enabled."""
    if settings.postgres_enabled:
        return fetch_processlist_postgres()
    return fetch_processlist_mysql()


def explain_json_postgres(sql: str) -> dict[str, Any] | None:
    if not settings.postgres_enabled or not sql.strip():
        return None
    text = sql.strip().rstrip(";")
    if not text:
        return None
    if text.upper().startswith("EXPLAIN"):
        explain_stmt = text
    else:
        explain_stmt = f"EXPLAIN (FORMAT JSON) {text}"
    try:
        import psycopg2
        import psycopg2.extras

        conn = psycopg2.connect(**_postgres_conn_kwargs())
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(explain_stmt)
                row = cur.fetchone()
        finally:
            conn.close()
        if not row:
            return None
        raw = next(iter(row.values()))
        if isinstance(raw, str):
            parsed = json.loads(raw)
        else:
            parsed = raw
        if isinstance(parsed, list) and parsed:
            return parsed[0] if isinstance(parsed[0], dict) else {"Plan": parsed[0]}
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def explain_json_mysql(sql: str) -> dict[str, Any] | None:
    if not settings.mysql_enabled or not sql.strip():
        return None
    try:
        import pymysql

        conn = pymysql.connect(
            host=settings.mysql_host,
            port=settings.mysql_port,
            user=settings.mysql_user,
            password=settings.mysql_password,
            database=settings.mysql_database or None,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
        )
        with conn.cursor() as cur:
            cur.execute(f"EXPLAIN FORMAT=JSON {sql}")
            row = cur.fetchone()
        conn.close()
        if not row:
            return None
        key = next(iter(row))
        raw = row[key]
        if isinstance(raw, str):
            return json.loads(raw)
        return raw if isinstance(raw, dict) else None
    except Exception:
        return None


def explain_json_for_query(sql: str) -> dict[str, Any] | None:
    if settings.postgres_enabled:
        return explain_json_postgres(sql)
    if settings.mysql_enabled:
        return explain_json_mysql(sql)
    return None


def top_slow_queries(limit: int = 3) -> list[tuple[SlowQueryInfo, dict[str, Any] | None]]:
    plist = fetch_processlist()
    slow = [p for p in plist if p.time_sec >= settings.query_time_threshold_sec and p.info]
    slow.sort(key=lambda x: x.time_sec, reverse=True)
    result: list[tuple[SlowQueryInfo, dict[str, Any] | None]] = []
    for p in slow[:limit]:
        plan = explain_json_for_query(p.info or "")
        result.append((p, plan))
    return result


def active_dbms_for_prescriptions() -> str:
    if settings.postgres_enabled:
        return "postgresql"
    return "mysql"


def demo_query_bundle() -> tuple[str, dict[str, Any]]:
    """Synthetic slow query + plan for UI when no DB is enabled."""
    q = (
        "SELECT * FROM orders o JOIN users u ON o.user_id = u.id "
        "WHERE o.status = 'pending' ORDER BY o.created_at DESC LIMIT 100"
    )
    plan = {
        "query_block": {
            "select_id": 1,
            "cost_info": {"query_cost": "999.00"},
            "table": {
                "table_name": "orders",
                "access_type": "ALL",
                "rows_examined_per_scan": 500000,
                "filtered": "10.00",
                "possible_keys": None,
            },
        },
        "Extra": "Using temporary; Using filesort",
    }
    return q, plan
