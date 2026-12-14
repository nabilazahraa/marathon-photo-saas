import type { PublicEvent } from "../lib/types.ts";
import { galleryModeLabel } from "../lib/gallery-mode-label.ts";
import { formatDateTime } from "./format.ts";
import { Icon } from "./Icon.tsx";
import { EventCover, EventLogoTile, publicBrandingSrc } from "./EventBranding.tsx";

/**
 * The event's banner: its cover (or the brand colour with a course-line pattern), the logo on
 * a white tile overlapping the bottom edge, the organizer and name beside it, then the date,
 * place and gallery status lined up after the logo.
 */
export function EventHero({ event }: { event: PublicEvent }) {
  return (
    <section className="event-hero" aria-labelledby="event-title">
      <EventCover src={publicBrandingSrc(event, "cover")} color={event.brandPrimaryColor} variant="hero" fade>
        <div className="event-hero-title">
          <p>Organized by {event.organizerName}</p>
          <h1 id="event-title">{event.name}</h1>
        </div>
      </EventCover>
      <EventLogoTile
        className="event-hero-logo"
        src={publicBrandingSrc(event, "logo")}
        name={event.name}
        color={event.brandPrimaryColor}
        size="lg"
      />
      <div className="event-hero-facts">
        <p className="event-hero-fact">
          <Icon name="calendar" size={17} />
          <span>{formatDateTime(event.startsAt, event.timezoneName)} ({event.timezoneName})</span>
        </p>
        {event.locationLabel ? (
          <p className="event-hero-fact">
            <Icon name="pin" size={17} />
            <span>{event.locationLabel}</span>
          </p>
        ) : null}
        <span className="brand-badge"><span className="status-dot" /> Gallery live · {galleryModeLabel(event.galleryMode).replace(" gallery", "")}</span>
      </div>
    </section>
  );
}

/** Signed in: a thin strip so the photos stay the focus. */
export function EventStrip({ event }: { event: PublicEvent }) {
  return (
    <section className="event-strip" aria-labelledby="event-title">
      <EventCover src={publicBrandingSrc(event, "cover")} color={event.brandPrimaryColor} variant="strip">
        <span className="event-strip-shade" aria-hidden="true" />
        <div className="event-strip-content">
          <EventLogoTile src={publicBrandingSrc(event, "logo")} name={event.name} color={event.brandPrimaryColor} size="xs" />
          <div>
            <h1 id="event-title">{event.name}</h1>
            <p>{formatDateTime(event.startsAt, event.timezoneName)}{event.locationLabel ? ` · ${event.locationLabel}` : ""}</p>
          </div>
        </div>
      </EventCover>
    </section>
  );
}
