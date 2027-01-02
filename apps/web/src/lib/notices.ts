import { ApiError } from "./api-client.ts";
import { FormError } from "./forms.ts";

/**
 * Flash messages travel as fixed codes in the URL (`?notice=` / `?error=`), never as free
 * text, so nothing user-supplied or API-supplied is reflected into the page.
 */
export const NOTICES = {
  saved: "Saved.",
  created: "Created.",
  invited: "Invitation recorded. Staff must sign in and explicitly accept it before receiving access.",
  invitation_accepted: "Invitation accepted.",
  status_changed: "Status updated.",
  uploaded: "Uploaded.",
  branding_uploaded: "Uploaded. Runners see it once fotosho has checked it.",
  approval_approved: "Approved. Runners can see it on fotosho now.",
  approval_approved_no_email: "Approved. Runners can see it on fotosho now, but the email to the owner could not be sent.",
  approval_rejected: "Rejected. The owner has been emailed the reason.",
  approval_rejected_no_email: "Rejected, but the email to the owner could not be sent. They see the reason in their dashboard.",
  event_hidden: "Event hidden. Runners can’t open it until you show it again.",
  event_shown: "Event shown again.",
  branding_removed: "Removed. Runners no longer see it.",
  import_validated: "File validated. Review the preview, then import or discard.",
  import_failed: "The file has errors. Nothing was imported; see the report below.",
  committed: "Roster imported. New runners were added and runners already on the roster were updated.",
  runner_added: "Runner added to the roster.",
  discarded: "Import discarded.",
  signed_out: "You are signed out.",
  signin_unavailable:
    "Staff sign-in is unavailable. Ask the operator to check the authentication configuration.",
  signin_failed: "Sign-in did not work. Check your email and password and try again.",
  password_rejected:
    "That password cannot be used. Use at least 8 characters with an uppercase letter, a lowercase letter, a number and a symbol.",
  passwords_differ: "The two passwords did not match. Enter them again.",
  new_password_ended: "That step timed out. Sign in again with your temporary password to choose a new one.",
  new_password_saved: "Your new password was saved, but sign-in did not complete. Sign in with your new password.",
  step_ended: "That step has ended. Start again.",
  reset_code_rejected: "That code did not work. Check it and try again, or ask for a new code.",
  reset_failed: "That password reset has ended. Ask for a new code.",
  reset_unavailable: "Password reset is not available right now. Try again later.",
  password_reset: "Password changed. Sign in with your new password.",
  session_ended: "Your session has ended. Sign in again.",
  publication_saved: "Publication status updated.",
  photos_deleted: "Photos deleted. They are gone everywhere now; their files are removed by the clean-up.",
  photos_deleted_more_remain: "A round of photos was deleted, but more remain. Run Delete every photo again to finish.",
  photos_published: "Photos published. Runners matched to them can see them now.",
  photos_hidden: "Photos hidden. Runners don’t see them now.",
  photos_in_review: "Photos moved to review. Runners don’t see them now.",
  match_reviewed: "Match review saved.",
  // P6-027 (round 23): what each review choice did. The runner's page names the runner.
  match_approved: "Approved. The runner sees the photo once it is published.",
  match_rejected: "Rejected. The runner doesn’t see the photo.",
  match_undone: "Undone. The photo is back to how matching left it.",
  email_changed:
    "Email corrected. The runner's open sign-in codes were cancelled and they were signed out; new codes go to the corrected email. Any face search consent and enrolled face were cleared, and photos found by face are hidden until the runner enrols again.",
  face_none: "This runner has no enrolled face to clear. Nothing changed.",
  face_cleared:
    "Enrolled face cleared. It no longer works for face search, the cleanup job deletes the stored face, and the runner can enrol a new selfie. Their consent and photos already found stay.",
  face_search_off: "Face search is off. This event's face data is being deleted.",
  upload_window_opened: "Upload window opened. Uploads can start now.",
  upload_window_closed: "Upload window closed. Nobody can start or finish an upload until it is opened again.",
  bib_corrected: "Bib fixed. The photo moves to the runner with that bib once its matches are re-checked, in a few minutes.",
  retry_queued: "Retry queued. The cleanup job is pending again.",
  retry_unchanged: "That job was already pending; nothing changed.",
  selling_on: "Selling is on. Runners' payments are collected in the platform's account and added to your balance.",
  selling_off: "Selling is off. Runners can no longer start new purchases for this event.",
  currency_changed: "Prices saved. Selling is on in the new currency.",
  coupon_created: "Coupon created.",
  coupon_on: "Coupon turned on. Runners can use it again.",
  coupon_off: "Coupon turned off. Runners can no longer use it; orders already placed keep their discount.",
  refund_requested: "Refund requested. The order and the runner's access change once the payment provider confirms it.",
  payout_recorded: "Payout recorded. The organizer's balance is reduced by this amount.",
  photo_emails_on: "Saved. Organizers can email runners that their photos are ready, up to this many a day.",
  photo_emails_off: "Photo emails are off. No more go out until you set a number.",
  next_refund_declined: "The payment simulation will decline the next refund request.",
  next_refund_approved: "The payment simulation will approve the next refund request.",
} as const;

