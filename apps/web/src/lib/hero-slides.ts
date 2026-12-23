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
  // The Commons runner's stride (credited on /photo-credits). On phones the picture is scaled up so
  // the planted foot sits in the clear band above the text, as before.
  { src: "/img/home/hero-stride.jpg", width: 1600, height: 1050, focus: [0.4, 0.66], mobile: { width: 200, left: -78, top: -60.5 }, faces: [] },
  // The rest are free photos from Unsplash (Unsplash License: commercial use allowed, no credit
  // required), cut to 1600 px wide. Leviosa Hou, unsplash.com/photos/kt6GAISxHzk
  { src: "/img/home/hero/finish-vancouver.jpg", width: 1600, height: 900, focus: [0.5, 1], mobile: { width: 200, left: -60, top: -58 }, faces: [[43.8, 72.8, 7.5], [90.8, 82.6, 4.1]] },
  // Sawyer Griffin, unsplash.com/photos/7MirWRrL-9Y
  { src: "/img/home/hero/finish-flag.jpg", width: 1600, height: 1100, focus: [0.5, 0.5], mobile: { width: 130, left: -15, top: -23 }, faces: [[50, 52.3, 10.6]] },
  // Cecep Rahmat, unsplash.com/photos/H3YvH_LALTc
  { src: "/img/home/hero/group-jakarta.jpg", width: 1600, height: 1066, focus: [0.5, 0.3], mobile: { width: 150, left: -20, top: -8 }, faces: [[18.1, 35.9, 5.3], [26.8, 36.6, 5.9], [48.3, 30.3, 6.2], [63.5, 36.6, 6.2], [69.2, 36.6, 5.6]] },
  // Miguel A Amutio, unsplash.com/photos/WivYzpzTJEQ
  { src: "/img/home/hero/runners-toward.jpg", width: 1600, height: 937, focus: [0.5, 0.6], mobile: { width: 150, left: -25, top: -34 }, faces: [[41.1, 67.2, 5.3], [52.8, 69.4, 5.3], [67.2, 55.8, 5], [84.8, 59.4, 5]] },
  // Daniel Stiel, unsplash.com/photos/fW-drUfhcwc
  { src: "/img/home/hero/runners-above.jpg", width: 1600, height: 1050, focus: [0.5, 0.8], mobile: { width: 200, left: -30, top: -66 }, faces: [[24.5, 74, 3.3], [37.9, 76.6, 3.1], [50.7, 76, 3.1], [61.8, 77.3, 3.1], [44.9, 60.4, 2.8], [32.3, 55.9, 2.8], [53.7, 62, 2.8], [23.4, 67.7, 2.8], [81.5, 83.5, 2.9]] },
];

/**
 * On phones the photo is a square above the text (home.css, below 60rem): it is clear from 10%
 * to 34% of its height and mostly ink by 46%. A face's brackets show there only if its whole box
 * lies in that band; the rest are drawn on wider screens alone.
 */
export const PHONE_BAND = { top: 10, bottom: 38, left: 2, right: 98 } as const;

/** A face's box in the phone square, as percentages of the square's side. */
export function phoneBox(slide: HeroSlide, [cx, cy, size]: HeroFace) {
  const { width, left, top } = slide.mobile;
  const height = width / (slide.width / slide.height);
  const side = (size / 100) * width;
  const x = left + (cx / 100) * width - side / 2;
  const y = top + (cy / 100) * height - side / 2;
  return { left: x, top: y, right: x + side, bottom: y + side };
}

export function onPhone(slide: HeroSlide, face: HeroFace): boolean {
  const box = phoneBox(slide, face);
  const band = PHONE_BAND;
  return box.left >= band.left && box.right <= band.right && box.top >= band.top && box.bottom <= band.bottom;
}

export interface FaceMark {
  readonly corner: "tl" | "br";
  readonly left: string;
  readonly top: string;
  readonly width: string;
  /** False when the face falls outside the clear band of the phone layout. */
  readonly phone: boolean;
}

/** The bracket share of a face box's side. */
const BRACKET = 0.42;

const pct = (n: number) => `${Math.round(n * 100) / 100}%`;

/** A bracket corner placed in percentages of its photo. */
export type FaceCorner = Omit<FaceMark, "phone">;

/** The two corners of the logo's box around one face: paper top left, lime bottom right. */
export function faceCorners(photo: { readonly width: number; readonly height: number }, [cx, cy, size]: HeroFace): [FaceCorner, FaceCorner] {
  const ratio = photo.width / photo.height;
  const boxHeight = size * ratio;
  const left = cx - size / 2;
  const top = cy - boxHeight / 2;
  const bracket = size * BRACKET;
  return [
    { corner: "tl", left: pct(left), top: pct(top), width: pct(bracket) },
    { corner: "br", left: pct(left + size - bracket), top: pct(top + boxHeight - bracket * ratio), width: pct(bracket) },
  ];
}

/** Every face's corners on a hero slide, each saying whether it shows on phones. */
export function faceMarks(slide: HeroSlide): FaceMark[] {
  return slide.faces.flatMap((face) => {
    const phone = onPhone(slide, face);
    return faceCorners(slide, face).map((corner) => ({ ...corner, phone }));
  });
}

/**
 * P6-044: the organizer panel under the homepage ("Bring your race to fotosho") shows the hero's
 * last photo behind its heading, in the same ink duotone, with brackets on the faces in the clear
 * band between the heading and the buttons. home.css sizes the photo from the panel's width and
 * hangs it from the buttons, so these faces sit in that band at every width: `band` is the part
 * of the photo's height left clear, and every box lies inside it.
 */
export const COURSE_PHOTO = {
  src: "/img/home/hero/runners-above.jpg",
  width: 1600,
  height: 1050,
  band: [48, 80],
  faces: [[24.5, 74, 3.3], [37.9, 76.6, 3.1], [50.7, 76, 3.1], [61.8, 77.3, 3.1], [44.9, 60.4, 2.8], [32.3, 55.9, 2.8], [53.7, 62, 2.8], [23.4, 67.7, 2.8], [21.4, 56.3, 2.8], [40, 54.4, 2.6], [50.3, 53.1, 2.6], [55.9, 50.4, 2.6]],
} as const satisfies { src: string; width: number; height: number; band: readonly [number, number]; faces: readonly HeroFace[] };
