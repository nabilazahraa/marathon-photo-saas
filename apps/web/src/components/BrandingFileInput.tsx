"use client";

import { useEffect, useRef, useState } from "react";
import { useFormStatus } from "react-dom";

import {
  BRANDING_MESSAGES,
  BRANDING_TARGET_BYTES,
  MAX_ATTEMPTS,
  brandingFileName,
  BRANDING_TYPES,
  isBrandingType,
  needsRedraw,
  qualitiesFor,
  redrawSize,
  type BrandingType,
} from "../lib/branding-image.ts";

class TooLarge extends Error {}

async function decode(file: File): Promise<ImageBitmap> {
  try {
    // from-image applies the photo's EXIF rotation, so phone pictures keep their orientation.
    return await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch (error) {
    // Older browsers reject the option value; current ones apply EXIF rotation by default.
    if (error instanceof TypeError) return createImageBitmap(file);
    throw error;
  }
}

/** Encoders to try: the chosen type, then PNG where the browser cannot write WebP (Safari). */
function outputTypes(type: BrandingType): BrandingType[] {
  return type === "image/webp" ? ["image/webp", "image/png"] : [type];
}

async function redraw(file: File, type: BrandingType): Promise<File> {
  const bitmap = await decode(file);
  try {
    if (!needsRedraw(type, file.size, bitmap.width, bitmap.height)) return file;
    for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt += 1) {
      const size = redrawSize(bitmap.width, bitmap.height, attempt);
      const canvas = document.createElement("canvas");
      canvas.width = size.width;
      canvas.height = size.height;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("canvas");
      if (type === "image/jpeg") {
        // JPEG has no transparency: paint white under the picture.
        context.fillStyle = "#fff";
        context.fillRect(0, 0, size.width, size.height);
      }
      context.drawImage(bitmap, 0, 0, size.width, size.height);
      for (const output of outputTypes(type)) {
        let supported = true;
        for (const quality of qualitiesFor(output)) {
          const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, output, quality));
          if (!blob) throw new Error("encode");
          // Browsers write PNG when they cannot encode the requested type.
          if (blob.type !== output) {
            supported = false;
            break;
          }
          if (blob.size <= BRANDING_TARGET_BYTES) return new File([blob], brandingFileName(output), { type: output });
        }
        if (supported) break;
      }
    }
    throw new TooLarge();
  } finally {
    bitmap.close();
  }
}

/**
 * The file field of the logo and cover form. It prepares the chosen picture in the browser
 * (see lib/branding-image.ts) and blocks submitting until the picture fits.
 */
export function BrandingFileInput({
  id,
  buttonLabel,
  buttonClassName,
}: {
  id?: string;
  /** With a label, the field is a button that uploads the picture as soon as it is ready. */
  buttonLabel?: string;
  buttonClassName?: string;
} = {}) {
  const input = useRef<HTMLInputElement>(null);
  const current = useRef(0);
  const [message, setMessage] = useState("");

  function block(text: string) {
    input.current?.setCustomValidity(text);
    setMessage(text);
  }

  async function prepare(field: HTMLInputElement) {
    const file = field.files?.[0];
    const run = (current.current += 1);
    if (!file) {
      block("");
      return;
    }
    if (!isBrandingType(file.type)) {
      block(BRANDING_MESSAGES.type);
      return;
    }
    block(BRANDING_MESSAGES.preparing);
    try {
      const prepared = await redraw(file, file.type);
      if (run !== current.current) return;
      if (prepared !== file) {
        const transfer = new DataTransfer();
        transfer.items.add(prepared);
        field.files = transfer.files;
      }
      block("");
      if (buttonLabel) field.form?.requestSubmit();
    } catch (error) {
      if (run !== current.current) return;
      block(error instanceof TooLarge ? BRANDING_MESSAGES.tooLarge : BRANDING_MESSAGES.unreadable);
    }
  }

  // A file picked before the page finished loading gets no change event: prepare it now.
  useEffect(() => {
    if (input.current?.files?.length) void prepare(input.current);
  }, []); // Once on mount; prepare reads the field each time.

  return (
    <>
      <input
        ref={input}
        id={id}
        type="file"
        name="file"
        accept={BRANDING_TYPES.join(",")}
        required
        className={buttonLabel ? "visually-hidden" : undefined}
        tabIndex={buttonLabel ? -1 : undefined}
        aria-label={buttonLabel}
        onChange={(event) => void prepare(event.currentTarget)}
      />
      {buttonLabel ? (
        <PickButton label={buttonLabel} className={buttonClassName} preparing={message === BRANDING_MESSAGES.preparing} onPick={() => input.current?.click()} />
      ) : null}
      {message ? (
        <span className="hint" role="status" aria-live="polite">
          {message}
        </span>
      ) : null}
    </>
  );
}

/** The visible picker of a button-style field; it waits while the picture uploads. */
function PickButton({
  label,
  className,
  preparing,
  onPick,
}: {
  label: string;
  className?: string;
  preparing: boolean;
  onPick: () => void;
}) {
  const { pending } = useFormStatus();
  const working = pending || preparing;
  return (
    <span className="upload-submit">
      <button type="button" className={className} disabled={working} aria-disabled={working} onClick={onPick}>
        {pending ? "Uploading…" : label}
      </button>
      {working ? <span className="spinner" aria-hidden="true" /> : null}
    </span>
  );
}
