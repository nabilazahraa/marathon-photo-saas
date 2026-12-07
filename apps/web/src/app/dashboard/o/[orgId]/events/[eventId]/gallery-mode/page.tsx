import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import { load, requireEvent } from "../../../../../../../server/staff.ts";
import { updateGalleryMode } from "./actions.ts";

type Mode = "free" | "prepaid" | "paid";

const MODES: ReadonlyArray<{ mode: Mode; label: string; hint: string }> = [
  { mode: "paid", label: "Paid", hint: "Runners buy single photos or all their photos at your prices." },
  { mode: "free", label: "Free", hint: "Every registered runner gets all their photos at no charge." },
  {
    mode: "prepaid",
    label: "Prepaid",
    hint: "Photos are included in the race entry. Runners get access through vouchers; nothing is sold here.",
  },
];

export default async function GalleryModePage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, org, event } = await requireEvent(orgId, eventId, "billing");
  const current = await load(client.get<{ eventId: string; mode: Mode }>(`/v1/organizer/events/${event.id}/gallery-mode`));
  return (
    <>
      <Flash params={await searchParams} />
      <h2 style={{ marginTop: 0 }}>How runners get photos</h2>
      <form className="stack" action={updateGalleryMode}>
        <input type="hidden" name="organizationId" value={org.id} />
        <input type="hidden" name="eventId" value={event.id} />
        <fieldset>
          <legend>Gallery mode</legend>
          {MODES.map(({ mode, label, hint }) => (
            <label key={mode}>
              <input type="radio" name="mode" value={mode} defaultChecked={current.mode === mode} aria-describedby={`mode-${mode}-hint`} />{" "}
              {label}
              <span className="hint" id={`mode-${mode}-hint`}>{hint}</span>
            </label>
          ))}
        </fieldset>
        <p className="section-note">Open orders are checked again when the runner continues to payment.</p>
        <button type="submit">Save gallery mode</button>
      </form>
    </>
  );
}
