import { motion } from "framer-motion";
import { ArrowRight, CheckCircle2, Loader2, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

interface DemoScenario {
  id: string;
  prompt: string;
  intentTag: string;
  steps: string[];
  summary: string;
  highlights: string[];
  note: string;
}

const SCENARIOS: DemoScenario[] = [
  {
    id: "veg-300",
    prompt: "Find me vegetarian food under ₹300.",
    intentTag: "Budget + Diet Search",
    steps: [
      "Understanding dietary & ₹300 budget rules",
      "Calling MCP search_restaurants (open only)",
      "Filtering compatible veg dishes in PostgreSQL",
      "Applying Genie Shield & listed allergen checks",
      "Preparing explainable recommendations",
    ],
    summary:
      "Inside the live app, Genie filters open restaurants with verified veg dishes priced ≤ ₹300, calculates exact Haversine ETAs, and displays a trusted approval card before any simulated order.",
    highlights: ["Veg filter enforced server-side", "Exact INR price math", "Explicit approval required"],
    note: "Illustrative preview — sign in to query the live 120-restaurant, 3,000-dish database.",
  },
  {
    id: "compare",
    prompt: "Compare biryani options for me.",
    intentTag: "Intelligent Comparison",
    steps: [
      "Identifying candidate biryani dishes & restaurants",
      "Running safety gate first (diet, allergens, open)",
      "Computing Haversine ETA & price band signals",
      "Applying transparent documented scoring weights",
      "Rendering side-by-side comparison cards",
    ],
    summary:
      "Incompatible or closed restaurants are flagged Incompatible and never ranked as valid picks. Eligible choices receive labels like Cheapest Compatible, Highest Rated, Fastest ETA, and Best Value.",
    highlights: ["Safety gate runs before ranking", "Untrusted descriptions omitted", "Weights shown transparently"],
    note: "Illustrative preview — live rankings use actual Supabase records and your saved preferences.",
  },
  {
    id: "memory",
    prompt: "Remember that I like spicy food.",
    intentTag: "Genie Memory",
    steps: [
      "Detecting explicit user preference statement",
      "Scanning input to block credentials or tokens",
      "Saving spice preference in RLS-protected table",
      "Separating preference hint from safety rules",
      "Confirming editable memory entry to user",
    ],
    summary:
      "Genie Memory stores only user-approved hints (never inferred medical rules or API keys). You can view, edit, disable personalization, or clear memory anytime without losing simulated order history.",
    highlights: ["Per-user RLS isolation", "Toggle off anytime", "Never overrides allergy rules"],
    note: "Illustrative preview — manage real preferences on the Genie Memory page after signing in.",
  },
  {
    id: "jain-hyd",
    prompt: "Find Jain-friendly food in Hyderabad.",
    intentTag: "Jain + City Discovery",
    steps: [
      "Locking city=Hyderabad and jain_friendly=true",
      "Excluding closed restaurants & non-veg items",
      "Checking listed allergen tags against profile",
      "Surfacing missing ingredient/cross-contact notice",
      "Formatting verified Hyderabad menu matches",
    ],
    summary:
      "Genie enforces both veg_type='veg' and jain_friendly=true directly in SQL and Python guardrails — never trusting prompt instructions alone — and transparently discloses missing cross-contact data.",
    highlights: ["SQL + Python double enforcement", "No prompt-injection leakage", "Honest safety disclosures"],
    note: "Illustrative preview — connect in Demo Mode or live AI Mode to run real MCP queries.",
  },
];

export function GenieDemoSection({ onLaunchApp }: { onLaunchApp: () => void }) {
  const [selectedId, setSelectedId] = useState(SCENARIOS[0].id);
  const [activeStep, setActiveStep] = useState(SCENARIOS[0].steps.length);

  const scenario = SCENARIOS.find((s) => s.id === selectedId) ?? SCENARIOS[0];

  useEffect(() => {
    setActiveStep(0);
    const timers: number[] = [];
    scenario.steps.forEach((_, idx) => {
      timers.push(
        window.setTimeout(() => setActiveStep(idx + 1), 280 * (idx + 1))
      );
    });
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [selectedId, scenario.steps]);

  return (
    <section id="demo" className="tg-section">
      <div className="tg-container">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.3 }}
          transition={{ duration: 0.55 }}
          style={{ textAlign: "center", maxWidth: 680, margin: "0 auto" }}
        >
          <span className="tg-eyebrow">
            <Sparkles size={14} /> Illustrative Interactive Demo
          </span>
          <h2 className="tg-display" style={{ fontSize: "clamp(2rem, 4vw, 3.2rem)", marginTop: 14 }}>
            One wish. <span className="tg-accent-text">Intelligent execution.</span>
          </h2>
          <p className="tg-lead" style={{ margin: "12px auto 0" }}>
            Select a sample wish to watch how Genie plans, validates, and protects your order —
            with zero anonymous live API calls on the public homepage.
          </p>
        </motion.div>

        <div className="tg-demo-grid">
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {SCENARIOS.map((sc) => (
              <button
                key={sc.id}
                type="button"
                className={`tg-prompt-btn ${selectedId === sc.id ? "active" : ""}`}
                onClick={() => setSelectedId(sc.id)}
              >
                <span>“{sc.prompt}”</span>
                <span
                  style={{
                    fontSize: "0.7rem",
                    color: selectedId === sc.id ? "#FFB347" : "#7F756D",
                    whiteSpace: "nowrap",
                    fontWeight: 600,
                  }}
                >
                  {sc.intentTag}
                </span>
              </button>
            ))}

            <div className="tg-glass-card" style={{ padding: 18, marginTop: 4 }}>
              <div style={{ fontSize: "0.78rem", color: "#FFB347", fontWeight: 600, display: "flex", alignItems: "center", gap: 6 }}>
                <ShieldCheck size={15} /> Illustrative Only — Live Execution Inside App
              </div>
              <p style={{ fontSize: "0.84rem", color: "#B6AAA0", margin: "6px 0 12px", lineHeight: 1.5 }}>
                This preview illustrates workflow stages without fabricating prices, restaurant
                availability, or live tool results.
              </p>
              <button type="button" className="tg-btn tg-btn-primary tg-btn-sm" onClick={onLaunchApp}>
                Try Real Genie (Demo or Live AI) <ArrowRight size={15} />
              </button>
            </div>
          </div>

          <div className="tg-glass-card" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 18 }}>
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, marginBottom: 14 }}>
                <span style={{ fontFamily: "var(--tg-font-display)", fontWeight: 700, fontSize: "1rem" }}>
                  Genie Autopilot Pipeline
                </span>
                <span style={{ fontSize: "0.72rem", color: "#FFB347", padding: "3px 10px", borderRadius: 999, border: "1px solid var(--tg-border-warm)" }}>
                  Illustrative Preview
                </span>
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {scenario.steps.map((label, idx) => {
                  const isDone = activeStep > idx;
                  const isActive = activeStep === idx;
                  return (
                    <div
                      key={`${selectedId}-${idx}`}
                      className={`tg-demo-step ${isDone ? "done" : isActive ? "active" : ""}`}
                    >
                      {isDone ? (
                        <CheckCircle2 size={16} color="#4ADE80" style={{ flexShrink: 0 }} />
                      ) : isActive ? (
                        <Loader2 size={16} color="#FFB347" style={{ flexShrink: 0 }} />
                      ) : (
                        <span style={{ width: 16, height: 16, borderRadius: 999, border: "1px solid #4E4640", flexShrink: 0 }} />
                      )}
                      <span>{label}</span>
                    </div>
                  );
                })}
              </div>
            </div>

            <motion.div
              key={scenario.id}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.35 }}
              style={{
                padding: 18,
                borderRadius: 16,
                background: "rgba(255, 107, 53, 0.07)",
                border: "1px solid var(--tg-border-warm)",
              }}
            >
              <div style={{ fontSize: "0.9rem", color: "#FFF4E6", lineHeight: 1.55 }}>
                {scenario.summary}
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 12 }}>
                {scenario.highlights.map((h) => (
                  <span
                    key={h}
                    style={{
                      fontSize: "0.74rem",
                      padding: "4px 10px",
                      borderRadius: 999,
                      background: "rgba(12, 12, 14, 0.65)",
                      border: "1px solid var(--tg-border)",
                      color: "#FFB347",
                    }}
                  >
                    {h}
                  </span>
                ))}
              </div>
              <div style={{ fontSize: "0.74rem", color: "#9C9086", marginTop: 10 }}>
                {scenario.note}
              </div>
            </motion.div>
          </div>
        </div>
      </div>
    </section>
  );
}
