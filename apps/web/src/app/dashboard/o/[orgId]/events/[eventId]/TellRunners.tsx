import { redirect, unstable_rethrow } from "next/navigation";
import type { ReactNode } from "react";
import { formatDateTime } from "../../../../../../components/format.ts";
import { ApiError, type ApiClient } from "../../../../../../lib/api-client.ts";
import type { PhotoEmailStatus } from "../../../../../../lib/photo-emails.ts";
import { sendPhotoEmails } from "./actions.ts";
import { TellRunnersPanel } from "./TellRunnersPanel.tsx";
import "./tell-runners.css";

function Panel({ children }: { children: ReactNode }) {
  return (
    <section className="hm-ov-panel" aria-labelledby="tell-title">
      <div className="hm-ov-panel__head"><h2 id="tell-title">Tell runners</h2></div>
      {children}
    </section>
  );
}

/** Shown while the API counts, so that the rest of the page does not wait for it. */
export const TellRunnersLoading = () => <Panel><p className="hm-ov-quiet">Counting runners with photos…</p></Panel>;

/**
 * P6-069: one email to each runner whose photos are ready, sent by an owner or admin from the
 * event's Overview. `processing` is the number of photos that are not ready yet.
 */
export async function TellRunners({ client, event, processing, platformAdmin }: {
  client: ApiClient;
  event: { id: string; timezoneName: string };
  processing: number;
  platformAdmin: boolean;
}) {
  let status: PhotoEmailStatus | null = null;
  try {
    status = await client.get<PhotoEmailStatus>(`/v1/organizer/events/${event.id}/photo-emails`);
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiError && error.status === 401) redirect("/auth/expired");
  }
  return (
    <Panel>
      {status ? (
        <TellRunnersPanel
          eventId={event.id}
          status={status}
          lastSent={status.lastSentAt ? formatDateTime(status.lastSentAt, event.timezoneName) : null}
          processing={processing}
          platformAdmin={platformAdmin}
          send={sendPhotoEmails}
        />
      ) : (
        <div className="hm-ov-lead hm-ov-lead--text"><strong>Not loaded</strong><span>Reload to try again</span></div>
      )}
    </Panel>
  );
}
