import { motion } from "framer-motion";
import { ArrowRight, Compass } from "lucide-react";

export function FinalCTA({
  onMakeWish,
  onExplore,
}: {
  onMakeWish: () => void;
  onExplore: () => void;
}) {
  return (
    <section className="tg-final-cta">
      <img
        src="/images/cta-feast.jpg"
        alt="Atmospheric spread of Indian dishes including biryani, masala dosa, and paneer tikka"
        className="tg-final-cta-bg"
        loading="lazy"
      />
      <div className="tg-final-cta-overlay" aria-hidden="true" />
      <motion.div
        className="tg-container"
        style={{ position: "relative", zIndex: 2, maxWidth: 680 }}
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.35 }}
        transition={{ duration: 0.6 }}
      >
        <h2 className="tg-display" style={{ fontSize: "clamp(2.4rem, 5vw, 4.2rem)" }}>
          Hungry?
          <br />
          <span className="tg-accent-text">Your Genie awaits.</span>
        </h2>
        <p className="tg-lead" style={{ margin: "16px auto 0" }}>
          Your next favourite meal is just a conversation away.
        </p>
        <div className="tg-hero-ctas" style={{ justifyContent: "center", marginTop: 30 }}>
          <button type="button" className="tg-btn tg-btn-primary" onClick={onMakeWish}>
            Make Your First Wish <ArrowRight size={17} />
          </button>
          <button type="button" className="tg-btn" onClick={onExplore}>
            <Compass size={17} /> Explore Genie
          </button>
        </div>
      </motion.div>
    </section>
  );
}
