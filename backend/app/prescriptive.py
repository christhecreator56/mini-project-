"""
Rule engine: Scenario A (full scan), B (filesort/temp), C (OFFSET pagination).
Enforces rules.md: zero-guessing, scope, optimal fixes, output format.
"""

from __future__ import annotations

import json
import re
from typing import Any


def insufficient_telemetry() -> str:
    return (
        "ERROR: Insufficient telemetry. Require SHAP bottleneck classification "
        "and JSON execution plan."
    )


def _top_shap_name(shap_vals: dict[str, float] | None) -> str | None:
    if not shap_vals:
        return None
    return max(shap_vals.items(), key=lambda x: abs(x[1]))[0]


def _explain_has(explain: dict[str, Any], *needles: str) -> bool:
    blob = json.dumps(explain, default=str, separators=(",", ":")).lower()
    return all(n.lower() in blob for n in needles)


def _walk_plan(obj: Any) -> tuple[bool, bool]:
    """Returns (has_full_scan, has_filesort_or_temp). MySQL + PostgreSQL EXPLAIN JSON shapes."""
    fs = False
    scan = False
    if isinstance(obj, dict):
        at = str(obj.get("access_type", obj.get("type", ""))).lower()
        if at == "all":
            scan = True
        node_type = str(obj.get("Node Type", "")).lower()
        if node_type == "seq scan":
            scan = True
        extra = str(obj.get("Extra", "")).lower()
        if "filesort" in extra or "temporary" in extra:
            fs = True
        sort_method = str(obj.get("Sort Method", "")).lower()
        if "external" in sort_method or "disk" in sort_method:
            fs = True
        if node_type == "sort" and obj.get("Sort Space Type") == "Disk":
            fs = True
        for v in obj.values():
            s, f = _walk_plan(v)
            scan = scan or s
            fs = fs or f
    elif isinstance(obj, list):
        for v in obj:
            s, f = _walk_plan(v)
            scan = scan or s
            fs = fs or f
    return scan, fs


def _is_full_scan(explain: dict[str, Any]) -> bool:
    scan, _ = _walk_plan(explain)
    if scan:
        return True
    blob = json.dumps(explain, default=str, separators=(",", ":")).lower()
    return "fulltablescan" in blob.replace(" ", "") or '"access_type":"all"' in blob


def _has_filesort_or_temp(explain: dict[str, Any]) -> bool:
    _, fs = _walk_plan(explain)
    if fs:
        return True
    blob = json.dumps(explain, default=str, separators=(",", ":")).lower()
    return "filesort" in blob or "temporary" in blob or "usingfilesort" in blob.replace(" ", "")


def _large_offset(query: str) -> bool:
    m = re.search(r"limit\s+(\d+)\s*,\s*\d+", query, re.I)
    if m and int(m.group(1)) >= 1000:
        return True
    m2 = re.search(r"offset\s+(\d+)", query, re.I)
    return bool(m2 and int(m2.group(1)) >= 1000)


def _where_columns(query: str) -> list[str]:
    m = re.search(r"where\s+(.+?)(?:\s+order\s+by|\s+group\s+by|\s+limit|$)", query, re.I | re.S)
    if not m:
        return []
    frag = m.group(1)
    cols: list[str] = []
    for part in re.split(r"\s+and\s+|\s+or\s+", frag, flags=re.I):
        cm = re.match(r"^\s*([a-zA-Z_][\w.]*)\s*[=<>!]", part.strip())
        if cm:
            cols.append(cm.group(1).split(".")[-1])
    return cols


def _order_by_columns(query: str) -> list[str]:
    m = re.search(r"order\s+by\s+([^;]+?)(?:\s+limit|\s*$)", query, re.I | re.S)
    if not m:
        return []
    raw = m.group(1).strip()
    out: list[str] = []
    for chunk in raw.split(","):
        c = chunk.strip().split()[0].strip()
        if c:
            out.append(c.split(".")[-1])
    return out


