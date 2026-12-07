"use client";

import { useRef, useState, type FormEvent } from "react";

const EDGE = 1280;
const LIMIT = 900 * 1024;

/** Shrinks the chosen picture in the browser before upload; the server limit is 1 MB. */
async function shrink(file: File): Promise<File> {
  const bitmap = await createImageBitmap(file);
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
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const chosen = input.current?.files?.[0];
    if (!chosen) {
      setProblem("Choose a selfie first.");
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      const data = new FormData();
      data.set("selfie", await shrink(chosen));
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
      <label htmlFor="selfie">Your selfie (only your face, looking at the camera)</label>
      <input ref={input} id="selfie" name="selfie" type="file" accept="image/jpeg,image/png" capture="user" required />
      {problem ? <p className="flash error" role="alert">{problem}</p> : null}
      <button type="submit" disabled={busy}>{busy ? "Uploading…" : "Enrol my selfie"}</button>
    </form>
  );
}
