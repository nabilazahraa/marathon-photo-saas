/* eslint-disable @next/next/no-img-element -- the hero photo is a small static file; the Next image
   optimizer is not used. */
import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";
import "../public.css";

export const metadata = {
  title: "For organizers · Fotosho",
  description: "Fotosho for race organizers: one workspace for runners, photographers, uploads, sales and payouts.",
};

/*
 * For organizers (P6-035), built from the owner's locked round 31 board
 * (docs/design/approved/pages/organizers.html, page-3 copy PublicOrganizers-yqp5): the ink hero
 * with the start-line photo, the four stages as a course ending on the checkered finish, four
 * statements on privacy, the fee set large, the six workspace lines and the ink contact band.
 * The 20% fee is the owner's decision of 17 December 2026; whether the other gallery modes
 * carry a fee is still open, and the page says so.
 */
export default function OrganizersPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader current="organizers" />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-hero hm-on-ink" aria-labelledby="org-title">
          <figure className="hm-pub-hero__photo">
            <img src="/img/auth/start-line.jpg" srcSet="/img/auth/start-line-800.jpg 800w, /img/auth/start-line.jpg 1600w" sizes="(max-width: 60rem) 100vw, 55vw" width={1600} height={1200} alt="" fetchPriority="high" decoding="async" />
          </figure>
          <div className="hm-container hm-pub-hero__in">
            <h1 id="org-title">Give every runner their photos.</h1>
            <p className="hm-pub-hero__lead">Your race-day photos, sorted so each runner finds theirs in seconds.</p>
            <div className="hm-pub-acts">
              <a className="hm-btn hm-btn--primary" href={`mailto:${CONTACT_EMAIL}`}>Talk to us</a>
              <Link className="hm-btn hm-btn--on-ink" href="/photo-discovery">How photos are found</Link>
            </div>
          </div>
          <div className="hm-ribbon hm-pub-ribbon" aria-hidden="true" />
        </section>

        <section className="hm-pub-band" id="how" aria-labelledby="how-title">
          <div className="hm-container">
            <div className="hm-pub-head"><h2 id="how-title">From the start line to every runner</h2></div>
            {/* role="list" keeps list semantics in Safari, which drops them with list-style: none. */}
            <ol className="hm-pub-course" role="list">
              <li className="hm-pub-course__s"><span className="hm-pub-course__m" aria-hidden="true">1</span><h3>Set up your event</h3><p>Your logo, colours and runner list.</p></li>
              <li className="hm-pub-course__s"><span className="hm-pub-course__m" aria-hidden="true">2</span><h3>Invite your photographers</h3><p>They upload to events you assign.</p></li>
              <li className="hm-pub-course__s"><span className="hm-pub-course__m" aria-hidden="true">3</span><h3>Fotosho finds each runner</h3><p>Bibs read from every photo. Selfies if allowed.</p></li>
              <li className="hm-pub-course__s"><span className="hm-pub-course__m" aria-hidden="true">4</span><h3>Publish</h3><p>Runners sign in with an emailed code.</p></li>
              <li className="hm-pub-course__s hm-pub-course__s--fin"><span className="hm-pub-course__flag" aria-hidden="true" /><h3>Every runner has their photos</h3><p>Their own, privately.</p></li>
            </ol>
          </div>
        </section>

        <section className="hm-pub-band hm-pub-band--tint" id="privacy" aria-labelledby="privacy-title">
          <div className="hm-container">
            <div className="hm-pub-head">
              <h2 id="privacy-title">Built to protect your runners</h2>
              <p><Link className="hm-link" href="/privacy">Read the privacy policy</Link></p>
            </div>
            <ul className="hm-pub-facts" role="list">
              <li><h3>Each organizer’s runner data is kept apart</h3></li>
              <li><h3>A bib number alone opens nothing</h3></li>
              <li><h3>Original photos are never public</h3></li>
              <li><h3>Selfie search stays off until you turn it on</h3></li>
            </ul>
          </div>
        </section>

        <section className="hm-pub-band" id="fee" aria-labelledby="fee-title">
          <div className="hm-container hm-pub-fee">
            <p className="hm-pub-fee__big">20%</p>
            <div className="hm-pub-fee__body">
              <h2 id="fee-title">One fee, only when you sell</h2>
              <ul className="hm-pub-fee__list" role="list">
                <li>Taken from what the runner paid, after any coupon.</li>
                <li>A refund returns its fee.</li>
                <li>No charge per upload, photo or runner.</li>
                <li>Free and Prepaid galleries: still being decided.</li>
              </ul>
              <p className="hm-pub-fee__note">This is our new pricing. An event already on an earlier photo plan keeps that plan.</p>
            </div>
          </div>
        </section>

        <section className="hm-pub-band hm-pub-band--tint" id="features" aria-labelledby="features-title">
          <div className="hm-container">
            <div className="hm-pub-head"><h2 id="features-title">In your workspace</h2></div>
            <ul className="hm-pub-idx" role="list">
              <li><h3>Runner list</h3><p>Import a CSV and correct anyone later.</p></li>
              <li><h3>Photographers and uploads</h3><p>Assign events and open uploads.</p></li>
              <li><h3>Bib and selfie matching</h3><p>Bibs on a runner match at once.</p></li>
              <li><h3>Your branding</h3><p>Your logo and colours on every gallery.</p></li>
              <li><h3>Prices and sales</h3><p>Free or paid, with coupons and refunds.</p></li>
              <li><h3>Payouts</h3><p>Every sale adds to your balance, paid by bank transfer.</p></li>
            </ul>
          </div>
        </section>

        <section className="hm-pub-talk hm-on-ink" id="talk" aria-labelledby="talk-title">
          <div className="hm-ribbon hm-pub-ribbon hm-pub-ribbon--top" aria-hidden="true" />
          <div className="hm-container hm-pub-talk__in">
            <h2 id="talk-title">Run your next race with us</h2>
            <div className="hm-pub-talk__ways">
              <a className="hm-pub-talk__mail" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
              <a href={WHATSAPP_URL} className="hm-link" target="_blank" rel="noopener noreferrer">
                WhatsApp {WHATSAPP_DISPLAY}
                <span className="visually-hidden"> (opens in a new tab)</span>
              </a>
            </div>
          </div>
        </section>
      </main>
      <PublicFooter credits={<PhotoCredit />} />
    </div>
  );
}

/** Credit for the hero photograph, from Wikimedia Commons (the sign-in page shows it too). */
function PhotoCredit() {
  return (
    <>
      Photograph, cropped and tinted:{" "}
      <a href="https://commons.wikimedia.org/wiki/File:Chicago_2005_marathon_start.jpg">Richard Smith</a>{" "}
      (<a href="https://creativecommons.org/licenses/by/2.0/">CC BY 2.0</a>), via Wikimedia Commons.
    </>
  );
}
