import { Flash, type SearchParams } from "../../../../../../../../components/Flash.tsx";
import { ReviewNotices } from "../../../../../../../../components/ReviewNotices.tsx";
import { requireEvent } from "../../../../../../../../server/staff.ts";
import { removeBranding, saveBrandColor, uploadBranding } from "../../actions.ts";
import { DetailsTabs } from "../DetailsTabs.tsx";
import { BrandingWorkspace } from "./BrandingWorkspace.tsx";
import "../details.css";

/**
 * The Branding tab of "Details and branding": logo, cover and brand colour for runners.
 * P6-021 (round 17 board): the three as ticked steps beside the live preview.
 */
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
    <div className="hm hm-det">
      <DetailsTabs base={base} />
      <Flash params={await searchParams} />
      <ReviewNotices event={event} only="images" />
      <BrandingWorkspace
        organizationId={org.id}
        eventId={event.id}
        eventName={event.name}
        startsAt={event.startsAt}
        timezoneName={event.timezoneName}
        logoSrc={event.hasLogo ? `${base}/branding/logo${fresh}` : null}
        coverSrc={event.hasCover ? `${base}/branding/cover${fresh}` : null}
        color={event.brandPrimaryColor}
        upload={uploadBranding}
        remove={removeBranding}
        saveColor={saveBrandColor}
      />
    </div>
  );
}
