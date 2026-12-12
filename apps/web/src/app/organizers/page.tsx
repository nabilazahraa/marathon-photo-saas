import Link from "next/link";
import { PolicyPage } from "../../components/PolicyPage.tsx";

export const metadata = { title: "For organizers · Marathon Photo" };

export default function OrganizersPage() {
  return (
    <PolicyPage title="Marathon Photo for organizers" eyebrow="FOR ORGANIZERS">
      <h2>How it works</h2>
      <ol>
        <li>Create your event, import your runner list and invite your photographers.</li>
        <li>Your photographers or your own team upload originals; we make watermarked previews and read bib numbers.</li>
        <li>Your team reviews bib matches and publishes photos.</li>
        <li>Runners sign in with their bib number and registered email and see only their own photos.</li>
      </ol>
      <h2>Pricing</h2>
      <p>
        Each event runs as a free gallery or a paid gallery. In a paid gallery you set the photo prices in your workspace;
        runners pay at checkout and get clean downloads of the photos they buy. Platform fees and payouts are agreed with
        you before your event goes live.
      </p>
      <h2>Privacy by design</h2>
      <p>
        Runner data stays separate per organization, a bib number alone never opens a gallery, and originals are never
        shown in public galleries. Read the <Link href="/privacy">privacy policy</Link>.
      </p>
      <p>
        <Link className="button-primary" href="/login">Staff workspace</Link>
      </p>
    </PolicyPage>
  );
}
