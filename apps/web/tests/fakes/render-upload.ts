/**
 * P6-025: renders one synthetic upload state with plain React SSR. Run it in a child process
 * (the test runner uses the react-server condition, where client hooks are unavailable):
 *   node --import ./tests/setup.mjs tests/fakes/render-upload.ts <scenario>
 */
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ConfirmDialog } from "../../src/components/ConfirmDialog.tsx";
import { UploadView, type UploadActions } from "../../src/components/UploadView.tsx";
import { CLOSE_WINDOW_CONFIRM } from "../../src/lib/upload-page.ts";
import { scenario } from "./upload-models.ts";

const noop = () => {};
const actions: UploadActions = { select: noop, start: noop, pause: noop, pauseAll: noop, cancel: noop, cancelRemote: noop, refresh: noop, seal: noop, newBatch: noop, restore: noop, forget: noop, reviewPrevious: noop };

export function renderScenario(name: string): string {
  const { model, owner, eventSoFar } = scenario(name);
  const windowControl = owner
    ? {
        open: h("form", { className: "hm-up-winform" }, h("button", { type: "submit", role: "switch", "aria-checked": false, className: "hm-up-switch", title: "Open upload window" }, h("span", { className: "visually-hidden" }, "Uploads"))),
        close: h("form", { className: "hm-up-winform" }, h(ConfirmDialog, { label: "", hiddenLabel: "Uploads", switchOn: true, confirmLabel: "Close upload window", title: CLOSE_WINDOW_CONFIRM.title, body: CLOSE_WINDOW_CONFIRM.body, points: CLOSE_WINDOW_CONFIRM.points, className: "hm-up-switch" })),
      }
    : null;
  return renderToStaticMarkup(h(UploadView, { model, actions, windowControl, eventSoFar }));
}

/** Every state the tests look at, rendered in one process. */
export const SCENARIOS = ["loading", "new", "new-photographer", "closed", "closed-photographer", "chosen", "issues", "uploading", "uploading-photographer", "finish", "done", "done-photographer", "restored", "verify-failed", "remote", "full", "toomany", "notloaded", "notloaded-batch", "persist", "failure-storage", "failure-unavailable", "failure-conflict", "failure-mismatch", "failure-capacity", "failure-persistence", "failure-permission", "failure-authentication", "failure-invalid", "failure-etag"];

if (process.argv[1]?.endsWith("render-upload.ts")) {
  const name = process.argv[2] ?? "all";
  process.stdout.write(name === "all" ? JSON.stringify(Object.fromEntries(SCENARIOS.map((s) => [s, renderScenario(s)]))) : renderScenario(name));
}
