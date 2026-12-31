/** What the help form and the Help panel show (P6-063). Safe to use in the browser. */
export const SUPPORT_TOPICS = {
  photos: "Finding my photos",
  sign_in: "Signing in",
  payment: "Payment or download",
  privacy: "Privacy or removing a photo",
  other: "Something else",
} as const;
export type SupportTopic = keyof typeof SUPPORT_TOPICS;

export interface HelpFormValues {
  email: string;
  topic: string;
  order: string;
  event: string;
  bib: string;
  message: string;
}

export interface HelpFormState {
  status: "idle" | "invalid" | "failed" | "limited" | "unsure" | "sent";
  errors: { email?: string; topic?: string; message?: string };
  values: HelpFormValues;
}

export const EMPTY_HELP_FORM: HelpFormState = {
  status: "idle",
  errors: {},
  values: { email: "", topic: "", order: "", event: "", bib: "", message: "" },
};

export type HelpFormAction = (state: HelpFormState, form: FormData) => Promise<HelpFormState>;

/** An order the runner can point at; `reference` is what fotosho looks up. */
export interface HelpOrder { reference: string; label: string }

export type HelpPlace = "sign-in" | "gallery" | "orders";

const ANSWERS = {
  code: { q: "No code arrived", a: "Check your spam folder and that you used the email you registered with, then ask for a new code. Codes last 10 minutes." },
  many: { q: "Too many attempts", a: "Sign-in pauses after repeated wrong codes. Try again later." },
  selfie: { q: "What happens to my selfie?", a: "It is deleted within 24 hours." },
  notMe: { q: "A photo isn’t me", a: "Choose “This isn’t me” on the photo and it leaves your gallery." },
  notThere: { q: "My photos aren’t there yet", a: "Photos appear once the organizer has matched and published them, and more can arrive after the race. Check back later, or ask your organizer." },
  paid: { q: "I paid but can’t download", a: "Reload this page first. If the download still isn’t here, send us a message and we’ll look up your order." },
  downloads: { q: "Where are my downloads?", a: "They are on this page, full quality, until the gallery closes." },
} as const;

/** The questions, the topic already chosen and the way back, for the page the runner is on. */
export const HELP_PLACES: Record<HelpPlace, { answers: readonly { q: string; a: string }[]; topic: SupportTopic; back: string }> = {
  "sign-in": { answers: [ANSWERS.code, ANSWERS.many, ANSWERS.selfie], topic: "sign_in", back: "Back to sign-in" },
  gallery: { answers: [ANSWERS.notMe, ANSWERS.notThere, ANSWERS.selfie], topic: "photos", back: "Back to your photos" },
  orders: { answers: [ANSWERS.paid, ANSWERS.downloads], topic: "payment", back: "Back to your orders" },
};
