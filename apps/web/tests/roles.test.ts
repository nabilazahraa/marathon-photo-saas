import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { decideAccess } from "../src/lib/access.ts";
import { eventNav, GRANTABLE_ROLES, invitableRoles, managedRoles, organizationNav, roleAllows, uploadWindowControl, MEMBERSHIP_ROLES, eventSettingsTabs, eventPages } from "../src/lib/roles.ts";
import { landingPath, type Viewer } from "../src/lib/viewer.ts";

const ORG_A = "10000000-0000-4000-8000-00000000000a";
const ORG_B = "10000000-0000-4000-8000-00000000000b";
const EVENT = "20000000-0000-4000-8000-000000000001";

function viewer(role: (typeof MEMBERSHIP_ROLES)[number], platformAdmin = false): Viewer {
  return { platformAdmin, organizations: [{ id: ORG_A, name: "Synthetic A", role }] };
}

describe("capabilities mirror the API", () => {
  it("owners and admins have management capabilities and upload (P4-009)", () => {
    for (const role of ["owner", "admin"] as const) {
      for (const cap of ["metadata", "upload", "manage", "staff", "roster", "billing"] as const) {
        assert.ok(roleAllows(role, cap), `${role} ${cap}`);
      }
    }
  });

  it("photographers have metadata and upload only", () => {
    assert.ok(roleAllows("photographer", "metadata"));
    assert.ok(roleAllows("photographer", "upload"));
    for (const cap of ["manage", "staff", "roster", "billing"] as const) {
      assert.equal(roleAllows("photographer", cap), false, cap);
    }
  });

  it("billing members get billing but never roster", () => {
    assert.ok(roleAllows("billing", "billing"));
    assert.equal(roleAllows("billing", "roster"), false);
    assert.equal(roleAllows("viewer", "billing"), false);
  });

  it("only owners and admins get the upload window control (P4-009)", () => {
    for (const role of ["owner", "admin"] as const) {
      assert.deepEqual(uploadWindowControl(role, true), { intent: "close", label: "Close upload window" });
      assert.deepEqual(uploadWindowControl(role, false), { intent: "open", label: "Open upload window" });
    }
    for (const role of ["photographer", "billing", "viewer"] as const) {
      assert.equal(uploadWindowControl(role, true), null);
      assert.equal(uploadWindowControl(role, false), null);
    }
  });

  it("billing members and viewers never upload", () => {
    assert.equal(roleAllows("billing", "upload"), false);
    assert.equal(roleAllows("viewer", "upload"), false);
  });
});

