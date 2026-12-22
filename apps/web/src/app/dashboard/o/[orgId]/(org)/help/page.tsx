import { notFound } from "next/navigation";
import { FEE_PERCENT } from "../../../../../../lib/pricing.ts";
import { roleAllows } from "../../../../../../lib/roles.ts";
import { requireOrg } from "../../../../../../server/staff.ts";
import "./help.css";

/**
 * Dashboard redesign (22 December 2026): step-by-step guides and common questions for organizers.
 * Static text only. Each answer describes what the product does today; change it with the product.
 */
const GUIDES: { title: string; note: string; steps: string[] }[] = [
  {
    title: "Set up your first event",
    note: "About 15 minutes",
    steps: [
      "Create the event from Events. It stays a private draft while you set it up.",
      "Add at least one race with a checkpoint under Event settings, Races.",
      "Import your runner list on Runners (see Prepare your runner list).",
      "Add your photographers to the event on Event team.",
      "Turn on face search under Event settings before photos are uploaded. Only photos that pass checks after it is on are scanned.",
      "Choose a gallery and set your prices under Event settings, Gallery and Prices, then turn selling on from Sales.",
      "Set the start time, then publish the event from its Overview. Runners can sign in only once it is published.",
    ],
  },
  {
    title: "Prepare your runner list",
    note: "The CSV file and what goes in it",
    steps: [
      "Download the CSV template from the Runners page, or export your registration list as a CSV file.",
      "Required columns: bib, email and status (active or withdrawn). Optional: display_name and race_category.",
      "Give every runner their own email. It is how they sign in to see their photos.",
      "Race values must match the races set up under Event settings, Races.",
      "Keep the file under 5 MB and 20,000 rows. One row with a problem stops the whole file, and the check lists every problem so you can fix them all at once.",
      "Importing again updates runners whose bib is already on the list.",
    ],
  },
  {
    title: "On race day and after",
    note: "Photos, review and runners",
    steps: [
      "Open the upload window, so your photographers can upload from Upload photos.",
      "Watch Photos: a photo reaches runners only once it is published and matched to them.",
      "Check Photo review for matches that need a person to look at them.",
      "Share your event link with runners. They sign in with the email on your runner list.",
    ],
  },
  {
    title: "Getting paid",
    note: "Fees, refunds and payouts",
    steps: [
      "Runners pay fotosho at checkout, and each sale is added to your balance.",
      `Fotosho’s fee is ${FEE_PERCENT}% of what each runner pays, after any coupon. It is taken off when fotosho pays you.`,
      "Refunds come off your balance. Refunds still in progress are held back.",
      "Payouts shows your balance and every bank transfer fotosho has made to you, with its bank reference.",
    ],
  },
];

const QUESTIONS: { q: string; a: string[] }[] = [
  {
    q: "Why can’t a runner find their photos?",
    a: [
      "Check that the event is published, that the runner is on your runner list with the status active, and that they sign in with the same email.",
      "Then check Photos and Photo review: a photo reaches a runner only once it is published and matched to them.",
    ],
  },
  {
    q: "How do runners sign in?",
    a: [
      "They open your event page and type the email on your runner list. Fotosho emails them a one-time code, and they type it in. There is no password.",
      "Each runner sees only their own photos.",
    ],
  },
  {
    q: "Can I refund an order?",
    a: ["Yes. Open the order in Sales and choose what to refund: the whole order or some of its photos."],
  },
  {
    q: "What happens when I archive an event?",
    a: [
      "It leaves the public event list, and runners can no longer sign in, buy or download, including photos they already bought. Tell your runners a closing date first.",
      "The event’s face data is deleted. An archived event can’t be published again.",
    ],
  },
  {
    q: "How long is face data kept?",
    a: [
      "A runner’s selfie is deleted within 24 hours.",
      "The event’s face data is deleted when you archive the event or 90 days after race day, whichever comes first.",
    ],
  },
  {
    q: "Who can upload photos?",
    a: ["Uploads work only while the event’s upload window is open, for everyone. Owners and admins can upload to any event; photographers only to events they’ve been added to."],
  },
];

export default async function HelpPage({ params }: { params: Promise<{ orgId: string }> }) {
  // Organizers only, like the sidebar entry: owners, admins and billing members.
  const { org } = await requireOrg((await params).orgId);
  if (!roleAllows(org.role, "manage") && !roleAllows(org.role, "billing")) notFound();
  return (
    <div className="hm hm-help">
      <div className="hm-help-head">
        <h1>Help</h1>
        <p>Step-by-step guides and answers to common questions.</p>
      </div>

      <section aria-labelledby="hm-help-guides">
        <h2 id="hm-help-guides">Guides</h2>
        <div className="hm-help-list">
          {GUIDES.map((guide, index) => (
            <details key={guide.title} className="hm-help-item" open={index === 0}>
              <summary>
                <span className="hm-help-item__title">{guide.title}</span>
                <span className="hm-help-item__note">{guide.note}</span>
              </summary>
              <ol className="hm-help-steps">
                {guide.steps.map((step) => <li key={step}>{step}</li>)}
              </ol>
            </details>
          ))}
        </div>
      </section>

      <section aria-labelledby="hm-help-faq">
        <h2 id="hm-help-faq">Common questions</h2>
        <div className="hm-help-list">
          {QUESTIONS.map((item) => (
            <details key={item.q} className="hm-help-item">
              <summary><span className="hm-help-item__title">{item.q}</span></summary>
              <div className="hm-help-answer">
                {item.a.map((line) => <p key={line}>{line}</p>)}
              </div>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}
