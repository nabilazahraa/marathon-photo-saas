/* eslint-disable @next/next/no-img-element -- branding images are streamed by this site's own
   routes at their stored size; the Next image optimizer would add a second cache in front. */
import type { ReactNode } from "react";
import type { PublicEvent } from "../lib/types.ts";
import { eventInitials } from "../lib/brand-color.ts";
import { galleryModeLabel } from "../lib/gallery-mode-label.ts";
import { formatDateTime } from "./format.ts";
import { Icon } from "./Icon.tsx";
import { publicBrandingSrc } from "./EventBranding.tsx";

/** The event's cover in full colour, behind the hero or the strip; nothing without a cover. */
function CoverPhoto({ event }: { event: PublicEvent }) {
  const cover = publicBrandingSrc(event, "cover");
  if (!cover) return null;
  return (
    <figure className="hm-photo hm-evhero__photo">
      <img src={cover} alt="" decoding="async" fetchPriority="high" />
    </figure>
  );
}

/**
 * Before sign-in (P6-018, round 14 board): the cover with the public header on it, "All events",
 * the organizer, the name in big condensed caps, the date with its timezone, the place and the
 * gallery, and the find-your-photos panel on the right, standing on the checkered start line.
 */
export function EventHero({ event, children }: { event: PublicEvent; children: ReactNode }) {
  return (
    <section className="hm-evhero hm-on-ink" aria-labelledby="event-title">
      <CoverPhoto event={event} />
      <div className="hm-evhero__body">
        <div className="hm-container hm-evhero__grid">
          <div className="hm-evhero__head">
            <a className="hm-evback" href="/#events">All events</a>
            <p className="hm-evorg">Organized by {event.organizerName}</p>
            <h1 id="event-title">{event.name}</h1>
            <ul className="hm-evfacts">
              <li>
                <Icon name="calendar" size={20} />
                <span>{formatDateTime(event.startsAt, event.timezoneName)} ({event.timezoneName})</span>
              </li>
              {event.locationLabel ? (
                <li>
                  <Icon name="pin" size={20} />
                  <span>{event.locationLabel}</span>
                </li>
              ) : null}
              <li>
                <Icon name="camera" size={20} />
                <span>Gallery live, {galleryModeLabel(event.galleryMode).replace(" gallery", "").toLowerCase()}</span>
              </li>
            </ul>
          </div>
          <div className="hm-evhero__card">{children}</div>
        </div>
      </div>
      <div className="hm-ribbon hm-evhero__ribbon" aria-hidden="true" />
    </section>
  );
}

/** Signed in (round 14b board): a thin strip with the logo tile, name, date and place, so the photos stay the focus. */
export function EventStrip({ event }: { event: PublicEvent }) {
  const logo = publicBrandingSrc(event, "logo");
  return (
    <section className="hm-evhero hm-evstrip hm-on-ink" aria-labelledby="event-title">
      <CoverPhoto event={event} />
      <div className="hm-evstrip__body">
        <div className="hm-container hm-evstrip__row">
          {logo ? (
            <span className="hm-evlogo"><img src={logo} alt={`${event.name} logo`} decoding="async" /></span>
          ) : (
            <span className="hm-evlogo" aria-hidden="true">{eventInitials(event.name)}</span>
          )}
          <div>
            <h1 id="event-title">{event.name}</h1>
            <p>
              <span>{formatDateTime(event.startsAt, event.timezoneName)}</span>
              {event.locationLabel ? <span><span className="visually-hidden">, </span>{event.locationLabel}</span> : null}
            </p>
          </div>
        </div>
      </div>
      <div className="hm-ribbon hm-evhero__ribbon" aria-hidden="true" />
    </section>
  );
}
