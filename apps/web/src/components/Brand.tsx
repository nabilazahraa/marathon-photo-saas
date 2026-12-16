import Link from "next/link";

/**
 * The Stride lockup (P6-015, docs/design/approved/design.md): the o as a lens ring, an ink
 * bracket top left, the accent bracket bottom right, and the italic wordmark with the accent
 * full stop. Its colours come from system.css: ink on paper; on ink bars, paper with lime.
 */
export function StrideMark({ className = "brand-mark", size = 30 }: { className?: string; size?: number }) {
  return (
    <svg className={className} viewBox="0 0 100 100" width={size} height={size} fill="none" aria-hidden="true" focusable="false">
      <path className="stroke-ink" d="M49.65 30A20 20 0 0 0 41.55 68.13M50.35 70A20 20 0 0 0 58.45 31.87" strokeWidth="12" />
      <path className="stroke-ink" d="M8 36V22q0-14 14-14h14" strokeWidth="12" strokeLinecap="round" />
      <path className="stroke-accent" d="M92 64v14q0 14-14 14H64" strokeWidth="12" strokeLinecap="round" />
    </svg>
  );
}

export function Brand({ href = "/" }: { href?: string }) {
  return (
    <Link className="brand" href={href} aria-label="Fotosho home">
      <StrideMark />
      <span className="brand-word">fotosho<span className="brand-dot">.</span></span>
    </Link>
  );
}
