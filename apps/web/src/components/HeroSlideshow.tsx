"use client";
/* eslint-disable @next/next/no-img-element -- the hero photos are small static files; the Next
   image optimizer is not used on the homepage. */
import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { faceMarks, HERO_INTERVAL_MS, type HeroSlide } from "../lib/hero-slides.ts";

const TL = "M10 60V30q0-20 20-20h30";
const BR = "M90 40v30q0 20-20 20H40";

function slideStyle(slide: HeroSlide): CSSProperties {
  return {
    "--ar": String(slide.width / slide.height),
    "--fx": String(slide.focus[0]),
    "--fy": String(slide.focus[1]),
    "--mw": `${slide.mobile.width}cqw`,
    "--ml": `${slide.mobile.left}cqw`,
    "--mt": `${slide.mobile.top}cqw`,
  } as CSSProperties;
}

/**
 * P6-043: the homepage hero's photos. The next fades in every three seconds; the photo stays
 * while the pointer is over the hero or focus is inside it, while the pause button is pressed,
 * while the tab is hidden, and always for people who ask for reduced motion.
 */
export function HeroSlideshow({ slides }: { slides: readonly HeroSlide[] }) {
  const figure = useRef<HTMLElement>(null);
  const [index, setIndex] = useState(0);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [still, setStill] = useState(false);

  // Hover and focus anywhere in the hero: the text sits over the photo, so listen on the section.
  useEffect(() => {
    const hero = figure.current?.parentElement;
    if (!hero) return;
    const enter = () => setHovered(true);
    const leave = () => setHovered(false);
    const focusIn = () => setFocused(true);
    const focusOut = (event: FocusEvent) => {
      if (!(event.relatedTarget instanceof Node) || !hero.contains(event.relatedTarget)) setFocused(false);
    };
    hero.addEventListener("mouseenter", enter);
    hero.addEventListener("mouseleave", leave);
    hero.addEventListener("focusin", focusIn);
    hero.addEventListener("focusout", focusOut);
    return () => {
      hero.removeEventListener("mouseenter", enter);
      hero.removeEventListener("mouseleave", leave);
      hero.removeEventListener("focusin", focusIn);
      hero.removeEventListener("focusout", focusOut);
    };
  }, []);

  useEffect(() => {
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setStill(motion.matches);
    const visibility = () => setHidden(document.hidden);
    sync();
    visibility();
    motion.addEventListener("change", sync);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      motion.removeEventListener("change", sync);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, []);

  const paused = hovered || focused || stopped || hidden || still;
  useEffect(() => {
    if (paused || slides.length < 2) return;
    const timer = window.setTimeout(() => setIndex((i) => (i + 1) % slides.length), HERO_INTERVAL_MS);
    return () => window.clearTimeout(timer);
  }, [index, paused, slides.length]);

  return (
    <>
      <figure ref={figure} className="hm-hero__photo hm-photo hm-photo--duotone">
        {slides.map((slide, i) => (
          <span key={slide.src} className={i === index ? "hm-slide is-active" : "hm-slide"} style={slideStyle(slide)}>
            <img src={slide.src} width={slide.width} height={slide.height} alt="" decoding="async" fetchPriority={i === 0 ? "high" : "low"} />
          </span>
        ))}
        {slides.map((slide, i) =>
          slide.faces.length === 0 ? null : (
            <span key={`${slide.src}#faces`} className={i === index ? "hm-slide hm-slide--faces is-active" : "hm-slide hm-slide--faces"} style={slideStyle(slide)} aria-hidden="true">
              {faceMarks(slide).map((mark, m) => (
                <svg key={m} className={`hm-face hm-face--${mark.corner}`} viewBox="0 0 100 100" fill="none" focusable="false" style={{ left: mark.left, top: mark.top, width: mark.width }}>
                  <path d={mark.corner === "tl" ? TL : BR} strokeLinecap="round" vectorEffect="non-scaling-stroke" />
                </svg>
              ))}
            </span>
          ),
        )}
      </figure>
      {slides.length > 1 && !still ? (
        <button type="button" className="hm-hero__pause" aria-pressed={stopped} aria-label="Pause the photo slideshow" onClick={() => setStopped((s) => !s)}>
          {stopped ? (
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false"><path d="M4.5 2.75v10.5L13 8z" fill="currentColor" /></svg>
          ) : (
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false"><path d="M4 2.5h2.75v11H4zm5.25 0H12v11H9.25z" fill="currentColor" /></svg>
          )}
        </button>
      ) : null}
    </>
  );
}
