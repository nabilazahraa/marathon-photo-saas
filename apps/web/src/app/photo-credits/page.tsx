/* eslint-disable @next/next/no-img-element -- the photos are small static files; the Next image
   optimizer is not used. */
import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../components/PublicChrome.tsx";
import { CC_PHOTOS } from "../../lib/photo-credits.ts";
import "../public.css";

export const metadata = {
  title: "Photo credits · Fotosho",
  description: "Who took the Creative Commons photographs on Fotosho, and the licence each one is used under.",
};

/*
 * Photo credits (P6-052): the credits that stood in the page footers, on one page linked from
 * About (the user's choice of 23 December 2026). The Creative Commons licences require them, so a
 * new photo that needs a credit is added to lib/photo-credits.ts.
 */
export default function PhotoCreditsPage() {
  return (
    <div className="hm hm-pub">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <section className="hm-pub-dhead">
          <div className="hm-container">
            <h1>Photo credits</h1>
            <p className="hm-pub-dhead__lead">These photographers share their work under Creative Commons licences. Thank you.</p>
          </div>
        </section>
        <section className="hm-pub-credits" aria-label="Photographs">
          <div className="hm-container">
            <ul className="hm-pub-credits__list" role="list">
              {CC_PHOTOS.map((photo) => (
                <li key={photo.source}>
                  <img src={photo.thumb} alt="" loading="lazy" decoding="async" />
                  <div>
                    <h2><a className="hm-link" href={photo.source}>{photo.title}</a></h2>
                    <p>By {photo.author}, via Wikimedia Commons. Licence: <a className="hm-link" href={photo.licence.url}>{photo.licence.name}</a>.</p>
                    <p className="hm-pub-credits__use">{photo.changes} Shown on: {photo.pages.map((page, i) => (
                      <span key={page.href}>{i > 0 ? ", " : ""}<Link className="hm-link" href={page.href}>{page.name}</Link></span>
                    ))}.</p>
                  </div>
                </li>
              ))}
            </ul>
            <p className="hm-pub-credits__rest">Our other stock photos come from Unsplash and Pexels, whose licences need no credit.</p>
          </div>
        </section>
      </main>
      <PublicFooter />
    </div>
  );
}
