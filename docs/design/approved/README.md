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
