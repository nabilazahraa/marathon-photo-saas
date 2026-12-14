import { Flash, type SearchParams } from "../../../../../../../../components/Flash.tsx";
import { formatDateTime } from "../../../../../../../../components/format.ts";
import { requireEvent } from "../../../../../../../../server/staff.ts";
import { removeBranding, saveBrandColor, uploadBranding } from "../../actions.ts";
import { DetailsTabs } from "../DetailsTabs.tsx";
import { BrandingWorkspace } from "./BrandingWorkspace.tsx";

/** The Branding tab of "Details and branding": logo, cover and brand colour for runners. */
export default async function EventBrandingPage({
  params,
  searchParams,
}: {
  params: Promise<{ orgId: string; eventId: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { orgId, eventId } = await params;
  const { org, event } = await requireEvent(orgId, eventId, "manage");
  const base = `/dashboard/o/${org.id}/events/${event.id}`;
  // The staff image route is unversioned (no-store); a new address per render makes the
  // browser show a just-uploaded picture instead of the one it already has.
  const fresh = `?t=${Date.now()}`;
  return (
    <>
      <DetailsTabs base={base} />
      <Flash params={await searchParams} />
      <BrandingWorkspace
        organizationId={org.id}
        eventId={event.id}
        eventName={event.name}
        organizerName={org.name}
        dateLabel={formatDateTime(event.startsAt, event.timezoneName)}
        locationLabel={event.locationLabel}
        logoSrc={event.hasLogo ? `${base}/branding/logo${fresh}` : null}
        coverSrc={event.hasCover ? `${base}/branding/cover${fresh}` : null}
        color={event.brandPrimaryColor}
        upload={uploadBranding}
        remove={removeBranding}
        saveColor={saveBrandColor}
      />
    </>
  );
}
