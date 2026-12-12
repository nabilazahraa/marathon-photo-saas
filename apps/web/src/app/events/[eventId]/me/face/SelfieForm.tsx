"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { CAMERA_CONSTRAINTS, cameraAvailable, cameraFailureText, stopStream } from "../../../../../lib/selfie-camera.ts";

const EDGE = 1280;
const LIMIT = 900 * 1024;

/** Shrinks a picture in the browser before upload; the server limit is 1 MB. */
async function shrink(source: ImageBitmapSource): Promise<File> {
  const bitmap = await createImageBitmap(source);
  const scale = Math.min(1, EDGE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  for (const quality of [0.9, 0.8, 0.7, 0.6]) {
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    if (blob && blob.size <= LIMIT) return new File([blob], "selfie.jpg", { type: "image/jpeg" });
  }
  throw new Error("too large");
}

/** P4-010: consents ticked in the same form as the selfie and sent with it. */
export interface SelfieConsent {
  policyVersion: string;
  items: { kind: string; title: string; body: string; agree: string }[];
}

export function SelfieForm({
  action,
  consent,
  submitLabel = "Use this selfie",
}: {
  action: (formData: FormData) => Promise<void>;
  consent?: SelfieConsent;
  submitLabel?: string;
}) {
  const [ticked, setTicked] = useState<string[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const mounted = useRef(true);
  const [opening, setOpening] = useState(false);
  const [canUseCamera, setCanUseCamera] = useState(false);
  const [cameraOn, setCameraOn] = useState(false);
  const [captured, setCaptured] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [hasChosen, setHasChosen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    mounted.current = true;
    setCanUseCamera(cameraAvailable(navigator, window.isSecureContext));
    return () => {
      mounted.current = false;
      stopStream(stream.current);
      stream.current = null;
    };
  }, []);

  useEffect(() => () => {
    if (preview) URL.revokeObjectURL(preview);
  }, [preview]);

  function closeCamera() {
    stopStream(stream.current);
    stream.current = null;
    setCameraOn(false);
  }

  async function openCamera() {
    if (opening || stream.current) return;
    setOpening(true);
    setProblem(null);
    let opened: MediaStream;
    try {
      opened = await navigator.mediaDevices.getUserMedia(CAMERA_CONSTRAINTS);
    } catch (error) {
      if (mounted.current) {
        setOpening(false);
        setProblem(cameraFailureText(error));
      }
      return;
    }
    // The page was left, or a stream already exists, while permission was pending.
    if (!mounted.current || stream.current) {
      stopStream(opened);
      return;
    }
    stream.current = opened;
    setOpening(false);
    setCameraOn(true);
    try {
      if (video.current) {
        video.current.srcObject = opened;
        await video.current.play();
      }
    } catch {
      // Cancel or leaving the page during play() is not a camera failure.
      if (stream.current !== opened) return;
      closeCamera();
      if (mounted.current) setProblem(cameraFailureText(null));
      return;
    }
    // The previous still is replaced only once the camera is really running.
    setCaptured(null);
    setPreview(null);
  }

  async function takePhoto() {
    const frame = video.current;
    if (!frame || !frame.videoWidth) return;
    try {
      // Sent unmirrored, the way race photos see the face; only the screen shows it mirrored.
      const file = await shrink(frame);
      closeCamera();
      setCaptured(file);
      setPreview(URL.createObjectURL(file));
    } catch {
      setProblem("That picture could not be prepared. Try again or choose a photo instead.");
    }
  }

  /** Shows the chosen file (not mirrored: it is not a camera view). */
  function chooseFile() {
    const chosen = input.current?.files?.[0];
    setHasChosen(Boolean(chosen));
    setProblem(null);
    if (!captured) setPreview(chosen ? URL.createObjectURL(chosen) : null);
  }

  /** Back to the chosen file, if there is one; a still replaced by the camera is gone. */
  function cancelCamera() {
    closeCamera();
    const chosen = input.current?.files?.[0];
    setPreview(chosen ? URL.createObjectURL(chosen) : null);
  }

  // The previous still stays until the camera is running again.
  function retake() {
    void openCamera();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const chosen = input.current?.files?.[0];
    if (!captured && !chosen) {
      setProblem("Take a selfie or choose a photo first.");
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      const data = new FormData();
      data.set("selfie", captured ?? (await shrink(chosen as File)));
      if (consent) {
        // Only boxes the runner ticked are sent; the server grants nothing else.
        if (ticked.length < consent.items.length) {
          setProblem("Tick each box first.");
          setBusy(false);
          return;
        }
        data.set("policyVersion", consent.policyVersion);
        for (const kind of ticked) data.append("consent", kind);
      }
      await action(data);
    } catch (error) {
      // A redirect from the server action is not a failure.
      if (error && typeof error === "object" && "digest" in error) throw error;
      setProblem("That picture could not be prepared. Try a JPEG or PNG photo.");
      setBusy(false);
    }
  }

  const picked = Boolean(captured) || hasChosen;
  const agreed = !consent || ticked.length === consent.items.length;
  return (
    <form onSubmit={submit} className={consent ? "selfie-form has-consent" : "selfie-form"} autoComplete="off">
      <div className="selfie-capture">
      <div className={cameraOn ? "selfie-stage is-live" : "selfie-stage"}>
        <video
          ref={video}
          hidden={!cameraOn}
          playsInline
          muted
          aria-label="Camera preview"
          className="selfie-mirrored"
        />
        {/* The outline only helps framing; nothing is checked in the browser. */}
        {cameraOn ? <span className="selfie-guide" aria-hidden="true" /> : null}
        {!cameraOn && preview ? (
          <img src={preview} alt="Your selfie" className={captured ? "selfie-mirrored" : undefined} />
        ) : null}
        {!cameraOn && !preview ? (
          <p className="selfie-empty">
            <span className="selfie-guide" aria-hidden="true" />
            <span>Only your face, looking at the camera, in good light.</span>
          </p>
        ) : null}
      </div>
      {cameraOn ? <p className="selfie-tip">Fit your face inside the outline, then take the photo.</p> : null}
      {canUseCamera ? (
        <div className="selfie-controls">
          {cameraOn ? (
            <>
              <button type="button" className="button-primary" onClick={takePhoto} disabled={busy}>Take photo</button>
              <button type="button" className="secondary" onClick={cancelCamera}>Cancel</button>
            </>
          ) : (
            <button
              type="button"
              className={picked ? "secondary" : "button-primary"}
              onClick={captured ? retake : openCamera}
              disabled={busy || opening}
            >
              {opening ? "Starting camera…" : captured ? "Retake" : "Open camera"}
            </button>
          )}
        </div>
      ) : null}
      {/* Kept mounted (only hidden) so a photo chosen before the camera opened is not lost. */}
      <div hidden={cameraOn || Boolean(captured)} className="selfie-file">
        <label htmlFor="selfie">{canUseCamera ? "Or choose a photo instead" : "Choose a photo"}</label>
        <input ref={input} id="selfie" name="selfie" type="file" accept="image/jpeg,image/png" capture="user" onChange={chooseFile} />
      </div>
      </div>
      {consent ? (
        <fieldset className="selfie-consents">
          <legend>Before we search</legend>
          {consent.items.map((item) => (
            <div key={item.kind} className="selfie-consent">
              <label className="consent-tick">
                <input
                  type="checkbox"
                  value={item.kind}
                  autoComplete="off"
                  checked={ticked.includes(item.kind)}
                  onChange={(event) =>
                    setTicked((now) => (event.target.checked ? [...now, item.kind] : now.filter((kind) => kind !== item.kind)))
                  }
                  aria-describedby={`selfie-consent-${item.kind}`}
                />
                <span>{item.agree}</span>
              </label>
              <p id={`selfie-consent-${item.kind}`}>{item.body}</p>
            </div>
          ))}
        </fieldset>
      ) : null}
      {problem ? <p className="flash error" role="alert">{problem}</p> : null}
      {consent ? (
        <button type="submit" className="button-primary selfie-submit" disabled={busy || cameraOn || !picked || !agreed}>
          {busy ? "Enrolling and searching…" : submitLabel}
        </button>
      ) : picked && !cameraOn ? (
        <button type="submit" className="button-primary selfie-submit" disabled={busy}>
          {busy ? "Enrolling and searching…" : submitLabel}
        </button>
      ) : null}
    </form>
  );
}
