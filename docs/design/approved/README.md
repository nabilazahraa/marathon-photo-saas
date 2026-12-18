# Approved page designs

The owner's approved designs for the fotosho web app, copied here in P6-015 so that later tasks do
not depend on a temporary folder. Implement only from what is in this folder.

- **Source.** The design canvas "Fotosho logo redesign" (artifact `f2d783d4-2b53-4b45-a7f0-fde8b0b31f95`),
  page 3 (`page-795x98`), at version `1797428341-8fbf` (16 December 2026). Only page 3 holds
  approved boards: the owner adds a board there after approving it. Pages 1 and 2 are design work
  in progress and are not copied. Re-read page 3 at the start of each task, because a newer
  approved board there replaces the copy here.
- **The locked system.** `design.md` (the rules), `tokens.css` (the source of truth for values),
  `base.css` and `site.css`. The web app carries them in `apps/web/src/app/system.css`.
- **Boards.** `boards/*.dc.html` are the page 3 boards exactly as the canvas serves them, with
  their CSS inlined. Their pictures point at the canvas's own storage (`/_blob/...`) and they load
  the canvas runtime, so they do not render on their own. Use them to read the markup and CSS.
  `page-3-notes.md` has the title and the green note for each board: what the design is, its
  placeholders, and wording that differs from the live app.
- **Page files.** The same designs as plain HTML that open in a browser from this folder:
  `index.html` + `site.css` (round 11 homepage), `signin*.html` + `signin.css` (rounds 12 and
  12b), `dashboard*.html` + `dashboard.css` (rounds 13 to 13c), `event*.html` + `event.css`
  (rounds 14 to 14c). The homepage board was checked against `index.html` and `site.css`: same
  CSS, same markup apart from image addresses.

| Board (page 3) | Round | App route | Task |
| --- | --- | --- | --- |
| Homepage4-hpri | 11 | `apps/web/src/app/page.tsx` | P6-015 |
| StaffSignIn-24z8, StaffSignInFlow-i4qv | 12, 12b | `apps/web/src/app/login` | P6-016 |
| StaffDashboard-yio9, StaffDashboardEmpty-aaar, StaffDashboardStates-dafh | 13, 13b, 13c | `apps/web/src/app/dashboard/o/[orgId]/(org)` | P6-017 |
| EventPageSignedOut-3f1v, EventPageGallery-7q1a, EventPageStates-ilmc | 14, 14b, 14c | `apps/web/src/app/events/[eventId]` | P6-018 |
| StaffEventOverview-0srm, StaffEventOverviewDraft-cotp, StaffEventOverviewStates-d9i6 | 15, 15b, 15c | `apps/web/src/app/dashboard/o/[orgId]/events/[eventId]` | P6-019 |

## Round 15 for P6-019 (resolved)

The owner's brief named round 16 for the event overview, while page 3 then held only round 15.
On 16 December 2026 the owner chose round 15 (15, 15b, 15c), which P6-019 builds from the boards
above. Round 16 (16, 16b, 16c) has since appeared on page 3 too; it belongs to no slice yet, and
its page files (`event-admin*.html`, `event-admin.css`) are not copied here.

## Round 16 replaces round 15 (P6-020)

