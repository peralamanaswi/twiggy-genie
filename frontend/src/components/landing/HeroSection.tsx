import { motion } from "framer-motion";
import {
  ArrowRight,
  ChevronDown,
  MessageSquare,
  Play,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Wallet,
} from "lucide-react";
import { useEffect, useState } from "react";

const TYPING_PROMPTS = [
  "Find me vegetarian food under ₹300 in Hyderabad...",
  "Show spicy paneer dishes without listed peanuts...",
  "Compare top South Indian restaurants near me...",
  "Find Jain-friendly dinner options under 30 min...",
];

const fadeUp = (delay = 0) => ({
  initial: { opacity: 0, y: 22 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.65, delay, ease: [0.22, 1, 0.36, 1] as const },
});

export function HeroSection({
  onMeetGenie,
  onSeeHow,
}: {
  onMeetGenie: () => void;
  onSeeHow: () => void;
}) {
  const [promptIdx, setPromptIdx] = useState(0);
  const [typed, setTyped] = useState("");
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    const target = TYPING_PROMPTS[promptIdx];
    const speed = deleting ? 22 : 42;
    const timeout = window.setTimeout(() => {
      if (!deleting && typed.length < target.length) {
        setTyped(target.slice(0, typed.length + 1));
      } else if (!deleting && typed.length === target.length) {
        window.setTimeout(() => setDeleting(true), 1600);
      } else if (deleting && typed.length > 0) {
        setTyped(target.slice(0, typed.length - 1));
      } else {
        setDeleting(false);
        setPromptIdx((i) => (i + 1) % TYPING_PROMPTS.length);
      }
    }, speed);
    return () => window.clearTimeout(timeout);
  }, [typed, deleting, promptIdx]);

  return (
    <section id="home" className="tg-hero">
      <div className="tg-container tg-hero-grid">
        {/* Left Copy Column */}
        <div>
          <motion.div {...fadeUp(0)}>
            <span className="tg-eyebrow">
              <Sparkles size={14} /> AI-Powered Food Companion
            </span>
          </motion.div>

          <motion.h1 className="tg-display tg-hero-title" {...fadeUp(0.08)}>
            Don&apos;t just order food.
            <br />
            <span className="tg-hero-underline">
              <span className="tg-accent-text">Wish for it.</span>
              <svg viewBox="0 0 280 18" fill="none" aria-hidden="true">
                <path
                  d="M4 13C72 3 196 2 276 11"
                  stroke="#FF6B35"
                  strokeWidth="4"
                  strokeLinecap="round"
                />
              </svg>
            </span>
          </motion.h1>

          <motion.div className="tg-hero-tagline" {...fadeUp(0.14)}>
            Your cravings. Your rules. Genie&apos;s intelligence.
          </motion.div>

          <motion.p className="tg-lead" style={{ marginTop: 14 }} {...fadeUp(0.18)}>
            Meet your intelligent food companion. Discover, compare, personalize and order
            meals through a simple conversation.
          </motion.p>

          <motion.div className="tg-hero-pills" {...fadeUp(0.24)}>
            <span className="tg-pill"><MessageSquare size={14} color="#FFB347" /> Chat &amp; Order</span>
            <span className="tg-pill"><SlidersHorizontal size={14} color="#FFB347" /> Personalized</span>
            <span className="tg-pill"><ShieldCheck size={14} color="#FFB347" /> Safe &amp; In Control</span>
          </motion.div>

          <motion.div className="tg-hero-ctas" {...fadeUp(0.3)}>
            <button type="button" className="tg-btn tg-btn-primary" onClick={onMeetGenie}>
              Meet Your Genie <ArrowRight size={17} />
            </button>
            <button type="button" className="tg-btn" onClick={onSeeHow}>
              <Play size={15} /> See How It Works
            </button>
          </motion.div>

          <motion.div className="tg-hero-promptbar" {...fadeUp(0.36)}>
            <div className="tg-hero-prompttext">
              <Sparkles size={16} color="#FF6B35" style={{ flexShrink: 0 }} />
              <span>
                {typed}
                <span className="tg-caret" aria-hidden="true" />
              </span>
            </div>
            <button
              type="button"
              className="tg-btn tg-btn-primary tg-btn-sm"
              style={{ padding: "8px 12px", flexShrink: 0 }}
              aria-label="Try interactive demo"
              onClick={() => document.getElementById("demo")?.scrollIntoView({ behavior: "smooth" })}
            >
              <ArrowRight size={16} />
            </button>
          </motion.div>
        </div>

        {/* Right Cinematic Visual Composition */}
        <motion.div
          className="tg-hero-visual"
          initial={{ opacity: 0, scale: 0.96 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.85, delay: 0.15, ease: [0.22, 1, 0.36, 1] }}
        >
          <div className="tg-hero-img-frame">
            <img
              src="/images/hero-biryani.jpg"
              alt="Steaming Hyderabadi saffron biryani in a copper handi alongside creamy paneer butter masala"
              width={1280}
              height={800}
              fetchPriority="high"
            />
            <div className="tg-hero-img-vignette" />
          </div>

          <motion.div
            className="tg-float-card tg-fc-1"
            animate={{ y: [0, -7, 0] }}
            transition={{ duration: 5.5, repeat: Infinity, ease: "easeInOut" }}
          >
            <div className="tg-float-icon"><Wallet size={16} /></div>
            <div>
              <div className="tg-float-title">Smart Budget</div>
              <div className="tg-float-sub">Meals optimized to your cap</div>
            </div>
          </motion.div>

          <motion.div
            className="tg-float-card tg-fc-2"
            animate={{ y: [0, 8, 0] }}
            transition={{ duration: 6.2, repeat: Infinity, ease: "easeInOut", delay: 0.5 }}
          >
            <div className="tg-float-icon"><ShieldCheck size={16} /></div>
            <div>
              <div className="tg-float-title">Genie Shield</div>
              <div className="tg-float-sub">Diet, allergens &amp; approvals</div>
            </div>
          </motion.div>

          <motion.div
            className="tg-float-card tg-fc-3"
            animate={{ y: [0, -6, 0] }}
            transition={{ duration: 5.8, repeat: Infinity, ease: "easeInOut", delay: 1.0 }}
          >
            <div className="tg-float-icon"><Sparkles size={16} /></div>
            <div>
              <div className="tg-float-title">Personalized Picks</div>
              <div className="tg-float-sub">Guided by your saved rules</div>
            </div>
          </motion.div>
        </motion.div>
      </div>

      <a
        href="#demo"
        className="tg-scroll-cue"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("demo")?.scrollIntoView({ behavior: "smooth" });
        }}
      >
        <span>Scroll to Explore</span>
        <ChevronDown size={16} />
      </a>
    </section>
  );
}
