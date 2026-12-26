interface BrandLogoProps {
  className?: string;
}

/**
 * Reroute Switch geometric brand mark for AI Supply Chain Copilot.
 * Uses theme-aware CSS variables so the emblem reads crisply in both dark and light modes.
 */
export function BrandLogo({ className = 'w-5 h-5' }: BrandLogoProps) {
  return (
    <svg
      viewBox="0 0 256 256"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <path
        fill="currentColor"
        d="M 22.0 162.0 L 62.9 162.0 L 174.9 50.0 L 234.0 50.0 L 234.0 94.0 L 193.1 94.0 L 81.1 206.0 L 22.0 206.0 Z"
      />
      <circle cx="52" cy="72" r="27" fill="var(--accent-brand)" />
      <path
        fill="var(--status-warn)"
        fillRule="evenodd"
        d="M 204.0 156.0 A 28.0 28.0 0 1 1 203.9 156.0 Z M 204.0 171.0 A 13.0 13.0 0 1 0 204.1 171.0 Z"
      />
    </svg>
  );
}
