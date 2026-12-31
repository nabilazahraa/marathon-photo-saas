import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CONTACT_EMAIL } from "../../lib/contact.ts";
import "../public.css";

export const metadata = {
  title: "Cookies · Fotosho",
  description: "The few cookies Fotosho uses, what they are for and how long they last.",
};

/*
 * Cookies (P6-061), opened from the cookie notice's "Read more" and the footer. Every line matches
 * the code: the runner session (lib/participant-auth.ts, 2 hours), the staff session and pending
 * sign-in (lib/auth/session-store.ts, 8 hours and 10 minutes; a password reset waits 30 minutes)
 * and the browser storage of the gallery, uploads and page settings. "What we count" is P6-065
 * (lib/visit-count.ts): totals without cookies or storage. Analytics that recognise a visitor, ads
 * or an embedded player change this page and need a consent choice first.
 */
export default function CookiesPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-dhead" aria-labelledby="cookies-title">
          <div className="hm-container">
            <h1 id="cookies-title">Cookies on fotosho</h1>
            <p className="hm-pub-dhead__lead">A cookie is a small piece of text a website saves in your browser. We use as few as we can, and only to sign you in.</p>
            <ul className="hm-pub-keep hm-pub-keep--three" role="list" aria-label="What our cookies are for, and how long they last">
              <li><span className="hm-pub-keep__n">2 hours</span><span className="hm-pub-keep__t"><strong>Runners</strong> stay signed in to their gallery for up to 2 hours.</span></li>
              <li><span className="hm-pub-keep__n">8 hours</span><span className="hm-pub-keep__t"><strong>Staff</strong> stay signed in to the dashboard for up to 8 hours.</span></li>
              <li><span className="hm-pub-keep__n">10 minutes</span><span className="hm-pub-keep__t"><strong>While you sign in</strong>, we usually remember it for 10 minutes, until you finish.</span></li>
            </ul>
          </div>
        </section>

        <section className="hm-pub-doc" aria-label="More about cookies">
          <div className="hm-container hm-pub-doc__in">
            <div className="hm-pub-doc__main hm-pub-cookies">
              <section aria-labelledby="never">
                <h2 id="never">What we don&apos;t do</h2>
                <p>No advertising cookies, no tracking, and no cookies that follow you to other websites.</p>
              </section>
              <section aria-labelledby="saved">
                <h2 id="saved">Other things saved in your browser</h2>
                <p>The photos you&apos;ve selected, a note that you went to pay for an order, your recent uploads if you&apos;re a photographer, small page settings, and that you closed the cookie message.</p>
              </section>
              <section aria-labelledby="counted">
                <h2 id="counted">What we count</h2>
                <p>How many visits the website gets each day, how many event pages and galleries are opened, how many runners sign in, and whether visitors came from Instagram, Google, Facebook or another website. We keep daily totals only: no cookies, and nothing about you.</p>
              </section>
              <section aria-labelledby="control">
                <h2 id="control">Your control</h2>
                <p>You can delete or block cookies in your browser settings. Without them you can still look around, but you can&apos;t sign in.</p>
              </section>
            </div>
            <aside className="hm-pub-ask" aria-labelledby="ask-title">
              <h2 id="ask-title">Questions about cookies?</h2>
              <p>Write to <a className="hm-link" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>, or read our <Link className="hm-link" href="/privacy">privacy policy</Link>.</p>
            </aside>
          </div>
        </section>
      </main>
      <PublicFooter current="cookies" />
    </div>
  );
}
