/* eslint-disable @next/next/no-img-element -- the hero photo is a small static file; the Next image
   optimizer is not used. */
import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import "../public.css";
import "../help.css";

export const metadata = {
  title: "Photo discovery · Fotosho",
  description: "How runners find their race photos on Fotosho: by bib number, or by selfie where the organizer has turned it on.",
};

/*
 * Photo discovery (P6-036), built from the owner's locked round 32 board
 * (docs/design/approved/pages/photo-discovery.html, page-3 copy PublicPhotoDiscovery-koe8): the
 * bib photo with the number boxed where it is read on a runner, the two ways to be found, the
 * steps ending on the finish, how long face data is kept, and an ink band.
 *
 * Every claim matches the code: a bib read on a runner matches with no staff review and shows
 * once the photo is published (P4-012); a number read off a runner waits for staff review; selfie
 * search is off for an event until the organizer turns it on, needs the runner's consent and shows
 * only strong matches; runners sign in with a code sent to their registered email; "This isn't me"
 * hides a photo. The retention times are the privacy policy's.
 */
export default function PhotoDiscoveryPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-help-hero" aria-labelledby="pd-title">
          <div className="hm-container hm-help-hero__in">
            <div className="hm-help-hero__text">
              <h1 id="pd-title">Your photos find you.</h1>
              <p className="hm-help-hero__lead">We read your bib, or your selfie where it’s turned on.</p>
              <div className="hm-pub-acts"><Link className="hm-btn hm-btn--primary" href="/#events">Find your event</Link></div>
            </div>
            {/* The homepage's example photo; the box marks the number as it is read on the runner. */}
            <figure className="hm-help-read">
              <img src="/img/home/bib-read.jpg" width={1600} height={982} alt="A runner wearing bib 6331, mid-race, with the bib number boxed" fetchPriority="high" decoding="async" />
              <span className="hm-help-read__box" aria-hidden="true" />
              <figcaption className="hm-help-read__tag">6331, read on a runner</figcaption>
            </figure>
          </div>
          <div className="hm-ribbon hm-pub-ribbon" aria-hidden="true" />
        </section>

        <section className="hm-pub-band" id="ways" aria-labelledby="ways-title">
          <div className="hm-container">
            <div className="hm-pub-head"><h2 id="ways-title">Bib number or selfie</h2></div>
            <div className="hm-help-ways">
              <div className="hm-help-ways__i">
                <h3>Bib number reading</h3>
                <p>Read when each photo is uploaded.</p>
                <dl className="hm-help-ways__dl">
                  <div><dt>On a runner</dt><dd>Straight to their gallery once published</dd></div>
                  <div><dt>On a sign, banner or marker</dt><dd>Checked by the organizer’s team first</dd></div>
                </dl>
              </div>
              <div className="hm-help-ways__i">
                <h3>Selfie search</h3>
                <p>Bib hidden? A selfie finds your face.</p>
                <dl className="hm-help-ways__dl">
                  <div><dt>Only strong matches</dt><dd>Shown in your gallery</dd></div>
                  <div><dt>Off by default</dt><dd>Until the organizer turns it on</dd></div>
                </dl>
              </div>
            </div>
          </div>
        </section>

        <section className="hm-pub-band hm-pub-band--tint" id="steps" aria-labelledby="steps-title">
          <div className="hm-container">
            <div className="hm-pub-head"><h2 id="steps-title">Three steps to your gallery</h2></div>
            {/* role="list" keeps list semantics in Safari, which drops them with list-style: none. */}
            <ol className="hm-pub-course hm-help-course4" role="list">
              <li className="hm-pub-course__s"><span className="hm-pub-course__m" aria-hidden="true">1</span><h3>Find your event</h3><p>Open your race.</p></li>
              <li className="hm-pub-course__s"><span className="hm-pub-course__m" aria-hidden="true">2</span><h3>Sign in</h3><p>Only the code sent to your registered email opens it.</p></li>
              <li className="hm-pub-course__s"><span className="hm-pub-course__m" aria-hidden="true">3</span><h3>See your photos</h3><p>Published photos matched to your bib.</p></li>
              <li className="hm-pub-course__s hm-pub-course__s--fin"><span className="hm-pub-course__flag" aria-hidden="true" /><h3>Your gallery</h3><p>Add a selfie for more, where it’s turned on.</p></li>
            </ol>
          </div>
        </section>

        <section className="hm-pub-band" id="control" aria-labelledby="control-title">
          <div className="hm-container">
            <div className="hm-pub-head">
              <h2 id="control-title">Private by design</h2>
              <p>Face data only finds your photos at that event. <Link className="hm-link" href="/privacy">Privacy policy</Link></p>
            </div>
            <ul className="hm-pub-keep hm-help-keep" role="list">
              <li><span className="hm-pub-keep__n">24 hours</span><span className="hm-pub-keep__t"><strong>Your selfie</strong> is deleted within 24 hours.</span></li>
              <li><span className="hm-pub-keep__n">90 days</span><span className="hm-pub-keep__t"><strong>Face data</strong> goes 90 days after the event, or sooner if its gallery closes.</span></li>
              <li className="hm-help-keep__w"><strong>Your choice</strong><span className="hm-pub-keep__t">Selfie search only if you agree. Bib search works without it.</span></li>
              <li className="hm-help-keep__w"><strong>Not you?</strong><span className="hm-pub-keep__t">Hide it with “This isn’t me”.</span></li>
            </ul>
          </div>
        </section>

        <section className="hm-help-go hm-on-ink" aria-labelledby="go-title">
          <div className="hm-ribbon hm-pub-ribbon hm-pub-ribbon--top" aria-hidden="true" />
          <div className="hm-container hm-help-go__in">
            <h2 id="go-title">A gallery of your photos, and nobody else’s</h2>
            <Link className="hm-btn hm-btn--primary" href="/#events">Find your event</Link>
          </div>
        </section>
      </main>
      <PublicFooter current="photo-discovery" credits={<PhotoCredit />} />
    </div>
  );
}

/** Credit for the bib photograph, from Wikimedia Commons (the homepage shows it too). */
function PhotoCredit() {
  return (
    <>
      Photograph, cropped and tinted:{" "}
      <a href="https://commons.wikimedia.org/wiki/File:David_Bizet_-_Marathon_de_Paris_2014.jpg">Marie-Lan Nguyen</a>{" "}
      (<a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>), via Wikimedia Commons.
    </>
  );
}
