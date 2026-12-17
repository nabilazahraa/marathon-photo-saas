import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import { describe, it } from "node:test";
import ts from "typescript";

describe("upload client and rendering boundaries", () => {
  it("keeps server authentication, API tokens and test adapters out of the client import graph", () => {
    const visited = new Set<string>();
    function visit(url: URL) {
      if (visited.has(url.href)) return; visited.add(url.href);
      const source = readFileSync(url, "utf8");
      assert.doesNotMatch(source, /currentSession|accessToken|cognito|createApiClient|server-only|console\.(log|error|warn)/);
      assert.doesNotMatch(url.pathname, /\/server\/|\/auth\/|\/tests\//);
      const ast = ts.createSourceFile(fileURLToPath(url), source, ts.ScriptTarget.Latest, true);
      for (const statement of ast.statements) {
        if (!ts.isImportDeclaration(statement) || statement.importClause?.isTypeOnly || !ts.isStringLiteral(statement.moduleSpecifier)) continue;
        const path = statement.moduleSpecifier.text;
        if (path.startsWith(".")) visit(new URL(path, url));
      }
    }
    visit(new URL("../src/components/UploadPanel.tsx", import.meta.url)); assert.ok(visited.size >= 6);
  });
  it("renders an accessible closed-window state with disabled transfer controls", () => {
    // The project test runner uses react-server. Render this Client Component in a
    // separate normal React SSR process; hooks are inactive until browser hydration.
    const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
      import { createElement } from "react";
      import { renderToStaticMarkup } from "react-dom/server";
      import Panel from "./src/components/UploadPanel.tsx";
      process.stdout.write(renderToStaticMarkup(createElement(Panel, { orgId: "10000000-0000-4000-8000-000000000001", eventId: "20000000-0000-4000-8000-000000000001", eventName: "Synthetic Marathon", initialWindowOpen: false })));
    `], { cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr);
    const html = result.stdout;
    // P6-025 (round 21): the window bar words the closed window; transfer controls stay disabled.
    assert.match(html, /Upload window closed/); assert.match(html, /Nobody can start a batch or send photos/); assert.match(html, /You can still finish your batch/);
    assert.match(html, /aria-labelledby="upload-heading"/); assert.match(html, /aria-live="polite"/); assert.match(html, /for="photo-files"/); assert.match(html, /id="photo-files"[^>]*disabled/);
    assert.doesNotMatch(html, /Bearer|accessToken|temporary=|storage\.example/);
  });
  it("renders an earlier batch's being-checked, accepted, duplicate, rejected and failed counts separately, without names or ids", () => {
    // P6-025 (round 21): earlier batches show counts and the reasons in words, never file names or session ids.
    const result = spawnSync(process.execPath, ["--import", "./tests/setup.mjs", "--input-type=module", "-e", `
      import { createElement } from "react";
      import { renderToStaticMarkup } from "react-dom/server";
      import { EarlierBatchEntry } from "./src/components/UploadView.tsx";
      const sessions = ["pending", "accepted", "duplicate", "rejected", "failed"].map((validationStatus, i) => ({ id: "session-" + i, status: "completed", validationStatus, validationErrorCode: validationStatus === "rejected" ? "invalid_image" : validationStatus === "failed" ? "processing_failed" : null }));
      process.stdout.write(renderToStaticMarkup(createElement(EarlierBatchEntry, { movedAt: null, batch: { id: "synthetic-batch", status: "processing", originalCount: 1, validationPendingCount: 1, duplicateCount: 1, rejectedCount: 1, validationFailedCount: 1, sessions } })));
    `], { cwd: fileURLToPath(new URL("..", import.meta.url)), encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr);
    for (const label of ["1 being checked", "<strong>1</strong> of 5 accepted", "1 already here", "1 rejected", "1 check didn’t finish", "Why 2 weren’t accepted", "Not a readable JPEG: 1. Check didn’t finish: 1."]) assert.ok(result.stdout.includes(label), label);
    assert.doesNotMatch(result.stdout, /session-|synthetic-batch|Bearer|accessToken|https:/);
  });
});
