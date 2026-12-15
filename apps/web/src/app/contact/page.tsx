import Link from "next/link";
import { PolicyPage } from "../../components/PolicyPage.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";

export const metadata = { title: "Contact · Fotosho" };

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
      <h2 id="contact-us">Contact Fotosho</h2>
      <p>For questions about Fotosho, a partnership or running your event with us, get in touch:</p>
      <ul className="contact-details">
        <li>
          Email: <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
        </li>
        <li>
          WhatsApp:{" "}
          <a href={WHATSAPP_URL} target="_blank" rel="noopener noreferrer">
            {WHATSAPP_DISPLAY}
            <span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        </li>
      </ul>
      <p className="muted">Never send us your sign-in code.</p>
      <h2>Organizers</h2>
      <p>
        To run your event with Fotosho, email <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a> or message us on
        WhatsApp. See <Link href="/organizers">how Fotosho works for organizers</Link>.
      </p>
    </PolicyPage>
  );
}
