import { motion } from "framer-motion";
import { ArrowRight, KeyRound, Layers, Sparkles } from "lucide-react";

const PROVIDERS = [
  {
    rank: "PRIMARY",
    name: "Google Gemini",
    model: "gemini-3.5-flash-lite",
    note: "First-choice orchestrator with multi-turn thought-signature preservation.",
    primary: true,
  },
  {
    rank: "SECONDARY FALLBACK",
    name: "Groq",
    model: "openai/gpt-oss-120b",
    note: "Ultra-fast automatic failover on rate limits, timeouts, or outages.",
    primary: false,
  },
  {
    rank: "TERTIARY FALLBACK",
    name: "OpenRouter",
    model: "nvidia/nemotron-3.5-lightning:free",
    note: "Free-tier ($0) safety net keeping conversations & tools running.",
    primary: false,
  },
];

const STACK = [
  "Model Context Protocol (Streamable HTTP)",
  "FastAPI",
  "Supabase PostgreSQL + RLS",
  "React + TypeScript + Vite",
  "Bring Your Own Key (BYOK)",
];

export function AIArchitectureSection() {
  return (
    <section id="ai-tech" className="tg-section">
      <div className="tg-container">
        <div style={{ textAlign: "center", maxWidth: 680, margin: "0 auto" }}>
          <span className="tg-eyebrow">
            <Sparkles size={14} /> Multi-Provider Architecture
          </span>
          <h2 className="tg-display" style={{ fontSize: "clamp(2rem, 4vw, 3.2rem)", marginTop: 14 }}>
            Three AI engines. <span className="tg-accent-text">One Genie.</span>
          </h2>
          <p className="tg-lead" style={{ margin: "12px auto 0" }}>
            One provider answers each request. On rate limits, timeouts, or outages, Genie switches
            automatically in sequence while preserving history, tool outputs, and safety rules — never
            switching to bypass a guardrail rejection.
          </p>
        </div>

        <div className="tg-arch-flow">
          {PROVIDERS.map((p, idx) => (
            <div key={p.name} style={{ display: "contents" }}>
              <motion.div
                className={`tg-provider-card ${p.primary ? "primary" : ""}`}
                initial={{ opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.5, delay: idx * 0.1 }}
              >
                <div style={{ fontSize: "0.7rem", fontWeight: 700, letterSpacing: "0.1em", color: p.primary ? "#FFB347" : "#9C9086" }}>
                  {p.rank}
                </div>
                <div style={{ fontFamily: "var(--tg-font-display)", fontSize: "1.3rem", fontWeight: 700, marginTop: 6 }}>
                  {p.name}
                </div>
                <code style={{ display: "inline-block", marginTop: 6, fontSize: "0.76rem", padding: "3px 8px", borderRadius: 6, background: "#1D1917", color: "#FFB347" }}>
                  {p.model}
                </code>
                <p style={{ fontSize: "0.84rem", color: "#B6AAA0", margin: "10px 0 0", lineHeight: 1.5 }}>
                  {p.note}
                </p>
              </motion.div>
              {idx < PROVIDERS.length - 1 && (
                <motion.div
                  className="tg-arch-arrow"
                  animate={{ x: [0, 4, 0] }}
                  transition={{ duration: 1.8, repeat: Infinity }}
                  style={{ color: "#FF6B35" }}
                  aria-hidden="true"
                >
                  <ArrowRight size={22} />
                </motion.div>
              )}
            </div>
          ))}
        </div>

        <div
          className="tg-glass-card"
          style={{
            marginTop: 22,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 14,
            flexWrap: "wrap",
            padding: "16px 24px",
            textAlign: "center",
          }}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "#FFB347", fontWeight: 600, fontSize: "0.88rem" }}>
            <Layers size={16} /> Unified Genie Orchestrator → 11 Authenticated MCP Tools (/mcp)
          </span>
          <span style={{ color: "#4E4640" }}>|</span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "#B6AAA0", fontSize: "0.85rem" }}>
            <KeyRound size={15} color="#FF6B35" /> Ephemeral Session BYOK &amp; Key-Free Demo Mode Supported
          </span>
        </div>

        <div className="tg-tech-strip">
          {STACK.map((item) => (
            <span key={item} className="tg-tech-chip">
              {item}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}
