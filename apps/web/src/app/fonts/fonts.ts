import localFont from "next/font/local";

/*
 * P6-015: the design system's three typefaces (docs/design/approved/design.md), served from
 * this site. Latin subsets from Google Fonts, under the SIL Open Font License 1.1 (the OFL-*.txt
 * files next to them). Nothing is fetched from Google at build time or by visitors.
 */

/** Body text, everywhere. A variable font: weights 400 to 800 come from one file. */
export const albertSans = localFont({
  src: "./albert-sans-latin.woff2",
  weight: "400 800",
  style: "normal",
  display: "swap",
  variable: "--font-albert-sans",
});

/** Display headings: condensed capitals, weight 800 only. */
export const sairaCondensed = localFont({
  src: "./saira-condensed-800-latin.woff2",
  weight: "800",
  style: "normal",
  display: "swap",
  variable: "--font-saira-condensed",
});

/** The wordmark only: italic 800. */
export const urbanist = localFont({
  src: "./urbanist-italic-latin.woff2",
  weight: "800",
  style: "italic",
  display: "swap",
  variable: "--font-urbanist",
});

export const fontVariables = `${albertSans.variable} ${sairaCondensed.variable} ${urbanist.variable}`;
