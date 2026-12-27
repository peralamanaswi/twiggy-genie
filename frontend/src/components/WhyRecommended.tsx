import { useState } from "react";
import type { ExplanationData } from "../types";

export function WhyRecommended({
  explanation,
  defaultOpen = false,
}: {
  explanation?: ExplanationData | null;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  if (!explanation) return null;

  return (
    <div style={{ marginTop: 6, borderTop: "1px dashed var(--border)", paddingTop: 6 }}>
      <button
        type="button"
        className="btn btn-sm btn-ghost"
        style={{ padding: "2px 6px", fontSize: "0.76rem", color: "var(--accent-strong)" }}
        onClick={() => setOpen((v) => !v)}
      >
        {open ? "▾" : "▸"} Why Genie recommended this · <span className="muted" style={{ fontSize: "0.74rem" }}>{explanation.summary}</span>
      </button>
      {open && (
        <div className="stack" style={{ gap: 6, marginTop: 6, fontSize: "0.76rem", padding: "8px 10px", borderRadius: 8, background: "var(--bg-muted)" }}>
          {explanation.verified_facts.length > 0 && (
            <div>
              <strong>Verified dataset facts</strong>
              <ul style={{ margin: "2px 0 0 16px", padding: 0 }}>
                {explanation.verified_facts.map((f, i) => <li key={i}>{f}</li>)}
              </ul>
            </div>
          )}
          {explanation.calculations.length > 0 && (
            <div>
              <strong>Deterministic calculations</strong>
              <ul style={{ margin: "2px 0 0 16px", padding: 0 }}>
                {explanation.calculations.map((c, i) => <li key={i}>{c}</li>)}
              </ul>
            </div>
          )}
          {explanation.user_preferences.length > 0 && (
            <div>
              <strong>User-approved preferences</strong>
              <ul style={{ margin: "2px 0 0 16px", padding: 0 }}>
                {explanation.user_preferences.map((p, i) => <li key={i}>{p}</li>)}
              </ul>
            </div>
          )}
          {explanation.ranking_factors.length > 0 && (
            <div>
              <strong>Ranking factors</strong>
              <ul style={{ margin: "2px 0 0 16px", padding: 0 }}>
                {explanation.ranking_factors.map((r, i) => <li key={i}>{r}</li>)}
              </ul>
            </div>
          )}
          {explanation.missing_information.length > 0 && (
            <div style={{ color: "var(--warn)" }}>
              <strong>Missing / unavailable data</strong>
              <ul style={{ margin: "2px 0 0 16px", padding: 0 }}>
                {explanation.missing_information.map((m, i) => <li key={i}>{m}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
