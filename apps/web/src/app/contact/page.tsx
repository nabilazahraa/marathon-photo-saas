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
      <h2 id="contact-form-title">Send us a message</h2>
      <p className="flash warning" role="note" id="contact-form-status">
        Online messages are not available yet, so this form cannot be sent. For now, contact the organizer of your
        event.
      </p>
      {/*
        Owner decision (8 Dec 2026): the form is shown but cannot send until a support channel exists. The
        fieldset is disabled and the form has no action, so nothing typed here can leave the browser.
      */}
      <form className="contact-form" aria-labelledby="contact-form-title" aria-describedby="contact-form-status">
        <fieldset disabled>
          <label>
            Your name
            <input type="text" autoComplete="name" maxLength={200} />
          </label>
          <label>
            Email address
            <input type="email" autoComplete="email" maxLength={320} />
          </label>
          <label>
            Event name
            <input type="text" maxLength={200} />
          </label>
          <label>
            Bib number (optional)
            <input type="text" autoComplete="off" maxLength={64} />
          </label>
          <label>
            Message
            <textarea rows={5} maxLength={4000} />
          </label>
          <p className="muted">Never include your sign-in code.</p>
          <button type="submit">Send message</button>
        </fieldset>
      </form>
      <h2>Organizers</h2>
      <p>
        Organizers can reach the Marathon Photo team through their staff workspace contact. See{" "}
        <Link href="/organizers">how Marathon Photo works for organizers</Link>.
      </p>
    </PolicyPage>
  );
}
