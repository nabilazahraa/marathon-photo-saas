/* eslint-disable @next/next/no-img-element -- the homepage photos are small static files and
   event covers are streamed by this site's own routes; the Next image optimizer is not used. */
import type { CSSProperties } from "react";
import Link from "next/link";
import { ApiError } from "../lib/api-client.ts";
import { eventInitials } from "../lib/brand-color.ts";
import { directoryHref, directoryQuery, parseDirectorySearch } from "../lib/directory.ts";
import type { Page, PublicEvent } from "../lib/types.ts";
import type { SearchParams } from "../components/Flash.tsx";
import { formatDate } from "../components/format.ts";
import { publicBrandingSrc } from "../components/EventBranding.tsx";
import { PublicHeader, PublicFooter } from "../components/PublicChrome.tsx";
import { publicClient } from "../server/public-api.ts";
import { HeroSlideshow } from "../components/HeroSlideshow.tsx";
import { COURSE_PHOTO, faceCorners, HERO_SLIDES } from "../lib/hero-slides.ts";
import { findCorners, findLine, SHOWCASE_FINDS, SHOWCASE_PHOTO, zoomStyle } from "../lib/showcase.ts";
import "./home.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "Every finish has a story · Fotosho" };

/*
 * The homepage (P6-015), built from the owner's approved round 11 board
 * (docs/design/approved/boards/Homepage4-hpri.dc.html): events first. A short hero with one
 * event search, the published events straight under it, then how runners get their photos and
 * what organizers and photographers do. The events, their covers and logos are real; the board's
 * sample events are not shipped.
 */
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
    <div className="hm hm-home">
      <PublicHeader onPhoto />
      <main className="hm-home__main" id="main-content">
        <section className="hm-hero hm-on-ink" aria-labelledby="hero-title">
          <HeroSlideshow slides={HERO_SLIDES} />
          <div className="hm-hero__body">
            <div className="hm-container">
              <h1 id="hero-title">The race ends.<br />The story stays.</h1>
              <form className="hm-search" method="get" action="/#events" role="search" aria-label="Find an event">
                <label className="visually-hidden" htmlFor="event-search">Search for an event</label>
                <input className="hm-input" id="event-search" name="name" type="search" placeholder="Search events" autoComplete="off" defaultValue={search.name} maxLength={100} />
                <button className="hm-btn hm-btn--primary" type="submit">Search</button>
              </form>
              <p className="lead">Find your race, then every photo of you, by bib or selfie.</p>
            </div>
          </div>
          <div className="hm-ribbon hm-hero__ribbon" aria-hidden="true" />
        </section>

        <section className="hm-events" id="events" aria-labelledby="events-title">
          <div className="hm-container">
            <div className="hm-headrow">
              <h2 id="events-title">Find your event</h2>
              {filtered ? (
                <p className="hm-results">
                  Search results{page ? <span className="hm-results__count num">{page.items.length}{page.nextCursor ? "+" : ""}</span> : null}
                  <Link className="hm-link" href="/#events">Clear filters</Link>
                </p>
              ) : null}
            </div>
            {failed ? (
              <div className="hm-state" role="status">
                <h3>A quick pause at the start line.</h3>
                <p>We couldn’t load the events right now. Please try again in a moment.</p>
                <Link className="hm-btn hm-btn--secondary" href={directoryHref(search)}>Try again</Link>
              </div>
            ) : page && page.items.length === 0 ? (
              <div className="hm-state">
                <h3>{filtered ? "No finish lines found. Yet." : "The next story is on its way."}</h3>
                <p>{filtered ? "Try another event name." : "Events will appear here when organizers publish them. Check back soon."}</p>
                {filtered ? <Link className="hm-btn hm-btn--secondary" href="/#events">See all events</Link> : null}
              </div>
            ) : (
              <ul className="hm-cards">
                {page?.items.map((event) => <EventCard key={event.id} event={event} />)}
              </ul>
            )}
            {page?.nextCursor ? (
              <div className="hm-more">
                <Link className="hm-btn hm-btn--secondary" href={`${directoryHref(search, page.nextCursor)}#events`}>More events</Link>
              </div>
            ) : null}
          </div>
        </section>

        <section className="hm-steps hm-on-ink" id="how" aria-labelledby="steps-title">
          <div className="hm-container">
            <h2 id="steps-title">Your photos in three steps</h2>
            <p className="hm-steps__lead">No account or password needed.</p>
            <ol className="hm-steps__list">
              <li>
                <div className="hm-steps__title"><span className="hm-steps__n" aria-hidden="true">1</span><h3>Find your event</h3></div>
                <div className="hm-mock" role="img" aria-label="The event search finding your race, its photos live">
                  <div className="hm-mock__field"><SearchGlyph /><span>Your race</span><span className="hm-mock__caret" /></div>
                  <div className="hm-mock__result"><b>Your race</b><span>Race day</span><span className="hm-mock__tag">Photos live</span></div>
                </div>
                <p>Search by name, or pick it above.</p>
              </li>
              <li>
                <div className="hm-steps__title"><span className="hm-steps__n" aria-hidden="true">2</span><h3>Verify your email</h3></div>
                <div className="hm-mock" role="img" aria-label="Your registered email entered, and five of the six digits of the one-time code typed in">
                  <div className="hm-mock__field"><MailGlyph /><span>Your registered email</span></div>
                  <div className="hm-mock__code"><span>4</span><span>8</span><span>2</span><span>1</span><span>9</span><span className="is-active"><span className="hm-mock__caret" /></span></div>
                  <p className="hm-mock__note">Code sent</p>
                </div>
                <p>Enter your registered email and the <span className="nowrap">one-time</span> code we send.</p>
              </li>
              <li>
                <div className="hm-steps__title"><span className="hm-steps__n hm-steps__n--finish" aria-hidden="true">3</span><h3>Choose, pay, download</h3></div>
                <div className="hm-mock" role="img" aria-label="Three of your photos, two of them selected, and a download button">
                  <div className="hm-mock__thumbs">
                    <figure className="hm-photo is-picked"><img src="/img/home/pick-1.jpg" width={240} height={300} alt="" loading="lazy" decoding="async" /><span className="hm-mock__check"><TickGlyph /></span></figure>
                    <figure className="hm-photo is-picked"><img src="/img/home/pick-2.jpg" width={240} height={300} alt="" loading="lazy" decoding="async" /><span className="hm-mock__check"><TickGlyph /></span></figure>
                    <figure className="hm-photo"><img src="/img/home/pick-3.jpg" width={240} height={300} alt="" loading="lazy" decoding="async" /></figure>
                  </div>
                  <div className="hm-mock__bar"><span>2 photos selected</span><span className="hm-mock__btn">Download</span></div>
                </div>
                <p>Pick photos, pay, and download full quality instantly.</p>
              </li>
            </ol>
            <div className="hm-steps__cta">
              <Link className="hm-btn hm-btn--primary" href="/#events">Find my photos</Link>
            </div>
          </div>
        </section>

        <section className="hm-showcase" aria-labelledby="showcase-title">
          <div className="hm-container hm-showcase__box">
            <div className="hm-showcase__head">
              <h2 id="showcase-title">Every frame you are in</h2>
              <p className="lead">We read the number on your chest in every photo from the course. Bib hidden? A selfie finds your face.</p>
            </div>
            <div className="hm-find">
              {/* One race photo with the hero's detection box on a face and on a bib (an illustration). */}
              <figure className="hm-find__photo hm-photo">
                <img src={SHOWCASE_PHOTO.src} width={SHOWCASE_PHOTO.width} height={SHOWCASE_PHOTO.height} alt={SHOWCASE_PHOTO.alt} loading="lazy" decoding="async" />
                {SHOWCASE_FINDS.map((find) => <span key={find.key} className="hm-find__line" style={findLine(find)} aria-hidden="true" />)}
                {SHOWCASE_FINDS.flatMap((find) =>
                  findCorners(find).map((mark) => (
                    <FindCorner key={`${find.key}-${mark.corner}`} corner={mark.corner} edge style={{ left: mark.left, top: mark.top, width: mark.width }} />
                  )),
                )}
              </figure>
              {/* role="list" keeps list semantics in Safari, which drops them with list-style: none. */}
              <ul className="hm-find__list" role="list">
                {SHOWCASE_FINDS.map((find) => (
                  <li key={find.key} className="hm-find__item" style={{ top: find.box[1] + "%" }}>
                    <span className="hm-find__zoom" aria-hidden="true">
                      <span className="hm-find__crop"><img src={SHOWCASE_PHOTO.src} width={SHOWCASE_PHOTO.width} height={SHOWCASE_PHOTO.height} alt="" loading="lazy" decoding="async" style={zoomStyle(find)} /></span>
                      <FindCorner corner="tl" />
                      <FindCorner corner="br" />
                    </span>
                    <p className="hm-find__text">
                      <span className="hm-find__label">{find.label}</span>
                      <strong className="hm-find__value">{find.value}</strong>
                      <span className="hm-find__note">{find.note}</span>
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section className="hm-staff" id="organizers" aria-labelledby="staff-title">
          <div className="hm-container hm-course">
            <div className="hm-course__panel hm-on-ink">
              {/* The hero's last photo, decorative, with the logo's brackets on its faces. */}
              <figure className="hm-course__photo" aria-hidden="true">
                <span className="hm-course__shot">
                  <img src={COURSE_PHOTO.src} width={COURSE_PHOTO.width} height={COURSE_PHOTO.height} alt="" loading="lazy" decoding="async" />
                  {COURSE_PHOTO.faces.flatMap((face, f) =>
                    faceCorners(COURSE_PHOTO, face).map((mark) => (
                      <svg key={`${f}-${mark.corner}`} className={`hm-face hm-face--${mark.corner}`} viewBox="0 0 100 100" fill="none" focusable="false" style={{ left: mark.left, top: mark.top, width: mark.width }}>
                        <path d={mark.corner === "tl" ? "M10 60V30q0-20 20-20h30" : "M90 40v30q0 20-20 20H40"} strokeLinecap="round" vectorEffect="non-scaling-stroke" />
                      </svg>
                    )),
                  )}
                </span>
              </figure>
              <h2 id="staff-title">Bring your race to fotosho</h2>
              <div className="hm-course__acts">
                <Link className="hm-btn hm-btn--primary" href="/contact">Talk to us</Link>
                <Link className="hm-btn hm-btn--on-ink" href="/login">Staff sign in</Link>
              </div>
              <div className="hm-ribbon hm-course__ribbon" aria-hidden="true" />
            </div>
            {/* role="list" keeps list semantics in Safari, which drops them with list-style: none. */}
            <ol className="hm-course__stages" role="list">
              <li className="hm-course__stage">
                <span className="hm-course__n" aria-hidden="true">1</span>
                <div className="hm-course__head"><h3>Before the start</h3><p className="hm-course__who"><FlagGlyph />Organizers</p></div>
                <ul role="list">
                  <li><Tick />Publish your event and upload the roster</li>
                  <li><Tick />Invite your team, each limited to their own events</li>
                </ul>
              </li>
              <li className="hm-course__stage">
                <span className="hm-course__n" aria-hidden="true">2</span>
                <div className="hm-course__head"><h3>On the course</h3><p className="hm-course__who"><CameraGlyph />Photographers</p></div>
                <ul role="list">
                  <li><Tick />Upload straight to the events you’re assigned</li>
                  <li><Tick />Bib matches appear as you upload</li>
                  <li><Tick />See only your own events, never the roster</li>
                </ul>
              </li>
              <li className="hm-course__stage">
                <span className="hm-course__n" aria-hidden="true">3</span>
                <div className="hm-course__head"><h3>After the finish</h3><p className="hm-course__who"><FlagGlyph />Organizers</p></div>
                <ul role="list">
                  <li><Tick />Your participants buy their photos</li>
                  <li><Tick />Follow sales, payouts and invoices</li>
                </ul>
              </li>
              <li className="hm-course__flag" aria-hidden="true" />
            </ol>
          </div>
        </section>
      </main>
      <PublicFooter credits={<PhotoCredits />} />
    </div>
  );
}

/** One published event: its cover (in colour), else its logo, else its initials; name and day. */
function EventCard({ event }: { event: PublicEvent }) {
  const cover = publicBrandingSrc(event, "cover");
  const logo = cover ? null : publicBrandingSrc(event, "logo");
  return (
    <li className="hm-card">
      {cover ? (
        <figure className="hm-card__media hm-photo"><img src={cover} alt="" loading="lazy" decoding="async" /></figure>
      ) : logo ? (
        <div className="hm-card__media hm-card__logo"><img src={logo} alt="" loading="lazy" decoding="async" /></div>
      ) : (
        <div className="hm-card__media hm-card__type" aria-hidden="true"><span className="hm-card__figure">{eventInitials(event.name)}</span></div>
      )}
      <h3><Link href={`/events/${event.id}`}>{event.name}</Link></h3>
      <time dateTime={event.startsAt ?? undefined}>{formatDate(event.startsAt, event.timezoneName)}</time>
    </li>
  );
}

/** Credits for the photographs this page shows, all from Wikimedia Commons. */
function PhotoCredits() {
  return (
    <>
      Photographs, cropped, the hero also tinted:{" "}
      <a href="https://commons.wikimedia.org/wiki/File:Human_running_gait_-_terminal_swing_to_heel_strike_(runner_with_Asics_Metaspeed_Edge_Paris_-_2024_Ljubljana_Marathon).jpg">Petar Milošević</a>{" "}
      (<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>);{" "}
      <a href="https://commons.wikimedia.org/wiki/File:Runners_along_the_Seine_in_the_2007_Paris_Marathon.jpg">gadl</a>{" "}
      (<a href="https://creativecommons.org/licenses/by-sa/2.0/">CC BY-SA 2.0</a>);{" "}
      <a href="https://commons.wikimedia.org/wiki/File:2021_London_Marathon.jpg">DanHuddleston</a>{" "}
      (<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>); all via Wikimedia Commons.
    </>
  );
}

/** One corner of the hero's detection box (the logo's bracket); `edge` adds the dark outline it needs on a colour photo. */
function FindCorner({ corner, edge = false, style }: { corner: "tl" | "br"; edge?: boolean; style?: CSSProperties }) {
  const d = corner === "tl" ? "M10 60V30q0-20 20-20h30" : "M90 40v30q0 20-20 20H40";
  return (
    <svg className={`hm-face hm-face--${corner}`} viewBox="0 0 100 100" fill="none" aria-hidden="true" focusable="false" style={style}>
      {edge ? <path className="hm-find__edge" d={d} strokeLinecap="round" vectorEffect="non-scaling-stroke" /> : null}
      <path d={d} strokeLinecap="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** A list tick in the organizer section: a lime tick on an ink tile. */
function Tick() {
  return <span className="hm-course__tick" aria-hidden="true"><TickGlyph /></span>;
}

function FlagGlyph() {
  return <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M3.5 14V2.5M3.5 3h8.5l-2 2.75 2 2.75H3.5" /></svg>;
}

function CameraGlyph() {
  return <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d="M2 5.5h2.5l1-1.5h5l1 1.5H14v7H2z" /><circle cx="8" cy="8.75" r="2.25" /></svg>;
}

function SearchGlyph() {
  return <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true" focusable="false"><circle cx="7" cy="7" r="4.5" /><path d="m10.5 10.5 3.5 3.5" /></svg>;
}

function MailGlyph() {
  return <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true" focusable="false"><rect x="1.75" y="3.25" width="12.5" height="9.5" rx="1.5" /><path d="m2.5 4.5 5.5 4.25 5.5-4.25" /></svg>;
}

function TickGlyph() {
  return <svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" focusable="false"><path d="m2.5 6.25 2.25 2.25 4.75-5" /></svg>;
}
