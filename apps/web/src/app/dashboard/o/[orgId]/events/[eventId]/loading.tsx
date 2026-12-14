import { EventPageSkeleton } from "../../../../../../components/Skeletons.tsx";

/**
 * P6-013: shown inside the event layout (the sidebar and the page title stay) the moment a
 * section is clicked, until its page has loaded.
 */
export default function Loading() {
  return <EventPageSkeleton />;
}
