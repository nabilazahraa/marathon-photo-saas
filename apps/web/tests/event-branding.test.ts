import assert from "node:assert/strict";
import { test } from "node:test";
import type { ReactElement } from "react";
import { CoursePattern, EventCover, EventLogoTile, publicBrandingSrc } from "../src/components/EventBranding.tsx";
import { brandStyle, brandTheme, contrastRatio, DEFAULT_BRAND, eventInitials, normalizeHex } from "../src/lib/brand-color.ts";
import { suggestColors } from "../src/lib/logo-colors.ts";

test("contrast ratios follow WCAG", () => {
  assert.equal(contrastRatio("#FFFFFF", "#000000").toFixed(1), "21.0");
  assert.equal(contrastRatio("#214E3D", "#FFFFFF").toFixed(1), "9.5");
  assert.equal(contrastRatio("#777777", "#777777"), 1);
});

test("button text is white or near-black, whichever reads better", () => {
  const yellow = brandTheme("#f5c400");
  assert.equal(yellow.brand, "#F5C400");
  assert.equal(yellow.onBrand, "#111111");
  assert.equal(yellow.lightText, false);
  assert.ok(yellow.readable && yellow.ratio > 10);
  const red = brandTheme("#C8102E");
  assert.equal(red.onBrand, "#FFFFFF");
  assert.ok(red.readable);
  for (const light of ["#FFFFFF", "#DEF29A", "#7DD3FC"]) assert.equal(brandTheme(light).onBrand, "#111111", light);
  for (const dark of ["#000000", "#1D4ED8", "#214E3D"]) assert.equal(brandTheme(dark).onBrand, "#FFFFFF", dark);
});

test("no or invalid colour falls back to the fotosho indigo (owner, 16 Dec 2026)", () => {
  assert.equal(DEFAULT_BRAND, "#151447");
  for (const value of [null, undefined, "", "red", "#12345", "#1234567", "#GGGGGG"]) {
    assert.equal(normalizeHex(value), null);
    assert.equal(brandTheme(value).brand, DEFAULT_BRAND);
  }
  assert.deepEqual(brandStyle(null), { "--brand": DEFAULT_BRAND, "--on-brand": "#FFFFFF" });
});

test("initials take two words' first letters", () => {
  assert.equal(eventInitials("Karachi Marathon 2027"), "KM");
  assert.equal(eventInitials("lahore 10k"), "LA");
  assert.equal(eventInitials("2027"), "20");
  assert.equal(eventInitials("  "), "?");
  assert.equal(eventInitials("Ölüdeniz Trail Run"), "ÖT");
});

test("public image addresses carry the version and nothing else", () => {
  const event = { id: "6f1c0e4e-1a4b-4c8e-9f2a-0d7a1c2b3e4f", name: "Run", brandPrimaryColor: null };
  assert.equal(publicBrandingSrc({ ...event, hasLogo: false, logoVersion: null }, "logo"), null);
  assert.equal(
    publicBrandingSrc({ ...event, hasCover: true, coverVersion: "0123456789abcdef" }, "cover"),
    `/events/${event.id}/branding/cover?v=0123456789abcdef`,
  );
});

type Node = ReactElement<Record<string, unknown> & { children?: unknown }>;

/** Every element in a tree of plain React elements (components are not called). */
function elements(node: unknown): Node[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!node || typeof node !== "object" || !("props" in node)) return [];
  const element = node as Node;
  return [element, ...elements(element.props.children)];
}

test("fallbacks: brand-colour cover with a pattern, initials tile; alt text", () => {
  const empty = EventCover({ src: null, color: "#F5C400", variant: "preview" }) as Node;
  assert.match(String(empty.props.className), /event-cover-empty/);
  assert.equal((empty.props.style as Record<string, string>)["--brand"], "#F5C400");
  assert.ok(elements(empty).some((el) => el.type === CoursePattern));
  assert.ok(!elements(empty).some((el) => el.type === "img"));

  const photo = elements(EventCover({ src: "/c.jpg", color: null, variant: "preview" })).find((el) => el.type === "img");
  assert.equal(photo?.props.src, "/c.jpg");
  assert.equal(photo?.props.alt, "");

  const initials = EventLogoTile({ src: null, name: "Karachi Marathon", color: null, size: "lg" }) as Node;
  assert.equal(initials.props.children, "KM");
  assert.equal(initials.props["aria-hidden"], "true");
  const logo = elements(EventLogoTile({ src: "/l.png", name: "Karachi Marathon", color: null, size: "lg" })).find((el) => el.type === "img");
  assert.equal(logo?.props.alt, "Karachi Marathon logo");
});

test("logo colours skip white, black, grey and transparent pixels", () => {
  const px = (r: number, g: number, b: number, a = 255, n = 10) => Array.from({ length: n }, () => [r, g, b, a]).flat();
  const pixels = [
    ...px(255, 255, 255, 255, 50),
    ...px(0, 0, 0, 255, 50),
    ...px(128, 128, 128, 255, 50),
    ...px(200, 16, 46, 0, 50),
    ...px(200, 16, 46, 255, 20),
    ...px(29, 78, 216, 255, 10),
  ];
  assert.deepEqual(suggestColors(pixels, 4), ["#C8102E", "#1D4ED8"]);
  // Pale edge tints and colours on a few pixels only are not suggested.
  const edges = [...px(200, 16, 46, 255, 40), ...px(242, 200, 207, 255, 30), ...px(29, 78, 216, 255, 2)];
  assert.deepEqual(suggestColors(edges, 4), ["#C8102E"]);
  assert.deepEqual(suggestColors([], 4), []);
});
