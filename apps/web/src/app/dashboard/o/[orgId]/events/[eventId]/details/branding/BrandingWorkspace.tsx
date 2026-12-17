"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { BrandingFramer } from "../../../../../../../../components/BrandingFramer.tsx";
import { DEFAULT_BRAND, normalizeHex } from "../../../../../../../../lib/brand-color.ts";
import { colourCheck, swatchLabel, swatches } from "../../../../../../../../lib/event-details.ts";
import { suggestColors } from "../../../../../../../../lib/logo-colors.ts";
import { Cover, EventCardPreview, EventPagePreview, Tile, brandVars, type PreviewEvent } from "../EventPreview.tsx";

type Action = (form: FormData) => Promise<void>;
type PreviewView = "page" | "card" | "phone";

export interface BrandingWorkspaceProps {
  organizationId: string;
  eventId: string;
  eventName: string;
  organizerName: string;
  startsAt: string | null;
  timezoneName: string;
  locationLabel: string | null;
  logoSrc: string | null;
  coverSrc: string | null;
  color: string | null;
  upload: Action;
  remove: Action;
  saveColor: Action;
}

const VIEWS = [
  ["page", "Event page"],
  ["card", "Event card"],
  ["phone", "Phone"],
] as const;

const Tick = () => (
  <svg className="hm-det-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3.5 3.5L15 7" /></svg>
);

/** A branding step: a ticked box when it is set, its number when not. */
function Step({ n, id, title, done, children }: { n: number; id: string; title: string; done: boolean; children: ReactNode }) {
  return (
    <section className={`hm-det-step${done ? " is-done" : ""}`} aria-labelledby={id}>
      <div className="hm-det-step__head">
        <span className="hm-det-step__n" aria-hidden="true">{done ? <Tick /> : n}</span>
        <h2 id={id}>
          {title}
          <span className="visually-hidden">{done ? ", set" : ", not set"}</span>
        </h2>
      </div>
      {children}
    </section>
  );
}

/**
 * The organizer's Branding tab (P6-021, round 17 board): cover, logo and brand colour as ticked
 * steps, the colour's readability check, and a live preview of what runners see.
 */
