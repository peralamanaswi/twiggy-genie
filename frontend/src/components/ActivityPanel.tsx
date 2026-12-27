import type { ActivityEvent, ActivityMetrics } from "../types";

export function ActivityPanel({
  events,
  metrics,
  onRefresh,
}: {
  events: ActivityEvent[];
  metrics?: ActivityMetrics | null;
  onRefresh?: () => void;
}) {
  const fmtMs = (val: number | null | undefined) => (val !== null && val !== undefined ? `${val} ms` : "N/A");

  return (
    <div className="stack">
      <div className="row">
        <div>
          <strong style={{ fontSize: "0.95rem" }}>Agent Activity</strong>
          <div className="muted" style={{ fontSize: "0.78rem" }}>
            Sanitized tool, memory, recovery &amp; provider events (zero tokens or secrets).
          </div>
        </div>
        {onRefresh && (
          <button className="btn btn-sm" onClick={onRefresh}>Refresh</button>
        )}
      </div>

      {metrics && (
        <div className="rec-grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: 8 }}>
          {[
            ["Tool executions", metrics.tool_executions],
            ["Avg tool latency", fmtMs(metrics.avg_tool_duration_ms)],
            ["Guardrail blocks", metrics.guardrail_rejections],
            ["Recovery attempts", metrics.recovery_attempts],
            ["Safe alternatives", metrics.recoveries_with_alternatives],
            ["Budget optimizations", metrics.budget_optimizations],
            ["Avg optimize time", fmtMs(metrics.avg_optimization_duration_ms)],
            ["Comparisons", metrics.comparisons],
            ["Memory reads", metrics.memory_reads],
            ["Provider fallbacks", metrics.provider_fallbacks],
          ].map(([label, val]) => (
            <div key={String(label)} className="card-flat" style={{ padding: 10 }}>
              <div className="muted" style={{ fontSize: "0.72rem" }}>{label}</div>
              <strong style={{ fontSize: "1.05rem" }}>{val}</strong>
            </div>
          ))}
        </div>
      )}

      {events.length === 0 ? (
        <div className="card-flat muted">No agent activity yet. Send a message to Genie Autopilot.</div>
      ) : (
        <div className="stack" style={{ gap: 8 }}>
          {events.map((ev, i) => {
            const p = ev.payload || {};
            const isErr = p.status === "error" || ev.event_type === "error" || p.passed === false;
            const isFb = ev.event_type === "provider_fallback" || ev.event_type === "recovery_initiated";
            return (
              <div key={ev.id || `${ev.request_id}-${i}`} className="card-flat" style={{ padding: 10, fontSize: "0.82rem" }}>
                <div className="row">
                  <strong>{ev.stage}</strong>
                  <span className={`badge ${isErr ? "badge-err" : isFb ? "badge-warn" : "badge-ok"}`}>
                    {ev.event_type}
                  </span>
                </div>
                <div className="muted mt-2" style={{ fontSize: "0.76rem" }}>
                  {p.tool_name && <>Tool: <strong>{p.tool_name}</strong> · </>}
                  {p.duration_ms !== undefined && <>{p.duration_ms} ms · </>}
                  {p.mcp_connect_ms !== undefined && <>MCP session: {p.mcp_connect_ms} ms · </>}
                  {p.provider && <>Provider: <strong>{p.provider}</strong> · </>}
                  {p.fallback_reason && <>Fallback: {p.fallback_reason} · </>}
                  {p.error_code && <>Code: {p.error_code} · </>}
                  {p.category && <>Class: {p.category} · </>}
                  {p.rule && <>Rule: {p.rule} · </>}
                  {ev.created_at && new Date(ev.created_at).toLocaleTimeString()}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
