import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { INVALID_TIMEZONE_HINT, NEW_EVENT_STEPS } from "../../../../../../../lib/new-event.ts";
import { roleAllows } from "../../../../../../../lib/roles.ts";
import { requireOrg } from "../../../../../../../server/staff.ts";
import { createEvent } from "../../actions.ts";
import { WhenFields } from "./WhenFields.tsx";
import "./new-event.css";

function timeZones(): string[] {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return [];
  }
}

/**
 * P6-008: creating an event has its own page, reached from the events list.
 * P6-038: the round 34 board (StaffNewEvent-f4mw): the form in three sections beside what
 * happens after it is created. Same server action, validation, field names and role gate.
 */
export default async function NewEventPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { org } = await requireOrg((await params).orgId);
  if (!roleAllows(org.role, "manage")) notFound();
  const query = await searchParams;
  const invalid = (Array.isArray(query.error) ? query.error[0] : query.error) === "invalid";
  return (
    <div className="hm hm-ne">
      <div className="hm-ne__head">
        <div>
          <p className="hm-ne__crumb">{org.name}</p>
          <h1>New event</h1>
        </div>
        <Link className="hm-btn hm-btn--secondary hm-btn--small hm-ne__cancel" href={`/dashboard/o/${org.id}`}>Cancel</Link>
      </div>
      <Flash params={query} />
      {invalid ? <p className="hm-ne-why">{INVALID_TIMEZONE_HINT}</p> : null}
      <div className="hm-ne-grid">
        <form className="hm-ne-form" action={createEvent}>
          <input type="hidden" name="organizationId" value={org.id} />
          <section className="hm-ne-sec" aria-labelledby="ne-name">
            <div className="hm-ne-sec__head"><h2 id="ne-name">Name</h2><p>On the event page, the event card and runners’ emails</p></div>
            <label className="hm-ne-field">
              <span>Event name</span>
              <input name="name" required maxLength={200} placeholder="City Marathon 2027" />
            </label>
            <label className="hm-ne-field">
              <span>Web address name</span>
              <input name="slug" required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="city-marathon-2027" aria-describedby="ne-slug-hint" />
              <span className="hm-ne-hint" id="ne-slug-hint">Lowercase letters, digits and single hyphens. No spaces.</span>
            </label>
          </section>
          <section className="hm-ne-sec" aria-labelledby="ne-when">
            <div className="hm-ne-sec__head"><h2 id="ne-when">When and where</h2><p>A start time is required before publishing</p></div>
            <WhenFields zones={timeZones()} />
            <label className="hm-ne-field">
              <span>Location</span>
              <input name="locationLabel" maxLength={200} placeholder="Optional" />
            </label>
          </section>
          <section className="hm-ne-sec" aria-labelledby="ne-gallery">
            <div className="hm-ne-sec__head"><h2 id="ne-gallery">Gallery</h2><p>Change it later in Event settings, under Gallery</p></div>
            <div className="hm-ne-grows" role="radiogroup" aria-labelledby="ne-gallery">
              <label className="hm-ne-grow">
                <input type="radio" name="galleryMode" value="paid" defaultChecked />
                <span className="hm-ne-grow__t">
                  <strong>Paid</strong>
                  <span>Runners buy their photos.</span>
                  <span className="hm-ne-grow__x">fotosho keeps 20% of each sale.</span>
                </span>
              </label>
              <label className="hm-ne-grow">
                <input type="radio" name="galleryMode" value="free" />
                <span className="hm-ne-grow__t">
                  <strong>Free</strong>
                  <span>Runners get their photos at no cost.</span>
                </span>
              </label>
            </div>
          </section>
          <div className="hm-ne-save">
            <button type="submit" className="hm-btn hm-btn--primary">Create draft event</button>
            <p>Drafts are private. Nothing is public until you publish.</p>
          </div>
        </form>
        <aside className="hm-ne-aside" aria-labelledby="ne-after">
          <h2 id="ne-after">After you create it</h2>
          <p className="hm-ne-quiet">You land on the event’s overview as a private draft, with these steps to get ready for race day.</p>
          <ol className="hm-ne-steps">
            {NEW_EVENT_STEPS.map((step, index) => (
              <li key={step.title}>
                <span className="hm-ne-steps__mark" aria-hidden="true">{index + 1}</span>
                <span><strong>{step.title}</strong><span>{step.detail}</span></span>
              </li>
            ))}
          </ol>
          <p className="hm-ne-who">Owners and admins can create events.</p>
        </aside>
      </div>
    </div>
  );
}
