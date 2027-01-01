import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import {
  ADMIN_NAV, FEE_WORDS, attemptsLabel, canRetry, ownerInvite, owedSummary, statusTag, transitions, waitingForApproval,
} from "../src/lib/admin-portal.ts";
import type { AdminFailedJob } from "../src/lib/failed-jobs.ts";

const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");

describe("P6-040 platform admin portal helpers", () => {
  it("has the six sidebar links in order", () => {
    assert.deepEqual(ADMIN_NAV.map((item) => item.label),
      ["Overview and organizations", "Approvals", "All events", "Activity", "Failed jobs", "Statistics", "Organizer payouts"]);
    assert.equal(ADMIN_NAV[0]?.href, "/dashboard/admin");
  });
  it("counts pending organizations and offers the API's transitions, forward moves in ink", () => {
    assert.equal(waitingForApproval([{ status: "pending" }, { status: "active" }, { status: "pending" }]), 2);
    assert.deepEqual(transitions("pending").map((t) => [t.label, t.ink]), [["Approve", true], ["Close", false]]);
    assert.deepEqual(transitions("active").map((t) => [t.label, t.ink]), [["Suspend", false], ["Close", false]]);
    assert.deepEqual(transitions("suspended").map((t) => [t.label, t.ink]), [["Reactivate", true], ["Close", false]]);
    assert.deepEqual(transitions("closed"), []);
  });
  it("offers the owner invitation only where the database accepts it", () => {
    assert.deepEqual(ownerInvite("pending"), { kind: "form" });
    assert.deepEqual(ownerInvite("active"), { kind: "form" });
    assert.deepEqual(ownerInvite("suspended"), { kind: "note", text: "Reactivate it first to invite an owner" });
    assert.deepEqual(ownerInvite("closed"), { kind: "note", text: "Closed: no changes" });
  });
  it("shows the API's balances per currency without working out a fee", () => {
    const row = (currency: string, balanceMinor: string) => ({ currency, balanceMinor, salesMinor: "0", refundedMinor: "0", pendingRefundMinor: "0", paidOutMinor: "0" });
    assert.deepEqual(owedSummary([]), { lead: "None yet", more: "" });
    assert.deepEqual(owedSummary([row("PKR", "42880000"), row("USD", "6000")]), { lead: "PKR 428,800", more: "USD 60" });
    assert.deepEqual(owedSummary([row("PKR", "-150000")]), { lead: "−PKR 1,500", more: "" });
    assert.match(FEE_WORDS, /^Fotosho’s fee is 20% of each sale, on what the runner paid after any coupon; a refund returns its fee\./);
    assert.match(FEE_WORDS, /before the fee\.$/);
  });
  it("labels attempts and keeps Retry to retryable upload cleanups", () => {
    assert.equal(attemptsLabel({ attemptCount: null, maxAttempts: null }), "None");
    assert.equal(attemptsLabel({ attemptCount: null, maxAttempts: 5 }), "None");
    assert.equal(attemptsLabel({ attemptCount: 5, maxAttempts: 5 }), "5 / 5");
    assert.equal(attemptsLabel({ attemptCount: 3, maxAttempts: null }), "3");
    const job = { category: "upload_cleanup", retryable: true } as AdminFailedJob;
    assert.equal(canRetry(job), true);
    assert.equal(canRetry({ ...job, retryable: false }), false);
    assert.equal(canRetry({ ...job, category: "processing" }), false);
  });
  it("tags statuses with the board's tones", () => {
    assert.equal(statusTag("published"), "ok");
    assert.equal(statusTag("pending"), "wait");
    assert.equal(statusTag("suspended"), "bad");
    assert.equal(statusTag("archived"), "off");
    assert.equal(statusTag("draft"), "plain");
  });
  it("keeps the shell's refusal, drops the top bar and the fee-contract UI, and styles with tokens only", () => {
    const layout = read("src/app/dashboard/admin/layout.tsx");
    assert.match(layout, /if \(!viewer\.platformAdmin\) notFound\(\);/);
    assert.match(layout, /<Sidebar/);
    assert.doesNotMatch(layout, /StaffTopbar|AdminNav/);
    assert.doesNotMatch(read("src/app/dashboard/admin/actions.ts"), /fee-contract|saveFeeContract/);
    const css = read("src/app/dashboard/admin/admin.css").replace(/\/\*[\s\S]*?\*\//g, "");
    assert.doesNotMatch(css, /#[0-9a-fA-F]{3,8}\b|oklch\(|rgb\(|transition|animation/);
    assert.match(css, /min-height: 100dvh/);
  });
});

it("round 35: search and owner-email inputs reach 44px on phones (review round 1)", () => {
  const css = read("src/app/dashboard/admin/admin.css").replace(/\/\*[\s\S]*?\*\//g, "");
  const phone = css.slice(css.indexOf("@media (max-width: 60rem)"));
  assert.match(phone, /\.hm \.hm-ad-find \.hm-ad-field input, \.hm \.hm-ad-find \.hm-ad-field select, \.hm \.hm-ad-inv input \{ min-height: 44px; \}/);
});
