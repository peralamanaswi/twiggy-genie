import { animate, motion, useInView } from "framer-motion";
import {
  BarChart3,
  Cpu,
  Layers,
  MapPin,
  ShieldCheck,
  Store,
  Target,
  UtensilsCrossed,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

interface StatItem {
  icon: typeof Store;
  end: number;
  decimals?: number;
  suffix?: string;
  label: string;
}

const STATS: StatItem[] = [
  { icon: Store, end: 120, label: "Restaurants" },
  { icon: UtensilsCrossed, end: 3000, label: "Menu Dishes" },
  { icon: MapPin, end: 6, label: "Indian Cities" },
  { icon: Layers, end: 11, label: "MCP Tools" },
  { icon: Cpu, end: 3, label: "AI Providers" },
  { icon: Target, end: 97.5, decimals: 1, suffix: "%", label: "Task Success*" },
  { icon: BarChart3, end: 40, suffix: "/40", label: "Official Intents Evaluated" },
  { icon: ShieldCheck, end: 46, suffix: "/46", label: "Regression Tests Passed" },
];

function AnimatedNumber({ end, decimals = 0, suffix = "" }: { end: number; decimals?: number; suffix?: string }) {
  const ref = useRef<HTMLSpanElement | null>(null);
  const inView = useInView(ref, { once: true, amount: 0.5 });
  const [display, setDisplay] = useState("0");

  useEffect(() => {
    if (!inView) return;
    const ctrl = animate(0, end, {
      duration: 1.15,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (v) => {
        if (decimals > 0) setDisplay(v.toFixed(decimals));
        else setDisplay(Math.round(v).toLocaleString("en-IN"));
      },
    });
    return () => ctrl.stop();
  }, [inView, end, decimals]);

  return (
    <span ref={ref}>
      {display}
      {suffix}
    </span>
  );
}

export function StatsSection() {
  return (
    <section className="tg-section" style={{ paddingTop: 32, paddingBottom: 56 }}>
      <div className="tg-container">
        <motion.div
          className="tg-stats-bar"
          initial={{ opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.2 }}
          transition={{ duration: 0.6 }}
        >
          {STATS.map((s) => {
            const Icon = s.icon;
            return (
              <div key={s.label} className="tg-stat-cell">
                <Icon size={20} color="#FF6B35" aria-hidden="true" />
                <div className="tg-stat-num">
                  <AnimatedNumber end={s.end} decimals={s.decimals} suffix={s.suffix} />
                </div>
                <div className="tg-stat-label">{s.label}</div>
              </div>
            );
          })}
        </motion.div>
        <p style={{ textAlign: "center", fontSize: "0.78rem", color: "#8A7E74", marginTop: 14 }}>
          *Measured on the official 40-intent evaluation set (39 passed, 1 partial due to dataset limitation, 0 failed) during Phase 7.
          Not a guarantee of future accuracy.
        </p>
      </div>
    </section>
  );
}
