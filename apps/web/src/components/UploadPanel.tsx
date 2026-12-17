"use client";

import { useEffect, useRef, useState } from "react";
import { UploadEngine } from "../lib/upload-engine.ts";
import { UploadPlanStore } from "../lib/upload-storage.ts";
import { UPLOAD_REFRESHED, windowToApply } from "../lib/upload-page.ts";
import { browserUploadApi, putPart } from "../lib/upload-transport.ts";
import { UploadView, type EventSoFar, type UploadActions, type UploadModel, type WindowControl } from "./UploadView.tsx";

const EMPTY = new Set<string>();

/**
 * The upload page's client part (P3-016, restyled for P6-025 from the round 21 boards). The
 * engine does every upload step; this component only builds the view from its state and
 * hands the view's buttons to it.
 */
export default function UploadPanel({
  ownerScope,
  orgId,
  eventId,
  initialWindowOpen,
  windowControl = null,
  eventSoFar = null,
}: {
  ownerScope: string;
  orgId: string;
  eventId: string;
  eventName?: string;
  initialWindowOpen: boolean;
  windowControl?: WindowControl | null;
  eventSoFar?: EventSoFar | null;
}) {
  const [engine, setEngine] = useState<UploadEngine | null>(null);
  const [, redraw] = useState(0);
  const [busy, setBusy] = useState(false);
  const [initError, setInitError] = useState("");
  const [chosen, setChosen] = useState(0);
  // The window state from the server that the engine last took (it is built with it).
  const appliedWindow = useRef(initialWindowOpen);
  const [previousTimes, setPreviousTimes] = useState<Record<string, number>>({});
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let current: UploadEngine | undefined;
    try {
      current = new UploadEngine({ api: browserUploadApi(`/dashboard/o/${orgId}/events/${eventId}/upload/control`), put: putPart, store: new UploadPlanStore(window.localStorage, ownerScope, orgId, eventId), windowOpen: initialWindowOpen });
      current.onChange = () => { timer ??= setTimeout(() => { timer = undefined; redraw(n => n + 1); }, 150); };
      appliedWindow.current = initialWindowOpen;
      setEngine(current); void current.restore();
    } catch { setInitError("This browser won’t let fotosho save your place, so uploading can’t start. Allow this site to store data, then reload."); }
    return () => { current?.dispose(); clearTimeout(timer); };
    // The window's state only seeds the engine; a later change is synced below, so a
    // reloaded page or a window change keeps the chosen files.
  }, [ownerScope, orgId, eventId]);
  // A new window state from the server (after Open or Close, or Refresh results) reaches the
  // engine once it is not sending, even if it changed while photos were sending.
  const running = engine?.running ?? false;
  useEffect(() => {
    if (!engine) return;
    const apply = windowToApply(appliedWindow.current, initialWindowOpen, engine.running);
    if (apply === null) return;
    appliedWindow.current = apply;
    if (engine.windowOpen !== apply) { engine.windowOpen = apply; redraw(n => n + 1); }
  }, [engine, initialWindowOpen, running]);

  async function act(run: () => Promise<void>) { if (busy) return; setBusy(true); try { await run(); } finally { setBusy(false); } }
  const rows = engine ? [...engine.rows.values()] : [];
  const model: UploadModel = {
    loaded: engine !== null,
    initError,
    ready: engine?.ready ?? false,
    open: engine?.windowOpen ?? initialWindowOpen,
    rows,
    batch: engine?.batch ?? null,
    remote: engine?.batch?.sessions.filter(s => !engine.rows.has(s.id)) ?? [],
    running: engine?.running ?? false,
    selecting: engine?.selecting ?? false,
    busy,
    canSeal: engine?.canSeal ?? false,
    canNewBatch: engine?.canNewBatch ?? false,
    capacityUsed: engine?.capacityUsed ?? 0,
    message: engine?.message ?? "",
    selection: engine?.selection ?? null,
    selectionIssues: engine?.selectionIssues ?? [],
    chosen,
    previousBatches: engine?.previousBatches ?? [],
    previousTimes,
    reviewingPrevious: engine?.reviewingPrevious ?? false,
    cancelling: engine?.cancelling ?? EMPTY,
  };
  const actions: UploadActions = {
    select: files => { if (!engine) return; setChosen(files.length); void engine.select(files); },
    start: ids => { void engine?.start(ids); },
    pause: id => engine?.pause(id),
    pauseAll: () => engine?.pauseAll(),
    cancel: id => { void engine?.cancel(id); },
    cancelRemote: id => { void engine?.cancelRemote(id); },
    refresh: () => { if (engine) void act(async () => { await engine.refresh(); window.dispatchEvent(new Event(UPLOAD_REFRESHED)); }); },
    seal: () => { if (engine) void act(() => engine.seal()); },
    newBatch: () => engine?.newBatch(),
    restore: () => { if (engine) void act(() => engine.restore()); },
    forget: () => engine?.forgetSavedPlan(),
    reviewPrevious: () => {
      if (!engine) return;
      void engine.reviewPreviousBatches().then(() => {
        // When each batch moved to Earlier batches: this browser's own note, shown only for
        // batches the server has just confirmed are still this person's.
        try { setPreviousTimes(Object.fromEntries(engine.store.previousBatches().map(item => [item.batchId, item.archivedAt]))); }
        catch { setPreviousTimes({}); }
      });
    },
  };
  return <UploadView model={model} actions={actions} windowControl={windowControl} eventSoFar={eventSoFar} />;
}
