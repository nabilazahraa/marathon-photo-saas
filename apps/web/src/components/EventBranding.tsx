/* eslint-disable @next/next/no-img-element -- branding images are streamed by this site's own
   routes at their stored size; the Next image optimizer would add a second cache in front. */
import type { CSSProperties, ReactNode } from "react";
import { brandStyle, eventInitials } from "../lib/brand-color.ts";

/** What the branding pieces need to know about an event. */
export interface BrandedEvent {
  id: string;
  name: string;
  brandPrimaryColor: string | null;
  hasLogo?: boolean;
  hasCover?: boolean;
  logoVersion?: string | null;
  coverVersion?: string | null;
}

/**
 * The public, cache-friendly address of a published event's logo or cover, or null when it
 * has none. The version changes with each upload; it is a digest, never the object key.
 */
export function publicBrandingSrc(event: BrandedEvent, kind: "logo" | "cover"): string | null {
  const has = kind === "logo" ? event.hasLogo : event.hasCover;
  if (!has) return null;
  const version = kind === "logo" ? event.logoVersion : event.coverVersion;
  return `/events/${encodeURIComponent(event.id)}/branding/${kind}${version ? `?v=${encodeURIComponent(version)}` : ""}`;
}

/** The faint course-line drawing used when there is no cover. Decorative. */
export function CoursePattern() {
  return (
    <svg className="course-pattern" viewBox="0 0 600 250" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">
      <path d="M-20 200 C 80 120, 160 230, 260 150 S 420 40, 520 110 S 640 190, 660 120" />
      <path d="M-20 160 C 90 80, 170 190, 270 110 S 430 0, 530 70 S 650 150, 670 80" />
      <path d="M-20 240 C 70 160, 150 270, 250 190 S 410 80, 510 150 S 630 230, 650 160" />
      <circle cx="260" cy="150" r="5" />
      <circle cx="520" cy="110" r="5" />
    </svg>
  );
}

export type CoverVariant = "hero" | "card" | "strip" | "preview";

/**
 * A cover image filling its box (object-fit: cover, centred), or, without one, the brand
 * colour with the course-line pattern. The cover is decorative (alt=""): the event name is
 * always written next to it. `fade` darkens the bottom so white text on it stays readable.
 */
export function EventCover({
  src,
  color,
  variant,
  fade = false,
  className,
  children,
}: {
  src: string | null;
  color: string | null;
  variant: CoverVariant;
  fade?: boolean;
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div
      className={["event-cover", `event-cover-${variant}`, src ? "" : "event-cover-empty", className ?? ""].filter(Boolean).join(" ")}
      style={brandStyle(color) as CSSProperties}
    >
      {src ? <img src={src} alt="" decoding="async" loading={variant === "card" ? "lazy" : "eager"} /> : <CoursePattern />}
      {fade ? <span className="event-cover-fade" aria-hidden="true" /> : null}
      {children}
    </div>
  );
}

export type LogoSize = "lg" | "md" | "sm" | "xs";

/**
 * The event logo on a white rounded tile, which keeps any logo readable on any photo; or,
 * without a logo, the event's initials on a brand-colour tile.
 */
export function EventLogoTile({
  src,
  name,
  color,
  size,
  className,
}: {
  src: string | null;
  name: string;
  color: string | null;
  size: LogoSize;
  className?: string;
}) {
  const classes = ["logo-tile", `logo-tile-${size}`, src ? "" : "logo-tile-initials", className ?? ""].filter(Boolean).join(" ");
  if (src) {
    return (
      <span className={classes}>
        <img src={src} alt={`${name} logo`} decoding="async" />
      </span>
    );
  }
  return (
    <span className={classes} style={brandStyle(color) as CSSProperties} aria-hidden="true">
      {eventInitials(name)}
    </span>
  );
}
