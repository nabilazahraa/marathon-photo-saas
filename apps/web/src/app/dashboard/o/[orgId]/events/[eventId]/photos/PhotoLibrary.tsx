"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { confirmText, count, detailActions, toolbarState, type ConfirmText, type LibraryStatus } from "../../../../../../../lib/library-page.ts";
import { useScriptReady } from "../../../../../../../lib/script-ready.ts";
import { changePublication, deletePhotos } from "./actions.ts";

/** One photo on the page, built by the server page: metadata and a signed thumbnail URL only. */
export interface LibraryTile {
  id: string;
  status: LibraryStatus;
  /** Signed https thumbnail URL (P6-014 batch), or null when none came back. */
  thumb: string | null;
  /** Its thumbnail came back, so it counts as ready to publish (owner decision, round 22). */
  ready: boolean;
  time: string;
  label: string;
  alt: string;
  taken: string;
  uploaded: string;
  since: string | null;
  size: string;
  pixels: string;
  /** Same-origin link that mints a fresh watermarked preview URL (the review preview route). */
  largeHref: string;
}

export interface LibraryView {
  organizationId: string;
  eventId: string;
  status: LibraryStatus | null;
  after: string | null;
  page: number | null;
}

const STATUS_LABEL: Record<LibraryStatus, string> = { published: "Published", review: "In review", hidden: "Hidden" };

const Ico = ({ d }: { d: string }) => (
  <svg className="hm-lib-ico" viewBox="0 0 20 20" aria-hidden="true"><path d={d} /></svg>
);
const TICK = "m5 10 3.5 3.5L15 7";
const EYE_OFF =
  "M3 3l14 14M8.5 8.6a2 2 0 0 0 2.9 2.8M6 6.3C4.4 7.3 3.2 8.6 2.5 10c1.4 3 4.4 5 7.5 5 1.3 0 2.6-.3 3.7-.9M10 5c3.1 0 6.1 2 7.5 5-.4.9-1 1.8-1.7 2.5";

export function StatusTag({ status }: { status: LibraryStatus }) {
  return (
    <span className={`hm-lib-tag hm-lib-tag--${status}`}>
      {status === "published" ? <Ico d={TICK} /> : status === "hidden" ? <Ico d={EYE_OFF} /> : null}
      {STATUS_LABEL[status]}
    </span>
  );
}

function ViewFields({ view }: { view: LibraryView }) {
  return (
    <>
      <input type="hidden" name="organizationId" value={view.organizationId} />
      <input type="hidden" name="eventId" value={view.eventId} />
      {view.status ? <input type="hidden" name="viewStatus" value={view.status} /> : null}
      {view.after ? <input type="hidden" name="viewAfter" value={view.after} /> : null}
      {view.after && view.page ? <input type="hidden" name="viewPage" value={String(view.page)} /> : null}
    </>
  );
}

/**
 * A submit button that, when `text` is given, first asks in a box on the page what the action
 * does to runners (round 22 dialogs). The box sits inside the action's form, so its confirm
 * button submits the same form with the same name, value and action. Deleting also needs the
 * form's confirmDelete tick box, which the server action checks. P6-066: a button that asks is
 * disabled until the page's script can open the box.
 */