On 17 December 2026 the owner rejected round 15 and approved round 16 as the event overview,
with her 20% fee update (the "Plan and usage" panel becomes "Fotosho’s fee", the "included
photos left" card goes, and the sidebar says "Prices and fees"). P6-020 builds it. The page-3
copies are `boards/StaffEventOverview2-dcup`, `StaffEventOverview2Draft-z1iu` and
`StaffEventOverview2States-t2v9`; the fee versions (canvas version 1797511153-3f41) are the
matching `*-fee.dc.html` files. Dashed "New" tags on the boards mark what the app does not do or
say yet; they are never shipped.

Page 3 now holds rounds 11 to 34, all locked by the owner. The locked pages' HTML and CSS
(`pages/`) and the scripts that generated them (`generators/gen_*.py`) are copied here from the
design scratchpad, and `pages/design.md` holds the written system and a note for each locked page.
`gen_ea2.py` and `gen_library.py` still hold the old plan panel and plan warnings; the fee
versions of the boards are the source for those parts.

## Round 19: Roster (P6-023)

The roster page (`apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/roster/`) is built from
the page-3 boards StaffEventRoster-12yi, StaffEventRosterCheck-8q7c, StaffEventRosterFailed-ggex
and StaffEventRosterStates-n380 (repo copies `pages/roster*.html`, `roster.css`). The page's CSS
is `roster.css` beside it (`hm-ros-` classes); the words and states are pure functions in
`apps/web/src/lib/roster.ts`, including the wording for every import problem code (a code the
page does not know is shown as itself). The board's runner total ("2,340 runners") is left out:
the API has no roster count. "Already up to date" is the accepted rows less the new and changed
ones the API counts. The board has no New tags.

## Round 17: Details and branding (P6-021)

P6-021 builds the event's "Details and branding" tabs from `boards/StaffEventDetails-ia2j`,
`StaffEventBranding-5zs6` and `StaffEventDetailsStates-eg2d` (17, 17b, 17c; page 3 at version
1797523956-2e80) into `apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/details`, with its
own `details.css` (hm-det- classes). The plain copies are `pages/details*.html` and `details.css`.
With the owner's decisions: the web address name stays; with no brand colour saved the default is
the fotosho indigo #151447 ("Use fotosho indigo"); the brand colour is never put on the runner's
"Email me a code" button, so the preview draws that button in lime and the readability check's
sample shows the event name. Runner pages have not drawn the saved colour since P6-018, so the
drawings of runner pages (preview, event card) show what those pages really draw, without the
colour, and the colour step says runner pages don't show it yet (review round 1). That open
question is recorded in `tasks/P6-021.yaml`.

## Placeholders and photographs

Sample events, organizers, names, figures, bibs and prices on the boards are placeholders. Never
ship them. The photographs in `img/` are Creative Commons stand-ins from Wikimedia Commons:

- `riverside.jpg`: gadl, *Runners along the Seine in the 2007 Paris Marathon*, CC BY-SA 2.0
- `bridge.jpg`: DanHuddleston, *2021 London Marathon*, CC BY-SA 4.0
- `old-town.jpg`: Richard Smith, *Chicago 2005 marathon start*, CC BY 2.0
- `night-run.jpg`: Petar Milošević, *Human running gait: terminal swing to heel strike*, CC BY-SA 4.0
- `bib-6331.jpg`: Marie-Lan Nguyen, *David Bizet, Marathon de Paris 2014*, CC BY 3.0

The round 11 hero photo (`img/hero-stride.jpg`, which `index.html` refers to) is the owner's
unlicensed 612 px stock preview, so it is not copied. On 16 December 2026 the owner chose to use
a free, credited photo until that licence is in place. The app's hero uses `night-run.jpg`
(Petar Milošević) instead, and the homepage footer credits it.

## Round 20: event Staff (P6-024)

P6-024 builds the event Staff page from `boards/StaffEventStaff-9f9j` and
`boards/StaffEventStaffStates-8q4a` (page-3 copies at canvas version 1797523956-2e80; the page
files are `pages/staff.html`, `pages/staff-states.html` and `pages/staff.css`). The app's version
is `apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/staff/` (page and `staff.css`, with
`hm-staff-` classes) and `apps/web/src/lib/event-staff.ts`, which works out 'Who can do what here'
from the API's rules. As the owner decided: no event-role select (photographers are added as
photographers, everyone else as viewer, which gives the same access as manager or editor), an
add picker grouped by what adding someone allows, Remove confirmed in the page, and no 'not on
this event' or 'always on every event' sections. The event layout keeps drawing the breadcrumb and
the "Staff" heading; the page starts with the lede and Invite someone. The boards carry no New
tags. Names and emails on the boards are placeholders.

## Round 18 for P6-022 (races and checkpoints)

P6-022 builds `StaffEventRaces-pj22`, `StaffEventRacesEdit-0thn` and `StaffEventRacesStates-ed5i`
(`pages/races*.html`, `races.css`) into `apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/races`.
The course is drawn by `courseOf` (shared with the overview), which gained the two-row labels for
close checkpoints. New checkpoints are saved at the end of the race's list, as the owner decided.
The two states-board proposals (the code clash line and our pattern wording) are built as typing
checks; the API still checks both.

