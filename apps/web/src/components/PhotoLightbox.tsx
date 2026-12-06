"use client";

import { useEffect, useState } from "react";

/**
 * Match review photo: a thumbnail that opens a full-window pop-up over a blurred backdrop.
 * The large image points at the same-origin review route, which mints a fresh signed URL
 * only when the pop-up opens (signed URLs expire after two minutes).
 */
export default function PhotoLightbox({ thumbUrl, largeHref }: { thumbUrl: string; largeHref: string }) {
  const [open, setOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
    };
  }, [open]);

  const show = () => {
    setState("loading");
    setAttempt((n) => n + 1);
    setOpen(true);
  };

  return (
    <>
      <button type="button" onClick={show} title="Enlarge photo" style={{ padding: 0, border: 0, background: "none", cursor: "zoom-in" }}>
        <img src={thumbUrl} alt="Photo preview" width={240} referrerPolicy="no-referrer" style={{ display: "block" }} />
      </button>
      {open ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Enlarged photo"
          onClick={() => setOpen(false)}
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 1000,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 16,
            background: "rgba(0, 0, 0, 0.55)",
            backdropFilter: "blur(6px)",
            WebkitBackdropFilter: "blur(6px)",
            cursor: "zoom-out",
          }}
        >
          <button
            type="button"
            aria-label="Close"
            onClick={() => setOpen(false)}
            style={{ position: "absolute", top: 12, right: 16, fontSize: 28, lineHeight: 1, color: "#fff", background: "none", border: 0, cursor: "pointer" }}
          >
            ×
          </button>
          {state === "loading" ? <p style={{ position: "absolute", color: "#fff" }}>Loading…</p> : null}
          {state === "failed" ? (
            <p style={{ position: "absolute", color: "#fff", textAlign: "center" }} onClick={(e) => e.stopPropagation()}>
              The photo couldn’t load (the server may be busy).{" "}
              <button type="button" onClick={() => { setState("loading"); setAttempt((n) => n + 1); }}>Try again</button>
            </p>
          ) : null}
          <img
            key={attempt}
            // The attempt number only defeats the browser cache on retry; the route ignores it.
            src={`${largeHref}?attempt=${attempt}`}
            alt="Enlarged photo"
            referrerPolicy="no-referrer"
            onLoad={() => setState("ready")}
            onError={() => setState("failed")}
            onClick={(e) => e.stopPropagation()}
            style={{
              maxWidth: "95vw",
              maxHeight: "92vh",
              objectFit: "contain",
              boxShadow: "0 8px 40px rgba(0, 0, 0, 0.5)",
              cursor: "default",
              visibility: state === "ready" ? "visible" : "hidden",
            }}
          />
        </div>
      ) : null}
    </>
  );
}
