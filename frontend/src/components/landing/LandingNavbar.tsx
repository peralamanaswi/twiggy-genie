import { AnimatePresence, motion } from "framer-motion";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { useEffect, useState } from "react";
import { BrandLogo } from "./BrandLogo";

const NAV_LINKS = [
  { id: "home", label: "Home" },
  { id: "features", label: "Features" },
  { id: "how-it-works", label: "How It Works" },
  { id: "ai-tech", label: "AI Technology" },
];

export function LandingNavbar({
  isAuthenticated,
  onSignIn,
  onGetStarted,
  onOpenApp,
}: {
  isAuthenticated: boolean;
  onSignIn: () => void;
  onGetStarted: () => void;
  onOpenApp: () => void;
}) {
  const [scrolled, setScrolled] = useState(false);
  const [active, setActive] = useState("home");
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 24);
      const scrollPos = window.scrollY + 140;
      for (const link of [...NAV_LINKS].reverse()) {
        const el = document.getElementById(link.id);
        if (el && el.offsetTop <= scrollPos) {
          setActive(link.id);
          break;
        }
      }
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const jumpTo = (id: string) => {
    setDrawerOpen(false);
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <>
      <header className={`tg-nav ${scrolled ? "scrolled" : ""}`}>
        <div className="tg-container tg-nav-inner">
          <BrandLogo onClick={() => jumpTo("home")} />

          <nav className="tg-nav-links" aria-label="Primary navigation">
            {NAV_LINKS.map((l) => (
              <a
                key={l.id}
                href={`#${l.id}`}
                className={`tg-nav-link ${active === l.id ? "active" : ""}`}
                onClick={(e) => {
                  e.preventDefault();
                  jumpTo(l.id);
                }}
              >
                {l.label}
              </a>
            ))}
          </nav>

          <div className="tg-nav-actions">
            {isAuthenticated ? (
              <button type="button" className="tg-btn tg-btn-primary tg-btn-sm" onClick={onOpenApp}>
                Open App <ArrowUpRight size={15} />
              </button>
            ) : (
              <>
                <button type="button" className="tg-btn tg-btn-sm" onClick={onSignIn}>
                  Sign In
                </button>
                <button type="button" className="tg-btn tg-btn-primary tg-btn-sm" onClick={onGetStarted}>
                  Get Started <ArrowUpRight size={15} />
                </button>
              </>
            )}
          </div>

          <button
            type="button"
            className="tg-nav-burger"
            aria-label="Open navigation menu"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen(true)}
          >
            <Menu size={20} />
          </button>
        </div>
      </header>

      <AnimatePresence>
        {drawerOpen && (
          <motion.div
            className="tg-mobile-drawer"
            initial={{ opacity: 0, x: 40 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 40 }}
            transition={{ duration: 0.22 }}
            role="dialog"
            aria-label="Mobile navigation"
          >
            <div className="tg-nav-inner">
              <BrandLogo onClick={() => jumpTo("home")} />
              <button
                type="button"
                className="tg-nav-burger"
                style={{ display: "inline-flex" }}
                aria-label="Close navigation menu"
                onClick={() => setDrawerOpen(false)}
              >
                <X size={20} />
              </button>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 14, marginTop: 24 }}>
              {NAV_LINKS.map((l) => (
                <a
                  key={l.id}
                  href={`#${l.id}`}
                  style={{
                    color: active === l.id ? "#FFB347" : "#FFF4E6",
                    fontFamily: "var(--tg-font-display)",
                    fontSize: "1.4rem",
                    fontWeight: 600,
                    textDecoration: "none",
                    padding: "8px 0",
                    borderBottom: "1px solid var(--tg-border)",
                  }}
                  onClick={(e) => {
                    e.preventDefault();
                    jumpTo(l.id);
                  }}
                >
                  {l.label}
                </a>
              ))}
            </div>
            <div style={{ marginTop: "auto", display: "flex", flexDirection: "column", gap: 12 }}>
              {isAuthenticated ? (
                <button type="button" className="tg-btn tg-btn-primary" onClick={onOpenApp}>
                  Open Genie App <ArrowUpRight size={16} />
                </button>
              ) : (
                <>
                  <button type="button" className="tg-btn" onClick={onSignIn}>
                    Sign In
                  </button>
                  <button type="button" className="tg-btn tg-btn-primary" onClick={onGetStarted}>
                    Get Started <ArrowUpRight size={16} />
                  </button>
                </>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
