"use client";

/* eslint-disable @next/next/no-img-element -- a local object URL of the picture being framed */
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { useFormStatus } from "react-dom";
import { BRANDING_MESSAGES, BRANDING_TARGET_BYTES, BRANDING_TYPES, isBrandingType, JPEG_QUALITIES, MAX_ATTEMPTS } from "../lib/branding-image.ts";
import {
  CENTRED,
  clampPosition,
  coverBox,
  coverScale,
  coverOutputSize,
  coverSource,
  dragPosition,
  KEY_STEP,
  MAX_ZOOM,
  type CoverPosition,
} from "../lib/cover-crop.ts";
import { EventCover } from "./EventBranding.tsx";

type Action = (form: FormData) => Promise<void>;

interface Picture {
  bitmap: ImageBitmap;
  url: string;
}

class TooLarge extends Error {}

/** Longest side of the on-screen copy; the saved cover is cut from the full picture. */
const SCREEN_EDGE = 1800;

async function decode(blob: Blob): Promise<ImageBitmap> {
  try {
    // from-image applies the photo's EXIF rotation, so phone pictures keep their orientation.
    return await createImageBitmap(blob, { imageOrientation: "from-image" });
  } catch (error) {
    if (error instanceof TypeError) return createImageBitmap(blob);
    throw error;
  }
}

function toBlob(canvas: HTMLCanvasElement, type: string, quality?: number): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("encode"))), type, quality),
  );
}

/** A small copy for the screen, drawn from the bitmap so it has the same orientation. */
async function screenCopy(bitmap: ImageBitmap): Promise<string> {
  const scale = Math.min(1, SCREEN_EDGE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error("canvas");
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return URL.createObjectURL(await toBlob(canvas, "image/jpeg", 0.85));
}

/** The framed part as a JPEG under the upload limit. */
async function framedCover(bitmap: ImageBitmap, position: CoverPosition): Promise<File> {
  const source = coverSource(bitmap, position);
  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
    const size = coverOutputSize(source.width, attempt);
    const canvas = document.createElement("canvas");
    canvas.width = size.width;
    canvas.height = size.height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("canvas");
    // JPEG has no transparency: paint white under the picture.
    context.fillStyle = "#fff";
    context.fillRect(0, 0, size.width, size.height);
    context.imageSmoothingQuality = "high";
    context.drawImage(bitmap, source.x, source.y, source.width, source.height, 0, 0, size.width, size.height);
    for (const quality of JPEG_QUALITIES) {
      const blob = await toBlob(canvas, "image/jpeg", quality);
      if (blob.size <= BRANDING_TARGET_BYTES) return new File([blob], "branding.jpg", { type: "image/jpeg" });
    }
  }
  throw new TooLarge();
}

/**
 * The cover card's picture: shows the saved cover, and lets the organizer choose a new picture
 * or reframe the saved one by dragging it and zooming inside the 12:5 frame. Only the framed
 * part is uploaded, through the same form and server action as before.
 */
