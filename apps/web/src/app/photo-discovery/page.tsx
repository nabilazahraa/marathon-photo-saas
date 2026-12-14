import Link from "next/link";
import { Icon } from "../../components/Icon.tsx";
import { InfoCards, InfoPage, InfoSection, InfoSteps } from "../../components/InfoPage.tsx";

export const metadata = { title: "AI-powered photo discovery · Fotosho" };

export default function PhotoDiscoveryPage() {
  return (
    <InfoPage
      eyebrow="AI-POWERED PHOTO DISCOVERY"
      title={<>Your photos find <span className="serif-word">you.</span></>}
      lead="A big race can produce tens of thousands of photos. Fotosho reads bib numbers and, where the organizer has turned it on, finds you from a selfie, so your gallery fills with your photos and nobody else's."
      actions={<Link className="button button-primary" href="/#events">Find your event <Icon name="arrow" size={18} /></Link>}
    >
      <InfoSection id="ways" eyebrow="TWO WAYS TO BE FOUND" title={<>Bib number or <span className="serif-word">selfie.</span></>}>
        <InfoCards
          items={[
            {
              icon: "search",
              title: "Bib number reading",
              body: "When a photo is uploaded, Fotosho reads the race numbers in it. A number read on a runner matches the photo to that runner with no manual review, so it shows in their gallery once the organizer publishes it. A number read on a sign, banner or distance marker waits for the organizer's team to check it.",
            },
            {
              icon: "camera",
              title: "Selfie search",
              body: "Bib hidden behind an arm or a jacket? Take a selfie and Fotosho finds the photos with your face in them, including ones where your number can't be read. Only strong matches are shown.",
            },
          ]}
        />
      </InfoSection>

      <InfoSection id="steps" eyebrow="HOW IT WORKS FOR RUNNERS" title={<>Three steps to your <span className="serif-word">gallery.</span></>}>
        <InfoSteps
          steps={[
            { title: "Find your event", body: "Search the event directory and open your race." },
            {
              title: "Sign in",
              body: "Enter the email you registered with and we send you a one-time code. Your gallery opens only with that code.",
            },
            {
              title: "See your photos",
              body: "Published photos matched to your bib appear in your gallery. Where the organizer has turned on selfie search, add a selfie to find more.",
            },
          ]}
        />
      </InfoSection>

      <InfoSection
        id="control"
        eyebrow="YOU ARE IN CONTROL"
        title={<>Private by <span className="serif-word">design.</span></>}
      >
        <InfoCards
          items={[
            {
              icon: "lock",
              title: "Your choice",
              body: "Selfie search is off until the organizer turns it on for the event, and you search with a selfie only if you agree to it. Bib search works without it.",
            },
            {
              icon: "calendar",
              title: "Deleted on a timer",
              body: "Your selfie is deleted within 24 hours. Face data for an event is deleted when its gallery closes or 90 days after the event, whichever comes first.",
            },
            {
              icon: "grid",
              title: "Not you? Hide it",
              body: "If a photo of someone else was found automatically and lands in your gallery, choose “This isn't me” to hide it. The organizer's team can also remove any match.",
            },
            {
              icon: "lock",
              title: "Only for you",
              body: (
                <>
                  Face data is used only to find your photos at that event, never to identify you anywhere else. Read our{" "}
                  <Link href="/privacy">privacy policy</Link>.
                </>
              ),
            },
          ]}
        />
      </InfoSection>
    </InfoPage>
  );
}
