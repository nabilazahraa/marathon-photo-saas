import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, it } from "node:test";
import { FACE_ATTESTATION_VERSION } from "../src/lib/face-attestation.ts";
import {
  CLOSED_TEXT,
  RUNNER_CONSENTS,
  SWITCHES,
  TURN_OFF_CONFIRM,
  day,
  daysLeft,
  deletionRule,
  faceMode,
  lifecycle,
  standing,
  wouldDeleteBy,
  type FaceSettings,
} from "../src/lib/face-search-page.ts";

// P6-032: the staff event Face search page from the approved round 28 boards (StaffEventFace-l8bw,
// StaffEventFaceOn-o10u, StaffEventFaceStates-d2v6). Display only: same settings read, same
// intents and field names, owners and admins only. No new pause or turn-off behaviour.
const WEB = fileURLToPath(new URL("..", import.meta.url));
const read = (path: string) => readFileSync(join(WEB, path), "utf8");
const DIR = "src/app/dashboard/o/[orgId]/events/[eventId]/face-search";
const page = read(`${DIR}/page.tsx`);
const css = read(`${DIR}/face.css`);
const actions = read(`${DIR}/actions.ts`);
const squash = (s: string) => s.replace(/\s+/g, " ");

const NOW = new Date("2026-12-17T12:00:00Z");
const START = "2026-12-13T02:00:00Z";
const base: FaceSettings = {
  indexingEnabled: false,
  searchEnabled: false,
  attested: false,
  attestedAt: null,
  attestationVersion: null,
  turnedOffBefore: false,
  deleteAfter: null,
  deletionRequested: false,
  deletionConfirmed: false,
  canTurnOn: true,
  currentAttestationVersion: FACE_ATTESTATION_VERSION,
};
const on: FaceSettings = {
  ...base,
  indexingEnabled: true,
  searchEnabled: true,
  attested: true,
  attestedAt: "2026-12-10T09:00:00Z",
  attestationVersion: FACE_ATTESTATION_VERSION,
  deleteAfter: "2027-03-13T02:00:00Z",
  canTurnOn: false,
};
const input = { startsAt: START, timeZone: "UTC", now: NOW, acceptedPhotos: null };
const text = (value: unknown) => JSON.stringify(value);

describe("face search page mode (P6-032)", () => {
  it("keeps the page's earlier decision between on, the statement and off", () => {
    assert.deepEqual(faceMode(on), { kind: "on" });
    assert.deepEqual(faceMode({ ...on, searchEnabled: false }), { kind: "on" });
    assert.deepEqual(faceMode(base), { kind: "offer" });
    assert.deepEqual(faceMode({ ...base, canTurnOn: false, turnedOffBefore: true }), { kind: "closed", reason: "turned-off" });
    assert.deepEqual(faceMode({ ...base, canTurnOn: false, deletionRequested: true }), { kind: "closed", reason: "turned-off" });
    assert.deepEqual(faceMode({ ...base, currentAttestationVersion: "2099-01-01.1" }), { kind: "closed", reason: "wording" });
    assert.deepEqual(faceMode({ ...base, canTurnOn: false }), { kind: "closed", reason: "unavailable" });
    assert.match(CLOSED_TEXT["turned-off"], /cannot be turned on again/);
    assert.match(CLOSED_TEXT.unavailable, /90-day/);
  });
});

