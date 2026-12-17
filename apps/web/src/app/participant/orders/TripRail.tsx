import { TRIP_FINISH, TRIP_STEPS, tripStatuses, type TripCurrent } from "../../../lib/checkout.ts";

export interface TripRailProps {
  current: TripCurrent;
  /** The screen already has its one lime button: the current step is marked in ink (a heavy
   * outline and an ink underline) instead of lime. */
  quiet?: boolean;
  heading: string;
}

/** P6-037 (round 33): the trip rail beside the receipt: check your order, pay on the
 * provider's page, come back, then the checkered flag. Display only. */
export function TripRail({ current, quiet = false, heading }: TripRailProps) {
  const statuses = tripStatuses(current);
  return (
    <aside className={quiet ? "hm-co-side hm-co-side--quiet" : "hm-co-side"} aria-labelledby="trip-title">
      <h2 id="trip-title">{heading}</h2>
      <ol className="hm-co-trip" aria-label="Paying for your photos">
        {TRIP_STEPS.map((step, index) => {
          const status = statuses[index];
          return (
            <li
              key={step.title}
              className={status === "done" ? "hm-co-trip__s hm-co-trip__s--done" : status === "now" ? "hm-co-trip__s hm-co-trip__s--now" : "hm-co-trip__s"}
              aria-current={status === "now" ? "step" : undefined}
            >
              <span className="hm-co-trip__m" aria-hidden="true">{index + 1}</span>
              <span className="hm-co-trip__t">
                <strong>{step.title}</strong> {step.detail}
              </span>
            </li>
          );
        })}
        <li className="hm-co-trip__s hm-co-trip__s--fin">
          <span className="hm-co-flag" aria-hidden="true" />
          <span className="hm-co-trip__t">
            <strong>{TRIP_FINISH.title}</strong> {TRIP_FINISH.detail}
          </span>
        </li>
      </ol>
    </aside>
  );
}
