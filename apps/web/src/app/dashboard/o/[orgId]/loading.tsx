import { ShellSkeleton } from "../../../../components/Skeletons.tsx";

/**
 * P6-013: shown when moving between the organization pages and an event (or arriving from
 * outside), while both the sidebar and the page load.
 */
export default function Loading() {
  return <ShellSkeleton />;
}
