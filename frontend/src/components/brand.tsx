import { useId } from 'react';

/** KampPro identity: mark, wordmark and copy constants. */
export const BRAND = {
  name: 'KampPro',
  tagline: 'University Intelligence. Connected.',
  description:
    'KampPro is a configurable university intelligence platform that connects student academic analytics, early-warning systems, personalised recommendations, skill-gap analysis, AI assistance and intervention tracking into one institutional workspace.',
};

/**
 * The mark: a "K" whose upper arm rises like a progress line to a coral dot, the student moving forward.
 * It draws itself in on load; on hover the arm lifts and the dot sends out a ripple (see `.kp-*` in index.css).
 * Motion is switched off for people who ask for reduced motion.
 */
export function KampProMark({ size = 22, className, animated = true }: { size?: number; className?: string; animated?: boolean }) {
  const id = useId().replace(/:/g, '');
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden className={`kp-mark ${animated ? 'kp-animated' : ''} ${className || ''}`}>
      <defs>
        <linearGradient id={`kpg${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#14857B" />
          <stop offset="1" stopColor="#0B5953" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#kpg${id})`} />
      <rect x="0.5" y="0.5" width="31" height="31" rx="8.5" fill="none" stroke="#fff" strokeOpacity="0.14" />
      <g fill="none" stroke="#fff" strokeLinecap="round" strokeLinejoin="round">
        <path className="kp-stem" d="M10.5 8v16" strokeWidth="3.2" />
        <path className="kp-arm-up" d="M10.5 18.5 20.6 9.6" strokeWidth="3.2" />
        <path className="kp-arm-down" d="M14.6 15.6 21.5 24" strokeWidth="3.2" />
      </g>
      <circle className="kp-ripple" cx="22.4" cy="8.2" r="2.8" fill="none" stroke="#F4A08A" strokeWidth="1.4" />
      <circle className="kp-dot" cx="22.4" cy="8.2" r="2.8" fill="#F08A70" />
    </svg>
  );
}

/** Mark + wordmark ("Kamp" in ink, "Pro" in teal). `tagline` adds the descriptor beneath the name. */
export function KampProWordmark({ size = 24, tagline = false, inverted = false, className }: { size?: number; tagline?: boolean; inverted?: boolean; className?: string }) {
  return (
    <span className={`kp-wordmark group inline-flex items-center gap-2.5 ${className || ''}`}>
      <KampProMark size={size} />
      <span className="leading-none">
        <span className={`block font-bold tracking-[-0.01em] ${inverted ? 'text-white' : 'text-ink'}`} style={{ fontSize: Math.round(size * 0.72) }} aria-label="KampPro">
          Kamp<span className={`transition-colors group-hover:text-bronze ${inverted ? 'text-[#9EE0D6]' : 'text-forest'}`}>Pro</span>
        </span>
        {tagline && <span className="mt-1 block text-[11px] tracking-normal text-muted">{BRAND.tagline}</span>}
      </span>
    </span>
  );
}

/** Older names kept so existing imports keep working. */
export const AcedraMark = KampProMark;
export const AcedraWordmark = KampProWordmark;
