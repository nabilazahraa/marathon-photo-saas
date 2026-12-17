"use client";

/* eslint-disable @next/next/no-img-element -- a local object URL of the picture being framed */
import { Component, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { useFormStatus } from "react-dom";
import { BRANDING_MESSAGES, BRANDING_TARGET_BYTES, BRANDING_TYPES, isBrandingType, JPEG_QUALITIES, MAX_ATTEMPTS } from "../lib/branding-image.ts";
import {
  CENTRED,
  clampPosition,
  COVER_FRAME,
  dragPosition,
  drawRect,
  frameBox,
  frameScale,
  KEY_STEP,
  LOGO_FRAME,
  MAX_ZOOM,
  movable,
  outputSize,
  type FramePosition,
  type FrameSpec,
} from "../lib/cover-crop.ts";
import { saveFailure } from "../lib/save-failure.ts";

type Action = (form: FormData) => Promise<void>;
export type BrandingKind = "cover" | "logo";

interface Picture {
  bitmap: ImageBitmap;
  url: string;
}

class TooLarge extends Error {}

/** Longest side of the on-screen copy; the saved picture is drawn from the full picture. */
const SCREEN_EDGE = 1800;

const TEXT = {
  cover: {
    spec: COVER_FRAME,
    choose: "Choose a picture",
    change: "Change picture",
    adjust: "Adjust position",
    save: "Save cover",
    frameLabel: "Cover position: drag the picture, or use the arrow keys, to choose what shows",
    editing: "Drag to move the picture and zoom to fill the frame. Keep faces and text inside the phone guide.",
    idle: "The dashed lines show what a phone keeps. A wide photo of your race or city, any size: JPEG, PNG or WebP.",
    none: "No cover yet: runners see a plain dark header, and your logo or the event’s initials in the event list. A wide photo of your race or city, any size: JPEG, PNG or WebP.",
    loadFailed: "The saved cover could not be loaded. Reload the page and try again.",
  },
  logo: {
    spec: LOGO_FRAME,
    choose: "Choose a logo",
    change: "Change logo",
    adjust: "Adjust logo",
    save: "Save logo",
    frameLabel: "Logo position: drag the logo, or use the arrow keys, and zoom to choose how it fills the tile",
    editing: "Drag to move the logo and zoom to fill the tile. Transparent areas stay transparent.",
    idle: "Shown on a white tile, so it reads on any photo. Any size: PNG, JPEG or WebP; transparent PNG works best.",
    none: "No logo yet: runners see the event’s initials. Any size: PNG, JPEG or WebP; transparent PNG works best.",
    loadFailed: "The saved logo could not be loaded. Reload the page and try again.",
  },
} as const;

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
  // PNG keeps a logo's transparency on screen.
  return URL.createObjectURL(await toBlob(canvas, "image/png"));
}

const PNG_TARGET_BYTES = 1_000_000;

/** Encodings to try: covers as JPEG; logos as WebP, else PNG, to keep transparency. */
const ENCODINGS: Record<BrandingKind, { type: "image/jpeg" | "image/webp" | "image/png"; qualities: readonly (number | undefined)[] }[]> = {
  cover: [{ type: "image/jpeg", qualities: JPEG_QUALITIES }],
  logo: [
    { type: "image/webp", qualities: JPEG_QUALITIES },
    { type: "image/png", qualities: [undefined] },
  ],
};

/** What the frame shows, as a file under the upload limit. */
async function framedFile(bitmap: ImageBitmap, position: FramePosition, kind: BrandingKind): Promise<File> {
  const spec = TEXT[kind].spec;
  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
    const size = outputSize(bitmap, position, spec, attempt);
    const canvas = document.createElement("canvas");
    canvas.width = size.width;
    canvas.height = size.height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("canvas");
    if (kind === "cover") {
      // JPEG has no transparency: paint white under the picture.
      context.fillStyle = "#fff";
      context.fillRect(0, 0, size.width, size.height);
    }
    context.imageSmoothingQuality = "high";
    const rect = drawRect(bitmap, position, spec, size);
    context.drawImage(bitmap, rect.x, rect.y, rect.width, rect.height);
    for (const encoding of ENCODINGS[kind]) {
      let supported = true;
      for (const quality of encoding.qualities) {
        const blob = await toBlob(canvas, encoding.type, quality);
        // Browsers that cannot write WebP (Safari) return PNG: move on to the PNG encoding.
        if (blob.type !== encoding.type) {
          supported = false;
          break;
        }
        // The API re-encodes PNG without optimising it, so a PNG needs more headroom.
        const limit = encoding.type === "image/png" ? PNG_TARGET_BYTES : BRANDING_TARGET_BYTES;
        if (blob.size <= limit) {
          const extension = encoding.type === "image/jpeg" ? "jpg" : encoding.type === "image/webp" ? "webp" : "png";
          return new File([blob], `branding.${extension}`, { type: encoding.type });
        }
      }
      if (supported) break;
    }
  }
  throw new TooLarge();
}

