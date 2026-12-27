import { motion } from "framer-motion";
import { CheckCircle2, Cpu, MessageCircle, Route } from "lucide-react";

const STEPS = [
  {
    num: "STEP 01",
    icon: MessageCircle,
    title: "Make a Wish",
    desc: "Tell Genie what you're craving, your dietary rules, listed allergens, or target budget in plain English.",
  },
  {
    num: "STEP 02",
    icon: Cpu,
    title: "Genie Thinks",
    desc: "Multi-provider AI calls real authenticated MCP tools to search, filter, compare, and personalize options.",
  },
  {
    num: "STEP 03",
    icon: CheckCircle2,
    title: "You Decide",
    desc: "Review the validated cart summary and explicitly approve before placing any order (extra check above ₹2,000).",
  },
  {
    num: "STEP 04",
    icon: Route,
    title: "Track Your Order",
    desc: "Follow the restart-safe timestamp delivery timeline from PLACED through DELIVERED — or cancel eligible orders.",
  },
];

export function HowItWorksSection() {
  return (
    <section id="how-it-works" className="tg-section" style={{ background: "radial-gradient(50% 40% at 50% 0%, rgba(255,107,53,0.08), transparent 70%)" }}>
      <div className="tg-container">
        <div style={{ textAlign: "center", maxWidth: 640, margin: "0 auto" }}>
          <span className="tg-eyebrow">How It Works</span>
          <h2 className="tg-display" style={{ fontSize: "clamp(2rem, 4vw, 3.1rem)", marginTop: 14 }}>
            From craving to tracked order <span className="tg-accent-text">in four calm steps.</span>
          </h2>
          <p className="tg-lead" style={{ margin: "12px auto 0" }}>
            Order placement, payment status, and delivery tracking are simulated for this competition build.
          </p>
        </div>

        <div className="tg-journey">
          {STEPS.map((st, idx) => {
            const Icon = st.icon;
            return (
              <motion.div
                key={st.num}
                className="tg-journey-step"
                initial={{ opacity: 0, y: 22 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.3 }}
                transition={{ duration: 0.5, delay: idx * 0.1 }}
              >
                <div className="tg-step-num">{st.num}</div>
                <div className="tg-bento-icon" style={{ marginBottom: 14 }}>
                  <Icon size={19} />
                </div>
                <h3 className="tg-bento-title">{st.title}</h3>
                <p className="tg-bento-desc">{st.desc}</p>
              </motion.div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
