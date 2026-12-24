import { redirect, unstable_rethrow } from "next/navigation";
import { requireEvent, uploadOwnerScope } from "../../../../../../../server/staff.ts";
import { ApiError } from "../../../../../../../lib/api-client.ts";
import type { PipelineProgress } from "../../../../../../../lib/photo-library.ts";
import { roleAllows, uploadWindowControl } from "../../../../../../../lib/roles.ts";
import type { UploadWindow } from "../../../../../../../lib/upload-contract.ts";
import { CLOSE_WINDOW_CONFIRM, eventSoFar } from "../../../../../../../lib/upload-page.ts";
import { ConfirmDialog } from "../../../../../../../components/ConfirmDialog.tsx";
import { Flash, type SearchParams } from "../../../../../../../components/Flash.tsx";
import UploadPanel from "../../../../../../../components/UploadPanel.tsx";
import { UploadRefresh } from "../../../../../../../components/UploadRefresh.tsx";
import { changeUploadWindow } from "./actions.ts";
import "./upload.css";

/** "10:42" in the event's timezone, for This event so far. */
function timeNow(timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("en-GB", { timeStyle: "short", timeZone }).format(new Date());
  } catch {
    return new Intl.DateTimeFormat("en-GB", { timeStyle: "short" }).format(new Date());
  }
}

/**
 * P3-016/P4-009, rebuilt for P6-025 from the approved round 21 boards (StaffEventUpload*):
 * the upload window bar, this batch as three steps, the event so far (owners and admins),
 * what a photo needs, earlier batches, then the photos of this batch in their own pane.
 */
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
  const api = `/v1/organizer/events/${event.id}`;
  let window: UploadWindow;
  try {
    window = await client.get<UploadWindow>(`${api}/upload-window`);
  } catch (error) {
    return (
      <div className="hm hm-up">
        <section className="hm-up-state" role="alert">
          <h2>Upload isn’t available right now</h2>
          <p>
            {error instanceof ApiError && error.status === 401
              ? "Your session has ended. Sign in again."
              : "Upload access couldn’t be checked. Refresh the page, or ask the event’s organizer."}
          </p>
        </section>
      </div>
    );
  }
  const open = window.eventId === event.id && window.isOpen === true;
  // Owners and admins only; the API refuses everyone else (P3-006 window rules).
  const openControl = uploadWindowControl(org.role, false);
  const closeControl = uploadWindowControl(org.role, true);
  const hidden = (
    <>
      <input type="hidden" name="organizationId" value={org.id} />
      <input type="hidden" name="eventId" value={event.id} />
    </>
  );
  const windowControl =
    openControl && closeControl
      ? {
          open: (
            <form action={changeUploadWindow} className="hm-up-winform">
              {hidden}
              <input type="hidden" name="intent" value={openControl.intent} />
              <button type="submit" role="switch" aria-checked={false} className="hm-up-switch" title={openControl.label}>
                <span className="visually-hidden">Uploads</span>
              </button>
            </form>
          ),
          close: (
            <form action={changeUploadWindow} className="hm-up-winform">
              {hidden}
              <input type="hidden" name="intent" value={closeControl.intent} />
              <ConfirmDialog
                label=""
                hiddenLabel="Uploads"
                switchOn
                confirmLabel={closeControl.label}
                title={CLOSE_WINDOW_CONFIRM.title}
                body={CLOSE_WINDOW_CONFIRM.body}
                points={CLOSE_WINDOW_CONFIRM.points}
                className="hm-up-switch"
              />
            </form>
          ),
        }
      : null;

  // This event so far: owners and admins only (the pipeline counts are a review read). A busy
  // or refused read shows as "Not loaded"; an ended session still goes to sign-in.
  let soFar = null;
  if (roleAllows(org.role, "review")) {
    let progress: PipelineProgress | null = null;
    try {
      progress = await client.get<PipelineProgress>(`${api}/pipeline-progress`);
    } catch (error) {
      unstable_rethrow(error);
      if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
    }
    soFar = {
      lines: progress ? eventSoFar(progress) : null,
      asOf: timeNow(event.timezoneName),
      libraryHref: `/dashboard/o/${org.id}/events/${event.id}/photos`,
    };
  }

  return (
    <div className="hm hm-up">
      <Flash params={await searchParams} />
      <UploadRefresh />
      <UploadPanel
        ownerScope={ownerScope}
        orgId={org.id}
        eventId={event.id}
        initialWindowOpen={open}
        windowControl={windowControl}
        eventSoFar={soFar}
      />
    </div>
  );
}
