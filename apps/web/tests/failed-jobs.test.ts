import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  categoryLabel,
  errorLabel,
  failedJobsPath,
  parseCursor,
  parseRetryForm,
  retryPath,
  retryReasonLabel,
} from "../src/lib/failed-jobs.ts";

const JOB = "30000000-0000-4000-8000-000000000001";

function form(fields: Record<string, string>): FormData {
  const data = new FormData();
  for (const [key, value] of Object.entries(fields)) data.set(key, value);
  return data;
}

describe("admin failed jobs view", () => {
  it("shows fixed labels and never echoes unknown codes", () => {
    assert.equal(errorLabel("transport_exhausted"), "Queue delivery exhausted");
    assert.equal(errorLabel(null), "None recorded");
    assert.equal(errorLabel("<script>alert(1)</script>"), "Other error");
    assert.equal(errorLabel("toString"), "Other error");
    assert.equal(categoryLabel("upload_cleanup"), "Upload cleanup");
    assert.equal(categoryLabel("constructor"), "Other");
    assert.equal(retryReasonLabel("eligible_cleanup"), "Retry available");
    assert.equal(retryReasonLabel("anything"), "Not eligible for retry");
  });

  it("forwards only cursors matching the API pattern", () => {
    assert.equal(parseCursor(`upload_cleanup:${JOB}`), `upload_cleanup:${JOB}`);
    for (const bad of [undefined, "", `other:${JOB}`, `upload_cleanup:${JOB}&limit=100`, `processing:${JOB}x`, ["a"]]) {
      assert.equal(parseCursor(bad), null);
    }
    assert.equal(failedJobsPath(null), "/v1/admin/failed-jobs?limit=50");
    assert.equal(
      failedJobsPath(`validation:${JOB}`),
      `/v1/admin/failed-jobs?limit=50&cursor=validation%3A${JOB}`,
    );
  });

  it("retries only confirmed upload-cleanup jobs with canonical ids", () => {
    const ok = parseRetryForm(form({ category: "upload_cleanup", jobId: JOB.toUpperCase(), confirm: "yes" }));
    assert.deepEqual(ok, { category: "upload_cleanup", jobId: JOB });
    assert.equal(retryPath(ok), `/v1/admin/failed-jobs/upload_cleanup/${JOB}/retry`);
    assert.throws(() => parseRetryForm(form({ category: "upload_cleanup", jobId: JOB })));
    assert.throws(() => parseRetryForm(form({ category: "processing", jobId: JOB, confirm: "yes" })));
    assert.throws(() => parseRetryForm(form({ category: "upload_cleanup", jobId: "../orgs", confirm: "yes" })));
  });
});
