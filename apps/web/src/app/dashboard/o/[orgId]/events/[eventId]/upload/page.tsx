import { requireEvent, uploadOwnerScope } from "../../../../../../../server/staff.ts";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import type { UploadWindow } from "../../../../../../../lib/upload-contract.ts";
import UploadPanel from "../../../../../../../components/UploadPanel.tsx";

export default async function UploadPage({
  params,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
}) {
  const { orgId, eventId } = await params;
  const { client, event, org } = await requireEvent(orgId, eventId, "upload");
  const ownerScope = await uploadOwnerScope();
  let window: UploadWindow;
  try { window = await client.get<UploadWindow>(`/v1/organizer/events/${event.id}/upload-window`); }
  catch (error) {
    return <section className="card"><h2>Photo upload unavailable</h2><p>{error instanceof ApiError && error.status === 401 ? "Your session has ended. Sign in again." : "Upload access could not be verified. Refresh the page or contact your event organizer."}</p></section>;
  }
  return (
    <UploadPanel ownerScope={ownerScope} orgId={org.id} eventId={event.id} eventName={event.name} initialWindowOpen={window.eventId === event.id && window.isOpen === true} />
  );
}
