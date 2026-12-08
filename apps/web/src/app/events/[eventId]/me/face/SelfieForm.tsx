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

export function SelfieForm({ action }: { action: (formData: FormData) => Promise<void> }) {
  const input = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const mounted = useRef(true);
  const [opening, setOpening] = useState(false);
  const [canUseCamera, setCanUseCamera] = useState(false);
  const [cameraOn, setCameraOn] = useState(false);
  const [captured, setCaptured] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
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
      await action(data);
    } catch (error) {
      // A redirect from the server action is not a failure.
      if (error && typeof error === "object" && "digest" in error) throw error;
      setProblem("That picture could not be prepared. Try a JPEG or PNG photo.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="selfie-form">
      <p>Your selfie: only your face, looking at the camera.</p>
      {canUseCamera ? (
        <div className="selfie-camera">
          <video
            ref={video}
            hidden={!cameraOn}
            playsInline
            muted
            aria-label="Camera preview"
            style={{ maxWidth: "100%", transform: "scaleX(-1)" }}
          />
          {preview ? <img src={preview} alt="Your selfie" style={{ maxWidth: "100%", transform: "scaleX(-1)" }} /> : null}
          {cameraOn ? (
            <p>
              <button type="button" onClick={takePhoto} disabled={busy}>Take photo</button>{" "}
              <button type="button" onClick={closeCamera}>Cancel</button>
            </p>
          ) : captured ? (
            <p><button type="button" onClick={retake} disabled={busy || opening}>Retake</button></p>
          ) : (
            <p><button type="button" onClick={openCamera} disabled={busy || opening}>
              {opening ? "Starting camera…" : "Take a selfie with your camera"}
            </button></p>
          )}
        </div>
      ) : null}
      {/* Kept mounted (only hidden) so a photo chosen before the camera opened is not lost. */}
      <div hidden={cameraOn || Boolean(captured)}>
        <label htmlFor="selfie">{canUseCamera ? "Or choose a photo" : "Choose a photo"}</label>
        <input ref={input} id="selfie" name="selfie" type="file" accept="image/jpeg,image/png" capture="user" />
      </div>
      {problem ? <p className="flash error" role="alert">{problem}</p> : null}
      <button type="submit" disabled={busy || cameraOn}>{busy ? "Uploading…" : "Enrol my selfie"}</button>
    </form>
  );
}
