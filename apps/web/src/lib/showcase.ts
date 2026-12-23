import { faceCorners, type FaceCorner, type HeroFace } from "./hero-slides.ts";

/**
 * P6-045: the homepage's "Every frame you are in" section shows one race photo with the hero's
 * detection box on a face and on a bib, and a zoomed crop of each beside it, tied to the photo by
 * a line: found by selfie, and found by bib number. The boxes and labels are an illustration
 * drawn on a stock photo; nothing on the page reads or matches anything.
 *
 * Photo: "Men Running" by RUN 4 FFWPU on Pexels (photo 2567036), cropped. The Pexels licence
 * allows commercial use with no credit, so the photo credits page does not list it.
 */
export const SHOWCASE_PHOTO = {
  src: "/img/home/showcase/two-runners.jpg",
  width: 1500,
  height: 1042,
  alt: "Two runners side by side mid-race, wearing bibs 1190 and 471",
} as const;

export interface ShowcaseFind {
  readonly key: "face" | "bib";
  /** The detection box: centre x, centre y and side, as percentages of the photo's width (y of its height). */
  readonly box: HeroFace;
  /** The zoomed crop: its left and top edge and its side, in photo pixels. */
  readonly zoom: readonly [number, number, number];
  readonly label: string;
  readonly value: string;
  readonly note: string;
}

/** Top to bottom on the photo: the right-hand runner's face, then the bib on his chest. */
export const SHOWCASE_FINDS: readonly ShowcaseFind[] = [
  { key: "face", box: [66.6, 19.39, 17.51], zoom: [874, 77, 250], label: "By selfie", value: "Match", note: "Found from your selfie" },
  { key: "bib", box: [63.1, 74.47, 15.45], zoom: [841, 671, 210], label: "By bib number", value: "471", note: "Read off your chest" },
];

const pct = (n: number) => `${Math.round(n * 100) / 100}%`;

/** The box's two corners on the photo: the hero's bracket geometry (lib/hero-slides.ts). */
export function findCorners(find: ShowcaseFind): [FaceCorner, FaceCorner] {
  return faceCorners(SHOWCASE_PHOTO, find.box);
}

/** Where the line leaves the box: just past its right edge, at its middle; it runs to the photo's right edge. */
export function findLine(find: ShowcaseFind): { left: string; top: string } {
  const [cx, cy, size] = find.box;
  return { left: pct(cx + size / 2 + 1), top: pct(cy) };
}

/** The photo placed inside a square tile so that the zoom's region fills it (percentages of the tile). */
export function zoomStyle(find: ShowcaseFind): { width: string; left: string; top: string } {
  const [x, y, side] = find.zoom;
  return { width: pct((SHOWCASE_PHOTO.width / side) * 100), left: pct((-x / side) * 100), top: pct((-y / side) * 100) };
}
