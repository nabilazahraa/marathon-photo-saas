"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DownloadAll, type DownloadAllProps } from "../../../../components/DownloadAll.tsx";
import { formatMinor } from "../../../../components/format.ts";
import {
  canHide,
  forgetSelection,
  keepEnterFromBuying,
  MAX_SELECTION,
  packageBeatsSelection,
  restoreSelection,
  selectionTotal,
  startingSelection,
  tileState,
  toggleSelection,
  type GalleryShop,
} from "../../../../lib/gallery-shop.ts";
import { DOWNLOAD_ALL_MIN } from "../../../../lib/download-all.ts";
import { couponDiscount, type CouponQuote } from "../../../../lib/orders.ts";
import type { CouponCheck } from "../../../participant/orders/actions.ts";
import { opensInPlace, shownIndex } from "../../../../lib/gallery-lightbox.ts";
import { useScriptReady } from "../../../../lib/script-ready.ts";
import { GalleryLightbox } from "./GalleryLightbox.tsx";

type FormAction = string | ((formData: FormData) => void | Promise<void>);

export interface ShopPhoto {
  photoId: string;
  previewUrl: string;
  thumbnailUrl: string;
  /** P4-011: shown without staff approval (found by face, or P4-012 by a bib read on the runner). */
  foundByFace?: boolean;
}

export interface GalleryShopViewProps {
  /** The photos on this gallery page: watermarked previews only. */
  photos: ShopPhoto[];
  shop: GalleryShop;
  /** The event this gallery page belongs to; the buy actions compare it with the session's. */
  eventId: string;
  /** The gallery has other pages, whose photos may still be ticked from here. */
  morePages?: boolean;
  /** Where ticks are kept while the runner pages through the gallery (this tab only). */
  storageKey: string;
  /** Fresh UUIDv4 ids rendered into the forms, so a double submit replays one order. */
  newOrderId: string;
  packageOrderId: string;
  buyNow: FormAction;
  startCheckout: FormAction;
  getFreeAccess: FormAction;
  downloadPhoto: FormAction;
  /** P6-068: "Download all" over every gallery page, shown from two owned photos. */
  downloadAll?: Pick<DownloadAllProps, "list" | "link">;
  /** How many photos the runner owns here, on all pages. */
  ownedCount?: number;
  /** P4-011: "This isn't me" on a photo shown without staff approval (face, or P4-012 bib on a person). */
  hidePhoto?: FormAction;
  /** P5-013: "Apply" for a coupon code in the buy bar. */
  checkCoupon?: (code: string) => Promise<CouponCheck>;
  /** Class names from the page's stylesheet. */
  classes: Record<string, string>;
}

const BUY_FORM = "gallery-buy";

function freshOrderId(fallback: string): string {
  // randomUUID needs a secure context; without it the rendered id is kept.
  return typeof crypto !== "undefined" && typeof crypto.randomUUID === "function" ? crypto.randomUUID() : fallback;
}

