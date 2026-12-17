"use client";

import { useState } from "react";
import { DEFAULT_TIMEZONE, startReadback } from "../../../../../../../lib/new-event.ts";

/**
 * P6-038: the timezone and start fields with the "Runners will see" read-back. The read-back
 * only rewords what is typed here; the field names and the server action are unchanged. It is
 * not a live region (it would be read out on every keystroke); both fields point at it instead.
 */
export function WhenFields({ zones }: { zones: string[] }) {
  const [zone, setZone] = useState(DEFAULT_TIMEZONE);
  const [start, setStart] = useState("");
  return (
    <>
      <div className="hm-ne-pair">
        <label className="hm-ne-field">
          <span>Timezone</span>
          <input name="timezoneName" required maxLength={64} list="timezones" defaultValue={DEFAULT_TIMEZONE} aria-describedby="ne-tz-hint ne-readback" onChange={(event) => setZone(event.currentTarget.value)} />
          <span className="hm-ne-hint" id="ne-tz-hint">Start typing a city, for example “Karachi” or “London”.</span>
        </label>
        <label className="hm-ne-field">
          <span>Start date and time</span>
          <input name="startsAt" type="datetime-local" aria-describedby="ne-start-hint ne-readback" onChange={(event) => setStart(event.currentTarget.value)} />
          <span className="hm-ne-hint" id="ne-start-hint">In the event’s timezone. Optional for now.</span>
        </label>
      </div>
      <datalist id="timezones">{zones.map((name) => <option key={name} value={name} />)}</datalist>
      <p className="hm-ne-readback" id="ne-readback">
        <svg className="hm-ne-ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="6.5" /><path d="M10 6.5V10l2.5 1.5" /></svg>
        <span>Runners will see</span>
        <strong>{startReadback(start, zone)}</strong>
      </p>
    </>
  );
}
