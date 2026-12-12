"use client";

import { useRef, useState, type ChangeEvent } from "react";

import {
  BRANDING_MESSAGES,
  BRANDING_TARGET_BYTES,
  MAX_ATTEMPTS,
  brandingFileName,
  isBrandingType,
  needsRedraw,
  qualitiesFor,
  redrawSize,
  type BrandingType,
} from "../lib/branding-image.ts";

class TooLarge extends Error {}

async function redraw(file: File, type: BrandingType): Promise<File> {
  // from-image applies the photo's EXIF rotation, so phone pictures keep their orientation.
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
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
      for (const quality of qualitiesFor(type)) {
        const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, quality));
        if (!blob || blob.type !== type) throw new Error("encode");
        if (blob.size <= BRANDING_TARGET_BYTES) return new File([blob], brandingFileName(type), { type });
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
export function BrandingFileInput() {
  const input = useRef<HTMLInputElement>(null);
  const current = useRef(0);
  const [message, setMessage] = useState("");

  function block(text: string) {
    input.current?.setCustomValidity(text);
    setMessage(text);
  }

  async function onChange(event: ChangeEvent<HTMLInputElement>) {
    const field = event.currentTarget;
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
    } catch (error) {
      if (run !== current.current) return;
      block(error instanceof TooLarge ? BRANDING_MESSAGES.tooLarge : BRANDING_MESSAGES.unreadable);
    }
  }

  return (
    <>
      <input ref={input} type="file" name="file" accept="image/png,image/jpeg,image/webp" required onChange={onChange} />
      {message ? (
        <span className="hint" role="status" aria-live="polite">
          {message}
        </span>
      ) : null}
    </>
  );
}
