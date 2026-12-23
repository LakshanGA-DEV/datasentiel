import { cx } from "@/lib/cx";

/** A sentinel shield holding a single sprout. Original mark. */
export function Mark({ size = 40, className }: { size?: number; className?: string }) {
  return (
    <svg viewBox="0 0 48 54" width={size} height={(size * 54) / 48} aria-hidden className={cx("shrink-0", className)}>
      <defs>
        <linearGradient id="mark" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ffe3b0" />
          <stop offset="0.55" stopColor="#ffc27a" />
          <stop offset="1" stopColor="#ed7f6c" />
        </linearGradient>
      </defs>
      <path d="M24 2.5 44 9v17.5C44 39 35.5 47.500 24 51.500 12.500 47.500 4 39 4 26.500V9Z" fill="#2a1438" stroke="url(#mark)" strokeWidth="2.6" strokeLinejoin="round" />
      <g fill="none" stroke="url(#mark)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
        <path d="M24 40V22" />
        <path d="M24 30c-7 0-10.500-4-10.500-10.500C20 19.500 24 23 24 30Z" />
        <path d="M24 24c0-6.500 3.600-10.500 10.500-10.500C34.500 20 31 24 24 24Z" />
      </g>
    </svg>
  );
}
