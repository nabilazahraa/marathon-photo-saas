"use client";

import Link from "next/link";
import { useActionState, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { CONTACT_EMAIL, WHATSAPP_URL } from "../lib/contact.ts";
import {
  EMPTY_HELP_FORM,
  SUPPORT_TOPICS,
  type HelpFormAction,
  type HelpOrder,
  type SupportTopic,
} from "../lib/support-form.ts";
import { Icon } from "./Icon.tsx";

function FieldError({ id, children }: { id: string; children?: string }) {
  return children ? <p className="hm-ask__err" id={id}><Icon name="alert" size={18} />{children}</p> : null;
}

/** Each ends before "WhatsApp us or email hello@fotosho.co". */
const PROBLEMS = {
  failed: "Your message was not sent. Try again, or",
  limited: "Your message was not sent: too many messages in the last hour. Try again later, or",
  unsure: "We could not confirm that your message was sent. To be sure,",
} as const;

/** Points a field at its error message while it has one. */
const invalid = (id: string, error?: string) => (error ? { "aria-invalid": true, "aria-describedby": id } : {});

function Select({ children, ...props }: { children: ReactNode; id: string; name: string; value: string; onChange: (value: string) => void }) {
  const { onChange, ...rest } = props;
  return (
    <div className="hm-ask__sel">
      <select className="hm-ask__in" {...rest} onChange={(event) => onChange(event.target.value)}>{children}</select>
      <Icon name="down" />
    </div>
  );
}

/**
 * The help message form (P6-063), in the Help panel and on the Contact page. The page gives the
 * event (Contact asks for it) and the runner's orders. It says "sent" only when the email
 * provider took the message, and keeps what was typed when anything goes wrong.
 */
export function HelpForm({ action, event, orders = [], topic: startTopic, done }: {
  action: HelpFormAction;
  /** The event of the page; without one the form asks for the event and the bib. */
  event?: { id: string; name: string | null };
  orders?: HelpOrder[];
  topic?: SupportTopic;
  /** Shown under "Message sent". */
  done?: ReactNode;
}) {
  const id = useId();
  const [state, submit, pending] = useActionState(action, EMPTY_HELP_FORM);
  const [email, setEmail] = useState(state.values.email);
  const [topic, setTopic] = useState<string>(state.values.topic || startTopic || "");
  const [order, setOrder] = useState(state.values.order || orders[0]?.reference || "");
  const [eventName, setEventName] = useState(state.values.event);
  const [bib, setBib] = useState(state.values.bib);
  const [message, setMessage] = useState(state.values.message);
  const [again, setAgain] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const sentTitle = useRef<HTMLHeadingElement>(null);
  const sent = state.status === "sent" && !again;

  // After each answer: to the first field to correct, or to the news that it was sent.
  useEffect(() => {
    if (state.status === "idle") return;
    setAgain(false);
    if (state.status === "sent") setMessage(state.values.message);
    if (state.status === "invalid") form.current?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus();
  }, [state]);
  useEffect(() => {
    if (sent) sentTitle.current?.focus();
  }, [sent]);

  if (sent) {
    return (
      <div className="hm-ask-sent">
        <span className="hm-ask-sent__tick"><Icon name="check" size={28} /></span>
        <h3 ref={sentTitle} tabIndex={-1}>Message sent</h3>
        <p>We’ll reply to <b>{state.values.email}</b>.</p>
        <p className="hm-ask__fine">
          Wrong address?{" "}
          <button
            type="button"
            className="hm-ask__again"
            onClick={() => {
              setAgain(true);
              requestAnimationFrame(() => form.current?.querySelector<HTMLElement>("[name=email]")?.focus());
            }}
          >
            Send it again with the right one
          </button>
        </p>
        {done}
      </div>
    );
  }
  const problem = Object.hasOwn(PROBLEMS, state.status) ? PROBLEMS[state.status as keyof typeof PROBLEMS] : null;
  return (
    <form
      ref={form}
      className="hm-ask"
      action={submit}
      noValidate
      // React resets a form after its action, which puts the browser's first choice back into the
      // dropdowns while the state keeps the old one: the next send would name the wrong order.
      onReset={(resetEvent: FormEvent) => resetEvent.preventDefault()}
      onSubmit={(submitEvent: FormEvent) => { if (pending) submitEvent.preventDefault(); }}
    >
      {event ? (
        <>
          <input type="hidden" name="eventId" value={event.id} />
          {event.name ? <p className="hm-ask__about">About <b>{event.name}</b></p> : null}
        </>
      ) : null}
      {/* Not for people: hidden from everyone, and a message with it filled in is not sent. */}
      <div className="hm-ask__trap" aria-hidden="true">
        <label htmlFor={`${id}-w`}>Leave this empty</label>
        <input id={`${id}-w`} name="website" tabIndex={-1} autoComplete="off" />
      </div>
      <div className="hm-ask__f">
        <label htmlFor={`${id}-e`}>Your email</label>
        <input className="hm-ask__in" id={`${id}-e`} name="email" type="email" autoComplete="email" maxLength={254} required value={email} onChange={(e) => setEmail(e.target.value)} {...invalid(`${id}-ee`, state.errors.email)} />
        <FieldError id={`${id}-ee`}>{state.errors.email}</FieldError>
      </div>
      {event ? null : (
        <div className="hm-ask__f">
          <label htmlFor={`${id}-v`}>Event <small>(optional)</small></label>
          <input className="hm-ask__in" id={`${id}-v`} name="event" autoComplete="off" maxLength={200} value={eventName} onChange={(e) => setEventName(e.target.value)} />
        </div>
      )}
      <div className="hm-ask__f">
        <label htmlFor={`${id}-t`}>What is it about?</label>
        <Select id={`${id}-t`} name="topic" value={topic} onChange={setTopic} {...invalid(`${id}-te`, state.errors.topic)}>
          {topic === "" ? <option value="">Choose one</option> : null}
          {Object.entries(SUPPORT_TOPICS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </Select>
        <FieldError id={`${id}-te`}>{state.errors.topic}</FieldError>
      </div>
      {topic === "payment" && orders.length > 0 ? (
        <div className="hm-ask__f">
          <label htmlFor={`${id}-o`}>Order</label>
          <Select id={`${id}-o`} name="order" value={order} onChange={setOrder}>
            {orders.map(({ reference, label }) => <option key={reference} value={reference}>{label}</option>)}
            <option value="">Not one of these</option>
          </Select>
        </div>
      ) : null}
      {event ? null : (
        <div className="hm-ask__f">
          <label htmlFor={`${id}-b`}>Bib number <small>(optional)</small></label>
          <input className="hm-ask__in" id={`${id}-b`} name="bib" autoComplete="off" maxLength={64} value={bib} onChange={(e) => setBib(e.target.value)} />
        </div>
      )}
      <div className="hm-ask__f hm-ask__f--wide">
        <label htmlFor={`${id}-m`}>Message</label>
        <textarea className="hm-ask__in" id={`${id}-m`} name="message" rows={4} maxLength={4000} required value={message} onChange={(e) => setMessage(e.target.value)} {...invalid(`${id}-me`, state.errors.message)} />
        <FieldError id={`${id}-me`}>{state.errors.message}</FieldError>
      </div>
      <p className="hm-ask__fine">
        Never send us your sign-in code. We use this message only to help you. <Link className="hm-link" href="/privacy">Privacy policy</Link>
      </p>
      {problem ? (
        <p className="hm-ask__fail" role="alert">
          {problem}{" "}
          <a href={WHATSAPP_URL} target="_blank" rel="noopener noreferrer">WhatsApp us<span className="visually-hidden"> (opens in a new tab)</span></a>
          {" or email "}
          <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.
        </p>
      ) : null}
      <noscript><p className="hm-ask__fine">This form needs JavaScript. Without it, use WhatsApp or email {CONTACT_EMAIL}.</p></noscript>
      <button type="submit" className="hm-btn hm-btn--primary" aria-disabled={pending || undefined}>
        {pending ? "Sending…" : "Send message"}
      </button>
    </form>
  );
}
