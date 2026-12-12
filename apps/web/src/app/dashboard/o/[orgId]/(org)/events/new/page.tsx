import Link from "next/link";
import { notFound } from "next/navigation";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { OrgHeader } from "../../../../../../../components/OrgHeader.tsx";
import { roleAllows } from "../../../../../../../lib/roles.ts";
import { requireOrg } from "../../../../../../../server/staff.ts";
import { createEvent } from "../../actions.ts";

function timeZones(): string[] {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return [];
  }
}

/** P6-008: creating an event has its own page, reached from the events list. */
export default async function NewEventPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { org } = await requireOrg((await params).orgId);
  if (!roleAllows(org.role, "manage")) notFound();
  return (
    <>
      <OrgHeader org={org} title="New event" actions={<Link className="button button-outline" href={`/dashboard/o/${org.id}`}>Cancel</Link>} />
      <Flash params={await searchParams} />
      <section className="card narrow-card">
        <form className="stack plain" action={createEvent}>
          <input type="hidden" name="organizationId" value={org.id} />
          <label>Event name<input name="name" required maxLength={200} placeholder="City Marathon 2027" /></label>
          <label>
            Web address name
            <input name="slug" required maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="city-marathon-2027" />
            <span className="hint">Lowercase letters, digits and single hyphens. No spaces.</span>
          </label>
          <label>
            Timezone
            <input name="timezoneName" required defaultValue="Asia/Karachi" maxLength={64} list="timezones" />
            <span className="hint">Start typing a city, for example “Karachi” or “London”.</span>
          </label>
          <datalist id="timezones">{timeZones().map((zone) => <option key={zone} value={zone} />)}</datalist>
          <label>
            Start date and time
            <input name="startsAt" type="datetime-local" />
            <span className="hint">In the event’s timezone. Optional for now, but required before publishing.</span>
          </label>
          <label>Location <input name="locationLabel" maxLength={200} placeholder="Optional" /></label>
          <label>
            Gallery
            <select name="galleryMode" defaultValue="paid">
              <option value="paid">Paid — runners buy their photos</option>
              <option value="free">Free — runners get their photos at no cost</option>
            </select>
          </label>
          <button type="submit">Create draft event</button>
          <span className="hint">Drafts are private. Nothing is public until you publish.</span>
        </form>
      </section>
    </>
  );
}
