import { motion } from "framer-motion";
import {
  AlertTriangle,
  CheckCircle2,
  Lock,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  Wallet,
} from "lucide-react";

const PROTECTIONS = [
  { icon: ShieldCheck, title: "Dietary Enforcement", desc: "Veg, non-veg, Jain, and eggetarian rules verified in backend SQL & Python." },
  { icon: ShieldAlert, title: "Listed Allergen Filtering", desc: "Normalized tags blocked across search, cart, optimizer, and comparison." },
  { icon: Wallet, title: "Budget Protection", desc: "Explicit integer-INR caps enforced — never silently exceeded." },
  { icon: UserCheck, title: "Explicit Human Approval", desc: "LLMs cannot execute place_order or cancel_order without trusted user action." },
  { icon: CheckCircle2, title: "Extra > ₹2,000 Confirmation", desc: "High-value orders require an explicit second confirmation checkbox." },
  { icon: Lock, title: "Auth, RLS & Private Memory", desc: "JWT auth, 15 RLS-enabled tables, and isolated per-user preferences." },
];

export function TrustSection() {
  return (
    <section className="tg-section" style={{ background: "radial-gradient(50% 45% at 20% 50%, rgba(255,107,53,0.08), transparent 70%)" }}>
      <div className="tg-container">
        <div className="tg-trust-grid">
          <div>
            <span className="tg-eyebrow">
              <ShieldCheck size={14} /> Genie Shield &amp; Security
            </span>
            <h2 className="tg-display" style={{ fontSize: "clamp(2rem, 3.8vw, 3rem)", marginTop: 14 }}>
              Your food. Your rules. <span className="tg-accent-text">Always.</span>
            </h2>
            <p className="tg-lead" style={{ marginTop: 12 }}>
              Safety checks run deterministically inside PostgreSQL and FastAPI — independently of
              whichever AI model answered — resisting prompt injections embedded in restaurant data.
            </p>

            <div className="tg-rule-grid" style={{ marginTop: 26 }}>
              {PROTECTIONS.map((item, idx) => {
                const Icon = item.icon;
                return (
                  <motion.div
                    key={item.title}
                    className="tg-glass-card"
                    style={{ padding: 18 }}
                    initial={{ opacity: 0, y: 14 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true, amount: 0.3 }}
                    transition={{ duration: 0.45, delay: idx * 0.05 }}
                  >
                    <Icon size={18} color="#FFB347" aria-hidden="true" />
                    <div style={{ fontFamily: "var(--tg-font-display)", fontWeight: 700, fontSize: "0.95rem", marginTop: 10 }}>
                      {item.title}
                    </div>
                    <div style={{ fontSize: "0.82rem", color: "#B6AAA0", marginTop: 4, lineHeight: 1.45 }}>
                      {item.desc}
                    </div>
                  </motion.div>
                );
              })}
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="tg-glass-card" style={{ borderColor: "var(--tg-border-warm)" }}>
              <div style={{ fontSize: "0.75rem", fontWeight: 700, letterSpacing: "0.08em", color: "#FFB347", textTransform: "uppercase" }}>
                Phase 7 Verified Evidence
              </div>
              <div style={{ display: "grid", gap: 14, marginTop: 16 }}>
                {[
                  ["0", "Observed guardrail violations across 40 official live intents"],
                  ["11/11", "Tested security audit controls verified (RLS, JWT, Origin, SQLi, injections)"],
                  ["0", "Unauthorized orders placed in evaluated scenarios"],
                ].map(([val, desc]) => (
                  <div key={desc} style={{ display: "flex", alignItems: "center", gap: 14, paddingBottom: 12, borderBottom: "1px solid var(--tg-border)" }}>
                    <span style={{ fontFamily: "var(--tg-font-display)", fontSize: "1.65rem", fontWeight: 700, color: "#4ADE80", minWidth: 68 }}>
                      {val}
                    </span>
                    <span style={{ fontSize: "0.86rem", color: "#FFF4E6", lineHeight: 1.4 }}>{desc}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="tg-glass-card" style={{ padding: 18, borderColor: "rgba(251, 191, 36, 0.3)", background: "rgba(245, 158, 11, 0.06)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, color: "#FBBF24", fontWeight: 700, fontSize: "0.86rem" }}>
                <AlertTriangle size={16} /> Honest Dataset Limitations
              </div>
              <p style={{ fontSize: "0.8rem", color: "#D6C9BC", margin: "8px 0 0", lineHeight: 1.55 }}>
                Allergen filtering checks structured dataset tags only. Full ingredient lists, kitchen
                cross-contact details, portion sizes, taxes, delivery fees, discounts, and real payment
                processing are unavailable in the competition dataset. Do not rely on this simulation for
                medical allergy decisions.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
