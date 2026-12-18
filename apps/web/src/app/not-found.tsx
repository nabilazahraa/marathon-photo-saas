import Link from "next/link";
import { PublicFooter, PublicHeader } from "../components/PublicChrome.tsx";
import "./public.css";
import "./errors.css";

/**
 * P6-041 (round 36, ErrorNotFound-jw9o): fotosho's own 404 page, in the public header and footer.
 * Next.js keeps the 404 status. The same fixed page answers a missing address and every notFound()
 * refusal, staff ones included: no data reads, no viewer lookup, static links only, so it never
 * hints whether something exists or the visitor lacks access.
 */
export default function NotFound() {
  return (
    <div className="hm hm-pub hm-err-page">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <div className="hm-container hm-err">
          <div className="hm-err-brk" aria-hidden="true"><span className="hm-err-brk__a" /><span /><span className="hm-err-brk__b" /></div>
          <section className="hm-err__body" aria-labelledby="not-found-title">
            <h1 id="not-found-title" className="hm-err__h">Page not found</h1>
            <p className="hm-err__p">The address may be wrong, or the event is not public yet.</p>
            <div className="hm-err__acts">
              <Link className="hm-btn hm-btn--primary" href="/#events">Find your event</Link>
              <Link className="hm-link" href="/">fotosho home</Link>
            </div>
          </section>
          <dl className="hm-err__more">
            <div><dt>Got a link in an email?</dt><dd>Open your event from the list, then sign in with your email.</dd></div>
            <div><dt>Staff</dt><dd><Link className="hm-link" href="/login">Staff sign in</Link> opens your dashboard.</dd></div>
          </dl>
        </div>
      </main>
      <PublicFooter />
    </div>
  );
}
