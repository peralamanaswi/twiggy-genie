import { useState } from "react";
import type { AIConnectState } from "../types";

interface StackGroup {
  label: string;
  items: { name: string; tip: string }[];
}

const STACK_GROUPS: StackGroup[] = [
  {
    label: "AI Providers (Integrated)",
    items: [
      { name: "Gemini", tip: "Google Gemini — Primary LLM adapter" },
      { name: "Groq", tip: "Groq — Secondary LLM adapter" },
      { name: "OpenRouter", tip: "OpenRouter — Tertiary LLM adapter" },
    ],
  },
  {
    label: "Agent Infrastructure",
    items: [
      { name: "MCP", tip: "Model Context Protocol (Streamable HTTP)" },
      { name: "Genie Autopilot", tip: "Single orchestrator with human approval gate" },
    ],
  },
  {
    label: "Backend & Data",
    items: [
      { name: "Python", tip: "Python 3.12.6" },
      { name: "FastAPI", tip: "Async REST & SSE API" },
      { name: "SQLAlchemy", tip: "Async ORM + Alembic migrations" },
      { name: "Supabase", tip: "Managed PostgreSQL with RLS" },
      { name: "PostgreSQL", tip: "Relational DB (14 tables)" },
    ],
  },
  {
    label: "Frontend",
    items: [
      { name: "React", tip: "React 18 UI" },
      { name: "TypeScript", tip: "Strict static typing" },
      { name: "Vite", tip: "Fast build & dev server" },
    ],
  },
];

export function PoweredBySection({ aiState }: { aiState: AIConnectState | null }) {
  const [expanded, setExpanded] = useState(false);

  const modeNote =
    aiState?.mode === "byok"
      ? `Live BYOK: ${aiState.active_provider}`
      : aiState?.mode === "default"
        ? "Default AI Mode (server keys)"
        : "Demo Mode active (no external API calls)";

  return (
    <section className="powered-by">
      <button type="button" className="section-toggle" onClick={() => setExpanded((v) => !v)}>
        <span style={{ fontSize: "0.73rem", letterSpacing: "0.04em" }}>POWERED BY</span>
        <span>{expanded ? "▾" : "▸"}</span>
      </button>

      {!expanded ? (
        <div className="tech-pills" style={{ marginTop: 6 }}>
          <span className="tech-pill" title="Model Context Protocol">MCP</span>
          <span className="tech-pill" title="FastAPI">FastAPI</span>
          <span className="tech-pill" title="Supabase PostgreSQL">Supabase</span>
          <span className="tech-pill" title="React + TypeScript + Vite">React</span>
          <span className="tech-pill" title="Google Gemini / Groq / OpenRouter adapters (not all connected)">3 LLMs*</span>
        </div>
      ) : (
        <div className="stack" style={{ gap: 6, marginTop: 8 }}>
          {STACK_GROUPS.map((g) => (
            <div key={g.label}>
              <div style={{ fontSize: "0.66rem", fontWeight: 700, color: "var(--text-muted)", marginBottom: 3 }}>
                {g.label}
              </div>
              <div className="tech-pills">
                {g.items.map((item) => (
                  <span key={item.name} className="tech-pill" title={item.tip}>
                    {item.name}
                  </span>
                ))}
              </div>
            </div>
          ))}
          <div style={{ fontSize: "0.65rem", color: "var(--text-muted)", lineHeight: 1.35 }}>
            *Providers listed are integrated adapters, not all connected. Current: {modeNote}.
          </div>
        </div>
      )}

      <div className="india-ai-tag">India AI Open 2026</div>
    </section>
  );
}
