import Link from "next/link";
import { Icon } from "../../components/Icon.tsx";
import { InfoCards, InfoPage, InfoSection } from "../../components/InfoPage.tsx";

export const metadata = { title: "About · Fotosho" };

export default function AboutPage() {
  return (
    <InfoPage
      eyebrow="ABOUT FOTOSHO"
      title={<>Every finish has a <span className="serif-word">story.</span></>}
      lead="Fotosho is a race photo platform. Organizers share their event's photos in one place, and runners find, buy and download their own, without scrolling through thousands of photos of other people."
      actions={
        <>
          <Link className="button button-primary" href="/#events">Find your event <Icon name="arrow" size={18} /></Link>
          <Link className="button button-outline" href="/organizers">For organizers</Link>
        </>
      }
    >
      <InfoSection id="who" eyebrow="WHAT WE DO" title={<>One place for race <span className="serif-word">photos.</span></>}>
        <InfoCards
          items={[
            {
              icon: "search",
              title: "For runners",
              body: (
                <>
                  Your photos are found by your bib number or a selfie, ready to buy and download. You sign in with a code
                  sent to the email you registered with. <Link href="/photo-discovery">How photo discovery works</Link>
                </>
              ),
            },
            {
              icon: "grid",
              title: "For organizers",
              body: (
                <>
                  One workspace for your runner list, photographers, uploads, branding, prices, sales and payouts.{" "}
                  <Link href="/organizers">See how it works</Link>
                </>
              ),
            },
            {
              icon: "camera",
              title: "For photographers",
              body: "Upload straight from the browser to the events you are assigned to. Fotosho makes the previews and reads the bib numbers.",
            },
          ]}
        />
      </InfoSection>

      <InfoSection id="beliefs" eyebrow="WHAT WE STAND FOR" title={<>Your photos, <span className="serif-word">your way.</span></>}>
        <InfoCards
          items={[
            {
              icon: "lock",
              title: "Only you see your gallery",
              body: "Your personal gallery opens only after you sign in with a code sent to your registered email. A bib number on its own never opens it.",
            },
            {
              icon: "camera",
              title: "Previews, not originals",
              body: "Galleries show watermarked previews. Clean copies are downloaded only by the runner in them, once bought, or when the event's photos are free or prepaid.",
            },
            {
              icon: "lock",
              title: "Privacy by design",
              body: (
                <>
                  Each organizer&apos;s data is kept separate. Selfies are deleted within 24 hours, and face data when the
                  gallery closes or 90 days after the event. Read our <Link href="/privacy">privacy policy</Link>.
                </>
              ),
            },
            {
              icon: "calendar",
              title: "Made for race day",
              body: "Photographers upload whole batches at once, and most photos reach their runners as soon as they are processed.",
            },
          ]}
        />
      </InfoSection>
    </InfoPage>
  );
}
