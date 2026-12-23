/* eslint-disable @next/next/no-img-element -- the band photo is a small static file; the Next image
   optimizer is not used. */
import Link from "next/link";
import { Icon } from "../../components/Icon.tsx";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";
import "../public.css";
import "../help.css";

export const metadata = { title: "Terms · Fotosho" };

/*
 * Terms of use (P6-036), laid out as the owner's locked round 32 board
 * (docs/design/approved/pages/terms.html, page-3 copy PublicTerms-8her): the terms as numbered
 * rows with the numbers set large.
 *
 * The terms text is the text the owner approved on 8 December 2026 (P4-002, FR-PUB-04), word for
 * word; a change to it needs her approval. Only the layout and the one-line lead are new.
 *
 * P6-050 (23 December 2026): the rows are compact, with each title beside its text, a last-updated
 * line under the title, and the contact page's photo and ink band at the end. The terms text is
 * unchanged.
 */
export default function TermsPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-dhead hm-help-terms-head" aria-labelledby="terms-title">
          <div className="hm-container">
            <h1 id="terms-title">Terms of use</h1>
            <p className="hm-pub-dhead__lead">The rules for using a race photo gallery.</p>
            <p className="hm-help-updated">Last updated <time dateTime="2026-12-08">8 December 2026</time></p>
          </div>
        </section>

        <section className="hm-help-terms" aria-label="The terms">
          <div className="hm-container">
            <div className="hm-help-term">
              <span className="hm-help-term__n" aria-hidden="true">1</span>
              <div className="hm-help-term__b">
                <h2>Using the gallery</h2>
                <p>
                  Sign in only with the email address you registered with, using the one-time code we send to it, and never share
                  your code. Do not try to reach other runners&apos; photos or data, or to get around the limits on sign-in attempts.
                </p>
              </div>
            </div>
            <div className="hm-help-term">
              <span className="hm-help-term__n" aria-hidden="true">2</span>
              <div className="hm-help-term__b">
                <h2>Photos</h2>
                <p>
                  Gallery previews are watermarked and are for viewing. Photos remain the property of the event organizer or its
                  photographers; download and use rights, where offered, are set out when you get a photo.
                </p>
              </div>
            </div>
            <div className="hm-help-term">
              <span className="hm-help-term__n" aria-hidden="true">3</span>
              <div className="hm-help-term__b">
                <h2>Availability</h2>
                <p>
                  A gallery is open while its event is published. The organizer can close it, and photos can be removed at any time.
                </p>
              </div>
            </div>
            <div className="hm-help-term hm-help-term--ask">
              <span className="hm-help-term__n" aria-hidden="true">4</span>
              <div className="hm-help-term__b">
                <h2>Questions</h2>
                <p>
                  See the <Link className="hm-link" href="/privacy">privacy policy</Link> or <Link className="hm-link" href="/contact">contact us</Link>.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section className="hm-help-split hm-help-split--short hm-on-ink" id="contact-us" aria-labelledby="talk-title">
          <figure className="hm-photo hm-help-split__photo">
            <img src="/img/home/hero/runners-above.jpg" width={1600} height={1050} alt="" loading="lazy" decoding="async" />
          </figure>
          <div className="hm-help-split__b">
            <h2 id="talk-title">A question about these terms? Write to us.</h2>
            <a className="hm-pub-talk__mail" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
            <a href={WHATSAPP_URL} target="_blank" rel="noopener noreferrer" className="hm-help-split__wa">
              <Icon name="chat" size={22} />
              WhatsApp {WHATSAPP_DISPLAY}
              <span className="visually-hidden"> (opens in a new tab)</span>
            </a>
          </div>
        </section>
      </main>
      <PublicFooter current="terms" />
    </div>
  );
}
