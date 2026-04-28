"""
OS telemetry: prefer Linux `iostat -x 1 2` when available; otherwise synthetic demo stream.
Aggregates 1s samples into 1m and 5m rolling windows; optionally pushes to Redis.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

import numpy as np

from app.config import settings

try:
    import redis

    _redis_ok = True
except ImportError:
    _redis_ok = False


@dataclass
class TelemetrySample:
    ts: float
    await_ms: float
    avgqu_sz: float
    util_pct: float
    ctx_switches: float = 0.0
    page_faults: float = 0.0

    def to_feature_dict(self) -> dict[str, float]:
        return {
            "await_ms": self.await_ms,
            "avgqu_sz": self.avgqu_sz,
            "util_pct": self.util_pct,
            "ctx_switches": self.ctx_switches,
            "page_faults": self.page_faults,
        }


class TelemetryStore:
    """In-memory ring buffers + optional Redis list for recent raw samples."""

    def __init__(self, maxlen: int = 3600) -> None:
        self._lock = Lock()
        self._raw: deque[TelemetrySample] = deque(maxlen=maxlen)
        self._redis: Any = None
        if settings.use_redis and _redis_ok:
            try:
                self._redis = redis.from_url(settings.redis_url, decode_responses=True)
                self._redis.ping()
            except Exception:
                self._redis = None

    def append(self, s: TelemetrySample) -> None:
        with self._lock:
            self._raw.append(s)
        if self._redis:
            try:
                key = "io:telemetry:raw"
                payload = (
                    f"{s.ts}|{s.await_ms}|{s.avgqu_sz}|{s.util_pct}|"
                    f"{s.ctx_switches}|{s.page_faults}"
                )
                self._redis.lpush(key, payload)
                self._redis.ltrim(key, 0, 3599)
            except Exception:
                pass

    def recent(self, n: int = 300) -> list[TelemetrySample]:
        with self._lock:
            return list(self._raw)[-n:]

    def rolling_features(self) -> dict[str, float]:
        """Last 60s → 1m window; last 300s → 5m proxy (5 one-minute buckets averaged)."""
        with self._lock:
            arr = list(self._raw)
        if not arr:
            return {
                "await_ms_1m": 0.0,
                "avgqu_sz_1m": 0.0,
                "util_pct_1m": 0.0,
                "ctx_switches_1m": 0.0,
                "page_faults_1m": 0.0,
                "await_ms_5m": 0.0,
                "avgqu_sz_5m": 0.0,
                "util_pct_5m": 0.0,
            }
        now = arr[-1].ts
        w1 = [s for s in arr if now - s.ts <= 60]
        w5 = [s for s in arr if now - s.ts <= 300]
        if not w1:
            w1 = arr[-1:]
        if not w5:
            w5 = arr

        def mean_attr(samples: list[TelemetrySample], attr: str) -> float:
            return float(np.mean([getattr(x, attr) for x in samples]))

        return {
            "await_ms_1m": mean_attr(w1, "await_ms"),
            "avgqu_sz_1m": mean_attr(w1, "avgqu_sz"),
            "util_pct_1m": mean_attr(w1, "util_pct"),
            "ctx_switches_1m": mean_attr(w1, "ctx_switches"),
            "page_faults_1m": mean_attr(w1, "page_faults"),
            "await_ms_5m": mean_attr(w5, "await_ms"),
            "avgqu_sz_5m": mean_attr(w5, "avgqu_sz"),
            "util_pct_5m": mean_attr(w5, "util_pct"),
        }


_store = TelemetryStore()
_demo_phase = 0.0


def _parse_iostat_line(line: str) -> TelemetrySample | None:
    # Typical: sda 0.00 0.00 ... await aqu-sz %util
    parts = line.split()
    if len(parts) < 14:
        return None
    try:
        await_ms = float(parts[5])
        avgqu_sz = float(parts[8])
        util_pct = float(parts[13])
    except (ValueError, IndexError):
        return None
    return TelemetrySample(
        ts=time.time(),
        await_ms=await_ms,
        avgqu_sz=avgqu_sz,
        util_pct=util_pct,
        ctx_switches=0.0,
        page_faults=0.0,
    )


def capture_from_iostat() -> TelemetrySample | None:
    if not shutil.which("iostat"):
        return None
    try:
        out = subprocess.run(
            ["iostat", "-x", "1", "2"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if out.returncode != 0 or not out.stdout:
            return None
        lines = out.stdout.strip().splitlines()
        for line in reversed(lines):
            if re.match(r"^\s*\w+\s", line) and "Device" not in line and "avg-cpu" not in line:
                sample = _parse_iostat_line(line)
                if sample:
                    return sample
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None
    return None


def capture_synthetic() -> TelemetrySample:
    """Deterministic-ish demo signal: occasional spikes for ML demo."""
    global _demo_phase
    _demo_phase += 0.08
    base_await = 8 + 4 * np.sin(_demo_phase)
    spike = max(0.0, 120 * np.exp(-((_demo_phase % 12.0) - 6) ** 2))
    await_ms = float(base_await + spike + np.random.randn() * 2)
    avgqu_sz = float(0.5 + spike / 40 + abs(np.random.randn()) * 0.3)
    util_pct = float(min(99.9, 15 + spike / 3 + np.random.rand() * 10))
    ctx = float(5000 + np.random.randn() * 200 + spike * 5)
    pf = float(200 + np.random.randn() * 30 + spike * 0.5)
    return TelemetrySample(
        ts=time.time(),
        await_ms=max(0.0, await_ms),
        avgqu_sz=max(0.0, avgqu_sz),
        util_pct=max(0.0, util_pct),
        ctx_switches=max(0.0, ctx),
        page_faults=max(0.0, pf),
    )


def capture_once() -> TelemetrySample:
    s = capture_from_iostat()
    if s is None:
        s = capture_synthetic()
    _store.append(s)
    return s


def get_store() -> TelemetryStore:
    return _store
