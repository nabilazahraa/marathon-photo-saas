import { requireEvent } from "../../../../../../../server/staff.ts";

/** Phase 2 placeholder (P2-016). Original uploads arrive with Phase 3 storage. */
export default async function UploadPage({
  params,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
}) {
  const { orgId, eventId } = await params;
  await requireEvent(orgId, eventId, "upload");
  return (
    <section className="card">
      <h2 style={{ marginTop: 0 }}>Photo upload</h2>
      <p>Uploading originals opens in a later release.</p>
      <p className="muted">
        This page is a placeholder. No files are accepted or stored here, and the upload API
        currently answers that the feature is unavailable.
      </p>
    </section>
  );
}
