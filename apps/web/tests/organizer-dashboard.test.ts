import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  countByStatus,
  eventFilter,
  eventNextStep,
  filterEvents,
  nextUpcoming,
  pipelineSegments,
  formatMoneyShort,
  pendingReviewCount,
  searchTerm,
  setupChecklist,
  type ChecklistInput,
} from "../src/lib/organizer-dashboard.ts";
import { eventNavGroups } from "../src/lib/roles.ts";
import type { OrganizerEvent } from "../src/lib/types.ts";

function event(overrides: Partial<OrganizerEvent> = {}): OrganizerEvent {
  return {
    id: "20000000-0000-4000-8000-000000000001",
    organizationId: "10000000-0000-4000-8000-00000000000a",
    slug: "city-10k",
    name: "City 10K",
    startsAt: "2027-01-12T02:00:00Z",
    timezoneName: "Asia/Karachi",
    locationLabel: "Karachi",
    galleryMode: "paid",
    status: "draft",
    publishedAt: null,
    brandPrimaryColor: null,
    hasLogo: false,
    hasCover: false,
    ...overrides,
  };
}

describe("events list helpers", () => {
  const list = [
    event({ id: "a", name: "Harbour Half", status: "published", locationLabel: "Clifton" }),
    event({ id: "b", name: "Night Run", status: "draft", startsAt: null }),
    event({ id: "c", name: "Old Marathon", status: "archived", startsAt: "2026-01-01T00:00:00Z" }),
  ];

  it("counts and filters by status and search term", () => {
    assert.deepEqual(countByStatus(list), { published: 1, draft: 1, archived: 1 });
    assert.deepEqual(filterEvents(list, "draft", null).map((e) => e.id), ["b"]);
    assert.deepEqual(filterEvents(list, null, "clifton").map((e) => e.id), ["a"]);
    assert.deepEqual(filterEvents(list, "archived", "harbour"), []);
  });

  it("accepts only known filters and bounded search terms", () => {
    assert.equal(eventFilter("published"), "published");
    assert.equal(eventFilter("deleted"), null);
    assert.equal(eventFilter(["draft"]), null);
    assert.equal(searchTerm("   "), null);
    assert.equal(searchTerm(" run "), "run");
    assert.equal(searchTerm("x".repeat(300))?.length, 100);
  });

  it("finds the next upcoming non-archived event", () => {
    const now = new Date("2026-12-12T00:00:00Z");
    assert.equal(nextUpcoming(list, now)?.id, "a");
    assert.equal(nextUpcoming([list[1]!, list[2]!], now), null);
  });

  it("suggests a next step from the event's own fields", () => {
    assert.deepEqual(eventNextStep(event({ startsAt: null }), true), { label: "Set the start date", path: "details" });
    assert.equal(eventNextStep(event(), true).label, "Finish setup and publish");
    assert.equal(eventNextStep(event(), false).path, "");
    assert.equal(eventNextStep(event({ status: "archived" }), true).label, "Gallery closed");
  });
});

describe("setup checklist", () => {
  const base: ChecklistInput = {
    event: event(),
    activeRaces: 1,
    checkpoints: 2,
    rosterHasRunners: false,
    photographers: 0,
    prices: 0,
  };

  it("lists all six steps for a manager and marks the finished ones", () => {
    const steps = setupChecklist(base);
    assert.deepEqual(steps.map((s) => s.key), ["details", "races", "roster", "photographers", "prices", "branding"]);
    assert.deepEqual(steps.filter((s) => s.done).map((s) => s.key), ["details", "races"]);
  });

  it("treats a free gallery as priced and leaves out steps the actor cannot see", () => {
    const steps = setupChecklist({ ...base, event: event({ galleryMode: "free" }), rosterHasRunners: null, photographers: null });
    assert.deepEqual(steps.map((s) => s.key), ["details", "races", "prices", "branding"]);
    const prices = steps.find((s) => s.key === "prices");
    assert.equal(prices?.done, true);
    assert.equal(prices?.path, "gallery-mode");
  });

  it("needs a checkpoint, not just a race", () => {
    assert.equal(setupChecklist({ ...base, checkpoints: 0 }).find((s) => s.key === "races")?.done, false);
  });
});

describe("pipeline and queue", () => {
  it("splits the pipeline bar into shares", () => {
    const segments = pipelineSegments({ publishedCount: 3, processingCount: 1, validationPendingCount: 0, failedCount: 0 });
    assert.deepEqual(segments.map((s) => s.percent), [75, 25, 0, 0]);
    assert.ok(pipelineSegments({ publishedCount: 0, processingCount: 0, validationPendingCount: 0, failedCount: 0 }).every((s) => s.percent === 0));
  });

  it("counts only active undecided matches, as a floor when there are more pages", () => {
    const items = [
      { decision: "candidate", isActive: true },
      { decision: "candidate", isActive: false },
      { decision: "approved", isActive: true },
      { decision: "rejected", isActive: true },
    ];
    assert.deepEqual(pendingReviewCount(items, false), { pending: 1, label: "1" });
    assert.deepEqual(pendingReviewCount(items, true), { pending: 1, label: "1+" });
  });
});

describe("event sidebar groups", () => {
  it("photographers get only the overview and upload", () => {
    assert.deepEqual(
      eventNavGroups("photographer", "/e").map((g) => [g.label, g.items.map((i) => i.href)]),
      [[null, ["/e"]], ["Photos", ["/e/upload"]]],
    );
  });

  it("viewers get no empty groups", () => {
    assert.deepEqual(eventNavGroups("viewer", "/e").map((g) => g.label), [null]);
  });
});

describe("money on tiles", () => {
  it("groups thousands and drops zero minor units", () => {
    assert.equal(formatMoneyShort("92300000", "PKR"), "PKR 923,000");
    assert.equal(formatMoneyShort("12345", "PKR"), "PKR 123.45");
    assert.equal(formatMoneyShort("-500", "PKR"), "-PKR 5");
  });
});