describe("where face search stands", () => {
  it("shows on, open and the API's deletion date with the days left", () => {
    const stand = standing(on, faceMode(on), input);
    assert.deepEqual(stand.cells.map((cell) => cell.n), ["On", "Open", "13 Mar 2027"]);
    assert.equal(stand.cells[0]?.then, `Confirmed on 10 Dec 2026, statement ${FACE_ATTESTATION_VERSION}.`);
    assert.equal(stand.cells[2]?.then, "In 86 days, or sooner when the gallery closes.");
    assert.deepEqual(stand.photos, ["Photos are scanned as they pass checks."]);
  });

  it("says paused without claiming face-found photos are hidden", () => {
    const paused = { ...on, searchEnabled: false };
    const stand = standing(paused, faceMode(paused), input);
    assert.equal(stand.cells[1]?.n, "Paused");
    assert.ok(!/hidden|hide/i.test(text(stand)));
    assert.ok(!/hidden|hide/i.test(text(lifecycle(paused, faceMode(paused), input))));
  });

  it("shows only the real photo count when off, and leaves it out when unread", () => {
    const many = standing(base, faceMode(base), { ...input, acceptedPhotos: 4512 });
    assert.deepEqual(many.photos, [
      "4,512 photos have already passed checks and won’t be scanned.",
      "Only photos that pass checks after you turn it on are scanned.",
    ]);
    assert.equal(standing(base, faceMode(base), { ...input, acceptedPhotos: 1 }).photos[0], "1 photo has already passed checks and won’t be scanned.");
    assert.match(standing(base, faceMode(base), { ...input, acceptedPhotos: 0 }).photos[0] ?? "", /^No photos have passed checks yet/);
    const unread = standing(base, faceMode(base), input);
    assert.deepEqual(unread.photos, ["Only photos that pass checks after you turn it on are scanned."]);
    assert.ok(!/\d/.test(unread.photos.join(" ")));
    assert.deepEqual(unread.cells.map((cell) => cell.n), ["Off", "13 Mar 2027"]);
  });

  it("works out the would-be deadline only from the API rule", () => {
    assert.equal(wouldDeleteBy(base, START), "2027-03-13T02:00:00.000Z");
    assert.equal(wouldDeleteBy({ ...base, deleteAfter: "2027-01-01T00:00:00Z" }, START), "2027-01-01T00:00:00Z");
    assert.equal(wouldDeleteBy(base, null), null);
    const noStart = standing(base, faceMode(base), { ...input, startsAt: null });
    assert.equal(noStart.cells[1]?.n, "90 days");
    assert.match(deletionRule(null), /first turned on/);
    assert.match(deletionRule(START), /90 days after race day/);
  });

  it("counts days left and formats dates in the event's time zone", () => {
    assert.equal(daysLeft(null, NOW), null);
    assert.equal(daysLeft("2026-12-01T00:00:00Z", NOW), null);
    assert.equal(daysLeft("2026-12-17T20:00:00Z", NOW), "Today");
    assert.equal(daysLeft("2026-12-18T13:00:00Z", NOW), "Tomorrow");
    assert.equal(daysLeft("2026-12-19T00:30:00Z", NOW), "In 2 days");
    assert.equal(day("2026-12-31T20:00:00Z", "Asia/Karachi"), "1 Jan 2027");
    assert.equal(day("2026-12-31T20:00:00Z", "Not/AZone"), "31 Dec 2026");
    assert.equal(day(null), "—");
  });

  it("shows off for good without dates or counts", () => {
    const closed = { ...base, canTurnOn: false, turnedOffBefore: true, deletionRequested: true };
    const stand = standing(closed, faceMode(closed), { ...input, acceptedPhotos: 30 });
    assert.equal(stand.cells.length, 1);
    assert.ok(!/30/.test(text(stand)));
  });
});

describe("review round 1 fixes", () => {
  it("counts calendar days in the event's time zone, so the words agree with the date shown", () => {
    // 10 hours left, but in Karachi (UTC+5) the deadline is already tomorrow's date.
    const late = new Date("2026-12-17T18:30:00Z"); // 23:30 on 17 Dec in Karachi
    const end = "2026-12-18T04:30:00Z"; // 09:30 on 18 Dec in Karachi, 18 Dec in UTC too
    assert.equal(daysLeft(end, late, "Asia/Karachi"), "Tomorrow");
    assert.equal(day(end, "Asia/Karachi"), "18 Dec 2026");
    // Under a day left and the same date in the zone: Today.
    assert.equal(daysLeft("2026-12-17T18:50:00Z", new Date("2026-12-17T08:00:00Z"), "Asia/Karachi"), "Today");
    // Across midnight UTC but the same day in Los Angeles.
    assert.equal(daysLeft("2026-12-18T06:00:00Z", new Date("2026-12-17T20:00:00Z"), "America/Los_Angeles"), "Today");
    // The strip uses the event's zone.
    const stand = standing(on, faceMode(on), { ...input, timeZone: "Asia/Karachi" });
    assert.equal(stand.cells[2]?.then, "In 86 days, or sooner when the gallery closes.");
  });

  it("adds 90 calendar days in UTC, as Postgres does with a UTC session, across DST and midnight", () => {
    // Starts just before midnight UTC; 90 days later is the same clock time, no hour drift.
    assert.equal(wouldDeleteBy(base, "2027-01-15T23:30:00Z"), "2027-04-15T23:30:00.000Z");
    // Spans the US (14 Mar 2027) and EU (28 Mar 2027) clock changes: still the same UTC clock time.
    assert.equal(wouldDeleteBy(base, "2027-02-01T00:00:00Z"), "2027-05-02T00:00:00.000Z");
    // An offset start is read as an instant first.
    assert.equal(wouldDeleteBy(base, "2027-03-01T01:00:00+05:00"), "2027-05-29T20:00:00.000Z");
  });

  it("does not say face matches are paused or hidden while selfie search is paused", () => {
    const paused = { ...on, searchEnabled: false };
    const life = lifecycle(paused, faceMode(paused), input);
    const matches = life.steps[3];
    assert.equal(matches?.when, "No new matches");
    assert.equal(matches?.text, "Selfie search is paused, so no new matches are found.");
    assert.ok(!/paused/i.test(matches?.when ?? ""));
    assert.ok(!/hid|still show/i.test(text(life)));
  });

  it("uses tokens for the timeline's sizes", () => {
    const life = css.slice(css.indexOf(".hm-face-life {"), css.indexOf("/* The statement to confirm. */"));
    assert.ok(!/\d+px/.test(life), life);
  });
});

