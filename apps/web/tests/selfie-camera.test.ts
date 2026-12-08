import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CAMERA_CONSTRAINTS, cameraAvailable, cameraFailureText, stopStream } from "../src/lib/selfie-camera.ts";

describe("live selfie camera", () => {
  it("is offered only with getUserMedia on a secure page", () => {
    const nav = { mediaDevices: { getUserMedia: () => undefined } };
    assert.equal(cameraAvailable(nav, true), true);
    assert.equal(cameraAvailable(nav, false), false);
    assert.equal(cameraAvailable({ mediaDevices: {} }, true), false);
    assert.equal(cameraAvailable({}, true), false);
    assert.equal(cameraAvailable(undefined, true), false);
  });

  it("asks for the front camera and never for audio", () => {
    assert.equal(CAMERA_CONSTRAINTS.audio, false);
    assert.equal(CAMERA_CONSTRAINTS.video.facingMode, "user");
  });

  it("shows fixed text for camera errors, never the browser message", () => {
    const secret = "device id 1234 path /dev/video0";
    for (const name of ["NotAllowedError", "SecurityError", "NotFoundError", "OverconstrainedError", "NotReadableError", "AbortError"]) {
      const text = cameraFailureText({ name, message: secret });
      assert.ok(text.length > 0);
      assert.ok(!text.includes(secret));
      assert.match(text, /photo instead/);
    }
    assert.match(cameraFailureText({ name: "NotAllowedError" }), /not allowed/);
    assert.match(cameraFailureText({ name: "NotFoundError" }), /No camera/);
    assert.match(cameraFailureText(null), /could not be started/);
    assert.match(cameraFailureText("boom"), /could not be started/);
  });

  it("stops every track and tolerates no stream", () => {
    const stopped: string[] = [];
    const stream = { getTracks: () => [{ stop: () => stopped.push("video") }, { stop: () => stopped.push("other") }] };
    stopStream(stream);
    assert.deepEqual(stopped, ["video", "other"]);
    stopStream(null);
    stopStream(undefined);
  });
});
