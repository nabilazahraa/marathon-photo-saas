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
  const [canUseCamera, setCanUseCamera] = useState(false);
  const [cameraOn, setCameraOn] = useState(false);
  const [captured, setCaptured] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    setCanUseCamera(cameraAvailable(navigator, window.isSecureContext));
    return () => stopStream(stream.current);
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
    setProblem(null);
    try {
      const opened = await navigator.mediaDevices.getUserMedia(CAMERA_CONSTRAINTS);
      stream.current = opened;
      setCameraOn(true);
      if (video.current) {
        video.current.srcObject = opened;
        await video.current.play();
      }
    } catch (error) {
      closeCamera();
      setProblem(cameraFailureText(error));
    }
  }

  async function takePhoto() {
    const frame = video.current;
    if (!frame || !frame.videoWidth) return;
    try {
      const file = await shrink(frame);
      closeCamera();
      setCaptured(file);
      setPreview(URL.createObjectURL(file));
      if (input.current) input.current.value = "";
    } catch {
      setProblem("That picture could not be prepared. Try again or choose a photo instead.");
    }
  }

  function retake() {
    setCaptured(null);
    setPreview(null);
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
          {preview ? <img src={preview} alt="Your selfie" style={{ maxWidth: "100%" }} /> : null}
          {cameraOn ? (
            <p>
              <button type="button" onClick={takePhoto}>Take photo</button>{" "}
              <button type="button" onClick={closeCamera}>Cancel</button>
            </p>
          ) : captured ? (
            <p><button type="button" onClick={retake}>Retake</button></p>
          ) : (
            <p><button type="button" onClick={openCamera}>Take a selfie with your camera</button></p>
          )}
        </div>
      ) : null}
      {!cameraOn && !captured ? (
        <>
          <label htmlFor="selfie">{canUseCamera ? "Or choose a photo" : "Choose a photo"}</label>
          <input ref={input} id="selfie" name="selfie" type="file" accept="image/jpeg,image/png" capture="user" />
        </>
      ) : null}
      {problem ? <p className="flash error" role="alert">{problem}</p> : null}
      <button type="submit" disabled={busy || cameraOn}>{busy ? "Uploading…" : "Enrol my selfie"}</button>
    </form>
  );
}
