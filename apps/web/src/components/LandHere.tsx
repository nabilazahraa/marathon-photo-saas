"use client";

import { useEffect } from "react";

/**
 * Brings a link that ends in `#id` to that part of the page. The browser and a Link look for it
 * while the page still shows its loading screen, do not find it, and stay at the top.
 */
export function LandHere({ id }: { id: string }) {
  useEffect(() => {
    if (window.location.hash === `#${id}`) document.getElementById(id)?.scrollIntoView();
  }, [id]);
  return null;
}
