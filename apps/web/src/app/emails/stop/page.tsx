import Link from "next/link";
import { PublicFooter, PublicHeader } from "../../../components/PublicChrome.tsx";
import { stopTokenFrom } from "../../../lib/photo-emails.ts";
import { stopEmails } from "./actions.ts";
import "../../public.css";
import "../../errors.css";

export const metadata = { title: "Stop photo emails · Fotosho", robots: { index: false, follow: false } };

type Query = Record<string, string | string[] | undefined>;

/**
 * P6-069: opened from the link at the end of a "your photos are ready" email, without signing in.
 * Opening it changes nothing, because mail programs open links to check them; the button does.
 * It never says whose address the link is for.
 */
export default async function StopEmailsPage({ searchParams }: { searchParams: Promise<Query> }) {
  const query = await searchParams;
  const token = stopTokenFrom(query.t);
  return (
    <div className="hm hm-pub hm-err-page">
      <PublicHeader />
      <main className="hm-pub-main" id="main-content">
        <div className="hm-container hm-err">
          <section className="hm-err__body" aria-labelledby="stop-title">
            {query.done === "1" ? (
              <>
                <h1 id="stop-title" className="hm-err__h">You won’t get these emails again</h1>
                <p className="hm-err__p">Your photos stay where they are. Open your event and sign in with your email to see them; the sign-in code still comes.</p>
                <div className="hm-err__acts"><Link className="hm-btn hm-btn--primary" href="/#events">Find your event</Link></div>
              </>
            ) : token ? (
              <>
                <h1 id="stop-title" className="hm-err__h">Stop photo emails?</h1>
                <p className="hm-err__p">We won’t email you again when photos of you are ready, for any event on fotosho. Sign-in codes still come when you ask for one.</p>
                {query.again === "1" ? <p className="hm-err__p" role="alert"><strong>That didn’t work, so nothing has changed yet. Try again in a moment.</strong></p> : null}
                <form action={stopEmails} className="hm-err__acts">
                  <input type="hidden" name="token" value={token} />
                  <button type="submit" className="hm-btn hm-btn--primary">Stop these emails</button>
                  <Link className="hm-link" href="/">Keep getting them</Link>
                </form>
              </>
            ) : (
              <>
                <h1 id="stop-title" className="hm-err__h">This link doesn’t work</h1>
                <p className="hm-err__p">Some of it may be missing. Open it again from the email. If it still doesn’t work, reply to that email and ask us to stop.</p>
                <div className="hm-err__acts"><Link className="hm-link" href="/">fotosho home</Link></div>
              </>
            )}
          </section>
        </div>
      </main>
      <PublicFooter />
    </div>
  );
}