export function CoverEditor({
  src,
  color,
  organizationId,
  eventId,
  upload,
  removeForm,
}: {
  src: string | null;
  color: string | null;
  organizationId: string;
  eventId: string;
  upload: Action;
  removeForm: ReactNode;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const fileField = useRef<HTMLInputElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const [picture, setPicture] = useState<Picture | null>(null);
  const [position, setPosition] = useState<CoverPosition>(CENTRED);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  // The picture being framed, read after awaits: a cancel or a new picture stops a save.
  const current = useRef<Picture | null>(null);
  current.current = picture;

  // Free the decoded picture when it is replaced or the page closes.
  useEffect(() => {
    if (!picture) return;
    return () => {
      URL.revokeObjectURL(picture.url);
      picture.bitmap.close();
    };
  }, [picture]);

  async function open(blob: Blob, unreadable: string = BRANDING_MESSAGES.unreadable) {
    setBusy(true);
    setMessage("");
    try {
      const bitmap = await decode(blob);
      try {
        setPicture({ bitmap, url: await screenCopy(bitmap) });
      } catch (error) {
        bitmap.close();
        throw error;
      }
      setPosition(CENTRED);
    } catch {
      setMessage(unreadable);
    } finally {
      setBusy(false);
    }
  }

  async function chooseFile(field: HTMLInputElement) {
    const file = field.files?.[0];
    field.value = "";
    if (!file) return;
    if (!isBrandingType(file.type)) {
      setMessage(BRANDING_MESSAGES.type);
      return;
    }
    await open(file);
  }

  async function adjustSaved() {
    if (!src || busy) return;
    const failed = "The saved cover could not be loaded. Reload the page and try again.";
    setBusy(true);
    try {
      const response = await fetch(src, { cache: "no-store" });
      if (!response.ok) throw new Error("load");
      await open(await response.blob(), failed);
    } catch {
      setMessage(failed);
      setBusy(false);
    }
  }

  async function save() {
    if (!picture || !fileField.current || !form.current) return;
    setBusy(true);
    setMessage("");
    try {
      const file = await framedCover(picture.bitmap, position);
      if (current.current !== picture) return;
      const transfer = new DataTransfer();
      transfer.items.add(file);
      fileField.current.files = transfer.files;
      form.current.requestSubmit();
    } catch (error) {
      if (current.current !== picture) return;
      setMessage(error instanceof TooLarge ? BRANDING_MESSAGES.tooLarge : BRANDING_MESSAGES.unreadable);
    } finally {
      setBusy(false);
    }
  }

  function move(dx: number, dy: number) {
    const box = frame.current?.getBoundingClientRect();
    if (!picture || !box) return;
    setPosition((current) => dragPosition(current, picture.bitmap, box, dx, dy));
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    // One finger or the main mouse button only: a second finger would make the picture jump.
    if (!event.isPrimary || event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { x: event.clientX, y: event.clientY };
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!drag.current || !event.isPrimary) return;
    move(event.clientX - drag.current.x, event.clientY - drag.current.y);
    drag.current = { x: event.clientX, y: event.clientY };
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const steps: Record<string, [number, number]> = {
      ArrowLeft: [KEY_STEP, 0],
      ArrowRight: [-KEY_STEP, 0],
      ArrowUp: [0, KEY_STEP],
      ArrowDown: [0, -KEY_STEP],
    };
    const step = steps[event.key];
    if (!step) return;
    event.preventDefault();
    // Arrow keys move the picture: left shows more of its right side.
    const [dx, dy] = step;
    if (!picture) return;
    const { width, height } = picture.bitmap;
    // Like dragging, an axis with no room to move stays where it is.
    setPosition((now) => {
      const scale = coverScale(width, height, now.zoom);
      return clampPosition({ ...now, x: scale.width > 1 ? now.x + dx : now.x, y: scale.height > 1 ? now.y + dy : now.y });
    });
  }

  function close() {
    setPicture(null);
    setMessage("");
  }

  const box = picture ? coverBox(picture.bitmap, position) : null;

  return (
    <>
      {picture && box ? (
        <div
          ref={frame}
          className="cover-frame"
          tabIndex={0}
          role="group"
          aria-label="Cover position: drag the picture, or use the arrow keys, to choose what shows"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={() => (drag.current = null)}
          onPointerCancel={() => (drag.current = null)}
          onKeyDown={onKeyDown}
        >
          <img
            src={picture.url}
            alt=""
            draggable={false}
            style={{ width: `${box.width}%`, height: `${box.height}%`, left: `${box.left}%`, top: `${box.top}%` }}
          />
          <span className="phone-crop" aria-hidden="true"><span>Phone</span></span>
        </div>
      ) : (
        <EventCover src={src} color={color} variant="preview" />
      )}

      <div className="branding-actions">
      <form ref={form} action={upload} className="branding-upload">
        <input type="hidden" name="organizationId" value={organizationId} />
        <input type="hidden" name="eventId" value={eventId} />
        <input type="hidden" name="kind" value="cover" />
        <input ref={fileField} type="file" name="file" accept="image/jpeg" hidden tabIndex={-1} />
        {picture ? (
          <>
            <label className="cover-zoom">
              Zoom
              <input
                type="range"
                min={1}
                max={MAX_ZOOM}
                step={0.01}
                value={position.zoom}
                onChange={(event) => setPosition((current) => clampPosition({ ...current, zoom: Number(event.currentTarget.value) }))}
              />
            </label>
            <span className="branding-buttons">
              <SaveCover busy={busy} onSave={() => void save()} onDone={close} />
              <CancelButton busy={busy} onCancel={close} />
            </span>
          </>
        ) : (
          <span className="branding-buttons">
            <button type="button" className={src ? "secondary" : undefined} disabled={busy} onClick={() => picker.current?.click()}>
              {src ? "Change picture" : "Choose a picture"}
            </button>
            {src ? (
              <button type="button" className="secondary" disabled={busy} onClick={() => void adjustSaved()}>
                Adjust position
              </button>
            ) : null}
          </span>
        )}
      </form>
      {picture ? null : removeForm}
      </div>
      <input
        ref={picker}
        type="file"
        accept={BRANDING_TYPES.join(",")}
        className="visually-hidden"
        tabIndex={-1}
        aria-label="Cover picture"
        onChange={(event) => void chooseFile(event.currentTarget)}
      />
      <p className="hint" role="status" aria-live="polite">
        {message ||
          (picture
            ? "Drag to move the picture and zoom to fill the frame. Keep faces and text inside the phone guide."
            : "A wide photo of your race or city. JPEG, PNG or WebP; you can position it after choosing.")}
      </p>
    </>
  );
}

/** Save button: frames and uploads, then closes the editor when the upload has finished. */
function SaveCover({ busy, onSave, onDone }: { busy: boolean; onSave: () => void; onDone: () => void }) {
  const { pending } = useFormStatus();
  const sent = useRef(false);
  useEffect(() => {
    if (pending) sent.current = true;
    else if (sent.current) {
      sent.current = false;
      onDone();
    }
  }, [pending, onDone]);
  const working = busy || pending;
  return (
    <span className="upload-submit">
      <button type="button" disabled={working} aria-disabled={working} onClick={onSave}>
        {working ? "Saving…" : "Save cover"}
      </button>
      {working ? <span className="spinner" aria-hidden="true" /> : null}
    </span>
  );
}

function CancelButton({ busy, onCancel }: { busy: boolean; onCancel: () => void }) {
  const { pending } = useFormStatus();
  return (
    <button type="button" className="secondary" disabled={busy || pending} onClick={onCancel}>
      Cancel
    </button>
  );
}
