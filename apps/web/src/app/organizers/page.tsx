import Link from "next/link";
import { Icon } from "../../components/Icon.tsx";
import { CONTACT_EMAIL, WHATSAPP_DISPLAY, WHATSAPP_URL } from "../../lib/contact.ts";
import { InfoCards, InfoPage, InfoSection, InfoSteps } from "../../components/InfoPage.tsx";

export const metadata = { title: "For organizers · Fotosho" };

export default function OrganizersPage() {
  return (
    <InfoPage
      eyebrow="FOR ORGANIZERS"
      title={<>Give every runner their <span className="serif-word">photos.</span></>}
      lead="Fotosho turns your race-day photos into a gallery where each runner finds their own in seconds. You set it up once; Fotosho sorts, matches, sells and pays out."
      actions={
        <>
          <Link className="button button-primary" href="/login">Staff workspace <Icon name="arrow" size={18} /></Link>
          <Link className="button button-outline" href="/photo-discovery">How photos are found</Link>
        </>
      }
    >
      <InfoSection id="how" eyebrow="HOW IT WORKS" title={<>From the start line to every <span className="serif-word">inbox.</span></>}>
        <InfoSteps
          steps={[
            {
              title: "Set up your event",
              body: "Create the event, add your logo, cover and colours, and import your runner list from a CSV file.",
            },
            {
              title: "Invite your photographers",
              body: "Photographers upload to the events you assign them. You choose when uploads are open.",
            },
            {
              title: "Fotosho finds each runner",
              body: (
                <>
                  Fotosho makes watermarked previews and reads bib numbers. If you turn it on, runners can also find their
                  photos with a selfie. <Link href="/photo-discovery">Learn more</Link>
                </>
              ),
            },
            {
              title: "Publish, and runners get their photos",
              body: "Your team publishes the photos. Runners sign in with a code sent to the email on your runner list, and see only their own.",
            },
          ]}
        />
      </InfoSection>

      <InfoSection id="features" eyebrow="IN YOUR WORKSPACE" title={<>Everything for race-day <span className="serif-word">photos.</span></>}>
        <InfoCards
          items={[
            { icon: "grid", title: "Runner list", body: "Import runners from a CSV, check the file before it goes in, and correct a runner's details at any time." },
            { icon: "camera", title: "Photographers and uploads", body: "Assign photographers to events, open and close the upload window, and follow every upload as it is processed." },
            { icon: "search", title: "Bib and selfie matching", body: "Bibs read on a runner match them with no manual review. Numbers on signs or banners wait for your team to check them." },
            { icon: "pin", title: "Your branding", body: "Your logo, cover picture and colours on the event page and every runner's gallery." },
            { icon: "lock", title: "Prices and sales", body: "Run a free or paid gallery. Set your prices and coupons, follow sales and refunds, and export orders." },
            { icon: "calendar", title: "Payouts", body: "Runners pay Fotosho at checkout. Every sale is added to your balance, and we pay you out by bank transfer." },
          ]}
        />
      </InfoSection>

      <InfoSection
        id="privacy"
        eyebrow="PRIVACY BY DESIGN"
        title={<>Built to protect your <span className="serif-word">runners.</span></>}
        intro="Your runners' data stays separate from every other organizer's. A bib number alone never opens a gallery, original photos are never shown publicly, and selfie search stays off until you turn it on for your event."
      >
        <p className="info-more">
          <Link href="/privacy">Read the privacy policy</Link>
          <Link href="/contact">Contact and support</Link>
        </p>
      </InfoSection>

      <InfoSection id="talk" eyebrow="GET IN TOUCH" title={<>Run your next race with <span className="serif-word">us.</span></>}>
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
