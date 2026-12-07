import Link from "next/link";
import { PolicyPage } from "../../components/PolicyPage.tsx";

export const metadata = { title: "Privacy · Marathon Photo" };

export default function PrivacyPage() {
  return (
    <PolicyPage title="Privacy policy" eyebrow="PRIVACY">
      <h2>Who handles your data</h2>
      <p>
        Marathon Photo runs race photo galleries for event organizers. The organizer of your event
        decides which runners and photos are in its gallery; we process that data on the organizer&apos;s behalf.
      </p>
      <h2>What we use</h2>
      <ul>
        <li>Your registration from the organizer: bib number and registered email address.</li>
        <li>Event photos taken by the organizer&apos;s photographers, and the bib numbers read from them.</li>
        <li>Sign-in records: one-time codes (stored only in a protected, non-reversible form) and session records.</li>
        <li>If you choose selfie search and the organizer has enabled it: your selfie and face data, used only to find your photos at that event.</li>
      </ul>
      <h2>How long we keep it</h2>
      <ul>
        <li>Selfies are deleted within 24 hours.</li>
        <li>Face data for an event is deleted when its gallery closes or 90 days after the event, whichever comes first.</li>
        <li>Sign-in codes expire after 10 minutes and sessions after 2 hours.</li>
      </ul>
      <h2>Who can see your photos</h2>
      <p>
        Only you, signed in with your bib number and registered email, see your personal gallery. A bib number on its own never
        gives access. Galleries show watermarked previews; original photos are never shown in the gallery.
      </p>
      <h2>Your choices</h2>
      <p>
        To ask about your data or a photo of you, <Link href="/contact">contact us</Link> or the organizer of your event.
      </p>
    </PolicyPage>
  );
}