export function BrandingWorkspace(props: BrandingWorkspaceProps) {
  const [color, setColor] = useState(normalizeHex(props.color) ?? "");
  const [suggested, setSuggested] = useState<string[]>([]);
  const [view, setView] = useState<PreviewView>("page");
  const live = normalizeHex(color);
  const check = colourCheck(live);
  const list = swatches(suggested, live);
  const preview: PreviewEvent = {
    name: props.eventName,
    startsAt: props.startsAt,
    timezoneName: props.timezoneName,
    locationLabel: props.locationLabel,
    organizerName: props.organizerName,
    coverSrc: props.coverSrc,
    logoSrc: props.logoSrc,
    color: live,
  };

  const ids = (
    <>
      <input type="hidden" name="organizationId" value={props.organizationId} />
      <input type="hidden" name="eventId" value={props.eventId} />
    </>
  );

  return (
    <div className="hm-det-grid">
      <div>
        <Step n={1} id="step-cover" title="Cover image" done={props.coverSrc !== null}>
          <BrandingFramer
            kind="cover"
            src={props.coverSrc}
            organizationId={props.organizationId}
            eventId={props.eventId}
            upload={props.upload}
            preview={
              <Cover src={props.coverSrc} color={live} className="hm-det-frame">
                {props.coverSrc ? (
                  <span className="hm-det-phone" aria-hidden="true"><span>Phone</span></span>
                ) : (
                  <Tile src={props.logoSrc} name={props.eventName} color={live} />
                )}
              </Cover>
            }
            removeForm={props.coverSrc ? <RemoveForm action={props.remove} kind="cover" ids={ids} /> : null}
          />
        </Step>

        <Step n={2} id="step-logo" title="Logo" done={props.logoSrc !== null}>
          <BrandingFramer
            kind="logo"
            src={props.logoSrc}
            organizationId={props.organizationId}
            eventId={props.eventId}
            upload={props.upload}
            preview={
              props.logoSrc ? (
                <div className="hm-det-logos">
                  <div className="hm-det-cap">
                    <div className="hm-det-white">
                      <Tile src={props.logoSrc} name={props.eventName} size="lg" color={live} />
                    </div>
                    <p>On its white tile</p>
                  </div>
                  <div className="hm-det-cap">
                    <Cover src={props.coverSrc} color={live}>
                      <Tile src={props.logoSrc} name={props.eventName} color={live} />
                    </Cover>
                    <p>On the cover, as runners see it</p>
                  </div>
                </div>
              ) : null
            }
            removeForm={props.logoSrc ? <RemoveForm action={props.remove} kind="logo" ids={ids} /> : null}
          />
          {props.logoSrc ? <LogoColors src={props.logoSrc} onColors={setSuggested} /> : null}
        </Step>

        <Step n={3} id="step-colour" title="Brand colour" done={normalizeHex(props.color) !== null}>
          <form action={props.saveColor} className="hm-det-form">
            {ids}
            <div className="hm-det-swatches" role="group" aria-label="Suggested colours">
              <span className="hm-det-swatches__label">{swatchLabel(Math.min(suggested.length, 2))}</span>
              {list.map((swatch) => (
                <button
                  key={swatch}
                  type="button"
                  className="hm-det-swb"
                  style={brandVars(swatch)}
                  aria-label={`Use ${swatch}`}
                  aria-pressed={swatch === live}
                  onClick={() => setColor(swatch)}
                />
              ))}
              <label className="hm-det-hex">
                <span className="visually-hidden">Brand colour (hex)</span>
                <input
                  name="brandPrimaryColor"
                  value={color}
                  onChange={(event) => setColor(event.currentTarget.value.trim())}
                  maxLength={7}
                  pattern="#[0-9A-Fa-f]{6}"
                  placeholder={DEFAULT_BRAND}
                  spellCheck={false}
                  autoComplete="off"
                />
              </label>
            </div>
            <div className="hm-det-check" role="status">
              <span className="hm-det-check__ratio">
                <span className={`hm-det-tag${check.readable ? "" : " hm-det-tag--bad"}`}>{check.readable ? "Readable" : "Low contrast"}</span>
                <strong>{check.ratio}</strong>
              </span>
              <p>
                Text on this colour will be <strong>{check.textColour}</strong>
                {check.note}
              </p>
              <span className="hm-det-sample" style={brandVars(live)} aria-hidden="true">{props.eventName}</span>
            </div>
            <div className="hm-det-savebar">
              <button type="submit" className="hm-btn hm-btn--primary hm-det-btn">Save branding</button>
              {live ? (
                <button type="button" className="hm-det-plain" onClick={() => setColor("")}>Use fotosho indigo</button>
              ) : null}
              <p>Changes show on the public page as soon as you save.</p>
            </div>
          </form>
        </Step>
      </div>

      <aside className="hm-det-aside" aria-label="Live preview">
        <section className="hm-det-panel" aria-labelledby="preview-title">
          <div className="hm-det-panel__head"><h2 id="preview-title">Live preview</h2></div>
          <div className="hm-det-seg" role="group" aria-label="Preview">
            {VIEWS.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)}>
                {label}
              </button>
            ))}
          </div>
          {view === "card" ? <EventCardPreview event={preview} /> : <EventPagePreview event={preview} phone={view === "phone"} />}
          <p className="hm-det-quiet">The preview uses your saved images and the colour you pick, before you save it.</p>
        </section>
      </aside>
    </div>
  );
}

function RemoveForm({ action, kind, ids }: { action: Action; kind: "logo" | "cover"; ids: ReactNode }) {
  return (
    <form action={action}>
      {ids}
      <input type="hidden" name="kind" value={kind} />
      <button type="submit" className="hm-det-remove">
        Remove<span className="visually-hidden">{kind === "cover" ? " cover image" : " logo"}</span>
      </button>
    </form>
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