## Round 22: Photo library (P6-026)

P6-026 builds the round 22 photo library from the page-3 boards `StaffEventLibrary-xnrc`,
`StaffEventLibraryPublish-e0ec` and `StaffEventLibraryStates-0q4l`, read with the owner's fee
versions (the unsuffixed `StaffEventLibrary*` boards), so the page has no plan line and no plan or
allowance warnings. Owner decisions for the round: 48 photos a page; Publish counts only photos
whose thumbnail came back and waits for a refresh when previews failed to load; no Failed tab.
The dialogs' consequences for runners were checked against the gallery, download, deletion and
purge code. The event layout keeps its breadcrumb and heading; the page adds the lede and the
Upload photos link under them. `gen_library.py` still writes the old plan line and warnings.

## Round 21: Upload (P6-025)

`StaffEventUpload-yusr`, `StaffEventUploadDone-hmsu` and `StaffEventUploadStates-c8cm` (page
files `pages/upload*.html`, `upload.css`, `generators/gen_upload.py`) are built into
`apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/upload` by P6-025. The page body is
`components/UploadView.tsx`, a view of the upload engine's state that `UploadPanel.tsx` builds;
the wording lives in `lib/upload-page.ts`, and the CSS (`upload.css`, `hm-up-` classes) follows
the board CSS. The upload engine's protocol and checks are unchanged. The boards carry no New
tags. Left out: the finished batch's time (the API returns none). Earlier batches show
'Moved here <time>' from this browser's own note, and counts only.

## Round 26 for P6-030 (sales and refunds)

P6-030 builds `boards/StaffEventSales-fh4i`, `StaffEventSalesOrder-dvec` and
`StaffEventSalesStates-8xec` (page-3 copies at canvas version 1797523956-2e80; the page files are
`pages/sales*.html` and `pages/sales.css`) into
`apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/sales/` (the page, `orders/[orderId]/`,
`SalesFigures.tsx` and `sales.css`, with `hm-sales-` classes). The figures are the API's own:
the ledger runs from what runners paid to net sales, and the 20% rule is said in words, as on the
round 16 overview. The boards' New items that need figures the API does not work out (fotosho's
20% and "Yours" in the ledger, "Yours so far, after 20%" in the strip, the refund's balance after
the fee) are not built; the refund confirmation states the balance as the code changes it today
(down by the whole refund once the provider confirms it, held back from payouts until then). The
event layout keeps the breadcrumb and the "Sales and refunds" heading on both pages.

## Round 31: public Organizers, About and Privacy (P6-035)

P6-035 builds `boards/` page-3 copies `PublicOrganizers-yqp5`, `PublicAbout-s57w` and
`PublicPrivacy-aa3k` (the page files are `pages/organizers.html`, `about.html`, `privacy.html` and
`public.css`) into `apps/web/src/app/organizers`, `about` and `privacy`, with `hm-pub-` classes in
`apps/web/src/app/public.css`. The routes are unchanged; the public header marks the current page.
The privacy policy keeps the app's approved text word for word in closed rows (the board's copy
differs only in writing 'fotosho' in lower case and in curly apostrophes). The 20% shows only in
the Organizers fee section and About's 'Fair to organizers'; Free and Prepaid read 'still being
decided'. The New tags are not shipped. The Organizers hero reuses the sign-in start-line photo;
About adds a greyscale copy of `riverside.jpg` in `apps/web/public/img/public/`.

## Round 32: public Photo discovery, Terms and Contact (P6-036)

P6-036 builds `boards/` page-3 copies `PublicPhotoDiscovery-koe8`, `PublicTerms-8her` and
`PublicContact-mwqk` (the page files are `pages/photo-discovery.html`, `terms.html`, `contact.html`
and `help.css`) into `apps/web/src/app/photo-discovery`, `terms` and `contact`, on round 31's
`public.css` with `hm-help-` classes in `apps/web/src/app/help.css`. The routes are unchanged; the
footer marks the current page. The terms keep the app's approved text word for word (the board
differs only in a curly apostrophe). Contact stays an email link and WhatsApp, with no form. Photo
discovery reuses the homepage's bib photo; two step lines add 'Published' and 'where it’s turned
on' so they match what the code does.

