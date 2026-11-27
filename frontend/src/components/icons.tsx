import React from 'react'

type P = { size?: number; className?: string; style?: React.CSSProperties }
const s = (size = 16, style?: React.CSSProperties) => ({
  width: size, height: size, viewBox: '0 0 24 24', fill: 'none',
  stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const,
  style,
})

/* ---- primary navigation: three surfaces ---- */

// A recorded track: a polyline with its fixes.
export const IcExercise = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M3 17c3-1 4-6 7-6s3 5 6 4 5-6 5-6" />
    <circle cx="3.4" cy="16.9" r="1.4" />
    <circle cx="10" cy="11" r="1.4" />
    <circle cx="16" cy="15" r="1.4" />
    <circle cx="21" cy="9" r="1.4" />
  </svg>
)

// A statement admitted onto a page.
export const IcReview = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z" />
    <path d="M14 3v5h5" />
    <path d="m9 14 2 2 3.5-3.5" />
  </svg>
)

// A hash chain: two links joined.
export const IcAudit = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M10 13a5 5 0 0 0 7.5.5l2-2a5 5 0 0 0-7-7L11 6" />
    <path d="M14 11a5 5 0 0 0-7.5-.5l-2 2a5 5 0 0 0 7 7L13 18" />
  </svg>
)

export const IcAdmin = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <circle cx="12" cy="8" r="3.5" />
    <path d="M4.5 21a7.5 7.5 0 0 1 15 0" />
  </svg>
)

/* ---- used inside pages ---- */

export const IcReport = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z" />
    <path d="M14 3v5h5M9 13h6M9 17h4" />
  </svg>
)

export const IcReplay = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7v5l3.5 2" />
    <path d="M3.5 8.5 3 12" />
  </svg>
)

export const IcDownload = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M12 3v12M7 11l5 5 5-5M4 21h16" />
  </svg>
)

export const IcPrint = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M6 9V3h12v6" />
    <rect x="3" y="9" width="18" height="8" rx="2" />
    <path d="M6 17h12v4H6z" />
  </svg>
)

export const IcChevron = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}><path d="m9 6 6 6-6 6" /></svg>
)

export const IcClose = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}><path d="M18 6 6 18M6 6l12 12" /></svg>
)

export const IcPlus = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}><path d="M12 5v14M5 12h14" /></svg>
)

export const IcLogout = ({ size, className }: P) => (
  <svg {...s(size)} className={className}>
    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
    <path d="m16 17 5-5-5-5M21 12H9" />
  </svg>
)

export const IcShield = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M12 2 4 5v6c0 5 3.4 9.7 8 11 4.6-1.3 8-6 8-11V5l-8-3z" />
  </svg>
)

export const IcEye = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z" />
    <circle cx="12" cy="12" r="3" />
  </svg>
)

export const IcEyeOff = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M9.88 9.88a3 3 0 1 0 4.24 4.24" />
    <path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68" />
    <path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61" />
    <line x1="2" x2="22" y1="2" y2="22" />
  </svg>
)

export const IcLock = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <rect width="18" height="11" x="3" y="11" rx="2" ry="2" />
    <path d="M7 11V7a5 5 0 0 1 10 0v4" />
  </svg>
)

export const IcCheck = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}><path d="m5 12 5 5L20 7" /></svg>
)

export const IcAlert = ({ size, className, style }: P) => (
  <svg {...s(size, style)} className={className}>
    <path d="M12 3 2.5 20h19L12 3z" />
    <path d="M12 9v5M12 17.5v.5" />
  </svg>
)
