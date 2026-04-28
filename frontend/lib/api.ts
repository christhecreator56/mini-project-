const API = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type TelemetryPoint = {
  ts: number;
  await_ms: number;
  avgqu_sz: number;
  util_pct: number;
  ctx_switches: number;
  page_faults: number;
};

export type WarRoomState = {
  risk_score: number;
  shap: Record<string, number> | null;
  rolling: Record<string, number>;
  offending_query: string | null;
  explain_json: Record<string, unknown> | null;
  prescription: string | null;
  high_risk: boolean;
};

export async function fetchTelemetry(n = 120): Promise<TelemetryPoint[]> {
  const r = await fetch(`${API}/api/telemetry/latest?n=${n}`, { cache: "no-store" });
  if (!r.ok) throw new Error("telemetry failed");
  return r.json();
}

export async function fetchWarRoom(): Promise<WarRoomState | null> {
  const r = await fetch(`${API}/api/war-room`, { cache: "no-store" });
  if (!r.ok) throw new Error("war-room failed");
  return r.json();
}
