import Link from "next/link";

export function Brand({ href = "/" }: { href?: string }) {
  return (
    <Link className="brand" href={href} aria-label="Marathon Photo home">
      <span className="brand-mark" aria-hidden="true">
        <svg width="25" height="25" viewBox="0 0 28 28" fill="none">
          <path d="m5 21 7-14h5l-7 14H5Zm10 0 7-14h3l-7 14h-3Z" fill="currentColor" />
          <circle cx="23" cy="22" r="2" fill="currentColor" />
        </svg>
      </span>
      <span>marathon<span className="brand-light">photo</span><span className="brand-dot">.</span></span>
    </Link>
  );
}
