"""
FastAPI: telemetry tick, risk+SHAP, DBMS correlation, prescriptive output.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.config import settings
from app import dbms as dbms_mod
from app import ml_engine
from app import prescriptive
from app.telemetry import capture_once, get_store


class TelemetryPoint(BaseModel):
    ts: float
    await_ms: float
    avgqu_sz: float
    util_pct: float
    ctx_switches: float = 0.0
    page_faults: float = 0.0


class WarRoomState(BaseModel):
    risk_score: float
    shap: dict[str, float] | None = None
    rolling: dict[str, float] = Field(default_factory=dict)
    offending_query: str | None = None
    explain_json: dict[str, Any] | None = None
    prescription: str | None = None
    high_risk: bool = False


_latest: WarRoomState | None = None
_lock = asyncio.Lock()


async def telemetry_loop() -> None:
    global _latest
    while True:
        sample = await asyncio.to_thread(capture_once)
        store = get_store()
        rolling = store.rolling_features()
        risk, shap_vals = await asyncio.to_thread(
            ml_engine.predict_risk, rolling, settings.risk_threshold
        )
        high = risk >= settings.risk_threshold
        offending = None
        explain: dict[str, Any] | None = None
        prescription_text: str | None = None

        if high and shap_vals:
            if settings.mysql_enabled or settings.postgres_enabled:
                topq = dbms_mod.top_slow_queries(3)
                if topq:
                    p0, plan0 = topq[0]
                    offending = p0.info
                    explain = plan0
            if not offending or explain is None:
                demo_q, demo_plan = dbms_mod.demo_query_bundle()
                offending = offending or demo_q
                explain = explain if explain is not None else demo_plan
            prescription_text = prescriptive.prescribe(
                shap_vals,
                explain,
                offending or "",
                dbms_mod.active_dbms_for_prescriptions(),
            )
        elif high:
            prescription_text = insufficient_fallback()

        async with _lock:
            _latest = WarRoomState(
                risk_score=risk,
                shap=shap_vals,
                rolling=rolling,
                offending_query=offending,
                explain_json=explain,
                prescription=prescription_text,
                high_risk=high,
            )
        await asyncio.sleep(settings.telemetry_interval_sec)


def insufficient_fallback() -> str:
    return prescriptive.insufficient_telemetry()


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(telemetry_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Prescriptive I/O Performance Analyzer", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "postgres_live_queries": settings.postgres_enabled,
        "mysql_live_queries": settings.mysql_enabled,
    }


@app.get("/api/telemetry/latest", response_model=list[TelemetryPoint])
def telemetry_latest(n: int = 120) -> list[TelemetryPoint]:
    samples = get_store().recent(n)
    return [
        TelemetryPoint(
            ts=s.ts,
            await_ms=s.await_ms,
            avgqu_sz=s.avgqu_sz,
            util_pct=s.util_pct,
            ctx_switches=s.ctx_switches,
            page_faults=s.page_faults,
        )
        for s in samples
    ]


@app.get("/api/war-room", response_model=WarRoomState | None)
async def war_room() -> WarRoomState | None:
    async with _lock:
        return _latest


@app.post("/api/telemetry/tick")
async def manual_tick() -> WarRoomState | None:
    await asyncio.to_thread(capture_once)
    async with _lock:
        return _latest


class PrescribeBody(BaseModel):
    shap: dict[str, float]
    explain_json: dict[str, Any]
    query: str
    dbms: str = "mysql"


@app.post("/api/prescribe")
def prescribe_endpoint(body: PrescribeBody) -> dict[str, str]:
    text = prescriptive.prescribe(body.shap, body.explain_json, body.query, body.dbms)
    return {"output": text}
