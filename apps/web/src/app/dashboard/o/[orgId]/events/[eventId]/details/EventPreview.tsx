/* eslint-disable @next/next/no-img-element -- branding images come from this site's staff
   branding route at their stored size; the Next image optimizer would add a second cache. */
import type { CSSProperties, ReactNode } from "react";
import { formatDate } from "../../../../../../../components/format.ts";
import { brandTheme, eventInitials } from "../../../../../../../lib/brand-color.ts";

/**
 * P6-021 (round 17): the small drawings of what runners see, shared by the Event details and
 * Branding tabs. They draw what the runner pages really draw today (review round 1): the cover
 * in the ink duotone or a plain ink header, the logo or initials in ink on a white tile, and the
 * homepage's event card. Runner pages do not use the brand colour, so these never do; the colour
 * shows only in the colour step's swatches and sample (brandVars).
 */
export function brandVars(color: string | null): CSSProperties {
  const theme = brandTheme(color);
  return { "--hm-det-brand": theme.brand, "--hm-det-on-brand": theme.onBrand } as CSSProperties;
}

/** The logo on its white tile, or the event's initials in ink, as on the signed-in event strip. Decorative. */
export function Tile({ src, name, size }: { src: string | null; name: string; size?: "lg" | "sm" | "xs" }) {
  return (
    <span className={`hm-det-tile${size ? ` hm-det-tile--${size}` : ""}`} aria-hidden="true">
      {src ? <img src={src} alt="" decoding="async" /> : eventInitials(name)}
    </span>
  );
}

/** The cover in the ink duotone, or the plain ink header the event page shows without one. */
export function Cover({ src, className, children }: { src: string | null; className?: string; children?: ReactNode }) {
  const classes = ["hm-det-cover", src ? "hm-photo" : "hm-det-cover--none", className ?? ""].filter(Boolean).join(" ");
  return (
    <span className={classes}>
      {src ? <img src={src} alt="" decoding="async" /> : null}
      {children}
    </span>
  );
}

export interface PreviewEvent {
  name: string;
  startsAt: string | null;
  timezoneName: string;
  coverSrc: string | null;
  logoSrc: string | null;
}

/** The homepage's event card (app/page.tsx EventCard): cover, else logo, else initials; the name and the day. */
export function EventCardPreview({ event }: { event: PreviewEvent }) {
  return (
    <div className="hm-det-card">
      {event.coverSrc ? (
        <span className="hm-det-card__media hm-photo"><img src={event.coverSrc} alt="" decoding="async" /></span>
      ) : event.logoSrc ? (
        <span className="hm-det-card__media hm-det-card__logo"><img src={event.logoSrc} alt="" decoding="async" /></span>
      ) : (
        <span className="hm-det-card__media hm-det-card__type" aria-hidden="true"><span>{eventInitials(event.name)}</span></span>
      )}
      <strong>{event.name}</strong>
      <span>{formatDate(event.startsAt, event.timezoneName)}</span>
    </div>
  );
}

/**
 * The event page as a runner opens it (EventHero): the cover (or plain ink) with the name and no
 * logo, then "Find your race photos". The logo shows only after sign-in (EventStrip).
 */
export function EventPagePreview({ event, phone = false }: { event: PreviewEvent; phone?: boolean }) {
  return (
    <div className={`hm-det-pv${phone ? " hm-det-pv--phone" : ""}`}>
      <Cover src={event.coverSrc}>
        <span className="hm-det-pv__title">
          <span>{event.name}</span>
        </span>
      </Cover>
      <div className="hm-det-pv__find">
        <strong>Find your race photos</strong>
        <span className="hm-det-pv__input" aria-hidden="true" />
        <span className="hm-det-pv__button" aria-hidden="true">Email me a code</span>
      </div>
    </div>
  );
}
