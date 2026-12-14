/** Response shapes from docs/api/phase-2-runtime.md (camelCase JSON). */

export interface OrganizationMembership {
  organizationId: string;
  organizationName: string;
  role: string;
}

export interface OwnInvitation {
  membershipId: string;
  organizationId: string;
  organizationName: string;
  role: "owner" | "admin" | "billing" | "photographer" | "viewer";
  invitationRevision: number;
}

export interface OrganizerEvent {
  id: string;
  organizationId: string;
  slug: string;
  name: string;
  startsAt: string | null;
  timezoneName: string;
  locationLabel: string | null;
  /** Derived by the API (P5-006); changed only on the gallery-mode page. */
  galleryMode: "free" | "prepaid" | "paid";
  status: string;
  publishedAt: string | null;
  brandPrimaryColor: string | null;
  hasLogo: boolean;
  hasCover: boolean;
}

export interface Page<T> {
  items: T[];
  nextCursor?: string | null;
}

export interface AdminOrganization {
  id: string;
  name: string;
  slug: string;
  status: string;
  createdAt: string;
}

export interface AdminFeeContractView {
  feeContractId: string;
  organizationId: string;
  eventId: string;
  status: string;
}

export interface Member {
  membershipId: string;
  userId: string;
  email: string;
  displayName: string | null;
  role: string;
  status: string;
  createdAt: string;
}

export interface StaffAssignment {
  membershipId: string;
  eventId: string;
  eventRole: string;
  status: string;
}

export interface Checkpoint {
  id: string;
  raceId: string;
  name: string;
  distanceM: number | null;
  sortOrder: number;
  status: string;
}

export interface Race {
  id: string;
  code: string;
  name: string;
  distanceM: number | null;
  sortOrder: number;
  status: string;
  checkpoints: Checkpoint[];
}

export interface ImportBatch {
  id: string;
  eventId: string;
  status: string;
  acceptedCount: number;
  rejectedCount: number;
  /** P4-009: while uploaded, how the file changes the roster (absent after commit). */
  newCount?: number | null;
  updateCount?: number | null;
  emailChangeCount?: number | null;
  signInEndCount?: number | null;
  tooManyChanges?: boolean | null;
  /** Sent back with the commit, which is refused if the roster changed since this preview. */
  impact?: string | null;
  errors: { rowNumber: number; codes: string[] }[];
  preview: {
    rowNumber: number;
    bibNumber: string | null;
    email: string | null;
    displayName: string | null;
    raceCategory: string | null;
    status: string | null;
  }[];
}

export interface Registration {
  id: string;
  bibNumber: string;
  email: string;
  displayName: string | null;
  raceCategory: string | null;
  status: string;
}

export interface Price {
  id: string;
  productKind: string;
  currency: string;
  priceMinor: string;
  createdAt: string;
}

export interface Usage {
  eventId: string;
  acceptedPhotoCount: number;
  registeredParticipantCount: number;
  feeContract: {
    status: string;
    participantTierLimit: number;
    registeredParticipantCount: number;
    fixedFeeMinor: string;
    includedUniquePhotoCount: number;
    perExtraPhotoMinor: string;
    currency: string;
  } | null;
  includedPhotosRemaining: number | null;
  overagePhotoCount: number | null;
  /** P3-013: null when there is no fee contract. */
  allowanceWarning?: "none" | "warning" | "notice" | "exceeded" | null;
  estimatedOverageMinor: string | null;
}

export interface AdminSavedFeeContract {
  feeContractId: string;
  organizationId: string;
  eventId: string;
  participantTierLimit: number;
  registeredParticipantCount: number;
  fixedFeeMinor: string;
  includedUniquePhotoCount: number;
  perExtraPhotoMinor: string;
  currency: string;
  status: "draft" | "accepted" | "billed" | "closed";
  acceptedAt: string | null;
}

export interface PublicEvent {
  id: string;
  slug: string;
  name: string;
  startsAt: string | null;
  timezoneName: string;
  locationLabel: string | null;
  galleryMode: string;
  status: "published";
  publishedAt: string | null;
  brandPrimaryColor: string | null;
  organizerName: string;
  organizerSlug: string;
  /** Event branding (migration 0035). Versions are digests for cache-busting, never keys. */
  hasLogo: boolean;
  hasCover: boolean;
  logoVersion: string | null;
  coverVersion: string | null;
}
