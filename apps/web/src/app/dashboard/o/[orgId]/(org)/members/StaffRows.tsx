"use client";

import { createContext, useContext, useId, useState, type ReactNode } from "react";

/**
 * P6-033: a team row or a waiting invitation whose Change role opens the role editor under it
 * (round 29). Everything inside is rendered by the server page; this only opens and closes the
 * editor. The forms and server actions are unchanged by it, and the API checks every change.
 */
const Close = createContext<() => void>(() => {});

function Toggle({ open, onToggle, name, controls }: { open: boolean; onToggle: () => void; name: string; controls: string }) {
  return (
    <button type="button" className="hm-os-btn" aria-expanded={open} aria-controls={open ? controls : undefined} onClick={onToggle}>
      Change role<span className="visually-hidden">: {name}</span>
    </button>
  );
}

/** One person on the team: the server's cells, then the actions or the reason there are none. */
export function TeamRow({
  name,
  cells,
  why,
  editor,
  remove,
}: {
  name: string;
  cells: ReactNode;
  why: ReactNode | null;
  editor: ReactNode | null;
  remove: ReactNode | null;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <>
      <tr className={open ? "is-open" : undefined}>
        {cells}
        <td className="hm-os-tm__acts">
          {why ?? (
            <div className="hm-os-acts">
              {editor ? <Toggle open={open} onToggle={() => setOpen(!open)} name={name} controls={id} /> : null}
              {remove}
            </div>
          )}
        </td>
      </tr>
      {open && editor ? (
        <tr className="hm-os-tm__edit" id={id}>
          <td colSpan={5}>
            <Close.Provider value={() => setOpen(false)}>{editor}</Close.Provider>
          </td>
        </tr>
      ) : null}
    </>
  );
}

/** One waiting invitation: who, the actions, its path, and the editor when open. */
export function WaitRow({
  name,
  who,
  path,
  why,
  editor,
  withdraw,
}: {
  name: string;
  who: ReactNode;
  path: ReactNode;
  why: ReactNode | null;
  editor: ReactNode | null;
  withdraw: ReactNode | null;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <li className={open ? "is-open" : undefined}>
      {who}
      {why ?? (
        <div className="hm-os-acts">
          {editor ? <Toggle open={open} onToggle={() => setOpen(!open)} name={name} controls={id} /> : null}
          {withdraw}
        </div>
      )}
      {path}
      {open && editor ? (
        <div className="hm-os-wl__edit" id={id}>
          <Close.Provider value={() => setOpen(false)}>{editor}</Close.Provider>
        </div>
      ) : null}
    </li>
  );
}

/** The editor's Cancel: closes it without saving. */
export function EditCancel() {
  const close = useContext(Close);
  return (
    <button type="button" className="hm-os-btn" onClick={close}>
      Cancel
    </button>
  );
}