def prescribe(
    shap_vals: dict[str, float] | None,
    explain_json: dict[str, Any] | None,
    query: str,
    dbms: str = "mysql",
) -> str:
    """
    Returns brutalist formatted diagnosis per rules.md, or ERROR line.
    """
    if not shap_vals or not explain_json:
        return insufficient_telemetry()

    top = _top_shap_name(shap_vals)
    q = (query or "").strip()
    if not q:
        return insufficient_telemetry()

    # Scenario C: high random I/O proxy + large OFFSET
    if top in ("await_ms_1m", "util_pct_1m", "ctx_switches_1m") and _large_offset(q):
        return (
            "[DIAGNOSIS]: High random I/O latency correlates with deep offset pagination "
            f"({top} SHAP driver) forcing large seek-and-skip work.\n\n"
            "[PRESCRIPTION]: Replace OFFSET pagination with keyset (cursor) pagination on an "
            "indexed monotonic key.\n\n"
            "[CODE]: -- Application: fetch next page with WHERE id > :last_id ORDER BY id "
            "ASC LIMIT :page_size; -- Index: CREATE INDEX idx_primary_seek ON your_table (id);\n\n"
            "[PROJECTED IMPACT]: Reduces page fetch from O(offset) to O(page_size) indexed seeks."
        )

    # Scenario A: sequential / queue + full scan
    if (
        top in ("avgqu_sz_1m", "await_ms_1m", "util_pct_1m", "page_faults_1m")
        and _is_full_scan(explain_json)
    ):
        cols = _where_columns(q)
        idx_cols = ", ".join(cols[:3]) if cols else "filter_column"
        tbl_m = re.search(r"from\s+`?(\w+)`?", q, re.I)
        table = tbl_m.group(1) if tbl_m else "your_table"
        if dbms.lower() == "postgresql":
            code = f'CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_{table}_filter ON "{table}" ({idx_cols});'
        else:
            code = f"CREATE INDEX idx_{table}_filter ON {table} ({idx_cols});"
        return (
            f"[DIAGNOSIS]: Elevated {top} with full table scan (type ALL) indicates O(N) "
            "sequential reads dominating disk service time.\n\n"
            "[PRESCRIPTION]: Add a B-Tree index on filtered predicates to convert probe to O(log N).\n\n"
            f"[CODE]: {code}\n\n"
            "[PROJECTED IMPACT]: Eliminates full scan; seeks via B-Tree reduce bytes read per query."
        )

    # Scenario B: temp / filesort
    if top in ("page_faults_1m", "avgqu_sz_1m", "await_ms_1m") and _has_filesort_or_temp(
        explain_json
    ):
        w = _where_columns(q)
        o = _order_by_columns(q)
        composite = ", ".join(dict.fromkeys(w + o))  # preserve order, unique
        if not composite:
            composite = "join_key, sort_column"
        tbl_m = re.search(r"from\s+`?(\w+)`?", q, re.I)
        table = tbl_m.group(1) if tbl_m else "your_table"
        if dbms.lower() == "postgresql":
            code = f'CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_{table}_cover_sort ON "{table}" ({composite});'
        else:
            code = f"CREATE INDEX idx_{table}_cover_sort ON {table} ({composite});"
        return (
            f"[DIAGNOSIS]: Disk-backed sort/temporary structures align with SHAP emphasis on "
            f"{top} and EXPLAIN filesort/temporary paths.\n\n"
            "[PRESCRIPTION]: Composite index covering WHERE + ORDER BY to enable index-ordered "
            "retrieval and avoid on-disk sort.\n\n"
            f"[CODE]: {code}\n\n"
            "[PROJECTED IMPACT]: Removes filesort spill; sort becomes index-order walk."
        )

    # Fallback: still data-grounded
    return (
        f"[DIAGNOSIS]: Primary SHAP driver `{top}` with provided plan does not match "
        "standard Scenario A/B/C templates; manual plan review advised.\n\n"
        "[PRESCRIPTION]: Align indexes with highest-cost plan nodes shown in EXPLAIN JSON.\n\n"
        "[CODE]: /* Review JSON plan cost estimates and add targeted BTREE indexes on join "
        "and filter keys. */\n\n"
        "[PROJECTED IMPACT]: Depends on plan shape; expect proportional reduction in examined rows."
    )
