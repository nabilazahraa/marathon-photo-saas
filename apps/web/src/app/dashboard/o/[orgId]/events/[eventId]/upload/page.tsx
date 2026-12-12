import { requireEvent, uploadOwnerScope } from "../../../../../../../server/staff.ts";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import { roleAllows } from "../../../../../../../lib/roles.ts";
import type { UploadWindow } from "../../../../../../../lib/upload-contract.ts";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import UploadPanel from "../../../../../../../components/UploadPanel.tsx";
import { changeUploadWindow } from "./actions.ts";

export default async function UploadPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { client, event, org } = await requireEvent(orgId, eventId, "upload");
  const ownerScope = await uploadOwnerScope();
  let window: UploadWindow;
  try { window = await client.get<UploadWindow>(`/v1/organizer/events/${event.id}/upload-window`); }
  catch (error) {
    return <section className="card"><h2>Photo upload unavailable</h2><p>{error instanceof ApiError && error.status === 401 ? "Your session has ended. Sign in again." : "Upload access could not be verified. Refresh the page or contact your event organizer."}</p></section>;
  }
  const open = window.eventId === event.id && window.isOpen === true;
  return (
    <>
      <Flash params={await searchParams} />
      {roleAllows(org.role, "manage") && (
        // Owners and admins only; the API refuses everyone else (P3-006 window rules).
        <section className="card" aria-labelledby="upload-window-heading">
          <h2 id="upload-window-heading" style={{ marginTop: 0 }}>Upload window</h2>
          <p>
            {open
              ? "Open: photographers assigned to this event, owners and admins can upload."
              : "Closed: nobody can start or finish an upload. Uploads already finished stay in the event."}
          </p>
          <form action={changeUploadWindow}>
            <input type="hidden" name="organizationId" value={org.id} />
            <input type="hidden" name="eventId" value={event.id} />
            <input type="hidden" name="intent" value={open ? "close" : "open"} />
            <button type="submit" className={open ? "secondary" : undefined}>
              {open ? "Close upload window" : "Open upload window"}
            </button>
          </form>
        </section>
      )}
      <UploadPanel ownerScope={ownerScope} orgId={org.id} eventId={event.id} eventName={event.name} initialWindowOpen={open} />
    </>
  );
}
