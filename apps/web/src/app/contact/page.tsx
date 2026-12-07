import Link from "next/link";
import { PolicyPage } from "../../components/PolicyPage.tsx";

export const metadata = { title: "Contact · Marathon Photo" };

export default function ContactPage() {
  return (
    <PolicyPage title="Contact and support" eyebrow="HELP">
      <h2>Runners</h2>
      <p>
        For a missing or wrong photo, a sign-in problem or a question about your data, contact the organizer of your
        event, named on the event page. Include the event name and your bib number, never your sign-in code.
      </p>
      <ul>
        <li>No code arrived: check your spam folder, then ask for a new code from the event&apos;s sign-in page.</li>
        <li>Too many attempts: wait a little and try again; sign-in pauses for a while after repeated wrong codes.</li>
      </ul>
      <h2>Organizers</h2>
      <p>
        Organizers can reach the Marathon Photo team through their staff workspace contact. See{" "}
        <Link href="/organizers">how Marathon Photo works for organizers</Link>.
      </p>
    </PolicyPage>
  );
}
