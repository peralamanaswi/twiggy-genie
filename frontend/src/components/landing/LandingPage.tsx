import { MotionConfig } from "framer-motion";
import { AIArchitectureSection } from "./AIArchitectureSection";
import { FeatureBentoGrid } from "./FeatureBentoGrid";
import { FinalCTA } from "./FinalCTA";
import { GenieDemoSection } from "./GenieDemoSection";
import { HeroSection } from "./HeroSection";
import { HowItWorksSection } from "./HowItWorksSection";
import { LandingFooter } from "./LandingFooter";
import { LandingNavbar } from "./LandingNavbar";
import { StatsSection } from "./StatsSection";
import { TrustSection } from "./TrustSection";
import "./landing.css";

export function LandingPage({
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
  const goPrimary = isAuthenticated ? onOpenApp : onGetStarted;

  return (
    <MotionConfig reducedMotion="user">
      <div className="tg-landing">
        <LandingNavbar
          isAuthenticated={isAuthenticated}
          onSignIn={onSignIn}
          onGetStarted={onGetStarted}
          onOpenApp={onOpenApp}
        />
        <main>
          <HeroSection
            onMeetGenie={goPrimary}
            onSeeHow={() => document.getElementById("how-it-works")?.scrollIntoView({ behavior: "smooth" })}
          />
          <GenieDemoSection onLaunchApp={goPrimary} />
          <StatsSection />
          <FeatureBentoGrid />
          <HowItWorksSection />
          <AIArchitectureSection />
          <TrustSection />
          <FinalCTA onMakeWish={goPrimary} onExplore={isAuthenticated ? onOpenApp : onSignIn} />
        </main>
        <LandingFooter
          onHome={() => window.scrollTo({ top: 0, behavior: "smooth" })}
          onSignIn={onSignIn}
          onGetStarted={onGetStarted}
        />
      </div>
    </MotionConfig>
  );
}
