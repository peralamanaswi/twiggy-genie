export function BrandLogo({ onClick }: { onClick?: () => void }) {
  return (
    <button
      type="button"
      className="tg-logo"
      onClick={onClick}
      aria-label="Twiggy Genie home"
    >
      <svg width="36" height="36" viewBox="0 0 64 64" fill="none" aria-hidden="true">
        <defs>
          <linearGradient id="tgMarkGrad" x1="12" y1="14" x2="54" y2="50" gradientUnits="userSpaceOnUse">
            <stop stopColor="#FFB347" />
            <stop offset="1" stopColor="#FF6B35" />
          </linearGradient>
        </defs>
        <rect x="2" y="2" width="60" height="60" rx="16" fill="#181311" stroke="rgba(255,179,71,0.35)" strokeWidth="2" />
        {/* Cloche / genie lamp silhouette */}
        <path d="M17 40c0-8.6 6.7-14.5 15-14.5S47 31.4 47 40H17Z" fill="url(#tgMarkGrad)" />
        <path d="M13 43.5h38a2 2 0 1 1 0 4H13a2 2 0 1 1 0-4Z" fill="#FFF4E6" />
        {/* Intelligent spark */}
        <path d="M32 10c1.4 3.8 3.2 5.6 7 7-3.8 1.4-5.6 3.2-7 7-1.4-3.8-3.2-5.6-7-7 3.8-1.4 5.6-3.2 7-7Z" fill="#FFB347" />
        <circle cx="48" cy="18" r="2.2" fill="#FF6B35" />
      </svg>
      <span className="tg-logo-text">
        Twiggy <span className="tg-logo-accent">Genie</span>
      </span>
    </button>
  );
}
