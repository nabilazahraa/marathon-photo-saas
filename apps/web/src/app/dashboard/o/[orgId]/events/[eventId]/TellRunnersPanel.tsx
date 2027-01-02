"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ConfirmDialog } from "../../../../../../components/ConfirmDialog.tsx";
import {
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
  type RunResult,
  type RunTotals,
} from "../../../../../../lib/photo-emails.ts";

export interface TellRunnersPanelProps {
  eventId: string;
  status: PhotoEmailStatus;
  lastSent: string | null;
  processing: number;
  platformAdmin: boolean;
  /** Emails the next runners; asked again until nobody is left. */
  send: (eventId: string, retry: boolean) => Promise<BatchResult>;
}

/** P6-069: the figures, the button that asks first, and the run while this page is open. */
export function TellRunnersPanel({ eventId, status, lastSent, processing, platformAdmin, send }: TellRunnersPanelProps) {
  const router = useRouter();
  const [run, setRun] = useState<(RunTotals & { total: number }) | null>(null);
  const [stopping, setStopping] = useState(false);
  const [result, setResult] = useState<RunResult | null>(null);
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

  async function start(retry: boolean) {
    if (busy.current) return;
    busy.current = true;
    stop.current = false;
    const total = retry ? status.canRetry : status.waiting;
    setResult(null);
    setStopping(false);
    setRun({ sent: 0, failed: 0, total });
    const done = await runBatches({
      send: () => send(eventId, retry),
      wait: (ms) =>
        new Promise((resolve) => {
          wake.current = resolve;
          window.setTimeout(resolve, ms);
        }),
      stopped: () => stop.current,
      progress: (totals) => setRun({ ...totals, total }),
    });
    busy.current = false;
    setRun(null);
    setResult(done);
    // The new figures come from the API, never from adding up here.
    router.refresh();
  }

  const form = (question: Question, retry: boolean, className: string) => (
    <form onSubmit={(event) => { event.preventDefault(); void start(retry); }}>
      <ConfirmDialog label={question.label} title={question.title} body={question.body} points={question.points} confirmLabel="Send emails" className={className} />
    </form>
  );

  if (run) {
    const at = Math.min(run.sent + run.failed, run.total);
    return (
      <div className="hm-tell">
        <div className="hm-tell__what">
          <div className="hm-ov-lead"><strong>{run.sent.toLocaleString("en-GB")}</strong><span>of {run.total.toLocaleString("en-GB")} told</span></div>
          <div className="hm-tell__bar" aria-hidden="true"><span style={{ width: `${run.total === 0 ? 0 : (at / run.total) * 100}%` }} /></div>
          <p className="hm-ov-quiet"><strong>Keep this page open.</strong> If you leave, the rest wait and you can carry on later.</p>
          <p className="visually-hidden" role="status">{`${run.sent} of ${run.total} told.`}</p>
        </div>
        <button
          ref={stopButton}
          type="button"
          className="hm-btn hm-btn--secondary hm-btn--small hm-ov-btn"
          aria-disabled={stopping || undefined}
          onClick={() => {
            stop.current = true;
            setStopping(true);
            wake.current?.();
          }}
        >
          {stopping ? "Stopping…" : "Stop"}
        </button>
      </div>
    );
  }

  const lead = leadOf(status);
  const blocked = blockedText(status.state, platformAdmin);
  const outcome = result ? describeRun(result) : null;
  const words = !/^\d/.test(lead.figure);
  // What the run just said is not said again below it.
  const fresh = (sentence: string) => !outcome?.text.includes(sentence);
  return (
    <>
      {outcome ? (
        <p ref={said} tabIndex={-1} className={outcome.error ? "hm-tell__said hm-tell__said--error" : "hm-tell__said"}>
          {outcome.text}{result?.end === "ended" ? <> <Link className="hm-link" href="/login">Sign in</Link></> : null}
        </p>
      ) : null}
      <div className="hm-tell">
        <div className="hm-tell__what">
          <div className={words ? "hm-ov-lead hm-ov-lead--text" : "hm-ov-lead"}><strong>{lead.figure}</strong><span>{lead.text}</span></div>
          {linesOf(status, processing).filter(fresh).map((line) => <p key={line} className="hm-ov-quiet">{line}</p>)}
          {lastSent ? <p className="hm-ov-quiet">Last email {lastSent}.</p> : null}
          {blocked && fresh(blocked) ? (
            <p className="hm-tell__why">
              {blocked}{status.state === "off" && platformAdmin ? <> <Link className="hm-link" href="/dashboard/admin#hm-ad-mail">Switch them on in Platform admin</Link></> : null}
            </p>
          ) : null}
        </div>
        {!blocked && (status.waiting > 0 || status.canRetry > 0) ? (
          <div className="hm-tell__acts">
            {status.waiting > 0 ? form(askFirst(status), false, "hm-btn hm-btn--primary hm-btn--small hm-ov-btn") : null}
            {status.canRetry > 0 ? form(askAgain(status), true, "hm-btn hm-btn--secondary hm-btn--small hm-ov-btn") : null}
          </div>
        ) : null}
      </div>
    </>
  );
}
