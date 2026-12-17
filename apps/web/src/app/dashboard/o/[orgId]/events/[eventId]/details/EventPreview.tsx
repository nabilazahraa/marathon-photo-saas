/* eslint-disable @next/next/no-img-element -- branding images come from this site's staff
   branding route at their stored size; the Next image optimizer would add a second cache. */
import type { CSSProperties, ReactNode } from "react";
import { formatDateTime } from "../../../../../../../components/format.ts";
import { brandTheme, eventInitials } from "../../../../../../../lib/brand-color.ts";

/**
 * P6-021 (round 17): the small drawings of what runners see, shared by the Event details and
 * Branding tabs. Without a saved colour they use the fotosho indigo (DEFAULT_BRAND).
 */
export function brandVars(color: string | null): CSSProperties {
  const theme = brandTheme(color);
  return { "--hm-det-brand": theme.brand, "--hm-det-on-brand": theme.onBrand } as CSSProperties;
}

/** The logo on its white tile, or the event's initials in the brand colour. Decorative. */
export function Tile({ src, name, size, color }: { src: string | null; name: string; size?: "lg" | "sm" | "xs"; color: string | null }) {
  return (
    <span className={`hm-det-tile${size ? ` hm-det-tile--${size}` : ""}`} style={brandVars(color)} aria-hidden="true">
      {src ? <img src={src} alt="" decoding="async" /> : eventInitials(name)}
    </span>
  );
}

/** The cover in the ink duotone, or the brand colour when there is none. */
export function Cover({ src, color, className, children }: { src: string | null; color: string | null; className?: string; children?: ReactNode }) {
  const classes = ["hm-det-cover", src ? "hm-photo" : "hm-det-cover--brand", className ?? ""].filter(Boolean).join(" ");
  return (
    <span className={classes} style={brandVars(color)}>
      {src ? <img src={src} alt="" decoding="async" /> : null}
      {children}
    </span>
  );
}

export interface PreviewEvent {
  name: string;
  startsAt: string | null;
  timezoneName: string;
  locationLabel: string | null;
  organizerName: string;
  coverSrc: string | null;
  logoSrc: string | null;
  color: string | null;
}

/** The event card: the cover with the logo tile, the name, the start, the place and the organizer. */
export function EventCardPreview({ event }: { event: PreviewEvent }) {
  return (
    <div className="hm-det-card">
      <Cover src={event.coverSrc} color={event.color}>
        <Tile src={event.logoSrc} name={event.name} size="sm" color={event.color} />
      </Cover>
      <strong>{event.name}</strong>
      <span>{formatDateTime(event.startsAt, event.timezoneName)}</span>
      {event.locationLabel ? <span>{event.locationLabel}</span> : null}
      <span>By {event.organizerName}</span>
    </div>
  );
}

/** The event page as a runner opens it: the cover with the name, then "Find your race photos". */
export function EventPagePreview({ event, phone = false }: { event: PreviewEvent; phone?: boolean }) {
  return (
    <div className={`hm-det-pv${phone ? " hm-det-pv--phone" : ""}`}>
      <Cover src={event.coverSrc} color={event.color}>
        <span className="hm-det-pv__title">
          <Tile src={event.logoSrc} name={event.name} size="sm" color={event.color} />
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
