"use client";

import { useEffect, useMemo, useState } from "react";
import type { TelemetryPoint, WarRoomState } from "@/lib/api";
import { fetchTelemetry, fetchWarRoom } from "@/lib/api";

function Sparkline({ points, keyName }: { points: TelemetryPoint[]; keyName: keyof TelemetryPoint }) {
  const w = 640;
  const h = 140;
  const pad = 8;
  const vals = points.map((p) => Number(p[keyName]) || 0);
  const max = Math.max(1e-6, ...vals);
  const path = useMemo(() => {
    if (!points.length) return "";
    return points
      .map((p, i) => {
        const x = pad + (i / Math.max(1, points.length - 1)) * (w - pad * 2);
        const v = Number(p[keyName]) || 0;
        const y = h - pad - (v / max) * (h - pad * 2);
        return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }, [points, keyName, max]);

  return (
    <svg width="100%" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" style={{ display: "block" }}>
      <rect x="0" y="0" width={w} height={h} fill="#121214" stroke="#2a2a2e" />
      <path d={path} fill="none" stroke="#00ffb7" strokeWidth="1.5" />
    </svg>
  );
}

export default function Home() {
  const [telemetry, setTelemetry] = useState<TelemetryPoint[]>([]);
  const [war, setWar] = useState<WarRoomState | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const [t, w] = await Promise.all([fetchTelemetry(180), fetchWarRoom()]);
        if (!alive) return;
        setTelemetry(t);
        setWar(w);
        setErr(null);
      } catch (e) {
        if (!alive) return;
        setErr(e instanceof Error ? e.message : "poll error");
      }
    };
    tick();
    const id = setInterval(tick, 1500);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  const riskPct = war ? Math.round(war.risk_score * 1000) / 10 : 0;

  return (
    <main style={{ maxWidth: 1200, margin: "0 auto", padding: "24px 20px 48px" }}>
      <header
        style={{
          borderBottom: "3px solid #f2f2f0",
          paddingBottom: 16,
          marginBottom: 28,
        }}
      >
        <h1 style={{ margin: 0, fontSize: 28, letterSpacing: "-0.02em", fontWeight: 700 }}>
          PREScriptive I/O ANALYZER
        </h1>
        <p style={{ margin: "10px 0 0", color: "#6b6b6b", fontSize: 13 }}>
          Live telemetry · XGBoost risk · SHAP · EXPLAIN JSON · Rule engine
        </p>
      </header>

      {err && (
        <div
          style={{
            border: "2px solid #ff3b3b",
            padding: 12,
            marginBottom: 20,
            background: "#1a0a0a",
            color: "#ff9b9b",
          }}
        >
          BACKEND UNREACHABLE: {err} — start API:{" "}
          <code style={{ color: "#00ffb7" }}>cd backend && uvicorn app.main:app --reload</code>
        </div>
      )}

      <section style={{ marginBottom: 36 }}>
        <h2 style={{ fontSize: 12, letterSpacing: "0.2em", color: "#6b6b6b", margin: "0 0 12px" }}>
          TELEMETRY CANVAS
        </h2>
        <div style={{ display: "grid", gap: 16, gridTemplateColumns: "1fr" }}>
          <div style={{ border: "1px solid #2a2a2e", padding: 12, background: "#0a0a0b" }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
              <span>QUEUE (avgqu-sz)</span>
              <span style={{ color: "#00ffb7" }}>
                {telemetry.length ? telemetry[telemetry.length - 1].avgqu_sz.toFixed(2) : "—"}
              </span>
            </div>
            <Sparkline points={telemetry} keyName="avgqu_sz" />
          </div>
          <div style={{ border: "1px solid #2a2a2e", padding: 12, background: "#0a0a0b" }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
              <span>AWAIT (ms)</span>
              <span style={{ color: "#00ffb7" }}>
                {telemetry.length ? telemetry[telemetry.length - 1].await_ms.toFixed(1) : "—"}
              </span>
            </div>
            <Sparkline points={telemetry} keyName="await_ms" />
          </div>
          <div style={{ border: "1px solid #2a2a2e", padding: 12, background: "#0a0a0b" }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
              <span>% UTIL</span>
              <span style={{ color: "#00ffb7" }}>
                {telemetry.length ? telemetry[telemetry.length - 1].util_pct.toFixed(1) : "—"}
              </span>
            </div>
            <Sparkline points={telemetry} keyName="util_pct" />
          </div>
        </div>
      </section>

      <section>
        <h2 style={{ fontSize: 12, letterSpacing: "0.2em", color: "#6b6b6b", margin: "0 0 12px" }}>
          WAR ROOM
        </h2>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 16,
            border: war?.high_risk ? "3px solid #ff3b3b" : "1px solid #2a2a2e",
            padding: 16,
            background: war?.high_risk ? "#140808" : "#121214",
          }}
        >
          <div>
            <div style={{ color: "#6b6b6b", fontSize: 11, marginBottom: 6 }}>RISK SCORE</div>
            <div style={{ fontSize: 42, fontWeight: 700, color: war?.high_risk ? "#ff3b3b" : "#f2f2f0" }}>
              {war ? `${riskPct}%` : "—"}
            </div>
            <div style={{ marginTop: 12, fontSize: 11, color: "#6b6b6b" }}>ROLLING (1m / 5m)</div>
            <pre
              style={{
                margin: "8px 0 0",
                fontSize: 11,
                color: "#a8a8a8",
                whiteSpace: "pre-wrap",
                wordBreak: "break-all",
              }}
            >
              {war ? JSON.stringify(war.rolling, null, 2) : "{}"}
            </pre>
          </div>
          <div>
            <div style={{ color: "#6b6b6b", fontSize: 11, marginBottom: 6 }}>SHAP (TOP DRIVERS)</div>
            {war?.shap ? (
              <ul style={{ margin: 0, paddingLeft: 18, color: "#f2f2f0" }}>
                {Object.entries(war.shap)
                  .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
                  .slice(0, 5)
                  .map(([k, v]) => (
                    <li key={k}>
                      {k}: <span style={{ color: "#00ffb7" }}>{v.toFixed(4)}</span>
                    </li>
                  ))}
              </ul>
            ) : (
              <span style={{ color: "#6b6b6b" }}>No SHAP until risk exceeds threshold.</span>
            )}
          </div>
          <div style={{ gridColumn: "1 / -1", borderTop: "1px solid #2a2a2e", paddingTop: 12 }}>
            <div style={{ color: "#6b6b6b", fontSize: 11, marginBottom: 6 }}>OFFENDING QUERY</div>
            <pre
              style={{
                margin: 0,
                padding: 12,
                background: "#0a0a0b",
                border: "1px solid #2a2a2e",
                fontSize: 12,
                whiteSpace: "pre-wrap",
                wordBreak: "break-all",
                maxHeight: 160,
                overflow: "auto",
              }}
            >
              {war?.offending_query ?? "—"}
            </pre>
          </div>
          <div style={{ gridColumn: "1 / -1" }}>
            <div style={{ color: "#6b6b6b", fontSize: 11, marginBottom: 6 }}>EXPLAIN (JSON)</div>
            <pre
              style={{
                margin: 0,
                padding: 12,
                background: "#0a0a0b",
                border: "1px solid #2a2a2e",
                fontSize: 11,
                whiteSpace: "pre-wrap",
                maxHeight: 200,
                overflow: "auto",
              }}
            >
              {war?.explain_json ? JSON.stringify(war.explain_json, null, 2) : "—"}
            </pre>
          </div>
          <div style={{ gridColumn: "1 / -1" }}>
            <div style={{ color: "#6b6b6b", fontSize: 11, marginBottom: 6 }}>PRESCRIPTION</div>
            <pre
              style={{
                margin: 0,
                padding: 12,
                background: "#0a0a0b",
                border: "1px solid #00ffb7",
                fontSize: 12,
                whiteSpace: "pre-wrap",
                color: "#f2f2f0",
              }}
            >
              {war?.prescription ?? "—"}
            </pre>
          </div>
        </div>
      </section>
    </main>
  );
}
