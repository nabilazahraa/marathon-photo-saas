import { EventPageSkeleton } from "../../../../../../../components/Skeletons.tsx";

/**
 * P6-013: the Branding tab lives below event details, so moving between the two tabs needs a
 * boundary here too; the event-level one only covers moving between sections.
 */
export default function Loading() {
  return <EventPageSkeleton />;
}