## Round 27: event Coupons (P6-031)

P6-031 builds `boards/StaffEventCoupons-p0e8`, `boards/StaffEventCouponsNew-7x7g` and
`boards/StaffEventCouponsStates-l2dm` (page-3 copies at canvas version 1797523956-2e80; the page
files are `pages/coupons.html`, `pages/coupons-new.html`, `pages/coupons-states.html` and
`pages/coupons.css`, from `generators/gen_coupons.py`) into
`apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/coupons/` (page, `NewCoupon.tsx`,
`coupons.css` with `hm-cp-` classes) and `apps/web/src/lib/coupons.ts`. The strip's counts come
from the coupon list; whether coupons work now follows the API's checks (a Paid gallery, a live
event, selling on). The money preview shows only what the runner pays, with the API's rounding
(the discount rounds down); fotosho's 20% and 'You get' are not worked out, because the fee code
has not changed and its rounding is undecided. Not built: the 'Sales with it' column (no API
for it), the field-level messages and the loading skeleton. Names, codes and amounts on the
boards are placeholders.

## Round 24, Prices and fees (P6-028)

Boards: `boards/StaffEventPricing-ar9j`, `StaffEventPricingOver-16ad` and
`StaffEventPricingStates-l61r` (page 3, canvas version 1797523956-2e80); page copies
`pages/pricing*.html` and `pricing.css` (`generators/gen_pricing.py`). App route:
`apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/pricing` (owners, admins and assigned
billing members). The fee contract panel (plan, included photos, photo counting) is gone, as the
owner's 17 December 2026 fee decision replaced it; the fee-contract API is untouched. Fotosho's
20% is shown as words only, because the API still runs the old fee contracts and the fee's
rounding, and whether Free and Prepaid galleries carry one, are open. So the board's "You get PKR
400 a sale, after 20%", "PKR 400 You get from each photo", "Fotosho's fee, 20%" and "Yours" rows
are not built, and no "80% is yours" share is promised (today the organizer balance is credited
with the full net sales and the fee contracts are invoiced separately). The strip's second cell
reads "20%, Fotosho's fee, of what each runner pays, after coupons", as the round 16 overview does;
the rate and "No other charges" appear in a Paid gallery only. The sales so far show paid by
runners, refunded and net sales from the sales summary. Thousands-comma money is built; field-level price errors are not (the app's page-level
messages stay).

## Round 23: Bib match review (P6-027)

P6-027 builds `StaffEventReview-n46m`, `StaffEventReviewRunner-2sgk` and
`StaffEventReviewStates-sb6b` (repo copies `pages/review*.html`, `review.css`) into
`apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/review/` (classes `hm-rv-`, in
`review/review.css`). Owners and admins only. The page follows the API's rules: a bib read on a
person and a face match reach the runner without review; a number read off a person waits.
Differences from the board: the event layout keeps the breadcrumb and heading, so the runner's
name is a level-2 heading; the board's "her"/"she" become the runner's first name or "the
runner"; tiles say "Found by bib" (the API does not say whether a shown bib match was read on the
person); the large preview opens in a new tab through the existing staff preview route.

## Round 25 for P6-029 (gallery mode)

P6-029 builds `boards/StaffEventGallery-5c7v`, `boards/StaffEventGallerySwitch-q4qo` and
`boards/StaffEventGalleryStates-5vtv` (page-3 copies at canvas version 1797523956-2e80; the page
files are `pages/gallery.html`, `pages/gallery-switch.html`, `pages/gallery-states.html` and
`pages/gallery.css`) into `apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/gallery-mode/`
(page and `gallery-mode.css`, with `hm-gm-` classes) and `apps/web/src/lib/gallery-mode.ts`, which
holds every line about what a switch changes, each checked against the API first. There is no save
button until another mode is picked; the picked mode's 'Switching from X to Y' panel is shown by
CSS, so the page needs no script. Differences from the boards: Free and Prepaid say how they are
charged is still to be decided (not 'no fee'); Prepaid's catch is 'no runner can buy photos or get
them free'; the 'keep them' lines carry no count; 'what runners see' uses the gallery's wording
today. The boards carry no New tags. Counts, names and prices on the boards are placeholders.

## Round 29: Staff and invitations (P6-033)

