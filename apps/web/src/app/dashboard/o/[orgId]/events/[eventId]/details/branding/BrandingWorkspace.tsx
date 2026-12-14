"use client";

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { BrandingFileInput } from "../../../../../../../../components/BrandingFileInput.tsx";
import { EventCover, EventLogoTile } from "../../../../../../../../components/EventBranding.tsx";
import { UploadSubmitButton } from "../../../../../../../../components/UploadSubmitButton.tsx";
import { brandStyle, brandTheme, DEFAULT_BRAND, normalizeHex } from "../../../../../../../../lib/brand-color.ts";
import { suggestColors } from "../../../../../../../../lib/logo-colors.ts";

type Action = (form: FormData) => Promise<void>;
type PreviewView = "page" | "card" | "phone";

/** Used when there is no logo to suggest colours from. */
const PRESETS = ["#214E3D", "#C8102E", "#1D4ED8", "#F5C400", "#111827"];

export interface BrandingWorkspaceProps {
  organizationId: string;
  eventId: string;
  eventName: string;
  organizerName: string;
  dateLabel: string;
  locationLabel: string | null;
  logoSrc: string | null;
  coverSrc: string | null;
  color: string | null;
  upload: Action;
  remove: Action;
  saveColor: Action;
}

/**
 * The organizer's Branding tab: cover and logo with upload guidance and previews, the brand
 * colour with a readability check, and a live preview of what runners see.
 */
export function BrandingWorkspace(props: BrandingWorkspaceProps) {
  const [color, setColor] = useState(normalizeHex(props.color) ?? "");
  const [suggested, setSuggested] = useState<string[]>([]);
  const [showCrop, setShowCrop] = useState(true);
  const [view, setView] = useState<PreviewView>("page");
  const live = normalizeHex(color);
  const theme = brandTheme(live);
  // Up to two colours from the logo, then presets, and the current colour if it is not one.
  const swatches = unique([...suggested.slice(0, 2), ...PRESETS]).slice(0, 5);
  if (live && !swatches.includes(live)) swatches.push(live);

  const ids = (
    <>
      <input type="hidden" name="organizationId" value={props.organizationId} />
      <input type="hidden" name="eventId" value={props.eventId} />
    </>
  );

  return (
    <div className="branding-workspace">
      <div className="branding-forms">
        <section className="card branding-card" aria-labelledby="cover-title">
          <header className="branding-card-head">
            <h2 id="cover-title" className="card-title">Cover image</h2>
            <span className="muted">Wide photo of your race or city</span>
          </header>
          <div className="cover-editor">
            <EventCover src={props.coverSrc} color={live} variant="preview" />
            {showCrop ? (
              <span className="phone-crop" aria-hidden="true"><span>Phone crop</span></span>
            ) : null}
          </div>
          <div className="branding-actions">
            <form action={props.upload} className="branding-upload">
              {ids}
              <input type="hidden" name="kind" value="cover" />
              <label className="visually-hidden" htmlFor="cover-file">Cover image file</label>
              <BrandingFileInput id="cover-file" />
              <UploadSubmitButton label={props.coverSrc ? "Replace" : "Upload"} pendingLabel="Uploading…" />
            </form>
            {props.coverSrc ? <RemoveForm action={props.remove} kind="cover" ids={ids} /> : null}
            <label className="inline-check">
              <input type="checkbox" checked={showCrop} onChange={(event) => setShowCrop(event.currentTarget.checked)} />
              Show phone crop
            </label>
          </div>
          <p className="hint">
            Best at 2400 × 1000 px (12:5). Keep faces and text in the middle third; phones and cards crop the sides.
            JPEG or WebP, up to 2 MB.
          </p>
        </section>

        <section className="card branding-card" aria-labelledby="logo-title">
          <header className="branding-card-head">
            <h2 id="logo-title" className="card-title">Logo</h2>
            <span className="muted">Shown on a white tile everywhere</span>
          </header>
          <div className="logo-editor">
            <div className="logo-on-white">
              <EventLogoTile src={props.logoSrc} name={props.eventName} color={live} size="md" />
            </div>
            <EventCover src={props.coverSrc} color={live} variant="preview" className="logo-on-cover">
              <EventLogoTile src={props.logoSrc} name={props.eventName} color={live} size="sm" />
            </EventCover>
            <p className="muted">
              {props.logoSrc
                ? "Preview on white and on top of the cover. The white tile keeps any logo readable on any photo."
                : "No logo yet: runners see the event’s initials on a brand-colour tile."}
            </p>
          </div>
          <div className="branding-actions">
            <form action={props.upload} className="branding-upload">
              {ids}
              <input type="hidden" name="kind" value="logo" />
              <label className="visually-hidden" htmlFor="logo-file">Logo file</label>
              <BrandingFileInput id="logo-file" />
              <UploadSubmitButton label={props.logoSrc ? "Replace" : "Upload"} pendingLabel="Uploading…" />
            </form>
            {props.logoSrc ? <RemoveForm action={props.remove} kind="logo" ids={ids} /> : null}
          </div>
          <p className="hint">Square or round works best. Transparent PNG or WebP, at least 400 px, up to 2 MB.</p>
          {props.logoSrc ? <LogoColors src={props.logoSrc} onColors={setSuggested} /> : null}
        </section>

        <section className="card branding-card" aria-labelledby="colour-title">
          <h2 id="colour-title" className="card-title">Brand colour</h2>
          <form action={props.saveColor} className="colour-form">
            {ids}
            <div className="swatches" role="group" aria-label="Suggested colours">
              {swatches.map((swatch) => (
                <button
                  key={swatch}
                  type="button"
                  className="swatch"
                  style={{ background: swatch }}
                  aria-label={`Use ${swatch}`}
                  aria-pressed={swatch === live}
                  onClick={() => setColor(swatch)}
                />
              ))}
              <label className="visually-hidden" htmlFor="brand-colour">Brand colour (hex)</label>
              <input
                id="brand-colour"
                className="hex-input"
                name="brandPrimaryColor"
                value={color}
                onChange={(event) => setColor(event.currentTarget.value.trim())}
                maxLength={7}
                pattern="#[0-9A-Fa-f]{6}"
                placeholder={DEFAULT_BRAND}
                spellCheck={false}
                autoComplete="off"
              />
              <span className="muted">{suggested.length ? "Suggested from your logo" : "Or enter any hex colour"}</span>
            </div>
            <p className="readability" role="status">
              <span className={`badge ${theme.readable ? "ok" : "warn"}`}>
                {theme.readable ? "Readable" : "Low contrast"} · {theme.ratio.toFixed(1)}:1
              </span>{" "}
              Button text will be <strong>{theme.lightText ? "white" : "near-black"}</strong> on this colour
              {live ? "" : " (the default green, used when no colour is set)"}.
            </p>
            <div className="branding-save">
              <button type="submit">Save branding</button>
              {live ? (
                <button type="button" className="secondary" onClick={() => setColor("")}>Use default green</button>
              ) : null}
              <span className="muted">Changes show on the public page as soon as you save.</span>
            </div>
          </form>
        </section>
      </div>

      <aside className="card branding-preview" aria-labelledby="preview-title">
        <header className="branding-card-head">
          <h2 id="preview-title" className="card-title">Live preview</h2>
          <div className="segmented" role="group" aria-label="Preview">
            {(
              [
                ["page", "Event page"],
                ["card", "Event card"],
                ["phone", "Phone"],
              ] as const
            ).map(([key, label]) => (
              <button key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)}>
                {label}
              </button>
            ))}
          </div>
        </header>
        <div className={`preview-frame preview-${view}`} style={brandStyle(live) as CSSProperties}>
          {view === "card" ? <PreviewCard {...props} color={live} /> : <PreviewPage {...props} color={live} />}
        </div>
        <p className="hint">The preview uses your saved images and the colour above, before you save it.</p>
      </aside>
    </div>
  );
}

