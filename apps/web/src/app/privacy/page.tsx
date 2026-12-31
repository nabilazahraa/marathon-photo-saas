import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CONTACT_EMAIL } from "../../lib/contact.ts";
import "../public.css";

export const metadata = { title: "Privacy · Fotosho" };

/*
 * Privacy policy (P6-035), laid out as the owner's locked round 31 board
 * (docs/design/approved/pages/privacy.html, page-3 copy PublicPrivacy-aa3k): the four retention
 * times set large, then the policy in five closed rows with a questions box beside them.
 *
 * The policy text in the rows is the text the owner approved on 8 December 2026 (P4-002, FR-PUB-04),
 * word for word, plus the daily totals line of P6-065; a change to it needs her approval. Only the layout around it is new.
 */
export default function PrivacyPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader current="privacy" />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-dhead" aria-labelledby="privacy-title">
          <div className="hm-container">
            <h1 id="privacy-title">Privacy policy</h1>
            <p className="hm-pub-dhead__lead">How we handle runners’ data, and how long we keep it.</p>
            <ul className="hm-pub-keep" role="list" aria-label="How long we keep it, in short">
              <li><span className="hm-pub-keep__n">24 hours</span><span className="hm-pub-keep__t"><strong>Selfies</strong> are deleted within 24 hours.</span></li>
              <li><span className="hm-pub-keep__n">90 days</span><span className="hm-pub-keep__t"><strong>Face data</strong> goes 90 days after the event, or sooner if its gallery closes.</span></li>
              <li><span className="hm-pub-keep__n">10 minutes</span><span className="hm-pub-keep__t"><strong>Sign-in codes</strong> expire after 10 minutes.</span></li>
              <li><span className="hm-pub-keep__n">2 hours</span><span className="hm-pub-keep__t"><strong>Sessions</strong> end after 2 hours.</span></li>
            </ul>
          </div>
        </section>

        <section className="hm-pub-doc" aria-labelledby="full-title">
          <div className="hm-container hm-pub-doc__in">
            <div className="hm-pub-doc__main">
              <h2 id="full-title">The policy in full</h2>
              <div className="hm-pub-pols">
                <details className="hm-pub-pol" id="who">
                  <summary><h3>Who handles your data</h3></summary>
                  <div className="hm-pub-pol__b">
                    <p>
                      Fotosho runs race photo galleries for event organizers. The organizer of your event
                      decides which runners and photos are in its gallery; we process that data on the organizer&apos;s behalf.
                    </p>
                  </div>
                </details>
                <details className="hm-pub-pol" id="what">
                  <summary><h3>What we use</h3></summary>
                  <div className="hm-pub-pol__b">
                    <ul>
                      <li>Your registration from the organizer: bib number and registered email address.</li>
                      <li>Event photos taken by the organizer&apos;s photographers, and the bib numbers read from them.</li>
                      <li>Sign-in records: one-time codes (stored only in a protected, non-reversible form) and session records.</li>
                      <li>If you choose selfie search and the organizer has enabled it: your selfie and face data, used only to find your photos at that event.</li>
                      <li>Daily totals of website visits, event pages, sign-ins and galleries. They hold nothing about you.</li>
                    </ul>
                  </div>
                </details>
                <details className="hm-pub-pol" id="keep">
                  <summary><h3>How long we keep it</h3></summary>
                  <div className="hm-pub-pol__b">
                    <ul>
                      <li>Selfies are deleted within 24 hours.</li>
                      <li>Face data for an event is deleted when its gallery closes or 90 days after the event, whichever comes first.</li>
                      <li>Sign-in codes expire after 10 minutes and sessions after 2 hours.</li>
                    </ul>
                  </div>
                </details>
                <details className="hm-pub-pol" id="see">
                  <summary><h3>Who can see your photos</h3></summary>
                  <div className="hm-pub-pol__b">
                    <p>
                      Only you, signed in with a one-time code sent to your registered email, see your personal gallery. A bib number on its own never
                      gives access. Galleries show watermarked previews; original photos are never shown in the gallery.
                    </p>
                  </div>
                </details>
                <details className="hm-pub-pol" id="choices">
                  <summary><h3>Your choices</h3></summary>
                  <div className="hm-pub-pol__b">
                    <p>
                      To ask about your data or a photo of you, <Link className="hm-link" href="/contact">contact us</Link> or the organizer of your event.
                    </p>
                  </div>
                </details>
              </div>
            </div>
            <aside className="hm-pub-ask" aria-labelledby="ask-title">
              <h2 id="ask-title">Questions about your data?</h2>
              <p>Write to <a className="hm-link" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>, or ask the organizer of your event.</p>
            </aside>
          </div>
        </section>
      </main>
      <PublicFooter />
    </div>
  );
}
