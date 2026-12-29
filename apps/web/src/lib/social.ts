/*
 * Fotosho's social accounts, shown as white marks at the right of the public header (owner
 * request, 22 December 2026). The profile addresses came on 29 December 2026 (P6-057); the header
 * links each one, opening in a new tab. A mark with no `href` shows as a plain picture, not a link.
 * LinkedIn was taken off the header on 29 December 2026 (P6-055); its mark stays for the founders
 * on About.
 */

export type SocialNetwork = "Instagram" | "Facebook" | "LinkedIn";

export interface SocialLink {
  readonly name: SocialNetwork;
  readonly href?: string;
}

export const SOCIAL_LINKS: readonly SocialLink[] = [
  { name: "Instagram", href: "https://www.instagram.com/fotosho.co/" },
  { name: "Facebook", href: "https://www.facebook.com/people/Fotosho/61597536489657/" },
];
