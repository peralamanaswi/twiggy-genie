import { motion } from "framer-motion";
import {
  Activity,
  Brain,
  Lightbulb,
  MessageSquareText,
  RefreshCw,
  Scale,
  ShieldCheck,
  Wallet,
} from "lucide-react";

const cardAnim = (idx: number) => ({
  initial: { opacity: 0, y: 20 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: true, amount: 0.2 },
  transition: { duration: 0.5, delay: idx * 0.05 },
});

export function FeatureBentoGrid() {
  return (
    <section id="features" className="tg-section">
      <div className="tg-container">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 20, flexWrap: "wrap" }}>
          <div>
            <span className="tg-eyebrow">Implemented Capabilities</span>
            <h2 className="tg-display" style={{ fontSize: "clamp(2rem, 4vw, 3.2rem)", marginTop: 14 }}>
              More than a food delivery app.
            </h2>
            <p className="tg-lead" style={{ marginTop: 10 }}>
              Intelligence in every bite. All previews below are illustrative examples of real P0 &amp; P1 modules.
            </p>
          </div>
        </div>

        <div className="tg-bento">
          {/* 1. Flagship — Genie Autopilot */}
          <motion.div className="tg-bento-card tg-span-6" {...cardAnim(0)}>
            <div>
              <div className="tg-bento-icon"><MessageSquareText size={20} /></div>
              <h3 className="tg-bento-title" style={{ marginTop: 14, fontSize: "1.45rem" }}>Genie Autopilot</h3>
              <p className="tg-bento-desc">
                One intelligent orchestrator turning natural cravings into real authenticated MCP tool
                calls, validated carts, and human-approved simulated orders.
              </p>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 8, padding: 14, borderRadius: 14, background: "rgba(12,12,14,0.6)", border: "1px solid var(--tg-border)" }}>
              {["1. Parse constraints & diet", "2. Call real /mcp tools", "3. Pause for human approval"].map((step, i) => (
                <motion.div
                  key={step}
                  style={{ display: "flex", alignItems: "center", justifyContent: "space-between", fontSize: "0.82rem", color: "#FFF4E6" }}
                  animate={{ opacity: [0.55, 1, 0.55] }}
                  transition={{ duration: 2.8, repeat: Infinity, delay: i * 0.6 }}
                >
                  <span>{step}</span>
                  <span style={{ color: "#FFB347", fontSize: "0.72rem" }}>MCP</span>
                </motion.div>
              ))}
            </div>
          </motion.div>

          {/* 2. Genie Memory */}
          <motion.div className="tg-bento-card tg-span-6" {...cardAnim(1)}>
            <div>
              <div className="tg-bento-icon"><Brain size={20} /></div>
              <h3 className="tg-bento-title" style={{ marginTop: 14 }}>Genie Memory</h3>
              <p className="tg-bento-desc">
                Remembers user-approved cuisines, spice levels, and dislikes with full RLS privacy —
                never overriding mandatory diet or allergy safety rules.
              </p>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              {["Favorite cuisine", "Preferred spice", "Disliked terms", "Toggle off anytime"].map((chip, i) => (
                <motion.span
                  key={chip}
                  style={{
                    padding: "6px 12px",
                    borderRadius: 999,
                    fontSize: "0.78rem",
                    background: "rgba(255, 107, 53, 0.12)",
                    border: "1px solid var(--tg-border-warm)",
                    color: "#FFB347",
                  }}
                  whileHover={{ scale: 1.05 }}
                  animate={{ y: [0, -3, 0] }}
                  transition={{ duration: 4, repeat: Infinity, delay: i * 0.35 }}
                >
                  {chip}
                </motion.span>
              ))}
            </div>
          </motion.div>

          {/* 3. AI Budget Optimizer */}
          <motion.div className="tg-bento-card tg-span-4" {...cardAnim(2)}>
            <div>
              <div className="tg-bento-icon"><Wallet size={20} /></div>
              <h3 className="tg-bento-title" style={{ marginTop: 14 }}>AI Budget Optimizer</h3>
              <p className="tg-bento-desc">
                Deterministic bounded search finds safe single-restaurant meal combos strictly within
                your exact INR budget — zero invented fees or discounts.
              </p>
            </div>
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.76rem", color: "#B6AAA0", marginBottom: 6 }}>
                <span>Illustrative cap</span>
                <strong style={{ color: "#FFB347" }}>≤ Budget</strong>
              </div>
              <div style={{ height: 8, borderRadius: 999, background: "#242428", overflow: "hidden" }}>
                <motion.div
                  style={{ height: "100%", borderRadius: 999, background: "linear-gradient(90deg, #FF6B35, #FFB347)" }}
                  initial={{ width: "22%" }}
                  whileInView={{ width: "78%" }}
                  viewport={{ once: true }}
                  transition={{ duration: 1.1, ease: "easeOut" }}
                />
              </div>
            </div>
          </motion.div>

          {/* 4. Genie Recovery */}
          <motion.div className="tg-bento-card tg-span-4" {...cardAnim(3)}>
            <div>
              <div className="tg-bento-icon"><RefreshCw size={20} /></div>
              <h3 className="tg-bento-title" style={{ marginTop: 14 }}>Genie Recovery</h3>
              <p className="tg-bento-desc">
                Detects closed restaurants, budget/allergen conflicts, and expired approvals — proposing
                safe alternatives without silently modifying your cart.
              </p>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.78rem" }}>
              <span style={{ padding: "4px 10px", borderRadius: 999, background: "rgba(239,68,68,0.16)", color: "#FCA5A5" }}>Closed</span>
              <span style={{ color: "#FFB347" }}>→</span>
              <span style={{ padding: "4px 10px", borderRadius: 999, background: "rgba(34,197,94,0.16)", color: "#86EFAC" }}>Safe alternative</span>
            </div>
          </motion.div>

          {/* 5. Intelligent Food Comparison */}
          <motion.div className="tg-bento-card tg-span-4" {...cardAnim(4)}>
            <div>
              <div className="tg-bento-icon"><Scale size={20} /></div>
              <h3 className="tg-bento-title" style={{ marginTop: 14 }}>Food Comparison</h3>
              <p className="tg-bento-desc">
                Safety gate runs first; eligible dishes &amp; restaurants are ranked transparently with
                documented weights across price, rating, and ETA.
              </p>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, fontSize: "0.74rem" }}>
              <div style={{ padding: 8, borderRadius: 10, background: "rgba(34,197,94,0.1)", color: "#86EFAC" }}>Eligible · Ranked</div>
              <div style={{ padding: 8, borderRadius: 10, background: "rgba(239,68,68,0.1)", color: "#FCA5A5" }}>Blocked · Excluded</div>
            </div>
          </motion.div>

          {/* 6. Explainable AI */}
          <motion.div className="tg-bento-card tg-span-4" {...cardAnim(5)}>
            <div>
              <div className="tg-bento-icon"><Lightbulb size={20} /></div>
              <h3 className="tg-bento-title" style={{ marginTop: 14 }}>Explainable AI</h3>
              <p className="tg-bento-desc">
                “Why Genie Recommended This” separates verified facts, calculations, preferences, and
                honest missing-data disclosures.
              </p>
            </div>
            <div style={{ fontSize: "0.76rem", color: "#FFB347" }}>Facts · Calculations · Preferences · Caveats</div>
          </motion.div>

          {/* 7. Genie Shield */}
          <motion.div className="tg-bento-card tg-span-4" {...cardAnim(6)}>
            <div>
              <motion.div
                className="tg-bento-icon"
                animate={{ boxShadow: ["0 0 0 0 rgba(255,107,53,0.35)", "0 0 0 10px rgba(255,107,53,0)", "0 0 0 0 rgba(255,107,53,0)"] }}
                transition={{ duration: 2.6, repeat: Infinity }}
              >
                <ShieldCheck size={20} />
              </motion.div>
              <h3 className="tg-bento-title" style={{ marginTop: 14 }}>Genie Shield</h3>
              <p className="tg-bento-desc">
                Deterministic diet, allergen, budget, and human-approval guardrails enforced in
                PostgreSQL and Python — independent of the LLM.
              </p>
            </div>
            <div style={{ fontSize: "0.76rem", color: "#86EFAC" }}>Zero autonomous orders · &gt;₹2,000 double check</div>
          </motion.div>

          {/* 8. Agent Activity Dashboard */}
          <motion.div className="tg-bento-card tg-span-4" {...cardAnim(7)}>
            <div>
              <div className="tg-bento-icon"><Activity size={20} /></div>
              <h3 className="tg-bento-title" style={{ marginTop: 14 }}>Agent Activity Dashboard</h3>
              <p className="tg-bento-desc">
                Sanitized live trace of MCP tool calls, latency, fallbacks, and guardrail blocks —
                zero leaked tokens, keys, or secrets.
              </p>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", fontSize: "0.72rem", color: "#B6AAA0" }}>
              <span style={{ padding: "3px 8px", borderRadius: 6, background: "#1B1816" }}>tool_result</span>
              <span style={{ padding: "3px 8px", borderRadius: 6, background: "#1B1816" }}>fallback</span>
              <span style={{ padding: "3px 8px", borderRadius: 6, background: "#1B1816" }}>mcp_session</span>
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  );
}
