import Link from "next/link";
import { Icon } from "../../components/Icon.tsx";
import { InfoCards, InfoPage, InfoSection } from "../../components/InfoPage.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";

export const metadata = {
  title: "About us · Fotosho",
  description:
    "Fotosho is a race photo platform. We help organizers share their event photos and help every runner find, buy and keep their own.",
};

export default function AboutPage() {
  return (
    <InfoPage
      eyebrow="ABOUT US"
      title={<>Every finish deserves to be <span className="serif-word">remembered.</span></>}
      lead="Fotosho is a race photo platform. We help event organizers share their race-day photos, and we help every runner find, buy and keep their own."
      actions={
        <>
          <Link className="button button-primary" href="/#events">Find your event <Icon name="arrow" size={18} /></Link>
          <Link className="button button-outline" href="/organizers">Work with us</Link>
        </>
      }
    >
      <InfoSection
        id="mission"
        eyebrow="OUR MISSION"
        title={<>Your race, in your <span className="serif-word">hands.</span></>}
        intro="A race takes months of training and one unforgettable morning. The photos from that morning should be easy to find and simple to keep. Our mission is to make sure every runner gets theirs, and that every organizer has a simple, fair way to deliver them."
      />

      <InfoSection
        id="why"
        eyebrow="WHY FOTOSHO"
        title={<>Built for a problem every runner <span className="serif-word">knows.</span></>}
        intro="After a big race, photographers can take tens of thousands of photos. Runners are often left scrolling through endless galleries, looking for their own face among thousands of others. Organizers are left handling uploads, questions and payments by hand. Fotosho brings all of it into one place: photos are sorted by runner, shown privately to each one, and sold and paid out without the paperwork."
      />

      <InfoSection id="what" eyebrow="WHAT WE DO" title={<>One platform, three <span className="serif-word">roles.</span></>}>
        <InfoCards
          items={[
            {
              icon: "search",
              title: "For runners",
              body: (
                <>
                  We find your photos by your bib number or, where the organizer allows it, by a selfie. You sign in with a
                  code sent to the email you registered with. <Link href="/photo-discovery">How photo discovery works</Link>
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
              body: "Upload straight from the browser to the events you are assigned to. We create the previews and read the bib numbers for you.",
            },
          ]}
        />
      </InfoSection>

      <InfoSection id="values" eyebrow="OUR VALUES" title={<>What we stand <span className="serif-word">for.</span></>}>
        <InfoCards
          items={[
            {
              icon: "lock",
              title: "Privacy first",
              body: (
                <>
                  Your gallery opens only with a code sent to your registered email; a bib number alone never opens it.
                  Selfies are deleted within 24 hours. Read our <Link href="/privacy">privacy policy</Link>.
                </>
              ),
            },
            {
              icon: "camera",
              title: "Respect for the work",
              body: "Photographers' work is shown as watermarked previews. Clean copies go only to the runner in the photo, once bought or when the event's photos are free.",
            },
            {
              icon: "grid",
              title: "Fair to organizers",
              body: "Runners pay at checkout, every sale is added to the organizer's balance, and we pay out by bank transfer. Our fee is agreed before the event goes live.",
            },
            {
              icon: "calendar",
              title: "Ready for race day",
              body: "Built for the busiest morning of the year: photographers upload whole batches at once, and runners see their photos as soon as the organizer publishes them.",
            },
          ]}
        />
      </InfoSection>

      <InfoSection
        id="contact"
        eyebrow="GET IN TOUCH"
        title={<>Let&apos;s talk about your next <span className="serif-word">race.</span></>}
        intro="Whether you organize a city marathon or a local fun run, we would love to hear from you. For questions about a photo from your race, please contact the organizer of your event first."
      >
        <p className="info-more">
          <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
          <a href={WHATSAPP_URL} target="_blank" rel="noopener noreferrer">
            WhatsApp {WHATSAPP_DISPLAY}
            <span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        </p>
      </InfoSection>
    </InfoPage>
  );
}