describe("navigation", () => {
  const labels = (items: { label: string }[]) => items.map((i) => i.label);

  it("photographer navigation has no roster, staff or commerce links", () => {
    const org = labels(organizationNav("photographer", "/o"));
    const event = labels(eventNav("photographer", "/e"));
    assert.deepEqual(org, ["Your events"]);
    assert.deepEqual(event, ["Overview", "Upload photos"]);
  });

  it("owners see the full workspace", () => {
    assert.deepEqual(labels(organizationNav("owner", "/o")), ["Events", "Team", "Payouts", "Help"]);
    assert.deepEqual(labels(eventNav("owner", "/e")),
      ["Overview", "Runners", "Photos", "Upload photos", "Photo review", "Sales", "Coupons", "Event team", "Event settings"]);
    assert.deepEqual(labels(eventSettingsTabs("owner", "/e")), ["Details and branding", "Races", "Prices", "Gallery", "Face search"]);
    const settings = eventNav("owner", "/e").find((item) => item.label === "Event settings");
    assert.equal(settings?.href, "/e/details");
    assert.deepEqual(settings?.also, ["/e/races", "/e/pricing", "/e/gallery-mode", "/e/face-search"]);
  });

  it("counts every Event settings tab as a page the role can open, for in-page links", () => {
    const owner = eventPages("owner", "/e");
    for (const path of ["/e/details", "/e/races", "/e/pricing", "/e/gallery-mode", "/e/face-search", "/e/sales"]) assert.ok(owner.has(path), path);
    const billing = eventPages("billing", "/e");
    assert.ok(billing.has("/e/gallery-mode") && billing.has("/e/pricing"));
    assert.ok(!billing.has("/e/face-search") && !billing.has("/e/details"));
    assert.deepEqual([...eventPages("photographer", "/e")], ["/e", "/e/upload"]);
  });

  it("billing members see commerce pages only", () => {
    assert.deepEqual(labels(eventNav("billing", "/e")), ["Overview", "Sales", "Coupons", "Event settings"]);
    assert.equal(eventNav("billing", "/e").at(-1)?.href, "/e/pricing");
    assert.deepEqual(labels(eventSettingsTabs("billing", "/e")), ["Prices", "Gallery"]);
    assert.deepEqual(eventSettingsTabs("photographer", "/e"), []);
    assert.deepEqual(labels(organizationNav("billing", "/o")), ["Events", "Payouts", "Help"]);
  });

  it("admins cannot invite owners or admins", () => {
    assert.deepEqual(invitableRoles("admin"), ["photographer"]);
    assert.deepEqual(invitableRoles("photographer"), []);
  });

  it("the dashboard sends only grantable roles, and existing billing or viewer members stay manageable", () => {
    assert.deepEqual(GRANTABLE_ROLES, ["owner", "admin", "photographer"]);
    assert.deepEqual(managedRoles("owner"), [...MEMBERSHIP_ROLES]);
    assert.deepEqual(managedRoles("admin"), ["billing", "photographer", "viewer"]);
    assert.deepEqual(managedRoles("photographer"), []);
    const actions = readFileSync(new URL("../src/app/dashboard/o/[orgId]/(org)/actions.ts", import.meta.url), "utf8");
    assert.equal(actions.match(/oneOf\(form, "role", GRANTABLE_ROLES\)/g)?.length, 2);
    assert.doesNotMatch(actions, /MEMBERSHIP_ROLES/);
    const page = readFileSync(new URL("../src/app/dashboard/o/[orgId]/(org)/members/page.tsx", import.meta.url), "utf8");
    // P6-033: the page offers changes through lib/org-staff.ts offerFor (managedRoles) and
    // role rows (radios) instead of a select.
    assert.match(page, /offerFor\(org\.role, target\)/);
    assert.match(page, /<input type="radio" name="role" value=\{role\} required /);
  });

  it("billing and viewer are not offered for now", () => {
    assert.deepEqual(invitableRoles("owner"), ["owner", "admin", "photographer"]);
    for (const actor of MEMBERSHIP_ROLES) {
      assert.ok(!invitableRoles(actor).includes("billing"));
      assert.ok(!invitableRoles(actor).includes("viewer"));
    }
  });

  it("lands on the first organization, then platform admin, else nowhere", () => {
    assert.equal(landingPath(viewer("viewer")), `/dashboard/o/${ORG_A}`);
    assert.equal(landingPath({ platformAdmin: true, organizations: [] }), "/dashboard/admin");
    assert.equal(landingPath({ platformAdmin: false, organizations: [] }), null);
  });
});

describe("page access is decided before any API call", () => {
  it("refuses a photographer on roster, staff and billing pages", () => {
    for (const cap of ["roster", "staff", "billing", "manage"] as const) {
      assert.deepEqual(decideAccess(viewer("photographer"), ORG_A, EVENT, cap),
        { ok: false, reason: "role_denied" });
    }
    assert.ok(decideAccess(viewer("photographer"), ORG_A, EVENT, "upload").ok);
  });

  it("lets owners and admins open the upload page, not billing or viewers", () => {
    for (const role of ["owner", "admin"] as const) assert.ok(decideAccess(viewer(role), ORG_A, EVENT, "upload").ok);
    for (const role of ["billing", "viewer"] as const) {
      assert.deepEqual(decideAccess(viewer(role), ORG_A, EVENT, "upload"), { ok: false, reason: "role_denied" });
    }
  });

  it("treats the URL organization as a selector only", () => {
    assert.deepEqual(decideAccess(viewer("owner"), ORG_B, EVENT, "metadata"),
      { ok: false, reason: "not_member" });
  });

  it("rejects malformed ids", () => {
    for (const bad of ["", "1", "../admin", `${ORG_A}/x`]) {
      assert.deepEqual(decideAccess(viewer("owner"), bad, undefined, "metadata"),
        { ok: false, reason: "bad_id" });
    }
    assert.deepEqual(decideAccess(viewer("owner"), ORG_A, "nope", "metadata"),
      { ok: false, reason: "bad_id" });
  });
});
