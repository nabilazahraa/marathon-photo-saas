/*
 * Fotosho's social accounts, shown as white marks at the right of the public header (owner
 * request, 22 December 2026). The owner has not given the profile addresses yet ("dont put the
 * links yet, just keep the buttons"): a mark with no `href` shows as a plain picture, not a link.
 * LinkedIn was taken off the header on 29 December 2026 (P6-054); its mark stays for the founders
 * on About.
 * Add each address here when she gives it; the header then links it, opening in a new tab.
 */

export type SocialNetwork = "Instagram" | "Facebook" | "LinkedIn";

export interface SocialLink {
  readonly name: SocialNetwork;
  readonly href?: string;
}

export const SOCIAL_LINKS: readonly SocialLink[] = [{ name: "Instagram" }, { name: "Facebook" }];
