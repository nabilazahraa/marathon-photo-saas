"use client";

import { useState } from "react";
import { runnersSee } from "../../../../../../../lib/event-details.ts";

/**
 * P6-021 (round 17): the start and timezone fields, with the "Runners see" line that reads the
 * start back as the event page will show it, as the organizer types.
 */
export function WhenFields({ startsAt, timezoneName }: { startsAt: string; timezoneName: string }) {
  const [start, setStart] = useState(startsAt);
  const [zone, setZone] = useState(timezoneName);
  const back = runnersSee(start, zone);
  return (
    <>
      <div className="hm-det-pair">
        <label className="hm-det-field">
          <span>Start date and time</span>
          <input name="startsAt" type="datetime-local" defaultValue={startsAt} onChange={(event) => setStart(event.currentTarget.value)} />
          <span className="hm-det-hint">In the event’s timezone.</span>
        </label>
        <label className="hm-det-field">
          <span>Timezone</span>
          <input
            name="timezoneName"
            required
            maxLength={64}
            defaultValue={timezoneName}
            onChange={(event) => setZone(event.currentTarget.value)}
            spellCheck={false}
            autoComplete="off"
          />
          <span className="hm-det-hint">An IANA name, for example Asia/Karachi or Europe/London.</span>
        </label>
      </div>
      <p className={`hm-det-readback${back.warn ? " hm-det-readback--warn" : ""}`} role="status">
        <svg className="hm-det-ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="6.5" /><path d="M10 6.5V10l2.5 1.5" /></svg>
        <span>Runners see</span>
        <strong>{back.text}</strong>
      </p>
    </>
  );
}
