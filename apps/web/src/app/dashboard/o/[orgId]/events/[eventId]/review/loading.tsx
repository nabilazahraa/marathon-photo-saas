import { EventPageSkeleton } from "../../../../../../../components/Skeletons.tsx";

/**
 * P6-013: a runner's page lives below the runner list, so opening it needs a boundary here too;
 * the event-level one only covers moving between sections.
 */
export default function Loading() {
  return <EventPageSkeleton />;
}
