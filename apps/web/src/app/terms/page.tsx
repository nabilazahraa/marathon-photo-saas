import Link from "next/link";
import { PolicyPage } from "../../components/PolicyPage.tsx";

export const metadata = { title: "Terms · Fotosho" };

export default function TermsPage() {
  return (
    <PolicyPage title="Terms of use" eyebrow="TERMS">
      <h2>Using the gallery</h2>
      <p>
        Sign in only with the email address you registered with, using the one-time code we send to it, and never share
        your code. Do not try to reach other runners&apos; photos or data, or to get around the limits on sign-in attempts.
      </p>
      <h2>Photos</h2>
      <p>
        Gallery previews are watermarked and are for viewing. Photos remain the property of the event organizer or its
        photographers; download and use rights, where offered, are set out when you get a photo.
      </p>
      <h2>Availability</h2>
      <p>
        A gallery is open while its event is published. The organizer can close it, and photos can be removed at any time.
      </p>
      <h2>Questions</h2>
      <p>
        See the <Link href="/privacy">privacy policy</Link> or <Link href="/contact">contact us</Link>.
      </p>
    </PolicyPage>
  );
}
