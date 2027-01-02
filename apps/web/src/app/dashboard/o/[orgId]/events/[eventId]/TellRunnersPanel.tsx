"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, useTransition } from "react";
import { ConfirmDialog } from "../../../../../../components/ConfirmDialog.tsx";
import {
  LOST,
  WAITING,
  askAgain,
  askFirst,
  blockedText,
  describeRun,
  leadOf,
  linesOf,
  runBatches,
  type BatchResult,
  type PhotoEmailStatus,
  type Question,
  type RunProgress,
  type RunResult,
} from "../../../../../../lib/photo-emails.ts";

export interface TellRunnersPanelProps {
  eventId: string;
  status: PhotoEmailStatus;
  lastSent: string | null;
  processing: number;
  platformAdmin: boolean;
  /** Emails the next runners, until `upTo` of the event were told; asked again until it is done. */
  send: (eventId: string, upTo: number, retryBefore: string | null) => Promise<BatchResult>;
}

/** P6-069: the figures, the button that asks first, and the run while this page is open. */
export function TellRunnersPanel({ eventId, status, lastSent, processing, platformAdmin, send }: TellRunnersPanelProps) {
  const router = useRouter();
  const [run, setRun] = useState<(RunProgress & { total: number }) | null>(null);
  const [stopping, setStopping] = useState(false);
  const [result, setResult] = useState<RunResult | null>(null);
  const [refreshing, refresh] = useTransition();
  // A second press can arrive before React draws the run, so a ref decides.
  const busy = useRef(false);
  const stop = useRef(false);
  const wake = useRef<(() => void) | null>(null);
  const stopButton = useRef<HTMLButtonElement>(null);
  const said = useRef<HTMLParagraphElement>(null);
  const running = run !== null;

  // Leaving the page ends the run after the emails that are going out.
  useEffect(() => {
    stop.current = false;
    return () => {
      stop.current = true;
      wake.current?.();
    };
  }, []);
  // The pressed button leaves the page, so the keyboard moves on to what took its place.
  useEffect(() => { if (running) stopButton.current?.focus(); }, [running]);
  useEffect(() => { if (result) said.current?.focus(); }, [result]);

  async function start({ count: total, retryBefore }: Question) {
    if (busy.current) return;
    busy.current = true;
    stop.current = false;
    setResult(null);
    setStopping(false);
    setRun({ sent: 0, failed: 0, unsure: 0, waiting: null, total });
    const done = await runBatches({
      toldBefore: status.sent,
      // The yes was for `total` runners: whoever gets photos meanwhile waits for another one.
      send: () => send(eventId, status.sent + total, retryBefore),
      wait: (ms) =>
        new Promise((resolve) => {
          wake.current = resolve;
          window.setTimeout(resolve, ms);
        }),
      stopped: () => stop.current,
      progress: (totals) => setRun({ ...totals, total }),
    });
    busy.current = false;
    const show = () => {
      setRun(null);
      setResult(done);
    };
    if (LOST.includes(done.end)) return show();
    // The new figures come from the API. What the run did appears with them, not beside the old.
    refresh(() => {
      show();
      router.refresh();
    });
  }

  const form = (question: Question, className: string) => (
    <form onSubmit={(event) => { event.preventDefault(); void start(question); }}>
      <ConfirmDialog label={question.label} title={question.title} body={question.body} points={question.points} confirmLabel="Send emails" className={className} />
    </form>
  );

  if (run) {
    // Somebody else may be telling runners of this event too.
    const told = Math.min(run.sent, run.total);
    const at = Math.min(run.sent + run.failed + run.unsure, run.total);
    return (
      <div className="hm-tell">
        <div className="hm-tell__what">
          <div className="hm-ov-lead"><strong>{told.toLocaleString("en-GB")}</strong><span>of {run.total.toLocaleString("en-GB")} told</span></div>
          <div className="hm-tell__bar" aria-hidden="true"><span style={{ width: `${run.total === 0 ? 0 : (at / run.total) * 100}%` }} /></div>
          <p className="hm-ov-quiet"><strong>Keep this page open.</strong> If you leave, the rest wait and you can carry on later.</p>
          <p className="visually-hidden" role="status">{`${told} of ${run.total} told.`}</p>
          <div role="status">{run.waiting ? <p className="hm-tell__why">{WAITING[run.waiting]}</p> : null}</div>
        </div>
        <button
          ref={stopButton}
          type="button"
          className="hm-btn hm-btn--secondary hm-btn--small hm-ov-btn"
          aria-disabled={stopping || refreshing || undefined}
          onClick={() => {
            stop.current = true;
            setStopping(true);
            wake.current?.();
          }}
        >
          {refreshing ? "Finishing…" : stopping ? "Stopping…" : "Stop"}
        </button>
      </div>
    );
  }

  const outcome = result ? describeRun(result) : null;
  const message = outcome ? (
    <p ref={said} tabIndex={-1} className={outcome.error ? "hm-tell__said hm-tell__said--error" : "hm-tell__said"}>{outcome.text}</p>
  ) : null;
  if (result && LOST.includes(result.end)) {
    return (
      <>
        {message}
        <div>
          {result.end === "ended" ? (
            <Link className="hm-btn hm-btn--secondary hm-btn--small hm-ov-btn" href="/login">Sign in</Link>
          ) : (
            <button type="button" className="hm-btn hm-btn--secondary hm-btn--small hm-ov-btn" onClick={() => window.location.reload()}>Reload the page</button>
          )}
        </div>
      </>
    );
  }

  const lead = leadOf(status);
  const blocked = blockedText(status, platformAdmin);
  const first = askFirst(status);
  const again = askAgain(status);
  const words = lead !== null && !/^\d/.test(lead.figure);
  // What the run just said is not said again below it.
  const fresh = (sentence: string) => !outcome?.text.includes(sentence);
  return (
    <>
      {message}
      <div className="hm-tell">
        <div className="hm-tell__what">
          {lead ? <div className={words ? "hm-ov-lead hm-ov-lead--text" : "hm-ov-lead"}><strong>{lead.figure}</strong><span>{lead.text}</span></div> : null}
          {linesOf(status, processing).filter(fresh).map((line) => <p key={line} className="hm-ov-quiet">{line}</p>)}
          {lastSent ? <p className="hm-ov-quiet">Last email {lastSent}.</p> : null}
          {blocked && fresh(blocked) ? (
            <p className="hm-tell__why">
              {/* A full page load, which goes to that panel; a Link stops at the top of the page. */}
              {blocked}{status.state === "off" && platformAdmin ? <> <a className="hm-link" href="/dashboard/admin#hm-ad-mail">Switch them on in Platform admin</a></> : null}
            </p>
          ) : null}
        </div>
        {first || again ? (
          <div className="hm-tell__acts">
            {first ? form(first, "hm-btn hm-btn--primary hm-btn--small hm-ov-btn") : null}
            {again ? form(again, "hm-btn hm-btn--secondary hm-btn--small hm-ov-btn") : null}
          </div>
        ) : null}
      </div>
    </>
  );
}
