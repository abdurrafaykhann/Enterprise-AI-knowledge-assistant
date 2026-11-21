/** Static first paint and no-WebGL fallback: the same palette and composition as the 3D hero. */
export default function Poster() {
  return (
    <svg className="poster-svg" viewBox="0 0 1000 700" preserveAspectRatio="xMaxYMid slice" role="presentation">
      <defs>
        <radialGradient id="pg-halo" cx="0.5" cy="0.45" r="0.5">
          <stop offset="0" stopColor="#ffd2a0" stopOpacity="0.95" />
          <stop offset="0.45" stopColor="#ff9a4d" stopOpacity="0.45" />
          <stop offset="1" stopColor="#ff9a4d" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="pg-body" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#6d7aa0" />
          <stop offset="0.45" stopColor="#1a2344" />
          <stop offset="1" stopColor="#0d1330" />
        </linearGradient>
        <filter id="pg-soft" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="1.2" />
        </filter>
      </defs>
      <circle cx="720" cy="270" r="330" fill="url(#pg-halo)" />
      <g filter="url(#pg-soft)">
        <ellipse cx="715" cy="215" rx="42" ry="52" fill="url(#pg-body)" />
        <rect x="700" y="255" width="30" height="40" rx="14" fill="url(#pg-body)" />
        <path d="M575 720 C 585 520 610 345 715 318 C 820 345 845 520 855 720 Z" fill="url(#pg-body)" />
        <path d="M600 345 C 540 395 500 440 470 500" stroke="url(#pg-body)" strokeWidth="38" strokeLinecap="round" fill="none" />
        <path d="M832 352 C 905 300 935 235 925 160" stroke="url(#pg-body)" strokeWidth="38" strokeLinecap="round" fill="none" />
      </g>
    </svg>
  );
}