/**
 * A branding picture card's picture and buttons: shows the saved picture, and lets the
 * organizer choose a new picture (any size) or reframe the saved one by dragging and zooming
 * inside the frame. Only what the frame shows is uploaded, through the existing server action.
 * P6-021: styled by the round 17 branding steps (details/details.css, hm-det- classes).
 */
export function BrandingFramer(props: {
  kind: BrandingKind;
  src: string | null;
  organizationId: string;
  eventId: string;
  upload: Action;
  /** The saved picture's preview, shown when not framing. */
  preview: ReactNode;
  removeForm: ReactNode;
}) {
  // A failed save (for example the site was briefly unreachable) shows a message in the card,
  // keeping the page, instead of the dashboard's error page.
  const [attempt, setAttempt] = useState(0);
  return (
    <SaveBoundary key={attempt} onReset={() => setAttempt((value) => value + 1)}>
      <Framer {...props} />
    </SaveBoundary>
  );
}

function Framer({
  kind,
  src,
  organizationId,
  eventId,
  upload,
  preview,
  removeForm,
}: {
  kind: BrandingKind;
  src: string | null;
  organizationId: string;
  eventId: string;
  upload: Action;
  preview: ReactNode;
  removeForm: ReactNode;
}) {
  const text = TEXT[kind];
  const spec: FrameSpec = text.spec;
  const picker = useRef<HTMLInputElement>(null);
  const fileField = useRef<HTMLInputElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  const [picture, setPicture] = useState<Picture | null>(null);
  const [position, setPosition] = useState<FramePosition>(CENTRED);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  // The picture being framed, read after awaits: a cancel or a new picture stops a save.
  const current = useRef<Picture | null>(null);
  useEffect(() => {
    current.current = picture;
  }, [picture]);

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
        const url = await screenCopy(bitmap);
        setPosition(CENTRED);
        setPicture({ bitmap, url });
      } catch (error) {
        bitmap.close();
        throw error;
      }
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
    setBusy(true);
    try {
      const response = await fetch(src, { cache: "no-store" });
      if (!response.ok) throw new Error("load");
      await open(await response.blob(), text.loadFailed);
    } catch {
      setMessage(text.loadFailed);
      setBusy(false);
    }
  }

  async function save() {
    if (!picture || !fileField.current || !form.current) return;
    setBusy(true);
    setMessage("");
    try {
      const file = await framedFile(picture.bitmap, position, kind);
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

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    // One finger or the main mouse button only: a second finger would make the picture jump.
    if (!event.isPrimary || event.button !== 0 || busy) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { x: event.clientX, y: event.clientY };
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!drag.current || !event.isPrimary || !picture) return;
    const box = frame.current?.getBoundingClientRect();
    if (!box || !box.width || !box.height) return;
    const dx = event.clientX - drag.current.x;
    const dy = event.clientY - drag.current.y;
    drag.current = { x: event.clientX, y: event.clientY };
    const image = { width: picture.bitmap.width, height: picture.bitmap.height };
    setPosition((now) => dragPosition(now, image, box, spec, dx, dy));
  }

  function endDrag(event: PointerEvent<HTMLDivElement>) {
    if (event.isPrimary) drag.current = null;
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const steps: Record<string, [number, number]> = {
      ArrowLeft: [KEY_STEP, 0],
      ArrowRight: [-KEY_STEP, 0],
      ArrowUp: [0, KEY_STEP],
      ArrowDown: [0, -KEY_STEP],
    };
    const step = steps[event.key];
    if (!step || !picture || busy) return;
    event.preventDefault();
    // Arrow keys move the picture: left shows more of its right side. An axis with no room
    // to move stays where it is.
    const [dx, dy] = step;
    const image = { width: picture.bitmap.width, height: picture.bitmap.height };
    setPosition((now) => {
      const can = movable(image, now.zoom, spec);
      // A picture smaller than the frame moves the other way for the same change of x or y.
      const scale = frameScale(image, now.zoom, spec);
      const sx = scale.width < 1 ? -1 : 1;
      const sy = scale.height < 1 ? -1 : 1;
      return clampPosition({ ...now, x: can.x ? now.x + sx * dx : now.x, y: can.y ? now.y + sy * dy : now.y });
    });
  }

  function close() {
    setPicture(null);
    setMessage("");
  }

  const box = picture ? frameBox({ width: picture.bitmap.width, height: picture.bitmap.height }, position, spec) : null;

  return (
    <>
      {picture && box ? (
        <div
          ref={frame}
          className={`hm-det-edit hm-det-edit--${kind}`}
          tabIndex={0}
          role="group"
          aria-label={text.frameLabel}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          onKeyDown={onKeyDown}
        >
          <img
            src={picture.url}
            alt=""
            draggable={false}
            style={{ width: `${box.width}%`, height: `${box.height}%`, left: `${box.left}%`, top: `${box.top}%` }}
          />
          {kind === "cover" ? <span className="hm-det-phone" aria-hidden="true"><span>Phone</span></span> : null}
        </div>
      ) : (
        preview
      )}

      <p className="hm-det-hint" role="status" aria-live="polite">
        {message || (picture ? text.editing : src ? text.idle : text.none)}
      </p>
      <div className="hm-det-acts">
        <form ref={form} action={upload}>
          <input type="hidden" name="organizationId" value={organizationId} />
          <input type="hidden" name="eventId" value={eventId} />
          <input type="hidden" name="kind" value={kind} />
          <input ref={fileField} type="file" name="file" hidden tabIndex={-1} />
          {picture ? (
            <>
              <label className="hm-det-zoom">
                Zoom
                <input
                  type="range"
                  min={1}
                  max={MAX_ZOOM}
                  step={0.01}
                  value={position.zoom}
                  disabled={busy}
                  onChange={(event) => {
                    const zoom = Number(event.currentTarget.value);
                    setPosition((now) => clampPosition({ ...now, zoom }));
                  }}
                />
              </label>
              <span className="hm-det-buttons">
                <SaveButton label={text.save} busy={busy} onSave={() => void save()} onDone={close} />
                <CancelButton busy={busy} onCancel={close} />
              </span>
            </>
          ) : (
            <span className="hm-det-buttons">
              <button type="button" className="hm-btn hm-btn--secondary hm-det-btn" disabled={busy} onClick={() => picker.current?.click()}>
                {src ? text.change : text.choose}
              </button>
              {src ? (
                <button type="button" className="hm-det-plain" disabled={busy} onClick={() => void adjustSaved()}>
                  {text.adjust}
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
        aria-label={kind === "cover" ? "Cover picture" : "Logo picture"}
        onChange={(event) => void chooseFile(event.currentTarget)}
      />
    </>
  );
}

/** Save button: frames and uploads, then closes the editor when the upload has finished. */
function SaveButton({ label, busy, onSave, onDone }: { label: string; busy: boolean; onSave: () => void; onDone: () => void }) {
  const { pending } = useFormStatus();
  const sent = useRef(false);
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  useEffect(() => {
    if (pending) sent.current = true;
    else if (sent.current) {
      sent.current = false;
      done.current();
    }
  }, [pending]);
  const working = busy || pending;
  return (
    <button type="button" className="hm-btn hm-btn--primary hm-det-btn" disabled={working} aria-busy={working} onClick={onSave}>
      {working ? "Saving…" : label}
    </button>
  );
}

function CancelButton({ busy, onCancel }: { busy: boolean; onCancel: () => void }) {
  const { pending } = useFormStatus();
  return (
    <button type="button" className="hm-det-plain" disabled={busy || pending} onClick={onCancel}>
      Cancel
    </button>
  );
}

/** Catches a failed save inside one card and offers to try again. */
class SaveBoundary extends Component<{ children: ReactNode; onReset: () => void }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError(error: unknown): { failed: boolean } {
    // Every save and remove ends in Next's redirect, which reaches here as an error: pass it
    // (and Next's other control flow) on, or a successful save would read as failed.
    return saveFailure(error);
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="hm-det-failed" role="alert">
        <p>The picture could not be saved. Check your connection and try again.</p>
        <button type="button" className="hm-det-plain" onClick={this.props.onReset}>
          Try again
        </button>
      </div>
    );
  }
}