function RemoveForm({ action, kind, ids }: { action: Action; kind: "logo" | "cover"; ids: ReactNode }) {
  return (
    <form action={action} className="branding-remove">
      {ids}
      <input type="hidden" name="kind" value={kind} />
      <button type="submit" className="link-danger">Remove</button>
    </form>
  );
}

function PreviewPage(props: BrandingWorkspaceProps & { color: string | null }) {
  return (
    <div className="preview-page">
      <EventCover src={props.coverSrc} color={props.color} variant="preview" fade>
        <div className="preview-title">
          <EventLogoTile src={props.logoSrc} name={props.eventName} color={props.color} size="xs" />
          <span>{props.eventName}</span>
        </div>
      </EventCover>
      <div className="preview-sign-in">
        <strong>Find your race photos</strong>
        <span className="preview-input" />
        <span className="preview-button">Email me a code</span>
      </div>
    </div>
  );
}

function PreviewCard(props: BrandingWorkspaceProps & { color: string | null }) {
  return (
    <div className="preview-card">
      <div className="event-card-cover">
        <EventCover src={props.coverSrc} color={props.color} variant="card" />
        <EventLogoTile className="event-card-logo" src={props.logoSrc} name={props.eventName} color={props.color} size="sm" />
      </div>
      <div className="preview-card-body">
        <strong>{props.eventName}</strong>
        <span>{props.dateLabel}</span>
        {props.locationLabel ? <span>{props.locationLabel}</span> : null}
        <span className="muted">By {props.organizerName}</span>
      </div>
    </div>
  );
}

/** Reads the logo once it loads and suggests its main colours. */
function LogoColors({ src, onColors }: { src: string; onColors: (colors: string[]) => void }) {
  const image = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const element = image.current;
    if (!element) return;
    const read = () => {
      try {
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 48;
        const context = canvas.getContext("2d", { willReadFrequently: true });
        if (!context) return;
        context.drawImage(element, 0, 0, 48, 48);
        onColors(suggestColors(context.getImageData(0, 0, 48, 48).data, 2));
      } catch {
        // An unreadable image only means no suggestions.
      }
    };
    if (element.complete && element.naturalWidth) read();
    else element.addEventListener("load", read, { once: true });
  }, [src, onColors]);
  // eslint-disable-next-line @next/next/no-img-element -- hidden source for colour sampling
  return <img ref={image} src={src} alt="" hidden />;
}

function unique(values: string[]): string[] {
  return [...new Set(values.map((value) => value.toUpperCase()))];
}
