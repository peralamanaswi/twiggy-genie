import { BrandLogo } from "./BrandLogo";

export function LandingFooter({
  onHome,
  onSignIn,
  onGetStarted,
}: {
  onHome: () => void;
  onSignIn: () => void;
  onGetStarted: () => void;
}) {
  const jump = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <footer className="tg-footer">
      <div className="tg-container">
        <div className="tg-footer-grid">
          <div>
            <BrandLogo onClick={onHome} />
            <p style={{ color: "#9C9086", fontSize: "0.88rem", marginTop: 12, maxWidth: 320, lineHeight: 1.55 }}>
              Your cravings. Your rules. Genie&apos;s intelligence.
            </p>
            <p style={{ color: "#6E645C", fontSize: "0.76rem", marginTop: 14, maxWidth: 340, lineHeight: 1.5 }}>
              Built for the India AI Open Round 2 competition. All orders, tracking timelines, and
              approvals are simulated — no real payments or food deliveries occur.
            </p>
          </div>

          <div>
            <div style={{ fontFamily: "var(--tg-font-display)", fontWeight: 700, fontSize: "0.9rem" }}>Product</div>
            <button type="button" className="tg-footer-link" onClick={() => jump("home")}>Home</button>
            <button type="button" className="tg-footer-link" onClick={() => jump("demo")}>Interactive Demo</button>
            <button type="button" className="tg-footer-link" onClick={() => jump("features")}>Features</button>
            <button type="button" className="tg-footer-link" onClick={() => jump("how-it-works")}>How It Works</button>
          </div>

          <div>
            <div style={{ fontFamily: "var(--tg-font-display)", fontWeight: 700, fontSize: "0.9rem" }}>Technology</div>
            <button type="button" className="tg-footer-link" onClick={() => jump("ai-tech")}>Multi-AI Engine</button>
            <button type="button" className="tg-footer-link" onClick={() => jump("features")}>MCP Tools (/mcp)</button>
            <button type="button" className="tg-footer-link" onClick={() => jump("features")}>Genie Shield</button>
          </div>

          <div>
            <div style={{ fontFamily: "var(--tg-font-display)", fontWeight: 700, fontSize: "0.9rem" }}>Get Started</div>
            <button type="button" className="tg-footer-link" onClick={onSignIn}>Sign In</button>
            <button type="button" className="tg-footer-link" onClick={onGetStarted}>Create Account</button>
          </div>
        </div>

        <div
          style={{
            marginTop: 40,
            paddingTop: 20,
            borderTop: "1px solid var(--tg-border)",
            display: "flex",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 12,
            fontSize: "0.78rem",
            color: "#7F756D",
          }}
        >
          <span>Twiggy Genie · India AI Open Round 2 Prototype</span>
          <span>Simulated Ordering · Demo Mode, Default AI Mode &amp; BYOK</span>
        </div>
      </div>
    </footer>
  );
}
