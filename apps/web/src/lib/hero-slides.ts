/*
 * P6-043: the homepage hero's photos (owner request, 22 December 2026). One shows at a time and
 * the next fades in every three seconds; the logo's bracket box marks each face, and a photo with
 * no clear face gets no brackets.
 *
 * Positions are percentages of each photo: a face is [centre x, centre y, box size], the size a
 * percentage of the photo's width, so the box stays square. `focus` places the photo when the
 * hero crops it (as object-position does). On small screens the photo is a square above the text
 * whose lower part fades into ink, so `mobile` gives the photo's width, left and top as
 * percentages of that square's side, placing the faces in the clear band at its top.
 */

export type HeroFace = readonly [cx: number, cy: number, size: number];

export interface HeroSlide {
  readonly src: string;
  readonly width: number;
  readonly height: number;
  readonly focus: readonly [x: number, y: number];
  readonly mobile: { readonly width: number; readonly left: number; readonly top: number };
  readonly faces: readonly HeroFace[];
}

/** How long each photo stays before the next fades in. */
export const HERO_INTERVAL_MS = 3000;

export const HERO_SLIDES: readonly HeroSlide[] = [
  // The Commons runner's stride (credited in the footer). On phones the picture is scaled up so
  // the planted foot sits in the clear band above the text, as before.
  { src: "/img/home/hero-stride.jpg", width: 1600, height: 1050, focus: [0.4, 0.66], mobile: { width: 200, left: -78, top: -60.5 }, faces: [] },
  { src: "/img/home/hero/celebrate.jpg", width: 612, height: 383, focus: [0.5, 0.57], mobile: { width: 130, left: -19, top: -22 }, faces: [[48, 41.6, 14], [20.6, 64.7, 13], [72.5, 56.8, 12], [86.5, 66.3, 12.5]] },
  { src: "/img/home/hero/finish.jpg", width: 612, height: 344, focus: [0.5, 0.33], mobile: { width: 150, left: -10, top: -16.5 }, faces: [[40, 45.7, 9.5]] },
  { src: "/img/home/hero/forest.jpg", width: 612, height: 408, focus: [0.5, 0.54], mobile: { width: 130, left: -21.5, top: -20 }, faces: [[19.3, 38.3, 10.2], [60.4, 34.9, 8.7], [90.8, 62.2, 7.9], [45.1, 66.8, 7.4]] },
  { src: "/img/home/hero/park.jpg", width: 612, height: 408, focus: [0.5, 0.26], mobile: { width: 150, left: 0, top: -8 }, faces: [[10.1, 24.5, 7.6], [20.9, 30.9, 5.3], [34.3, 30.4, 5.9], [41, 24.8, 7.6], [54.2, 30.7, 5], [59.2, 38.2, 3.8]] },
  { src: "/img/home/hero/crowd.jpg", width: 612, height: 408, focus: [0.5, 0.5], mobile: { width: 150, left: -25, top: -30 }, faces: [] },
];

export interface FaceMark {
  readonly corner: "tl" | "br";
  readonly left: string;
  readonly top: string;
  readonly width: string;
}

/** The bracket share of a face box's side. */
const BRACKET = 0.42;

const pct = (n: number) => `${Math.round(n * 100) / 100}%`;

/** The two corners of the logo's box around each face: paper top left, lime bottom right. */
export function faceMarks(slide: HeroSlide): FaceMark[] {
  const ratio = slide.width / slide.height;
  return slide.faces.flatMap(([cx, cy, size]) => {
    const boxHeight = size * ratio;
    const left = cx - size / 2;
    const top = cy - boxHeight / 2;
    const bracket = size * BRACKET;
    return [
      { corner: "tl" as const, left: pct(left), top: pct(top), width: pct(bracket) },
      { corner: "br" as const, left: pct(left + size - bracket), top: pct(top + boxHeight - bracket * ratio), width: pct(bracket) },
    ];
  });
}
