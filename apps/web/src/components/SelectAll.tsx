"use client";

import { useEffect, useRef, useState } from "react";

/**
 * "Select all on this page" plus a live count for the checkboxes named `name` in the
 * surrounding form. Selection still works without it; the server reads the checked boxes.
 */
export default function SelectAll({ name, noun }: { name: string; noun: string }) {
  const box = useRef<HTMLInputElement>(null);
  const [counts, setCounts] = useState({ checked: 0, total: 0 });

  useEffect(() => {
    const form = box.current?.form;
    if (!form) return;
    const boxes = () => Array.from(form.querySelectorAll<HTMLInputElement>(`input[type="checkbox"][name="${name}"]`));
    const update = () => {
      const all = boxes();
      setCounts({ checked: all.filter((item) => item.checked).length, total: all.length });
    };
    update();
    form.addEventListener("change", update);
    return () => form.removeEventListener("change", update);
  }, [name]);

  useEffect(() => {
    if (box.current) box.current.indeterminate = counts.checked > 0 && counts.checked < counts.total;
  }, [counts]);

  return (
    <label className="check select-all">
      <input
        ref={box}
        type="checkbox"
        checked={counts.total > 0 && counts.checked === counts.total}
        onChange={(event) => {
          const form = event.currentTarget.form;
          if (!form) return;
          for (const item of form.querySelectorAll<HTMLInputElement>(`input[type="checkbox"][name="${name}"]`)) {
            item.checked = event.currentTarget.checked;
          }
          form.dispatchEvent(new Event("change"));
        }}
      />
      <span aria-live="polite">
        {counts.checked > 0 ? `${counts.checked} of ${counts.total} ${noun} selected` : `Select all ${counts.total} on this page`}
      </span>
    </label>
  );
}