/** This tab's session storage, or null where reading the property itself is refused. */
function storageOf(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function photosText(count: number): string {
  return count === 1 ? "1 photo" : `${count} photos`;
}

/**
 * P5-011: the runner's gallery as the place to buy. Photos that can be bought get a tick
 * box, owned photos a Download button, and a bar under the photos shows the total and goes
 * straight to payment. The tick boxes belong to the buy form (plain form fields); scripts
 * add the running total and keep ticks across pages.
 */
export function GalleryShopView(props: GalleryShopViewProps) {
  const { photos, shop, classes, storageKey } = props;
  const buyable = useMemo(
    () => new Set(photos.filter((photo) => tileState(shop, photo.photoId) === "buyable").map((photo) => photo.photoId)),
    [photos, shop],
  );
  const onPage = useMemo(() => new Set(photos.map((photo) => photo.photoId)), [photos]);
  const [selected, setSelected] = useState<string[]>([]);
  const [orderId, setOrderId] = useState(props.newOrderId);
  const [packageOrderId, setPackageOrderId] = useState(props.packageOrderId);
  const [ready, setReady] = useState(false);
  const scriptReady = useScriptReady();
  const [couponText, setCouponText] = useState("");
  const [quote, setQuote] = useState<CouponQuote | null>(null);
  const [couponNote, setCouponNote] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  const closeViewer = useCallback(() => setViewing(null), []);
  const grid = useRef<HTMLUListElement>(null);
  // Back on the tile of the photo last shown, which may not be the one first opened.
  const focusTile = useCallback((index: number) => {
    grid.current?.querySelectorAll<HTMLAnchorElement>(":scope > li > a")[index]?.focus();
  }, []);

  // Restore this tab's ticks, plus any box ticked before the scripts loaded. A photo on this
  // page that can no longer be bought (now owned or being paid for) is dropped.
  useEffect(() => {
    let restored: string[] = [];
    try {
      restored = restoreSelection(window.sessionStorage.getItem(storageKey));
    } catch {
      // Storage is unavailable (private mode): ticks last for this page only.
    }
    const ticked = Array.from(
      document.querySelectorAll<HTMLInputElement>(`input[type="checkbox"][form="${BUY_FORM}"]:checked`),
      (box) => box.value,
    );
    setSelected(startingSelection(restored, ticked, onPage, buyable));
    // The browser can show this page again from its history with the ids it was rendered
    // with, which an earlier attempt may have used. Each mount starts with its own.
    setOrderId(freshOrderId(props.newOrderId));
    setPackageOrderId(freshOrderId(props.packageOrderId));
    setReady(true);
    // Runs once per page of photos; the parent gives a new key when the page changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!ready) return;
    try {
      if (selected.length > 0) window.sessionStorage.setItem(storageKey, JSON.stringify(selected));
      else window.sessionStorage.removeItem(storageKey);
    } catch {
      // Storage is unavailable: nothing to keep.
    }
  }, [ready, selected, storageKey]);

  function change(next: string[]) {
    setSelected(next);
    // Different photos are a different order; the same photos twice replay one order.
    setOrderId(freshOrderId(props.newOrderId));
  }

  function typeCoupon(value: string) {
    setCouponText(value);
    setQuote(null);
    setCouponNote(null);
    // Another coupon is another order; the same photos and coupon twice replay one order.
    setOrderId(freshOrderId(props.newOrderId));
    setPackageOrderId(freshOrderId(props.packageOrderId));
  }

  async function applyCoupon() {
    if (!props.checkCoupon || couponText.trim() === "" || checking) return;
    setChecking(true);
    try {
      const result = await props.checkCoupon(couponText);
      setQuote(result.ok ? result.quote : null);
      setCouponNote(result.ok ? couponLabel(result.quote) : result.message);
    } catch {
      setQuote(null);
      setCouponNote("Something went wrong. Try again.");
    } finally {
      setChecking(false);
    }
  }

  // The pop-up shows only while its index still names a photo on this page.
  const shown = shownIndex(viewing, photos.length);
  useEffect(() => {
    if (viewing !== null && shown === null) setViewing(null);
  }, [viewing, shown]);

  const count = selected.length;
  const elsewhere = selected.filter((id) => !onPage.has(id));
  const full = count >= MAX_SELECTION;
  const single = shop.single;
  const total = selectionTotal(single, count);
  const singlesOff = couponDiscount(quote, "single_photo", total);
  const packageOff = shop.package ? couponDiscount(quote, "all_event_photos", shop.package.priceMinor) : null;
  const beats = packageBeatsSelection(shop, count);
  // Nothing to tick here and nothing ticked elsewhere: do not ask the runner to tick.
  const showSingles = shop.canTick && single !== null && (buyable.size > 0 || count > 0 || props.morePages === true);
  const showForm = shop.kind === "paid" && (showSingles || shop.package !== null);

  // P6-063: the Help button sits above the buy bar while the bar is held at the bottom of the
  // screen, and goes back to its corner once the bar has scrolled up with the page.
  const bar = useRef<HTMLFormElement>(null);
  useEffect(() => {
    const element = bar.current;
    if (!showForm || !element) return;
    const root = document.documentElement.style;
    const place = () => {
      const { bottom, height } = element.getBoundingClientRect();
      const below = window.innerHeight - bottom;
      const notice = parseFloat(root.getPropertyValue("--cookie-notice-h")) || 0;
      // The button and its margins take up the lowest 80px above the cookie notice.
      if (below < notice + 80) root.setProperty("--buy-bar-h", `${Math.round(height) + 12}px`);
      else root.removeProperty("--buy-bar-h");
    };
    const observer = new ResizeObserver(place);
    observer.observe(element);
    window.addEventListener("scroll", place, { passive: true });
    window.addEventListener("resize", place);
    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", place);
      window.removeEventListener("resize", place);
      root.removeProperty("--buy-bar-h");
    };
  }, [showForm]);

  return (
    <>
      {shop.ownsAll && shop.downloadsOpen ? (
        <p className={classes.offer} role="status">You own all your photos from this event, including any added later.</p>
      ) : null}
      {props.downloadAll && shop.downloadsOpen && (props.ownedCount ?? 0) >= DOWNLOAD_ALL_MIN ? (
        <DownloadAll label={shop.ownsAll ? "Download all" : "Download all you own"} eventId={props.eventId} {...props.downloadAll} />
      ) : null}
      {showForm ? (
        <p className={classes.offer}>
          {showSingles && single ? `${formatMinor(single.priceMinor, single.currency)} each` : null}
          {showSingles && shop.package ? " · or " : null}
          {shop.package ? `${showSingles ? "all" : "All"} your photos for ${formatMinor(shop.package.priceMinor, shop.package.currency)}` : null}
        </p>
      ) : null}
      {shop.kind === "prepaid" ? (
        <p className={classes.offer}>Photos for this event are prepaid. Access comes with your race voucher.</p>
      ) : null}
      {shop.kind === "free" ? (
        <form action={props.getFreeAccess} className={classes.banner}>
          <input type="hidden" name="from" value="gallery" />
          <input type="hidden" name="event" value={props.eventId} />
          <input type="hidden" name="newOrderId" value={props.packageOrderId} />
          <p>The organizer has made this event&apos;s photos free for every runner.</p>
          <button type="submit">Get my photos</button>
        </form>
      ) : null}
      {shop.unfinished.map((order) => (
        <div key={order.id} className={classes.banner}>
          {order.state === "awaiting_payment" ? (
            <>
              <p>
                You started paying for {order.label.toLowerCase()} ({formatMinor(order.totalMinor, order.currency)}).
                Your photos are ready once payment is confirmed. To change the order, finish or cancel the payment first.
              </p>
              <a className="button" href={`/participant/orders/${order.id}/pay`} aria-label={`Finish paying for order ${order.orderReference}`}>
                Finish paying
              </a>
            </>
          ) : order.blocked ? (
            <p>
              Your unpaid order for {order.label.toLowerCase()} ({formatMinor(order.totalMinor, order.currency)}) waits
              until the payment you already started is finished or cancelled.
            </p>
          ) : (
            <form action={props.startCheckout} className={classes.bannerForm}>
              <input type="hidden" name="from" value="gallery" />
              <input type="hidden" name="orderId" value={order.id} />
              <p>
                You have an unpaid order for {order.label.toLowerCase()} ({formatMinor(order.totalMinor, order.currency)}).
              </p>
              <button type="submit" aria-label={`Continue to payment for order ${order.orderReference}`}>Continue to payment</button>
            </form>
          )}
        </div>
      ))}

      <ul ref={grid} className={classes.grid} aria-labelledby="gallery-title">
        {photos.map((photo, index) => {
          const state = tileState(shop, photo.photoId);
          const position = `${index + 1} of ${photos.length}`;
          const checked = selected.includes(photo.photoId);
          return (
            <li key={photo.photoId} className={classes.item}>
              <a
                className={classes.tile}
                href={photo.previewUrl}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(event) => {
                  // A plain click opens the pop-up on this screen; Cmd/Ctrl/Shift-click keeps a new tab.
                  if (!opensInPlace(event)) return;
                  event.preventDefault();
                  setViewing(index);
                }}
              >
                {/* Short-lived signed links: no image optimizer. */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={photo.thumbnailUrl}
                  alt={`Race photo ${position} on this page. Opens a larger watermarked preview.`}
                  loading="lazy"
                  decoding="async"
                  referrerPolicy="no-referrer"
                />
              </a>
              {state === "buyable" ? (
                <label className={classes.pick}>
                  <input
                    type="checkbox"
                    name="photoId"
                    value={photo.photoId}
                    form={BUY_FORM}
                    checked={checked}
                    disabled={full && !checked}
                    aria-label={`Select photo ${position} to buy`}
                    onChange={(event) => change(toggleSelection(selected, photo.photoId, event.currentTarget.checked))}
                    onKeyDown={keepEnterFromBuying}
                  />
                  <span aria-hidden="true">Select</span>
                </label>
              ) : null}
              {state === "owned" ? (
                <form action={props.downloadPhoto} className={classes.pick}>
                  <input type="hidden" name="from" value="gallery" />
                  <input type="hidden" name="photoId" value={photo.photoId} />
                  <button type="submit" aria-label={`Download photo ${position}`}>Download</button>
                </form>
              ) : null}
              {state === "paying" ? <p className={classes.pickNote}>Payment started</p> : null}
              {props.hidePhoto && canHide(shop, photo) ? (
                <form action={props.hidePhoto} className={classes.pick}>
                  <input type="hidden" name="from" value="gallery" />
                  <input type="hidden" name="photoId" value={photo.photoId} />
                  <button
                    type="submit"
                    className="secondary"
                    disabled={!scriptReady}
                    aria-label={`This isn't me: remove photo ${position} from your gallery`}
                    onClick={(event) => {
                      if (!window.confirm("Remove this photo from your gallery? Only the organizer can put it back.")) event.preventDefault();
                    }}
                  >
                    This isn&apos;t me
                  </button>
                </form>
              ) : null}
            </li>
          );
        })}
      </ul>
      {shown !== null ? (
        <GalleryLightbox photos={photos} index={shown} onIndex={setViewing} onClose={closeViewer} onReturnFocus={focusTile} classes={classes} />
      ) : null}

      {showForm ? (
        <form
          ref={bar}
          id={BUY_FORM}
          action={props.buyNow}
          className={classes.bar}
          aria-label="Buy photos"
          // Ticks are forgotten on every buy attempt: after it, some of them may be owned or
          // being paid for, and those on other pages could not be checked here.
          onSubmit={() => forgetSelection(storageOf(), storageKey)}
        >
          <input type="hidden" name="from" value="gallery" />
          <input type="hidden" name="event" value={props.eventId} />
          <input type="hidden" name="newOrderId" value={orderId} />
          <input type="hidden" name="packageOrderId" value={packageOrderId} />
          {elsewhere.map((id) => (
            <input key={id} type="hidden" name="photoId" value={id} />
          ))}
          {showSingles && single ? (
            <div className={classes.barRow}>
              <p aria-live="polite">
                {count === 0 || total === null
                  ? `Tick the photos you want. ${formatMinor(single.priceMinor, single.currency)} each.`
                  : singlesOff !== null && count > 0
                    ? `${photosText(count)} selected · ${formatMinor(total, single.currency)} − ${formatMinor(singlesOff, single.currency)} coupon = ${formatMinor(minus(total, singlesOff), single.currency)}`
                    : `${photosText(count)} selected · ${formatMinor(total, single.currency)}`}
                {elsewhere.length > 0 ? ` (${elsewhere.length} on other pages)` : null}
                {quote && singlesOff === null && count > 0 ? " Your coupon is not for single photos: clear it to buy these." : null}
              </p>
              <div className={classes.barButtons}>
                {count > 0 ? (
                  <button type="button" className="secondary" onClick={() => change([])}>Clear</button>
                ) : null}
                <button type="submit" disabled={ready && count === 0}>Buy now</button>
              </div>
            </div>
          ) : null}
          {shop.package ? (
            <div className={classes.barRow}>
              <p>
                {beats ? "Costs less: all your photos for " : showSingles ? "Or all your photos for " : "All your photos for "}
                {formatMinor(shop.package.priceMinor, shop.package.currency)}
                {showSingles ? null : ", including any added later"}
                {quote && packageOff === null ? " (your coupon is not for this; clear it to buy all your photos)" : null}
                {packageOff !== null
                  ? ` · with your coupon ${formatMinor(minus(shop.package.priceMinor, packageOff), shop.package.currency)}`
                  : null}
              </p>
              <div className={classes.barButtons}>
                <button type="submit" name="buy" value="package" className={showSingles && !beats ? "secondary" : undefined}>
                  Buy all my photos
                </button>
              </div>
            </div>
          ) : null}
          {props.checkCoupon ? (
            <div className={classes.barRow}>
              <label>
                Coupon code{" "}
                <input
                  name="couponCode"
                  value={couponText}
                  maxLength={64}
                  autoComplete="off"
                  autoCapitalize="characters"
                  spellCheck={false}
                  onChange={(event) => typeCoupon(event.currentTarget.value)}
                  onKeyDown={(event) => {
                    // Enter checks the code; it never buys.
                    if (event.key === "Enter") {
                      event.preventDefault();
                      void applyCoupon();
                    }
                  }}
                />
              </label>
              <div className={classes.barButtons}>
                <button type="button" className="secondary" onClick={() => void applyCoupon()} disabled={checking || couponText.trim() === ""}>
                  {checking ? "Checking…" : "Apply"}
                </button>
              </div>
              {couponNote ? <p aria-live="polite">{couponNote}</p> : null}
            </div>
          ) : null}
          {full ? (
            <p className={classes.barNote} role="status">
              One order holds up to {MAX_SELECTION} photos. Buy these first, then choose more.
            </p>
          ) : null}
        </form>
      ) : null}
      {showForm ? (
        <p className={classes.note}>
          You get the full-quality original without a watermark. Downloads stay available until the gallery closes.
          {shop.package ? " All your photos also covers photos of you added later." : null}
        </p>
      ) : null}
    </>
  );
}

function minus(total: string, off: string): string {
  return (BigInt(total) - BigInt(off)).toString();
}

/** "20% off single photos" and the like, for an applied coupon. */
function couponLabel(quote: CouponQuote): string {
  const what =
    quote.appliesTo === "single_photo" ? "single photos" : quote.appliesTo === "all_event_photos" ? "all your photos" : "your order";
  return quote.percentOff === 100 ? `Coupon applied: ${what} free.` : `Coupon applied: ${quote.percentOff}% off ${what}.`;
}

/** Sign out from the gallery, forgetting this tab's ticked photos first. */
export function GallerySignOut({ action, storageKey }: { action: FormAction; storageKey: string }) {
  return (
    <form action={action} onSubmit={() => forgetSelection(storageOf(), storageKey)}>
      <button type="submit" className="hm-btn hm-btn--secondary hm-btn--small">Sign out</button>
    </form>
  );
}