P6-033 builds the organization's Staff and invitations page from the page-3 boards
`StaffOrgTeam-crh2`, `StaffOrgTeamChange-jnxb` and `StaffOrgTeamStates-knmd` (the page files are
`pages/orgstaff.html`, `pages/orgstaff-change.html`, `pages/orgstaff-states.html` and
`pages/orgstaff.css`). The app's version is `apps/web/src/app/dashboard/o/[orgId]/(org)/members/`
(page, `StaffRows.tsx` for the role editor's open and close, and `members.css` with `hm-os-`
classes) and `apps/web/src/lib/org-staff.ts`. Every change the page offers follows the API's
rules: admins see 'Only an owner can change this' on owner and admin rows and invitations,
Change role appears only when another role can be chosen, and Invite again only for removed
people the API would let this person invite. Built from the New items: the why-not rows (from
roles only), the role editor's consequence line, the in-page confirmations and the page's own
conflict wording, and Invite again filling the form. Not built (they need API data the page
doesn't have): event counts and 'No events yet', the 'You' tag and 'Can't change yourself' on your
own row, the invite date on the invitation path, and the email field message.

## Round 30: organization Payouts (P6-034)

`StaffOrgPayouts-lp90`, `StaffOrgPayoutsTwo-yzya` and `StaffOrgPayoutsStates-zmvs` (page files
`pages/payouts*.html`, `payouts.css`, `generators/gen_payouts.py`) are built into
`apps/web/src/app/dashboard/o/[orgId]/(org)/payouts` by P6-034, display only. Every figure is
one the API returns, in its own currency (`lib/org-payouts.ts` formats them; `hm-po-` classes in
`payouts.css`). Every 20% line is left out: the code still invoices photo fees separately, so
the page says so. Also not built: 'Can be paid now', net sales, the fee share of the bar (the bar
shows paid out and still owed only) and the By event table (the API returns no per-event
figures). No lime: nothing on the page is an action.

## Round 31: public Organizers, About and Privacy (P6-035)

P6-035 builds `boards/` page-3 copies `PublicOrganizers-yqp5`, `PublicAbout-s57w` and
`PublicPrivacy-aa3k` (the page files are `pages/organizers.html`, `about.html`, `privacy.html` and
`public.css`) into `apps/web/src/app/organizers`, `about` and `privacy`, with `hm-pub-` classes in
`apps/web/src/app/public.css`. The routes are unchanged; the public header marks the current page.
The privacy policy keeps the app's approved text word for word in closed rows (the board's copy
differs only in writing 'fotosho' in lower case and in curly apostrophes). The 20% shows only in
the Organizers fee section and About's 'Fair to organizers'; Free and Prepaid read 'still being
decided'. The New tags are not shipped. The Organizers hero reuses the sign-in start-line photo;
About adds a greyscale copy of `riverside.jpg` in `apps/web/public/img/public/`.

## Round 34: New event and Invitations (P6-038)

Boards `boards/StaffNewEvent-f4mw`, `StaffNewEventStates-et3r`, `StaffInvitations-dw4l` and
`StaffInvitationsStates-6wzn`. New event (`(org)/events/new/page.tsx`, `WhenFields.tsx`,
`new-event.css`, `hm-ne-` classes) keeps its server action, field names and owner/admin gate;
the gallery select became two radio rows with the same values. Built from the New items: the
'Runners will see' read-back of the typed start (display only), the invalid-refusal timezone
hint and the invitation role lines. Invitations (`app/invitations/page.tsx`, `invitations.css`,
`hm-inv-` classes) sits on the sign-in card's `login.css`; display only, accepting is unchanged;
the first Accept is lime, later ones ink. Left out: keeping typed values after an error,
'Signed in as' (the session holds no email) and the proposed 409 wording.

## Round 28: Face search (P6-032)