function ConfirmSubmit({
  label,
  className,
  name,
  value,
  formAction,
  disabled,
  text,
}: {
  label: string;
  className: string;
  name?: string;
  value?: string;
  formAction?: (form: FormData) => Promise<void>;
  disabled?: boolean;
  text: ConfirmText | null;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [checked, setChecked] = useState(false);
  const ready = useScriptReady();
  const danger = className.includes("hm-lib-btn--danger");
  return (
    <>
      <button
        type="submit"
        className={className}
        name={name}
        value={value}
        formAction={formAction}
        disabled={disabled || (text !== null && !ready)}
        aria-haspopup={text ? "dialog" : undefined}
        onClick={(event) => {
          const dialog = ref.current;
          if (text && dialog && typeof dialog.showModal === "function") {
            event.preventDefault();
            setChecked(false);
            dialog.showModal();
          }
        }}
      >
        {label}
      </button>
      {text ? (
        <dialog ref={ref} className="hm-confirm hm-lib-dialog" aria-labelledby={`${id}-title`} onClose={() => setChecked(false)}>
          <h2 id={`${id}-title`}>{text.title}</h2>
          <p>{text.lead}</p>
          <ul>
            {text.points.map((point) => <li key={point}>{point}</li>)}
          </ul>
          {text.check ? (
            <label className="hm-lib-check">
              <input
                type="checkbox"
                name="confirmDelete"
                value="yes"
                checked={checked}
                onChange={(event) => setChecked(event.currentTarget.checked)}
              />
              <span>{text.check}</span>
            </label>
          ) : null}
          <div className="hm-confirm__acts">
            <button type="button" className="hm-confirm__cancel" onClick={() => ref.current?.close()}>Cancel</button>
            {/* Closing first: a refused change returns to this page, and an open box would cover
                its message. The submission still goes ahead. */}
            <button
              type="submit"
              className={danger ? "hm-lib-btn hm-lib-btn--danger" : "hm-btn hm-btn--secondary hm-btn--small"}
              name={name}
              value={value}
              formAction={formAction}
              disabled={!ready || (text.check !== null && !checked)}
              onClick={() => ref.current?.close()}
            >
              {text.confirm}
            </button>
          </div>
        </dialog>
      ) : null}
    </>
  );
}

/**
 * P6-026 (round 22): the ticked grid with its action bar, and the opened photo's details beside
 * it. The server page passes the pager and the side panels that need no state.
 */
export function PhotoLibrary({
  tiles,
  previewsFailed,
  view,
  pager,
  side,
}: {
  tiles: LibraryTile[];
  previewsFailed: boolean;
  view: LibraryView;
  pager: ReactNode;
  side: ReactNode;
}) {
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set());
  const [currentId, setCurrentId] = useState<string | null>(tiles[0]?.id ?? null);
  const allBox = useRef<HTMLInputElement>(null);
  const details = useRef<HTMLHeadingElement>(null);

  const picked = tiles.filter((tile) => selected.has(tile.id));
  const ready = previewsFailed ? 0 : picked.filter((tile) => tile.ready).length;
  const publishedPicked = picked.filter((tile) => tile.status === "published").length;
  const bar = toolbarState({ selected: picked.length, ready, previewsFailed });
  const all = tiles.length > 0 && picked.length === tiles.length;
  const current = tiles.find((tile) => tile.id === currentId) ?? tiles[0] ?? null;

  useEffect(() => {
    if (allBox.current) allBox.current.indeterminate = picked.length > 0 && !all;
  }, [picked.length, all]);

  const toggle = (id: string, on: boolean) =>
    setSelected((before) => {
      const next = new Set(before);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  const open = (id: string) => {
    setCurrentId(id);
    // One column (tablets and phones): jump to the details, which sit under the photos.
    if (typeof window !== "undefined" && window.matchMedia?.("(max-width: 75rem)").matches) {
      requestAnimationFrame(() => {
        details.current?.scrollIntoView({ block: "start" });
        details.current?.focus({ preventScroll: true });
      });
    }
  };

  return (
    <div className="hm-lib-lib">
      <form
        action={changePublication}
        className="hm-lib-main"
        id="hm-lib-photos"
        aria-label="Photos on this page"
        // The form data is already taken when this runs; a fresh selection then matches the boxes,
        // which the browser clears once the action is done.
        onSubmit={() => setSelected(new Set())}
      >
        <ViewFields view={view} />
        {/* The ticked photos travel as hidden fields drawn from state, so a form reset after an
            action can't leave the boxes and what is sent out of step. */}
        {picked.map((tile) => <input key={tile.id} type="hidden" name="photoId" value={tile.id} />)}
        {previewsFailed ? null : tiles.filter((tile) => tile.ready).map((tile) => (
          <input key={tile.id} type="hidden" name="readyId" value={tile.id} />
        ))}
        <div className="hm-lib-tbar">
          <label className="hm-lib-tbar__all">
            <input
              ref={allBox}
              type="checkbox"
              checked={all}
              onChange={(event) => setSelected(event.currentTarget.checked ? new Set(tiles.map((tile) => tile.id)) : new Set())}
            />
            Select all {count(tiles.length)} on this page
          </label>
          <span className="hm-lib-tbar__n" aria-live="polite">
            {picked.length === 0 ? "None selected" : <><strong>{count(picked.length)}</strong> selected</>}
          </span>
          <div className="hm-lib-tbar__acts">
            <button
              type="submit"
              name="publicationStatus"
              value="published"
              className="hm-btn hm-btn--primary hm-btn--small hm-lib-publish"
              disabled={!bar.canPublish}
            >
              {bar.publish > 0 ? `Publish ${count(bar.publish)}` : "Publish"}
            </button>
            <ConfirmSubmit
              label="Move to review"
              className="hm-lib-btn"
              name="publicationStatus"
              value="review"
              disabled={picked.length === 0}
              text={confirmText("review", picked.length, publishedPicked)}
            />
            <ConfirmSubmit
              label="Hide"
              className="hm-lib-btn"
              name="publicationStatus"
              value="hidden"
              disabled={picked.length === 0}
              text={confirmText("hidden", picked.length, publishedPicked)}
            />
            <ConfirmSubmit
              label="Delete"
              className="hm-lib-btn hm-lib-btn--danger"
              formAction={deletePhotos}
              disabled={picked.length === 0}
              text={picked.length > 0 ? confirmText("delete", picked.length, publishedPicked) : null}
            />
            {picked.length > 0 ? (
              <button type="button" className="hm-lib-btn hm-lib-btn--clear" onClick={() => setSelected(new Set())}>Clear</button>
            ) : null}
          </div>
          {bar.note ? <p className="hm-lib-tbar__note">{bar.note}</p> : null}
        </div>
        <div className="hm-lib-pane" role="region" aria-label="Photos on this page; scroll to see them all" tabIndex={0}>
          <ul className="hm-lib-tiles">
            {tiles.map((tile) => {
              const isSel = selected.has(tile.id);
              const isCur = current?.id === tile.id;
              return (
                <li key={tile.id} className={`hm-lib-tile${isSel ? " is-sel" : ""}${isCur ? " is-cur" : ""}`}>
                  <button
                    type="button"
                    className="hm-lib-tile__open"
                    aria-current={isCur ? "true" : undefined}
                    aria-label={`Show details of ${tile.label}`}
                    onClick={() => open(tile.id)}
                  >
                    {tile.thumb ? (
                      // Eager: the signed URL expires two minutes after this render.
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={tile.thumb} alt="" loading="eager" referrerPolicy="no-referrer" />
                    ) : (
                      <span className="hm-lib-tile__none">{previewsFailed ? "Preview didn’t load" : "No preview yet"}</span>
                    )}
                  </button>
                  <label className="hm-lib-tile__pick">
                    <input
                      type="checkbox"
                      value={tile.id}
                      checked={isSel}
                      onChange={(event) => toggle(tile.id, event.currentTarget.checked)}
                    />
                    <span className="visually-hidden">Select {tile.label}</span>
                  </label>
                  <span className="hm-lib-tile__meta">
                    <StatusTag status={tile.status} />
                    <span className="hm-lib-tile__time">{tile.time}</span>
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
        {pager}
      </form>
      <div className="hm-lib-side">
        {current ? (
          <section className="hm-lib-det" aria-labelledby="hm-lib-det-title">
            <a className="hm-link hm-lib-det__back" href="#hm-lib-photos">Back to the photos</a>
            <h2 id="hm-lib-det-title" ref={details} tabIndex={-1}>Photo details</h2>
            {current.thumb ? (
              <figure className="hm-lib-det__img">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={current.thumb} alt={current.alt} loading="eager" referrerPolicy="no-referrer" />
              </figure>
            ) : (
              <div className="hm-lib-det__img hm-lib-det__img--none">{previewsFailed ? "Preview didn’t load" : "No preview yet"}</div>
            )}
            {current.ready ? (
              <>
                <a className="hm-link hm-lib-det__big" href={current.largeHref} target="_blank" rel="noopener noreferrer">
                  <svg className="hm-lib-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M11 4h5v5M16 4l-7 7M14 12v4H4V6h4" /></svg>
                  Open the large preview<span className="visually-hidden">, opens in a new tab</span>
                </a>
                <p className="hm-lib-det__hint">Watermarked, as runners see it.</p>
              </>
            ) : !previewsFailed ? (
              <p className="hm-lib-det__why">
                It can be published once its preview is ready; reload to check. If no preview ever appears, fotosho support can look at why.
              </p>
            ) : null}
            <dl className="hm-lib-det__dl">
              <div>
                <dt>Status</dt>
                <dd>
                  <StatusTag status={current.status} />
                  {current.status === "published" && current.since ? <span>since {current.since}</span> : null}
                  {!current.ready && !previewsFailed ? <span>No preview yet</span> : null}
                </dd>
              </div>
              <div><dt>Taken</dt><dd>{current.taken}</dd></div>
              <div><dt>Uploaded</dt><dd>{current.uploaded}</dd></div>
              <div><dt>Size</dt><dd>{current.size}</dd></div>
              <div><dt>Pixels</dt><dd>{current.pixels}</dd></div>
            </dl>
            <form action={changePublication} className="hm-lib-det__acts" key={current.id}>
              <ViewFields view={view} />
              <input type="hidden" name="photoId" value={current.id} />
              {current.ready && !previewsFailed ? <input type="hidden" name="readyId" value={current.id} /> : null}
              {detailActions(current.status, current.ready && !previewsFailed).map((action) =>
                action === "published" ? (
                  <button key={action} type="submit" name="publicationStatus" value="published" className="hm-lib-btn">
                    Publish this photo
                  </button>
                ) : (
                  <ConfirmSubmit
                    key={action}
                    label={action === "hidden" ? "Hide" : "Move to review"}
                    className="hm-lib-btn"
                    name="publicationStatus"
                    value={action}
                    text={confirmText(action, 1, current.status === "published" ? 1 : 0)}
                  />
                ),
              )}
              <ConfirmSubmit
                label="Delete"
                className="hm-lib-btn hm-lib-btn--danger"
                formAction={deletePhotos}
                text={confirmText("delete", 1, current.status === "published" ? 1 : 0)}
              />
            </form>
          </section>
        ) : null}
        {side}
      </div>
    </div>
  );
}
