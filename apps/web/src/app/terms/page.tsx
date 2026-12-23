/* eslint-disable @next/next/no-img-element -- the photo is a small static file; the Next image
   optimizer is not used. */
import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CONTACT_EMAIL } from "../../lib/contact.ts";
import "../public.css";
import "../help.css";

export const metadata = { title: "Terms · Fotosho" };

/*
 * Terms of use. The owner approved the text on 8 December 2026 (P4-002, FR-PUB-04); the sign-in
 * sentence in the first term was reworded on 15 December 2026 (8d5910f). Any change to the terms
 * needs her approval, and the last-updated date below must move with it.
 *
 * Layout (P6-051, 23 December 2026): layout A, "Split photo", of the canvas "Terms of use page
 * layouts". A race photo and the title fill the left side; the terms read down the right.
 */
export default function TermsPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <div className="hm-terms">
          <div className="hm-terms__side hm-on-ink">
            <img src="/img/home/hero/runners-toward.jpg" width={1600} height={937} alt="" decoding="async" />
            <div className="hm-terms__title">
              <h1>Terms of use</h1>
              <p>The rules for using a race photo gallery.</p>
              <p className="hm-terms__date">Last updated <time dateTime="2026-12-15">15 December 2026</time></p>
            </div>
          </div>
          <div className="hm-terms__list">
            <section className="hm-terms__s" aria-labelledby="gallery">
              <h2 id="gallery">Using the gallery</h2>
              <p>
                Sign in only with the email address you registered with, using the one-time code we send to it, and never share
                your code. Do not try to reach other runners&apos; photos or data, or to get around the limits on sign-in attempts.
              </p>
            </section>
            <section className="hm-terms__s" aria-labelledby="photos">
              <h2 id="photos">Photos</h2>
              <p>
                Gallery previews are watermarked and are for viewing. Photos remain the property of the event organizer or its
                photographers; download and use rights, where offered, are set out when you get a photo.
              </p>
            </section>
            <section className="hm-terms__s" aria-labelledby="availability">
              <h2 id="availability">Availability</h2>
              <p>
                A gallery is open while its event is published. The organizer can close it, and photos can be removed at any time.
              </p>
            </section>
            <section className="hm-terms__s" aria-labelledby="questions">
              <h2 id="questions">Questions</h2>
              <p>
                See the <Link className="hm-link" href="/privacy">privacy policy</Link> or <Link className="hm-link" href="/contact">contact us</Link>.
              </p>
              <a className="hm-terms__mail" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
            </section>
          </div>
        </div>
      </main>
      <PublicFooter current="terms" />
    </div>
  );
}
