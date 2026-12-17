import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";
import "../public.css";
import "../help.css";

export const metadata = { title: "Contact · Fotosho" };

/*
 * Contact and support (P6-036), built from the owner's locked round 32 board
 * (docs/design/approved/pages/contact.html, page-3 copy PublicContact-mwqk): split by who is
 * asking, runners first with the common fixes, then the ink 'Contact fotosho' band with the email
 * set large. Contact stays an email link and a WhatsApp link (owner decision, 15 December 2026);
 * there is no message form, since the site sends no outbound messages for visitors.
 */
export default function ContactPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-dhead" aria-labelledby="contact-title">
          <div className="hm-container">
            <h1 id="contact-title">Contact and support</h1>
            <p className="hm-pub-dhead__lead">Runners, start with your event’s organizer. Everyone else, write to us.</p>
          </div>
        </section>

        <section className="hm-pub-band hm-help-tight" id="runners" aria-labelledby="runners-title">
          <div className="hm-container">
            <div className="hm-help-runners">
              <div className="hm-help-runners__who">
                <h2 id="runners-title">Runners</h2>
                <p>For a missing or wrong photo, a sign-in problem or a question about your data, ask your event’s organizer, named on the event page.</p>
                <p className="hm-help-runners__note">Include the event name and your bib. Never share your code.</p>
              </div>
              <dl className="hm-help-fixes">
                <div><dt>No code arrived</dt><dd>Check your spam folder, then ask for a new code on the event’s sign-in page.</dd></div>
                <div><dt>Too many attempts</dt><dd>Sign-in pauses after repeated wrong codes. Try again later.</dd></div>
              </dl>
            </div>
          </div>
        </section>

        <section className="hm-pub-talk hm-on-ink" id="contact-us" aria-labelledby="talk-title">
          <div className="hm-ribbon hm-pub-ribbon hm-pub-ribbon--top" aria-hidden="true" />
          <div className="hm-container hm-pub-talk__in">
            <div className="hm-help-talk__head">
              <h2 id="talk-title">Contact fotosho</h2>
              <p className="hm-help-talk__lead">Questions, partnerships, or running your event with us.</p>
            </div>
            <div className="hm-pub-talk__ways">
              <a className="hm-pub-talk__mail" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
              <a href={WHATSAPP_URL} target="_blank" rel="noopener noreferrer" className="hm-link">
                WhatsApp {WHATSAPP_DISPLAY}
                <span className="visually-hidden"> (opens in a new tab)</span>
              </a>
            </div>
            <p className="hm-pub-talk__note">
              Never send us your sign-in code. Organizers: see <Link className="hm-link" href="/organizers">how it works for organizers</Link>.
            </p>
          </div>
        </section>
      </main>
      <PublicFooter current="contact" />
    </div>
  );
}