export const ERRORS = {
  invalid: "Some values are invalid. Check the form and try again.",
  price_missing: "Enter a price for each product you sell, or untick the ones you don't.",
  price_format: "Enter prices as plain amounts, like 500 or 1250.50.",
  price_too_large: "That price is too large. Prices can be at most 10,000,000.",
  prices_saved_selling_off:
    "Prices were saved in the new currency, but selling could not be turned back on. Turn it on from the Sales page.",
  currency_switch_unavailable:
    "Selling can't switch to a new currency on this server because payments are not set up. Turn selling off on the Sales page, then save your prices.",
  prices_unsaved_selling_off:
    "Prices were not saved, and selling could not be turned back on. Turn it on from the Sales page, then try again.",
  forbidden: "You don't have permission to do that.",
  not_found: "Not found, or not available to you.",
  conflict: "That conflicts with existing data (for example a duplicate web address name, code or email).",
  transition: "That status change is not allowed from the current status.",
  admin_event_conflict: "This event changed since you opened it. Reload the page, review the current details and try again.",
  approval_changed: "Nothing was decided: the organizer changed it, or it was already decided. Check what is waiting now.",
  approval_reason: "Pick a reason before you reject.",
  approval_note: "The note is too long. Use at most 500 characters.",
  too_large: "The file is too large.",
  roster_too_large: "The file is over 5 MB. Split it into smaller files and check each one.",
  unsupported: "That file type is not supported.",
  image_too_large: "That image is over 2 MB. Choose a smaller image, or save it at a smaller size and try again.",
  image_type: "Choose a PNG, JPEG or WebP image.",
  image_unreadable:
    "That image could not be read. It may be damaged, animated or over 16 megapixels. Save it again as a PNG, JPEG or WebP and try again.",
  unavailable: "This feature is not available right now.",
  failed: "Something went wrong. Try again.",
  stale: "That item changed since the page loaded, or is not ready. Refresh and try again.",
  publish_refused:
    "Nothing was published. One of the photos wasn’t ready, or changed since the page loaded. Refresh and try again.",
  nothing_ready: "Nothing was published: none of the ticked photos has a preview yet.",
  // P6-027 (round 23): every refusal of a match review or bib fix (409) is this one message.
  review_conflict:
    "That photo or its reading changed since the page loaded, or the reading is already approved for another runner. Refresh and try again.",
  bib_no_runner: "No single active runner has that bib. Check the number, or the roster.",
  bib_rules: "That bib doesn’t follow this event’s bib rules.",
  retry_refused: "That job cannot be retried now. Refresh the list to see its current state.",
  coupon_code_taken: "That code is already used by another coupon for this event. Choose another code.",
  refund_refused:
    "That refund could not be requested. The order may have changed (lines already refunded or a refund still waiting), a coupon order can only be refunded in full, or payments are not available right now. Refresh the order and try again.",
  selling_refused:
    "Selling could not be turned on. Payments may not be set up on this server yet, or the event's prices are in another currency: change the currency on the Prices page.",
  bib_taken:
    "That bib or email is already on the roster. Each runner needs their own email. Search for it below to correct the email, or re-import the CSV to update that runner.",
  import_conflict:
    "This file was not imported: it was already finished, or the roster changed since the check. Review the check below again before importing.",
  simulation_refused: "The payment simulation did not accept that. It may not be running on this stack.",
  payout_refused:
    "That payout was refused. It may be more than the amount available (balance minus pending refunds); refresh and check.",
  gallery_mode_pick: "Choose the mode first, then press its Switch button.",
} as const;

export type NoticeCode = keyof typeof NOTICES;
export type ErrorCode = keyof typeof ERRORS;

export function errorCodeFor(error: unknown, conflict: ErrorCode = "conflict"): ErrorCode {
  if (error instanceof FormError) return error.code !== undefined && Object.hasOwn(ERRORS, error.code) ? (error.code as ErrorCode) : "invalid";
  if (!(error instanceof ApiError)) return "failed";
  switch (error.status) {
    case 400:
    case 422:
      return "invalid";
    case 403:
      return "forbidden";
    case 404:
      return "not_found";
    case 409:
      return conflict;
    case 413:
      return "too_large";
    case 415:
      return "unsupported";
    case 503:
      return "unavailable";
    default:
      return "failed";
  }
}

function pick(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

export function readFlash(params: Record<string, string | string[] | undefined>): {
  notice: string | null;
  error: string | null;
} {
  const notice = pick(params.notice);
  const error = pick(params.error);
  return {
    notice: notice && Object.hasOwn(NOTICES, notice) ? NOTICES[notice as NoticeCode] : null,
    error: error && Object.hasOwn(ERRORS, error) ? ERRORS[error as ErrorCode] : null,
  };
}

export function withFlash(path: string, flash: { notice?: NoticeCode; error?: ErrorCode }): string {
  const params = new URLSearchParams();
  if (flash.notice) params.set("notice", flash.notice);
  if (flash.error) params.set("error", flash.error);
  const query = params.toString();
  // Keep a #fragment (scroll target) after the query string.
  const hashAt = path.indexOf("#");
  const base = hashAt === -1 ? path : path.slice(0, hashAt);
  const hash = hashAt === -1 ? "" : path.slice(hashAt);
  return query ? `${base}${base.includes("?") ? "&" : "?"}${query}${hash}` : path;
}