describe("face data steps", () => {
  it("marks confirmed done and the live steps current when on", () => {
    const life = lifecycle(on, faceMode(on), input);
    assert.equal(life.title, "This event’s face data, from on to deleted");
    assert.deepEqual(life.steps.map((step) => step.state), ["done", "now", "now", "now", "next"]);
    assert.deepEqual(life.steps.map((step) => step.when), ["10 Dec 2026", "Since 10 Dec", "Now", "Now", "By 13 Mar 2027"]);
    assert.ok(!/race day included/.test(text(life)));
  });

  it("plans the five steps when off, with no staff review of face matches", () => {
    const life = lifecycle(base, faceMode(base), input);
    assert.equal(life.title, "If you turn it on today");
    assert.equal(life.steps.length, 5);
    assert.ok(life.steps.every((step) => step.state === "plan"));
    assert.match(life.steps[3]?.text ?? "", /No staff review/);
    assert.match(life.steps[2]?.text ?? "", /picture isn’t kept/);
    assert.equal(life.steps[4]?.when, "By 13 Mar 2027");
    assert.equal(lifecycle(base, faceMode(base), { ...input, startsAt: null }).steps[4]?.when, "Within 90 days");
  });
});

describe("wording kept true to the code", () => {
  it("quotes the runner's recorded consent wording exactly", () => {
    const panel = read("src/app/events/[eventId]/me/face/SelfiePanel.tsx").replace(/"\s*\+\s*"/g, "");
    for (const consent of RUNNER_CONSENTS) {
      assert.ok(panel.includes(`title: "${consent.title}"`), consent.title);
      assert.ok(panel.includes(consent.body), consent.title);
    }
  });

  it("does not claim pausing hides photos (an open owner question)", () => {
    const pausing = SWITCHES.find((item) => item.title === "Pausing");
    assert.ok(pausing && /still scanned/.test(pausing.text));
    assert.ok(!/hid/i.test(text(SWITCHES)));
    assert.ok(!/photos found by face are hidden/.test(squash(page)));
  });

  it("keeps the existing turn-off confirmation text", () => {
    assert.equal(
      TURN_OFF_CONFIRM.body,
      "Turn face search off for this event? All its face data will be deleted and face search cannot be turned on again for this event.",
    );
  });
});

describe("face search page (display only)", () => {
  it("keeps the role gate, the settings read, the intents and the field names", () => {
    assert.match(page, /requireEvent\(orgId, eventId, "manage"\)/);
    assert.match(page, /client\.get<FaceSettings>\(`\$\{api\}\/face-settings`\)/);
    assert.match(page, /optional\(client\.get<PipelineProgress>\(`\$\{api\}\/pipeline-progress`\)\)/);
    for (const field of ['name="organizationId"', 'name="eventId"', 'name="intent" value="on"', 'name="intent" value="off"', 'name="attest" value="yes" required']) {
      assert.ok(page.includes(field), field);
    }
    assert.match(page, /face\.searchEnabled \? "search-off" : "search-on"/);
    assert.equal((page.match(/action=\{changeFaceSettings\}/g) ?? []).length, 3);
    assert.match(actions, /const INTENTS = \["on", "search-on", "search-off", "off"\] as const;/);
    assert.match(actions, /send\("PUT", `\/v1\/organizer\/events\/\$\{eventId\}\/face-settings`/);
  });

  it("has one lime button, no New tags and no sample numbers", () => {
    assert.equal((page.match(/hm-btn--primary/g) ?? []).length, 1);
    assert.ok(!/tag--new|>New</.test(page));
    for (const sample of ["4,512", "86 days", "13 Mar 2027", "10 Dec 2026", "Rivertown", "City Half"]) {
      assert.ok(!page.includes(sample), sample);
    }
  });

  it("asks in a page box before turning off, and shows the confirmed wording only for its version", () => {
    assert.match(page, /<ConfirmDialog[\s\S]*?title=\{TURN_OFF_CONFIRM\.title\}/);
    assert.ok(!page.includes("ConfirmButton"));
    assert.match(page, /face\.attestationVersion === FACE_ATTESTATION_VERSION/);
  });

  it("keeps its styles inside the hm system with no motion or tracked capitals", () => {
    const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
    const selectors = plain
      .replace(/@media[^{]*\{/g, "")
      .split("}")
      .map((block) => block.split("{")[0]?.trim() ?? "")
      .filter(Boolean)
      .flatMap((selector) => selector.split(",").map((part) => part.trim()));
    for (const selector of selectors) assert.match(selector, /^\.hm(\b|-)/, selector);
    assert.ok(!/transition|animation|letter-spacing|small-caps/.test(plain));
    assert.ok(!/#[0-9a-f]{3,6}\b/i.test(plain));
  });
});
