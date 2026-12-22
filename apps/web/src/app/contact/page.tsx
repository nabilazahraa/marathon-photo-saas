/* eslint-disable @next/next/no-img-element -- the band photo is a small static file; the Next image
   optimizer is not used. */
import Link from "next/link";
import type { ReactNode } from "react";
import { Icon } from "../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";
import "../public.css";
import "../help.css";

export const metadata = { title: "Contact · Fotosho" };

/** The quick answers, in the order runners meet the problems: photos, sign-in, downloads, privacy. */
const ANSWERS: { q: string; a: ReactNode }[] = [
  { q: "My photos aren’t there yet", a: "Photos appear once the organizer has matched and published them, and more can arrive after the race. Check back later, or ask your organizer." },
  { q: "A photo isn’t me", a: "Choose “This isn’t me” on the photo and it leaves your gallery. If a photo has no such button, ask your organizer." },
  { q: "No code arrived", a: "Check your spam folder and that you used the email you registered with, then ask for a new code on the event’s sign-in page. Codes last 10 minutes." },
  { q: "Too many attempts", a: "Sign-in pauses after repeated wrong codes. Try again later." },
  { q: "Where are my downloads?", a: "Sign in to your event and open Your orders. Your downloads are there, full quality, until the gallery closes." },
  { q: "What happens to my selfie?", a: <>It is deleted within 24 hours. Face data for an event goes when its gallery closes or 90 days after the event, whichever comes first. <Link className="hm-link" href="/privacy">Privacy policy</Link></> },
];

/** What helps us answer in one reply. */
const SEND = ["Your event’s name", "Your bib number", "Your order details, for a payment question"];

/*
 * Contact and support (P6-048, the user's choice of 23 December 2026 from the canvas 'Contact and
 * support page layouts': layout C with layout D's quick answers in place of the answer cards).
 * Quick answers that open and close, a search band that sends runners to their race (a
 * full-width tinted band since P6-049), then the photo and ink band with the email set large, WhatsApp and what to send, and a strip for
 * organizers and photographers. It replaces the round 32 board (P6-036).
 *
 * Contact stays an email link and a WhatsApp link (owner decision, 15 December 2026): there is
 * still no message form, since the site sends no outbound messages for visitors. The one form on
 * the page is the homepage's event search, a GET to /#events. No reply time or opening hours are
 * stated: none has been decided.
 */
export default function ContactPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-dhead" aria-labelledby="contact-title">
          <div className="hm-container">
            <h1 id="contact-title">Contact and support</h1>
            <p className="hm-pub-dhead__lead">Most answers are on this page. If yours isn’t, write to us.</p>
          </div>
        </section>

        <section className="hm-help-qa" id="runners" aria-labelledby="answers-title">
          <div className="hm-container">
            <div className="hm-help-qa__in">
              <div className="hm-help-qa__side">
                <h2 id="answers-title">Quick answers</h2>
                <p>For anything about one race, ask your event’s organizer, named on the event page.</p>
                <p className="hm-help-qa__note">Never share your sign-in code.</p>
              </div>
              <div className="hm-pub-pols">
                {ANSWERS.map((item, index) => (
                  <details className="hm-pub-pol hm-help-q" key={item.q} open={index === 0}>
                    <summary><h3>{item.q}</h3></summary>
                    <div className="hm-pub-pol__b"><p>{item.a}</p></div>
                  </details>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* P6-049: the search is a full-width tinted band that sits directly on the contact band. */}
        <section className="hm-help-findband" aria-labelledby="find-title">
          <div className="hm-container">
            <div className="hm-help-find">
              <h2 id="find-title">Looking for your photos?</h2>
              <form className="hm-help-find__form" method="get" action="/#events" role="search" aria-labelledby="find-title">
                <label className="visually-hidden" htmlFor="contact-event-search">Search for an event</label>
                <input className="hm-input" id="contact-event-search" name="name" type="search" placeholder="Search events" autoComplete="off" maxLength={100} />
                <button className="hm-btn hm-btn--primary" type="submit">Search</button>
              </form>
            </div>
          </div>
        </section>

        <section className="hm-help-split hm-on-ink" id="contact-us" aria-labelledby="talk-title">
          <figure className="hm-photo hm-help-split__photo">
            <img src="/img/home/hero/runners-above.jpg" width={1600} height={1050} alt="" loading="lazy" decoding="async" />
          </figure>
          <div className="hm-help-split__b">
            <h2 id="talk-title">Still stuck? Write to us.</h2>
            <a className="hm-pub-talk__mail" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
            <a href={WHATSAPP_URL} target="_blank" rel="noopener noreferrer" className="hm-help-split__wa">
              <Icon name="chat" size={22} />
              WhatsApp {WHATSAPP_DISPLAY}
              <span className="visually-hidden"> (opens in a new tab)</span>
            </a>
            <div className="hm-help-send">
              <h3>Before you write</h3>
              {/* role="list" keeps list semantics in Safari, which drops them with list-style: none. */}
              <ul role="list">
                {SEND.map((line) => (
                  <li key={line}><span className="hm-help-tick" aria-hidden="true"><Icon name="check" size={16} /></span>{line}</li>
                ))}
                <li className="hm-help-send__never"><span className="hm-help-tick hm-help-tick--no" aria-hidden="true">!</span>Never send us your sign-in code.</li>
              </ul>
            </div>
          </div>
        </section>

        <section className="hm-pub-band" id="staff" aria-labelledby="staff-title">
          <div className="hm-container">
            <h2 className="visually-hidden" id="staff-title">Organizers and photographers</h2>
            <ul className="hm-pub-roles hm-help-roles" role="list">
              <li>
                <span className="hm-help-kicker"><Icon name="flag" size={18} /> Organizers</span>
                <h3>Bring your race to fotosho</h3>
                <p>One workspace for runners, photographers, uploads, sales and payouts.</p>
                <div className="hm-pub-acts hm-help-roles__acts">
                  <a className="hm-btn hm-btn--secondary" href={`mailto:${CONTACT_EMAIL}`}>Talk to us</a>
                  <Link className="hm-link" href="/organizers">How it works for organizers</Link>
                </div>
              </li>
              <li>
                <span className="hm-help-kicker"><Icon name="camera" size={18} /> Photographers</span>
                <h3>Upload to your events</h3>
                <p>Your organizer invites you. Sign in to upload to the events you are assigned.</p>
                <div className="hm-pub-acts hm-help-roles__acts">
                  <Link className="hm-btn hm-btn--secondary" href="/login">Staff sign in</Link>
                </div>
              </li>
            </ul>
          </div>
        </section>
      </main>
      <PublicFooter current="contact" />
    </div>
  );
}