P6-032 builds `boards/StaffEventFace-l8bw`, `StaffEventFaceOn-o10u` and
`StaffEventFaceStates-d2v6` (page-3 copies at canvas version 1797523956-2e80; the page files are
`pages/face*.html` and `pages/face.css`) into
`apps/web/src/app/dashboard/o/[orgId]/events/[eventId]/face-search/` (`page.tsx` and `face.css`,
with `hm-face-` classes; wording and steps in `apps/web/src/lib/face-search-page.ts`). Display
only: the same face settings read, the same four intents, field names and attestation flow, owners
and admins only. The strip, the five-step face data timeline, the statement, the controls the page
already had (pause or reopen runner selfie search, turn off and delete, now confirmed in a page
box), the confirmed wording folded, and the side panels quoting the runner's recorded consent text.
The board's New pause behaviour (hiding photos found by face while paused) is an open owner
question and is neither built nor claimed. The photo count is the API's accepted photo count, left
out when it cannot be read. The event layout keeps the breadcrumb and the "Face search" heading.

## Round 33: runner checkout (P6-037)

P6-037 builds `boards/RunnerPayment-wxr7`, `RunnerPaymentReturn-g1cu`, `RunnerOrders-iz3r` and
`RunnerCheckoutStates-uttz` (page-3 copies at canvas version 1797523956-2e80; the page files are
`pages/pay.html`, `pay-return.html`, `orders.html`, `checkout-states.html` and `checkout.css`, from
`generators/gen_checkout.py`) into `apps/web/src/app/participant/orders/` (the orders page and
`OrdersView.tsx`, `[orderId]/pay/`, `[orderId]/return/`, `TripRail.tsx` and `checkout.css` with
`hm-co-` classes) and `apps/web/src/lib/checkout.ts`. Display only: the payment hand-off, the
return page's polling and every order, payment and download action are unchanged. The payment
page already has its lime button, so its trip rail marks the current step in ink (a heavy
outline and an ink underline); the return page has no lime button and marks 'Come back' in lime.
The copy says 'ready' for the app's 'unlock'. Not built: the hand-off's photo previews and order
number (tagged New).

## Round 35: platform admin portal (P6-040)

P6-040 builds `boards/AdminOverview-ju1k`, `AdminOrganization-a64o`, `AdminEvents-fco6`,
`AdminEvent-zyyc`, `AdminActivity-f50l`, `AdminJobs-leqh`, `AdminPayouts-wi1c` and
`AdminStates-oad3` (page-3 copies; the page files are `pages/admin*.html` and `pages/admin.css`,
on top of `pages/payouts.css`, from `generators/gen_admin.py`) into
`apps/web/src/app/dashboard/admin/` (the seven pages, `layout.tsx` with the round 13 ink sidebar as
a "Platform admin" workspace, `AdminSwitcher.tsx`, `AdminParts.tsx` and `admin.css` with `hm-ad-`
classes) and `apps/web/src/lib/admin-portal.ts`. Organizer payouts reuses the round 30 ledger
classes from the organization Payouts page (P6-034). The fee-contract forms are removed from the
overview (owner decision, 17 December 2026: fotosho takes 20% of each sale); the API keeps its
fee-contract routes. The 20% is stated in the Sales page's words only: the board's "Fotosho's 20%"
column and figures, "Can be paid now" and the fee bar segment are not built, because the API does
not work them out. Invite owner shows only on pending and active organizations, as the database
requires.

## Round 36: error and loading pages (P6-041)

P6-041 builds `boards/ErrorStaff-fpxj`, `ErrorEvent-pn0w`, `LoadingEvent-pdyv` and
`LoadingStates-d5i5` (page-3 copies; the page files are `pages/staff-error.html`,
`event-error.html`, `loading-event.html`, `loading-states.html`, `errors.css` and `loading.css`,
from `generators/gen_errors.py`) into `apps/web/src/app/dashboard/error.tsx` (a card on paper
under the broken course bar), `apps/web/src/app/events/[eventId]/me/error.tsx` (the message under
the bar, with the purchases-kept line), `apps/web/src/app/errors.css` (`hm-err-` classes),
`apps/web/src/components/Skeletons.tsx` and the loading rules in `globals.css` (`hm-skel-`
classes). Display only: the same reset and links, no error details shown. Nothing moves for
anyone: flat paper-tone shapes, a still ink bar after the 0.12 s delay, and sidebar links dim like
the rest instead of showing a spinner. Not built, because the app has no such boundary:
`ErrorNotFound-jw9o` (a root `not-found.tsx`; Next.js shows its default 404) and the event page's
own `events/[eventId]/error.tsx` with the public header and footer.
