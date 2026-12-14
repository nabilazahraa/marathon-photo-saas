import { Tabs } from "../../../../../../../components/Tabs.tsx";

/** The two tabs of "Details and branding". */
export function DetailsTabs({ base }: { base: string }) {
  return (
    <Tabs
      label="Details and branding"
      items={[
        { href: `${base}/details`, label: "Event details" },
        { href: `${base}/details/branding`, label: "Branding" },
      ]}
    />
  );
}
