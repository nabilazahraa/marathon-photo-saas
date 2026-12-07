import Link from "next/link";
import { ApiError } from "../lib/api-client.ts";
import { directoryHref, directoryQuery, parseDirectorySearch } from "../lib/directory.ts";
import type { Page, PublicEvent } from "../lib/types.ts";
import type { SearchParams } from "../components/Flash.tsx";
import { formatDateTime } from "../components/format.ts";
import { Icon } from "../components/Icon.tsx";
import { PublicHeader, PublicFooter } from "../components/PublicChrome.tsx";
import { RaceArtwork } from "../components/RaceArtwork.tsx";
import { openWorkspace } from "../server/auth-actions.ts";
import { publicClient } from "../server/public-api.ts";

export const dynamic = "force-dynamic";
export const metadata = { title: "Every finish has a story · Marathon Photo" };

export default async function DirectoryPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const search = parseDirectorySearch(await searchParams);
  let page: Page<PublicEvent> | null = null;
  let failed = false;
  try {
    page = await publicClient().get<Page<PublicEvent>>("/v1/events", directoryQuery(search));
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    failed = true;
  }
  const filtered = Boolean(search.name || search.from || search.before);
  return (
    <>
      <PublicHeader />
      <main className="directory-main" id="main-content">
        <section className="hero" aria-labelledby="hero-title">
          <div className="hero-copy">
            <p className="eyebrow"><span className="status-dot" /> FOR EVERY RUNNER. EVERY MILE.</p>
            <h1 id="hero-title">The race ends.<br />The story <span className="serif-word">stays.</span></h1>
            <p className="hero-description">Early starts. Loud cheers. That finish-line feeling.<br className="desktop-break" /> Find the event. Remember every moment.</p>
            <Link className="button button-primary" href="#events">Find your event <Icon name="arrow" size={18} /></Link>
            <div className="hero-caption"><span className="caption-line" /> Your effort deserves to be remembered.</div>
          </div>
          <RaceArtwork />
        </section>

        <section className="directory-section" id="events" aria-labelledby="events-title">
          <div className="section-heading">
            <div><p className="eyebrow">THE EVENT DIRECTORY</p><h2 id="events-title">Find your <span className="serif-word">event.</span></h2></div>
            <p className="section-description">Big city marathons. Local finish lines.<br />It all starts with your event.</p>
          </div>
          <form className="event-filters" method="get" action="/#events" role="search" aria-label="Find an event">
            <label className="name-filter"><span>Search events</span><span className="input-icon"><Icon name="search" size={19} /><input name="name" placeholder="An event name…" defaultValue={search.name} maxLength={100} /></span></label>
            <label><span>From date</span><input type="date" name="from" defaultValue={search.from} /></label>
            <label><span>Before date</span><input type="date" name="before" defaultValue={search.before} /></label>
            <button type="submit">Search events <Icon name="arrow" size={17} /></button>
          </form>
          <div className="results-bar">
            <span>{filtered ? "Search results" : "Published events"}{page ? <span className="count-badge">{page.items.length}{page.nextCursor ? "+" : ""}</span> : null}</span>
            {filtered ? <Link className="text-link" href="/#events">Clear filters</Link> : <span className="results-note"><span className="status-dot" /> From our event organizers</span>}
          </div>
          {failed ? (
            <div className="empty-state" role="status">
              <span className="empty-icon"><Icon name="calendar" size={28} /></span>
              <h3>A quick pause at the start line.</h3>
              <p>We couldn’t load the events right now. Please try again in a moment.</p>
              <Link className="button button-outline" href={directoryHref(search)}>Try again <Icon name="arrow" size={16} /></Link>
            </div>
          ) : page && page.items.length === 0 ? (
            <div className="empty-state">
              <span className="empty-icon"><Icon name={filtered ? "search" : "calendar"} size={28} /></span>
              <h3>{filtered ? "No finish lines found. Yet." : "The next story is on its way."}</h3>
              <p>{filtered ? "Try another event name or a wider date range." : "Events will appear here when organizers publish them. Check back soon."}</p>
              {filtered ? <Link className="button button-outline" href="/#events">See all events <Icon name="arrow" size={16} /></Link> : null}
            </div>
          ) : (
            <div className="event-grid">
              {page?.items.map((event, index) => (
                <article className="event-card" key={event.id}>
                  <Link className={`event-card-art art-variant-${index % 3}`} href={`/events/${event.id}`} tabIndex={-1} aria-hidden="true">
                    <div className="mini-track"><span /><span /><span /><span /></div>
                    <span className="event-art-label">RACE DAY / {String(index + 1).padStart(2, "0")}</span>
                    <span className="event-art-name">{event.name}</span>
                    <span className="event-art-arrow"><Icon name="arrow" size={22} /></span>
                  </Link>
                  <div className="event-card-body">
                    <div className="event-card-meta"><span className="badge"><span className="status-dot" /> Published</span><span>{event.galleryMode === "free" ? "Free gallery" : "Paid gallery"}</span></div>
                    <h3><Link href={`/events/${event.id}`}>{event.name}</Link></h3>
                    <p><Icon name="calendar" size={16} />{formatDateTime(event.startsAt, event.timezoneName)}</p>
                    {event.locationLabel ? <p><Icon name="pin" size={16} />{event.locationLabel}</p> : null}
                    <div className="event-organizer"><span>By {event.organizerName}</span><Link href={`/events/${event.id}`} aria-label={`View ${event.name}`}><Icon name="arrow" size={18} /></Link></div>
                  </div>
                </article>
              ))}
            </div>
          )}
          {page?.nextCursor ? <div className="pagination"><Link className="button button-outline" href={`${directoryHref(search, page.nextCursor)}#events`}>More events <Icon name="arrow" size={17} /></Link></div> : null}
        </section>

        <aside className="organizer-callout">
          <span className="callout-icon"><Icon name="camera" size={28} /></span>
          <div><p className="eyebrow">BEHIND THE FINISH LINE?</p><h2>Your event. Every detail in one place.</h2><p>One workspace for organizers and their photography teams.</p></div>
          <form action={openWorkspace} style={{ display: "contents" }}>
            <button type="submit" className="button button-outline">Staff workspace <Icon name="arrow" size={17} /></button>
          </form>
        </aside>
      </main>
      <PublicFooter />
    </>
  );
}
