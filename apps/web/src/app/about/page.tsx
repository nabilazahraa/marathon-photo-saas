/* eslint-disable @next/next/no-img-element -- the photos are small static files; the Next image
   optimizer is not used. */
import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { SocialGlyph } from "../../components/SocialGlyph.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";
import { FOUNDERS } from "../../lib/founders.ts";
import "../public.css";

export const metadata = {
  title: "About us · Fotosho",
  description:
    "Fotosho is a race photo platform. We help organizers share their event photos and help every runner find, buy and keep their own.",
};

/*
 * About us (P6-035), built from the owner's locked round 31 board
 * (docs/design/approved/pages/about.html, page-3 copy PublicAbout-s57w): the hero, the three
 * roles, the mission as one display line, the four values (Fair to organizers carries the owner's
 * 20% of 17 December 2026), the riverside photo with the problem text, and the contact band.
 * The link to the photo credits page is under the problem text (P6-052). Who runs fotosho, with
 * the founders' portraits, email and LinkedIn, sits before the contact band (P6-053). The hero and
 * the mission each have a race photo beside the words (P6-055), both from Unsplash (Unsplash
 * License: commercial use allowed, no credit required): Felix yu, unsplash.com/photos/GOm2Q40oWeU,
 * and Jefferson Sees, unsplash.com/photos/gilCd9_Jjv0.
 */
export default function AboutPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader current="about" />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-ahero" aria-labelledby="about-title">
          <div className="hm-container hm-pub-ahero__in">
            <div className="hm-pub-ahero__side">
              <h1 id="about-title">Every finish deserves to be remembered.</h1>
              <p className="hm-pub-ahero__lead">We help every runner find, buy and keep their race photos.</p>
              <div className="hm-pub-acts">
                <Link className="hm-btn hm-btn--primary" href="/#events">Find your event</Link>
                <Link className="hm-btn hm-btn--secondary" href="/organizers">For organizers</Link>
              </div>
            </div>
            <figure className="hm-pub-why__photo">
              <img src="/img/about/finish-arms.jpg" width={1280} height={944} alt="" decoding="async" />
            </figure>
          </div>
          <div className="hm-ribbon hm-pub-ribbon" aria-hidden="true" />
        </section>

        <section className="hm-pub-band" id="what" aria-labelledby="what-title">
          <div className="hm-container">
            <div className="hm-pub-head"><h2 id="what-title">One platform, three roles</h2></div>
            <ul className="hm-pub-roles" role="list">
              <li><h3>Runners</h3><p>Found by your bib, or a selfie where allowed. Sign in with an emailed code.</p><Link className="hm-link" href="/photo-discovery">How photo discovery works</Link></li>
              <li><h3>Organizers</h3><p>One workspace for runners, photographers, uploads, prices and payouts.</p><Link className="hm-link" href="/organizers">See how it works</Link></li>
              <li><h3>Photographers</h3><p>Upload from the browser. We make the previews and read the bibs.</p></li>
            </ul>
          </div>
        </section>

        <section className="hm-pub-band hm-pub-band--tint" id="mission" aria-labelledby="mission-title">
          <div className="hm-container">
            <div className="hm-pub-mission">
              <div className="hm-pub-mission__words">
                <h2 id="mission-title">Our mission</h2>
                <p className="hm-pub-mission__big">Months of training, one unforgettable morning.</p>
                <p className="hm-pub-mission__text">Every runner should get the photos from it, and every organizer a fair, simple way to deliver them.</p>
              </div>
              <figure className="hm-pub-why__photo">
                <img src="/img/about/morning-run.jpg" width={1280} height={960} alt="" loading="lazy" decoding="async" />
              </figure>
            </div>
          </div>
        </section>

        <section className="hm-pub-band" id="values" aria-labelledby="values-title">
          <div className="hm-container">
            <div className="hm-pub-head"><h2 id="values-title">What we stand for</h2></div>
            <ul className="hm-pub-idx hm-pub-idx--values" role="list">
              <li><h3>Privacy first</h3><p>A bib alone never opens a gallery. Selfies are deleted within 24 hours.</p></li>
              <li><h3>Respect for the work</h3><p>Watermarked previews. Clean copies go only to the runner in the photo.</p></li>
              <li><h3>Fair to organizers</h3><p>We keep 20% of each sale and pay out the rest. Events on an earlier photo plan keep that plan.</p></li>
              <li><h3>Ready for race day</h3><p>Whole batches upload at once. Runners see photos the moment they’re published.</p></li>
            </ul>
          </div>
        </section>

        <section className="hm-pub-band hm-pub-band--tint" id="why" aria-labelledby="why-title">
          <div className="hm-container hm-pub-why">
            <figure className="hm-pub-why__photo">
              <img src="/img/public/riverside.jpg" width={960} height={720} alt="" loading="lazy" decoding="async" />
            </figure>
            <div className="hm-pub-why__text">
              <h2 id="why-title">Built for a problem every runner knows</h2>
              <p>A big race can mean tens of thousands of photos, and runners scrolling for hours to find themselves.</p>
              <p>Fotosho sorts them by runner and tracks every sale.</p>
              <Link className="hm-link hm-pub-why__credits" href="/photo-credits">Photo credits</Link>
            </div>
          </div>
        </section>

        <section className="hm-pub-band" id="who" aria-labelledby="who-title">
          <div className="hm-container hm-pub-crew">
            <div className="hm-pub-crew__intro">
              <h2 id="who-title">Who runs fotosho</h2>
              <p>Based in Pakistan.</p>
            </div>
            <ul className="hm-pub-crew__list" role="list">
              {FOUNDERS.map((founder) => (
                <li key={founder.email}>
                  <div className="hm-pub-crew__photo">
                    <img src={founder.photo} width={400} height={400} alt={`Portrait of ${founder.name}`} loading="lazy" decoding="async" />
                  </div>
                  <h3>{founder.name}</h3>
                  <p>{founder.role}</p>
                  <a className="hm-link" href={`mailto:${founder.email}`}>{founder.email}</a>
                  <a className="hm-link" href={founder.linkedin} target="_blank" rel="noopener noreferrer">
                    <SocialGlyph name="LinkedIn" />
                    <span>LinkedIn<span className="visually-hidden">{`: ${founder.name} (opens in a new tab)`}</span></span>
                  </a>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="hm-pub-talk hm-on-ink" id="contact" aria-labelledby="contact-title">
          <div className="hm-ribbon hm-pub-ribbon hm-pub-ribbon--top" aria-hidden="true" />
          <div className="hm-container hm-pub-talk__in">
            <h2 id="contact-title">Let’s talk about your next race</h2>
            <div className="hm-pub-talk__ways">
              <a className="hm-pub-talk__mail" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
              <a href={WHATSAPP_URL} className="hm-link" target="_blank" rel="noopener noreferrer">
                WhatsApp {WHATSAPP_DISPLAY}
                <span className="visually-hidden"> (opens in a new tab)</span>
              </a>
            </div>
            <p className="hm-pub-talk__note">For a question about a photo from your race, please ask your event’s organizer first.</p>
          </div>
        </section>
      </main>
      <PublicFooter />
    </div>
  );
}
