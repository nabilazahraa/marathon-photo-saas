"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import "../app/help-panel.css";
import { WHATSAPP_URL } from "../lib/contact.ts";
import { HELP_PLACES, type HelpFormAction, type HelpOrder, type HelpPlace } from "../lib/support-form.ts";
import { HelpForm } from "./HelpForm.tsx";
import { Icon } from "./Icon.tsx";

/** Phones get a sheet that dims the page; wider screens a panel in the corner beside it. */
const SHEET = "(max-width: 40rem)";

/**
 * The Help button and its panel on the event's sign-in page, the gallery and the orders page
 * (P6-063, canvas 'Help panel and message form', approved 1 January 2027): the answers for that
 * page, then a message form or WhatsApp. Without script the button is a link to Contact, which
 * has the answers, WhatsApp and the email (the form itself needs script). What was typed is kept when the panel closes.
 */
export function HelpPanel({ place, event, orders, action }: {
  place: HelpPlace;
  event: { id: string; name: string | null } | null;
  orders?: HelpOrder[];
  action: HelpFormAction;
}) {
  const { answers, topic, back } = HELP_PLACES[place];
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLAnchorElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const [open, setOpen] = useState(false);
  const [writing, setWriting] = useState(false);
  // A new form after a message has gone, so the next question starts empty.
  const [formKey, setFormKey] = useState(0);

  const show = () => {
    const element = dialog.current;
    if (!element || element.open) return;
    if (window.matchMedia(SHEET).matches) element.showModal();
    else element.show();
    setOpen(true);
    title.current?.focus();
  };
  const close = useCallback(() => dialog.current?.close(), []);
  // Also runs for the Escape key and the phone's back gesture, which close the sheet natively.
  const closed = () => {
    setOpen(false);
    requestAnimationFrame(() => opener.current?.focus());
  };
  const turn = (toForm: boolean) => {
    setWriting(toForm);
    title.current?.focus();
  };

  // A sheet turned to a wide screen (or back) is closed: it was opened for the other layout.
  useEffect(() => {
    const media = window.matchMedia(SHEET);
    media.addEventListener("change", close);
    return () => media.removeEventListener("change", close);
  }, [close]);

  return (
    <div className="hm-aid">
      <a
        ref={opener}
        className="hm-aid__btn"
        href="/contact"
        role="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label="Help"
        onClick={(click: MouseEvent) => {
          click.preventDefault();
          show();
        }}
        onKeyDown={(key: KeyboardEvent) => {
          if (key.key !== " ") return;
          key.preventDefault();
          show();
        }}
      >
        <Icon name="help" size={22} />
        <span className="hm-aid__word">Help</span>
      </a>
      <dialog
        ref={dialog}
        className="hm-aid__panel"
        aria-labelledby="help-panel-title"
        onClose={closed}
        onKeyDown={(key) => {
          // The corner panel is not modal, so the browser does not close it on Escape.
          if (key.key === "Escape" && !key.defaultPrevented) {
            key.preventDefault();
            close();
          }
        }}
        onClick={(click) => {
          if (click.target === dialog.current) close();
        }}
      >
        <div className="hm-aid__box">
          <div className={writing ? "hm-aid__head hm-aid__head--back" : "hm-aid__head"}>
            {writing ? (
              <button type="button" className="hm-aid__icon" aria-label="Back to help" onClick={() => turn(false)}><Icon name="back" size={22} /></button>
            ) : null}
            <h2 id="help-panel-title" ref={title} tabIndex={-1}>{writing ? "Send us a message" : "Help"}</h2>
            <button type="button" className="hm-aid__icon" aria-label="Close help" onClick={close}><Icon name="close" size={22} /></button>
          </div>
          <div className="hm-aid__line" aria-hidden="true" />
          <div className="hm-aid__body" hidden={writing}>
            {answers.map(({ q, a }, index) => (
              <details className="hm-aid__q" key={q} open={index === 0}>
                <summary>
                  {q}
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" aria-hidden="true">
                    <path d="M5 12h14" />
                    <path className="hm-aid__v" d="M12 5v14" />
                  </svg>
                </summary>
                <p>{a}</p>
              </details>
            ))}
            <Link className="hm-link hm-aid__more" href="/contact">All answers</Link>
            <h3 className="hm-aid__still">Still stuck?</h3>
            <div className="hm-aid__ways">
              <button type="button" className="hm-btn hm-btn--primary" onClick={() => turn(true)}><Icon name="mail" size={22} />Send us a message</button>
              <a className="hm-btn hm-btn--secondary" href={WHATSAPP_URL} target="_blank" rel="noopener noreferrer">
                <Icon name="chat" size={22} />WhatsApp us<span className="visually-hidden"> (opens in a new tab)</span>
              </a>
            </div>
          </div>
          {/* Kept in the page while hidden, so going back to the answers loses nothing typed. */}
          <div className="hm-aid__body" hidden={!writing}>
            <HelpForm
              key={formKey}
              action={action}
              event={event ?? undefined}
              orders={orders}
              topic={topic}
              done={(
                <button
                  type="button"
                  className="hm-btn hm-btn--secondary"
                  onClick={() => {
                    close();
                    setWriting(false);
                    setFormKey((value) => value + 1);
                  }}
                >
                  {back}
                </button>
              )}
            />
          </div>
        </div>
      </dialog>
    </div>
  );
}
