# round 35: the platform admin portal in the locked system (round 13 ink sidebar, round 30 payout books)
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_payouts.py", encoding="utf-8").read()
exec(src[:src.index("shell(body(), ")])
def apages(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="payouts.css">\n<link rel="stylesheet" href="admin.css">')
NAV = [("Overview and organizations", "admin.html"), ("All events", "admin-events.html"), ("Activity", "admin-activity.html"), ("Failed jobs", "admin-jobs.html"), ("Organizer payouts", "admin-payouts.html")]
def side_admin(cur):
    lis = "".join(f'<li><a href="{h}"' + (' aria-current="page"' if t == cur else '') + f'>{t}</a></li>' for t, h in NAV)
    return f'''<aside class="side">
  <div class="side__brand"><a class="lockup" href="admin.html" aria-label="fotosho platform admin">
          {LOGO}
          <span class="lockup__word">fotosho<span class="lockup__dot">.</span></span>
        </a></div>
  <details class="ws">
    <summary><span class="ws__tile" aria-hidden="true">PA</span><span class="ws__copy"><strong>Platform admin</strong><span>All organizations</span></span><svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4"/></svg><span class="visually-hidden">Switch workspace</span></summary>
    <ul>
      <li><a href="dashboard.html">Rivertown Runners</a></li>
      <li><a href="#">Invitations</a></li>
    </ul>
  </details>
  <nav class="side__nav" aria-label="Platform administration">
    <ul>{lis}</ul>
  </nav>
  <div class="side__foot">
    <span class="side__who">sana.m@example.invalid</span>
    <button type="button" class="btn btn--quiet">Sign out</button>
  </div>
</aside>'''
def ashell(cur, main, title, desc, fname):
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side_admin(cur)}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(apages(title, desc, body))
def ahead(h1, lede, crumb="Platform admin", acts=""):
    a = f'<div class="phead__acts">{acts}</div>' if acts else ""
    return f'<div><p class="head__crumb">{crumb}</p><div class="phead"><h1>{h1}</h1><p class="phead__lede">{lede}</p>{a}</div></div>'
def n(v): return f"{v:,}"
TONE = {"pending": ("Pending", "tag--wait"), "active": ("Active", "tag--ok"), "suspended": ("Suspended", "tag--bad"), "closed": ("Closed", "tag--off"),
        "published": ("Live", "tag--ok"), "draft": ("Draft", "tag--plain"), "archived": ("Archived", "tag--off")}
def tag(s):
    t, c = TONE[s]
    return f'<span class="tag {c}">{t}</span>'

# ---------- sample data (placeholders)
ORGS = [("Karachi Coastal Run", "karachi-coastal-run", "pending", "15 Dec 2026", "c4e1a7d2-6b0f-4f3a-9e21-8d5c0b7a1f64"),
        ("Islamabad Trail Club", "islamabad-trail-club", "pending", "16 Dec 2026", "0b9d3e58-2c71-4a8e-b6f4-1e7a9c3d5b20"),
        ("Rivertown Runners", "rivertown-runners", "active", "2 Sep 2026", "7a3f9c1e-5d24-4b86-a0e7-3c9b2f6d8e15"),
        ("Demo Sports Pakistan", "demo-sports-pk", "active", "14 Aug 2026", "e2c8b4f0-9a13-4d5e-8f62-7b1d0a4c3e98"),
        ("Lahore Striders", "lahore-striders", "suspended", "3 Oct 2026", "5f0a2d7c-8e46-4b19-93c5-2a6e1f8b0d37"),
        ("Old Town 5K", "old-town-5k", "closed", "21 Jul 2026", "9d6b1c3a-4f82-4e07-b5a9-6c2d8e0f7a41")]
TRANS = {"pending": [("Approve", "btn--ink"), ("Close", "btn--plain")], "active": [("Suspend", "btn--plain"), ("Close", "btn--plain")],
         "suspended": [("Reactivate", "btn--ink"), ("Close", "btn--plain")], "closed": []}
OV = dict(organizations=6, events=14, live=4, drafts=7, archived=3, staff=23, regs=4812, photos=38410, published=31905, processing=12, failed=3, orders=1206)
MONEY = [("PKR", 2368000, 82000, 6000, 457200, 1400000), ("USD", 1200, 0, 0, 240, 900)]
EVENTS = [("City Half Marathon", "city-half-marathon", "Rivertown Runners", "active", "13 Dec 2026, 06:00", "Asia/Karachi", "published", "Paid"),
          ("Lahore Night Run 2027", "lahore-night-run-2027", "Rivertown Runners", "active", "14 Feb 2027, 19:00", "Asia/Karachi", "draft", "Paid"),
          ("Clifton Beach 10K", "clifton-beach-10k", "Karachi Coastal Run", "pending", "Not scheduled", "Asia/Karachi", "draft", "Paid"),
          ("Margalla Hills Trail 25K", "margalla-trail-25k", "Islamabad Trail Club", "pending", "7 Mar 2027, 07:00", "Asia/Karachi", "draft", "Free"),
          ("Demo Fun Run", "demo-fun-run", "Demo Sports Pakistan", "active", "20 Dec 2026, 08:00", "Asia/Karachi", "published", "Free"),
          ("Autumn 10K", "autumn-10k", "Rivertown Runners", "active", "26 Oct 2026, 07:30", "Asia/Karachi", "archived", "Paid"),
          ("Canal Road Half", "canal-road-half", "Lahore Striders", "suspended", "15 Nov 2026, 06:30", "Asia/Karachi", "archived", "Paid"),
          ("London Charity 5K", "london-charity-5k", "Demo Sports Pakistan", "active", "4 Jan 2027, 09:00", "Europe/London", "published", "Paid")]

# ---------- shared pieces
def stats(ov, event=False, org=False):
    groups = []
    if org:
        groups.append(("Events", [("Events", ov["events"]), ("Live events", ov["live"]), ("Drafts", ov["drafts"]), ("Archived", ov["archived"])]))
    elif not event:
        groups.append(("Organizations and events", [("Organizations", ov["organizations"]), ("Events", ov["events"]), ("Live events", ov["live"]), ("Drafts", ov["drafts"]), ("Archived", ov["archived"])]))
    else:
        groups.append(("Events", [("Live events", ov["live"]), ("Drafts", ov["drafts"]), ("Archived", ov["archived"])]))
    groups += [("People", [("Active staff", ov["staff"]), ("Active registrations", ov["regs"])]),
               ("Photos", [("Photo records", ov["photos"]), ("Published photos", ov["published"]), ("Processing jobs", ov["processing"]), ("Failed processing / validation", ov["failed"])]),
               ("Orders", [("Orders", ov["orders"])])]
    out = ""
    for g, rows in groups:
        ds = "".join(f'<div><dt>{l}</dt><dd>{n(v)}</dd></div>' for l, v in rows)
        out += f'<div class="agrp"><h3>{g}</h3><dl>{ds}</dl></div>'
    return f'<div class="agrps">{out}</div>'

def money(rows=MONEY, event=False, test=0, sfx=""):
    note = "Recorded platform collections, by currency. " + (f"Includes {test} test-mode orders; these are simulated payments." if test else "Includes all recorded orders; live payments require the configured payment provider.")
    if event:
        note += " Organizer payouts are recorded per organization and are not allocated to individual events."
    if not rows:
        body = '<p class="aempty">No recorded platform collections or payouts yet.</p>'
    else:
        head = '<th scope="col">Currency</th><th scope="col" class="num">Sales</th><th scope="col" class="num">Refunded</th><th scope="col" class="num">Refunds in progress</th>'
        if not event:
            head += f'<th scope="col" class="num">Fotosho’s 20% {NEW}</th><th scope="col" class="num">Paid out</th>'
        head += f'<th scope="col" class="num">{"Sales less refunds" if event else "Owed to organizers"}</th>'
        trs = ""
        for c, s, r, p, fee, paid in rows:
            last = s - r if event else s - r - fee - paid
            mid = "" if event else f'<td class="num">{m(fee, c)}</td><td class="num">{m(paid, c)}</td>'
            trs += f'<tr><th scope="row">{c}</th><td class="num">{m(s, c)}</td><td class="num">{m(r, c)}</td><td class="num">{m(p, c)}</td>{mid}<td class="num"><strong>{m(last, c)}</strong></td></tr>'
        body = f'<div class="twrap"><table class="tbl tbl--money"><caption class="visually-hidden">Recorded sales and balances by currency</caption><thead><tr>{head}</tr></thead><tbody>{trs}</tbody></table></div>'
    return f'<section class="sec" aria-labelledby="mo-t{sfx}"><div class="sec__head"><div><h2 id="mo-t{sfx}">Sales and balances</h2><p class="sec__note">{note}</p></div></div>{body}</section>'

def event_table(rows=EVENTS, cap="Events across organizations"):
    if not rows:
        return '<p class="aempty">No events match these filters.</p>'
    trs = ""
    for a, b, o, os_, st, tz, s, g in rows:
        ost = "" if os_ == "active" else f'<span class="meta">{TONE[os_][0]}</span>'
        trs += f'<tr><td><a class="link" href="admin-event.html">{a}</a><span class="meta">{b}</span></td><td><a class="link link--in" href="admin-org.html">{o}</a>{ost}</td><td>{st}<span class="meta">{tz}</span></td><td>{tag(s)}</td><td>{g}</td></tr>'
    return f'<div class="twrap"><table class="tbl tbl--aev"><caption class="visually-hidden">{cap}</caption><thead><tr><th scope="col">Event</th><th scope="col">Organization</th><th scope="col">Starts</th><th scope="col">Status</th><th scope="col">Gallery</th></tr></thead><tbody>{trs}</tbody></table></div>'

def filt(fields, clear="Clear"):
    return f'<form class="afilt" method="get" action="#">{fields}<div class="afilt__acts"><button type="submit" class="btn btn--plain">Apply filters</button><a class="link" href="#">{clear}</a></div></form>'
def sel(label, opts, cur=0):
    os_ = "".join(f'<option{" selected" if i == cur else ""}>{o}</option>' for i, o in enumerate(opts))
    return f'<label class="pcur pcur--inline"><span>{label}</span><select>{os_}</select></label>'
def search(label, val=""):
    return f'<label class="ofind"><span>{label}</span><input type="search" maxlength="100" value="{val}"></label>'
def pagerl(first=False, nxt=True, a="First page", b="Next page"):
    ls = (f'<a class="link" href="#">{a}</a>' if first else "") + (f'<a class="link" href="#">{b}</a>' if nxt else "")
    return f'<nav class="apager" aria-label="Pages">{ls}</nav>' if ls else ""

# ---------- 35: Overview and organizations
def needs(pending=2, failed=3, owed="PKR 428,800", live=4, usd=True):
    cells = [(str(pending), f"Waiting for approval {NEW}", "New organizations start as pending", " is-key", "#orgs", "See them"),
             (str(failed), "Failed processing / validation", "Processing and validation jobs; neither has a safe retry", "", "admin-jobs.html", "Failed jobs"),
             (owed, f"Owed to organizers {NEW}", "After fotosho’s 20%, refunds and payouts" + ("; and USD 60" if usd else ""), "", "admin-payouts.html", "Organizer payouts"),
             (str(live), "Live events", "Runners can find their photos now", "", "admin-events.html", "All events")]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{v}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span><a class="link" href="{h}">{lk}</a></li>' for v, w, t, c, h, lk in cells)
    return f'<section class="stand" aria-labelledby="nd-t"><h2 id="nd-t" class="visually-hidden">What needs you</h2><ul class="stand__row stand__row--4">{lis}</ul></section>'

def org_rows(orgs=ORGS):
    out = ""
    for name, slug, st, created, oid in orgs:
        bt = "".join(f'<button type="submit" class="btn {c}">{l}</button>' for l, c in TRANS[st])
        if st in ("pending", "active"):
            inv = f'<form class="ainv" action="#" method="post"><input type="email" required maxlength="320" placeholder="Owner email" aria-label="Owner email for {name}"><button type="submit" class="btn btn--plain">Invite owner</button></form>'
        else:
            inv = f'<span class="meta">{"Reactivate it first to invite an owner" if st == "suspended" else "Closed: no changes"} {NEW}</span>'
        out += f'<tr><td><a class="link" href="admin-org.html">{name}</a><span class="meta">{slug}</span><span class="meta aid">{oid}</span></td><td>{tag(st)}</td><td class="tm__added">{created}</td><td><div class="aacts">{bt}</div></td><td>{inv}</td></tr>'
    return out

def orgs_sec(orgs=ORGS, q="", sfx=""):
    if orgs:
        tbl = f'''<div class="opane opane--org" tabindex="0" role="region" aria-label="Organizations, scrolls"><table class="tbl tbl--org"><caption class="visually-hidden">Organizations</caption>
        <thead><tr><th scope="col">Name and slug</th><th scope="col">Status</th><th scope="col">Created</th><th scope="col">Status change</th><th scope="col">Owner</th></tr></thead><tbody>{org_rows(orgs)}</tbody></table></div>'''
    else:
        tbl = '<p class="aempty">No organizations match that search.</p>'
    return f'''<section class="sec" id="orgs" aria-labelledby="or-t{sfx}"><div class="sec__head"><div><h2 id="or-t{sfx}">Organizations</h2><p class="sec__note">Approve a pending one, then invite its owner. The invitation waits until they sign in and accept it.</p></div>
        <form class="afind" method="get" action="#">{search("Search organizations", q)}<button type="submit" class="btn btn--plain">Search</button><a class="link" href="#">Clear</a><a class="btn btn--plain" href="#new-org">New organization</a></form></div>
      {tbl}</section>'''

def neworg(err=""):
    return f'''<section class="side2" id="new-org" aria-labelledby="no-t"><h2 id="no-t">New organization</h2>
        <form class="pform" action="#" method="post">{err}
          <label class="field"><span>Name</span><input name="name" required maxlength="200" placeholder="Karachi Coastal Run"></label>
          <label class="field"><span>Slug</span><input name="slug" required maxlength="63" pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="karachi-coastal-run"><span class="hint">Lowercase letters, digits and single hyphens. {NEW}</span></label>
          <div><button type="submit" class="btn btn--primary btn--app">Create as pending</button></div>
        </form>
        <p class="side2__foot">Then approve it in the list and invite its owner by email. {NEW}</p></section>'''

def admin_body(flash=""):
    return f'''{ahead("Platform admin", "Every organization on fotosho, what needs you, and the money by currency.")}
    {flash}
    {needs()}
    {money(test=38)}
    {orgs_sec()}
    <div class="rv">
      <div class="rv__main">
        <section class="sec" aria-labelledby="pl-t"><div class="sec__head"><div><h2 id="pl-t">The platform</h2><p class="sec__note">Counts across every organization, drafts and archived events included.</p></div></div>{stats(OV)}</section></div>
      <div class="rv__side">{neworg()}</div>
    </div>'''
ashell("Overview and organizations", admin_body(), "Platform admin · fotosho", "The fotosho platform admin: organizations, what needs attention and money by currency.", "admin.html")

# ---------- 35b: one organization
OVO = dict(organizations=1, events=3, live=1, drafts=1, archived=1, staff=8, regs=1912, photos=14280, published=12904, processing=0, failed=1, orders=482)
STAFF = [("Ayesha Siddiqui", "Owner", "Active", "Active", "2 Sep 2026", "a91c"), ("Bilal Khan", "Photographer", "Invited", "Active", "16 Dec 2026", "b27e"),
         ("Hira Ahmed", "Billing", "Active", "Active", "9 Sep 2026", "c3d0"), ("Staff member", "Photographer", "Active", "Disabled", "12 Oct 2026", "d48f"),
         ("Danish Rauf", "Photographer", "Removed", "Active", "20 Sep 2026", "e5a6")]
def staff_tbl(rows=STAFF):
    trs = "".join(f'<tr><td><span class="who">{a}</span><span class="meta aid">Membership {i}0f2-6e1b-4c7d-9a38-2f5b8d1e0c{i}</span></td><td>{r}</td><td>{ms}</td><td>{ac}</td><td class="tm__added">{d} UTC</td></tr>' for a, r, ms, ac, d, i in rows)
    return f'<div class="twrap"><table class="tbl"><caption class="visually-hidden">Staff memberships</caption><thead><tr><th scope="col">Staff member</th><th scope="col">Role</th><th scope="col">Membership</th><th scope="col">Account</th><th scope="col">Added</th></tr></thead><tbody>{trs}</tbody></table></div>'

def org_body():
    rr = [e for e in EVENTS if e[2] == "Rivertown Runners"]
    acts = '<a class="btn btn--plain btn--app" href="admin-activity.html">Organization activity</a><a class="btn btn--plain btn--app" href="admin-payouts.html">Balances and payouts</a>'
    return f'''<div><p class="head__crumb"><a class="link link--in" href="admin.html">Platform admin</a> / Organization</p><div class="phead"><h1>Rivertown Runners</h1><div class="phead__acts">{acts}</div></div></div>
    <dl class="amet"><div><dt>Status</dt><dd>{tag("active")}</dd></div><div><dt>Address name</dt><dd>rivertown-runners</dd></div><div><dt>Created</dt><dd>2 Sep 2026 UTC</dd></div></dl>
    {money([("PKR", 1184000, 41000, 6000, 228600, 700000)], test=14, sfx="o")}
    <div class="rv">
      <div class="rv__main">
        <section class="sec" aria-labelledby="ev-to"><div class="sec__head"><div><h2 id="ev-to">Events</h2></div><form class="afind" method="get" action="#">{search("Search this organization’s events")}<button type="submit" class="btn btn--plain">Search</button><a class="link" href="#">Clear</a></form></div>{event_table(rr, "Rivertown Runners events")}</section>
        <section class="sec" aria-labelledby="sf-to"><div class="sec__head"><div><h2 id="sf-to">Staff and invitations</h2><p class="sec__note">Memberships and account status. Contact information and sign-in identifiers are not shown.</p></div></div>{staff_tbl()}{pagerl(False, True, b="Next staff page")}</section></div>
      <div class="rv__side"><section class="side2" aria-labelledby="ct-o"><h2 id="ct-o">In this organization</h2>{stats(OVO, org=True)}</section></div>
    </div>'''
ashell("Overview and organizations", org_body(), "Rivertown Runners, platform admin · fotosho", "One organization in the fotosho platform admin.", "admin-org.html")

# ---------- 35c: all events
def events_body(rows=EVENTS, q="", first=False):
    f = filt(search("Search events or organizations", q) + sel("Organization", ["All organizations"] + [o[0] for o in ORGS]) + sel("Status", ["Every status", "Draft", "Live", "Archived"]))
    return f'''{ahead("All events", "Inspect every organization’s events, including drafts and archived events.")}
    <section class="sec" aria-label="Events">{f}{event_table(rows)}{pagerl(first, True)}</section>'''
ashell("All events", events_body(), "All events, platform admin · fotosho", "Every organization's events in the fotosho platform admin.", "admin-events.html")

# ---------- 35d: one event
OVE = dict(live=1, drafts=0, archived=0, staff=8, regs=1240, photos=9810, published=9112, processing=0, failed=1, orders=356)
def event_body(flash="", edit_open=False):
    meta = [("Status", tag("published")), ("Organization", "Rivertown Runners (active)"), ("Starts", '13 Dec 2026, 06:00<span class="meta">Asia/Karachi</span>'),
            ("Location", "Liberty Market, Lahore"), ("Gallery", "Paid"), ("Selling", "Enabled"), ("Face indexing / search", "On / On"),
            ("Face retention deadline", "13 Mar 2027, 06:00 UTC"), ("Event address name", "city-half-marathon"), ("Created", "12 Nov 2026, 10:14 UTC")]
    md = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in meta)
    races = [("Half marathon", "21.1 km", [("Start", "0 km"), ("Gulberg turn", "10.5 km"), ("Finish", "21.1 km")]), ("10K", "10 km", [("Start", "0 km"), ("Finish", "10 km")])]
    rs = ""
    for a, d, cps in races:
        cl = "".join(f'<li>{c} <span class="meta">{k} (active)</span></li>' for c, k in cps)
        rs += f'<li class="arace"><p><strong>{a}</strong> <span class="meta">{d} (active)</span></p><ol>{cl}</ol></li>'
    det = " open" if edit_open else ""
    closed = ico('<path d="m7 5 5 5-5 5"/>', "ico ico--closed")
    opened = ico('<path d="m5 7 5 5 5-5"/>', "ico ico--open")
    return f'''<div><p class="head__crumb"><a class="link link--in" href="admin-events.html">All events</a> / <a class="link link--in" href="admin-org.html">Rivertown Runners</a></p><div class="phead"><h1>City Half Marathon</h1><div class="phead__acts"><a class="btn btn--plain btn--app" href="admin-activity.html">View event activity</a></div></div></div>
    {flash}
    <dl class="amet amet--wide">{md}</dl>
    <div class="rv">
      <div class="rv__main">{money([("PKR", 923000, 41000, 6000, 0, 0)], event=True, test=9, sfx="e")}
        <section class="sec" aria-labelledby="rc-te"><div class="sec__head"><div><h2 id="rc-te">Races and checkpoints</h2></div></div><ul class="araces">{rs}</ul></section>
        <section class="sec" aria-labelledby="pp-te"><div class="sec__head"><div><h2 id="pp-te">Photo prices</h2></div></div>
          <div class="twrap"><table class="tbl"><thead><tr><th scope="col">Product</th><th scope="col" class="num">Price</th><th scope="col">Status</th></tr></thead><tbody><tr><td>Single photo</td><td class="num">PKR 500</td><td>Active</td></tr><tr><td>All event photos</td><td class="num">PKR 2,000</td><td>Active</td></tr></tbody></table></div></section>
        <details class="fold aedit"{det}><summary>{closed}{opened}Edit event details</summary>
          <div class="fold__body fold__body--plain">
            <p>Changes are saved as platform-administrator actions and recorded in activity. Concurrent edits are refused; reload before trying again.</p>
            <form class="pform" action="#" method="post">
              <label class="field"><span>Name</span><input required maxlength="200" value="City Half Marathon"></label>
              <label class="field"><span>Location</span><input maxlength="200" value="Liberty Market, Lahore"></label>
              <label class="field"><span>Start date and time (UTC)</span><input type="datetime-local" value="2026-12-13T01:00"></label>
              <p>Enter UTC. Current runner-facing time: 13 Dec 2026, 06:00 (Asia/Karachi). Leave empty to remove the schedule.</p>
              <label class="field"><span>Display timezone</span><input required maxlength="100" value="Asia/Karachi"></label>
              <div><button type="submit" class="btn btn--primary btn--app">Save event details</button></div>
            </form></div></details></div>
      <div class="rv__side"><section class="side2" aria-labelledby="ct-e"><h2 id="ct-e">In this event</h2>{stats(OVE, event=True)}</section></div>
    </div>'''
ashell("All events", event_body(), "City Half Marathon, platform admin · fotosho", "One event in the fotosho platform admin.", "admin-event.html")

# ---------- 35e: activity
ACT = [("17 Dec 2026, 16:02", "Karachi Coastal Run", "organization.created", "organization", "c4e1a7d2-6b0f-4f3a-9e21-8d5c0b7a1f64", False),
       ("17 Dec 2026, 15:47", "Rivertown Runners", "organizer.payout_recorded", "organizer payout", "a0d3f7e2-1b4c-4e8a-9d06-5c2b8f1e7a13", False),
       ("17 Dec 2026, 14:20", "Rivertown Runners", "event.admin_updated", "event", "3b81c94d-0e2f-4a67-b5d8-1c9e7f2a6d40", True),
       ("17 Dec 2026, 11:05", "Rivertown Runners", "photo.publication_changed", "photo", "", True),
       ("16 Dec 2026, 18:33", "Demo Sports Pakistan", "membership.accepted", "organization membership", "", False),
       ("16 Dec 2026, 09:12", "Islamabad Trail Club", "organization.owner_invited", "organization membership", "", False),
       ("15 Dec 2026, 20:41", "Rivertown Runners", "refund.requested", "order", "", True),
       ("15 Dec 2026, 07:58", "Lahore Striders", "organization.status_changed", "organization", "5f0a2d7c-8e46-4b19-93c5-2a6e1f8b0d37", False),
       ("14 Dec 2026, 13:26", "Rivertown Runners", "job.cleanup_retry_scheduled", "upload cleanup job", "", True)]
def act_tbl(rows=ACT):
    if not rows:
        return '<p class="aempty">No activity matches these filters.</p>'
    trs = ""
    for w, o, a, r, i, ev in rows:
        oc = o if o == "Platform" else f'<a class="link" href="admin-org.html">{o}</a>'
        rc = f'<a class="link" href="admin-event.html">{r}</a>' if ev else r
        idm = f'<span class="meta aid">{i}</span>' if i else ''
        trs += f'<tr><td class="tm__added">{w}</td><td>{oc}</td><td><code class="acode">{a}</code></td><td>{rc}{idm}</td></tr>'
    return f'<div class="opane opane--act" tabindex="0" role="region" aria-label="Activity, scrolls"><table class="tbl tbl--act"><caption class="visually-hidden">Audited platform and organization activity</caption><thead><tr><th scope="col">When (UTC)</th><th scope="col">Organization</th><th scope="col">Action</th><th scope="col">Resource</th></tr></thead><tbody>{trs}</tbody></table></div>'
def activity_body():
    f = filt(sel("Organization", ["All organizations"] + [o[0] for o in ORGS]) + '<label class="ofind"><span>Event ID (optional)</span><input pattern="[0-9a-fA-F-]{36}"></label>')
    return f'''{ahead("Activity", "Organization and platform actions, newest first. Shows action names, resource references and times.")}
    <section class="sec" aria-label="Activity">{f}{act_tbl()}{pagerl(False, True, b="Older activity")}</section>'''
ashell("Activity", activity_body(), "Activity, platform admin · fotosho", "Audited platform and organization activity in the fotosho platform admin.", "admin-activity.html")

# ---------- 35f: failed jobs
JOBS = [("Bib rematch", "4f7e2a90-6d1c-4b85-a3e0-8c9b5d2f1e07", "dead_letter", "None recorded", "NONE_NEW", "2026-12-15 08:27", "unsupported_recovery"),
        ("Processing", "2e8f0b14-7c9a-4d36-b1e5-0a4c8d2f6e93", "failed", "Processing failed", "2 / 5", "2026-12-17 06:18", "unsupported_recovery"),
        ("Processing", "6a1d9f37-0c4e-4b82-95d1-3e7b2c8f0a46", "dead_letter", "Retries exhausted", "5 / 5", "2026-12-16 23:51", "unsupported_recovery"),
        ("Publication", "8d0c5f3b-2a7e-4e16-b9d4-6f1a0c8e3b72", "dead_letter", "Queue delivery exhausted", "5 / 5", "2026-12-14 19:40", "unsupported_recovery"),
        ("Upload cleanup", "71c2a9e0-4b3d-4f18-a6c5-9d2e7b0f1c84", "dead_letter", "Cleanup failed", "5 / 5", "2026-12-17 09:42", "eligible_cleanup"),
        ("Upload cleanup", "c5b13e8a-0f6d-4a29-9e74-2d8c1f0b7a51", "dead_letter", "Storage provider unavailable", "3 / 5", "2026-12-16 14:55", "cleanup_eligibility_required"),
        ("Validation", "9a4d6c21-3e8b-4f07-8c5a-1b7e0d9f2a36", "dead_letter", "Unsupported format", "1 / 1", "2026-12-16 21:03", "unsupported_recovery")]
RR = {"eligible_cleanup": "Retry available", "cleanup_eligibility_required": "Not eligible for retry", "unsupported_recovery": "No safe retry for this job type"}
def jobs_tbl(rows=JOBS):
    trs = ""
    for cat, jid, st, err, att, rec, why in rows:
        t = '<span class="tag tag--bad">Dead letter</span>' if st == "dead_letter" else '<span class="tag tag--wait">Failed</span>'
        if why == "eligible_cleanup":
            r = '<form class="aretry" action="#" method="post"><label class="check"><input type="checkbox" required> Reset attempts and retry</label><button type="submit" class="btn btn--plain">Retry</button></form>'
        else:
            r = f'<span class="meta">{RR[why]}</span>'
        trs += f'<tr><td><strong class="who">{cat}</strong><span class="meta aid">{jid}</span></td><td>{t}</td><td>{err}</td><td class="num">{att.replace("NONE_NEW", "None " + NEW)}</td><td class="tm__added">{rec}</td><td><span class="meta aid">Org 7a3f9c1e-5d24-4b86-a0e7-3c9b2f6d8e15</span><span class="meta aid">Event 3b81c94d-0e2f-4a67-b5d8-1c9e7f2a6d40</span></td><td>{r}</td></tr>'
    return f'<div class="twrap"><table class="tbl tbl--jobs"><caption class="visually-hidden">Failed and dead-lettered jobs</caption><thead><tr><th scope="col">Job</th><th scope="col">Status</th><th scope="col">Error</th><th scope="col" class="num">Attempts</th><th scope="col">Recorded</th><th scope="col">Scope</th><th scope="col">Retry</th></tr></thead><tbody>{trs}</tbody></table></div>'
def jobs_body(flash=""):
    return f'''{ahead("Failed jobs", "Failed and dead-lettered jobs across all organizations. Only job metadata and fixed error codes are shown. Only upload-cleanup jobs have a safe retry. Listed by job type, as the app sorts them.")}
    {flash}
    <section class="stand" aria-labelledby="js-t"><h2 id="js-t" class="visually-hidden">On this page</h2><ul class="stand__row stand__row--3">
      <li class="stand__c is-key"><span class="stand__n">1</span><span class="stand__what">Can be retried {NEW}</span><span class="stand__then">An upload cleanup; tick the box, then Retry</span></li>
      <li class="stand__c"><span class="stand__n">1</span><span class="stand__what">Failed {NEW}</span><span class="stand__then">A processing job that stopped with an error (processing only)</span></li>
      <li class="stand__c"><span class="stand__n">6</span><span class="stand__what">Dead letter {NEW}</span><span class="stand__then">Stopped retrying: its attempts ran out or the queue could not deliver it</span></li></ul></section>
    <section class="sec" aria-label="Failed jobs">{jobs_tbl()}</section>'''
ashell("Failed jobs", jobs_body(), "Failed jobs, platform admin · fotosho", "Failed and dead-lettered jobs in the fotosho platform admin.", "admin-jobs.html")

# ---------- 35g: organizer payouts
def books_admin(b=B, cur="PKR"):
    return books(b, cur).replace("Paid out to you", "Paid out").replace("Owed to you", "Owed to the organizer").replace("Every transfer below", "Every transfer recorded below")
def bar_admin(b=B, cur="PKR"):
    return bar(b, cur).replace("Paid out to you", "Paid out").replace("Still owed to you", "Still owed")
def payform(err=""):
    return f'''<section class="side2" id="record" aria-labelledby="rp-t"><h2 id="rp-t">Record a payout</h2>
        <form class="pform" action="#" method="post">{err}
          <label class="pcur"><span>Currency</span><select required><option>PKR</option></select></label>
          <label class="field"><span>Amount</span><input required inputmode="decimal" placeholder="1500.00"><span class="hint">In the currency’s main unit with up to two decimals, for example 1500.00. Never more than the balance minus refunds in progress.</span></label>
          <label class="field"><span>Paid on</span><input type="date" required></label>
          <label class="field"><span>Transfer reference</span><input required maxlength="120"><span class="hint">The reference on the bank transfer. Never an account number.</span></label>
          <div><button type="submit" class="btn btn--primary btn--app">Record payout</button></div>
        </form></section>'''
def sim(state="approved"):
    btn = "Decline the next refund" if state == "approved" else "Approve the next refund after all"
    return f'''<section class="side2" aria-labelledby="sm-t{state}"><h2 id="sm-t{state}">Payment simulation</h2>
        <p class="side2__foot">This stack runs a pretend PayFast: no money moves. Refund requests are approved by themselves a few seconds after an organizer asks. To test a refusal, make the simulation decline the next one. The switch covers one refund, in any organization, and is forgotten when the service restarts.</p>
        <p>The next refund request will be <strong>{state}</strong>.</p>
        <form action="#" method="post"><button type="submit" class="btn btn--plain">{btn}</button></form></section>'''
def pay_pick(cur="Rivertown Runners"):
    names = [o[0] for o in ORGS]
    return f'<form class="afind" method="get" action="#">{sel("Organization", names, names.index(cur))}<button type="submit" class="btn btn--plain">Show</button></form>'
def pay_body(flash=""):
    net, fee, owed, can = calc(B)
    cells = [(m(owed), f"Owed to Rivertown Runners {NEW}", "After fotosho’s 20%, refunds and payouts", " is-key"),
             (m(can), f"Can be paid now {NEW}", f"{m(B['pending'])} is held for refunds still in progress", ""),
             ("PKR 300,000", f"Last payout {NEW}", "Paid 15 Dec 2026", "")]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{v}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for v, w, t, c in cells)
    rows = "".join(f'<tr><td class="po__date">{d}</td><td class="num">{m(a, c)}</td><td class="po__ref">{r}</td></tr>' for d, a, r, c in PAYOUTS)
    return f'''{ahead("Organizer payouts", f"Runners pay into the platform’s account. Each organizer is owed their paid sales minus fotosho’s 20% and confirmed refunds; record every bank transfer here so their balance stays right. {NEW}", acts=pay_pick())}
    {flash}
    <section class="stand" aria-labelledby="ps-t"><h2 id="ps-t" class="visually-hidden">Rivertown Runners balance</h2><ul class="stand__row stand__row--3">{lis}</ul></section>
    <div class="rv">
      <div class="rv__main">
        <section class="sec" aria-labelledby="bal-t"><div class="sec__head"><div><h2 id="bal-t">How the balance is worked out</h2><p class="sec__note">In PKR, since their first sale.</p></div></div>{bar_admin()}{books_admin()}</section>
        <section class="sec" aria-labelledby="pl-tp"><div class="sec__head"><div><h2 id="pl-tp">Payouts</h2></div></div>
          <div class="opane opane--po" tabindex="0" role="region" aria-label="Payouts, scrolls"><table class="tbl tbl--po"><thead><tr><th scope="col">Paid on</th><th scope="col" class="num">Amount</th><th scope="col">Transfer reference</th></tr></thead><tbody>{rows}</tbody></table></div></section>
      </div>
      <div class="rv__side">{payform()}{sim()}</div>
    </div>'''
ashell("Organizer payouts", pay_body(), "Organizer payouts, platform admin · fotosho", "Record bank transfers to fotosho organizers.", "admin-payouts.html")

# ---------- 35h: every state
def stx(label, inner, wide=False):
    return f'<section class="state{" state--wide" if wide else ""}" aria-label="{label}"><p class="state__l">{label}</p>{inner}</section>'
ST = [
 stx("Overview: created, status changed, owner invited", FL("Created.") + FL("Status updated.") + FL("Invitation recorded. Staff must sign in and explicitly accept it before receiving access.")),
 stx("Overview: refused", FL("That status change is not allowed from the current status.", True) + FL("That conflicts with existing data (for example a duplicate web address name, code or email).", True) + '<p class="quiet">A taken slug when creating, for example.</p>'),
 stx("Overview: a quiet platform", '<p>The needs-you row reads 0 waiting for approval, 0 failed, PKR 0 owed to organizers and 0 live events.</p>' + money([], sfx="q") + '<p class="aempty">No organizations match that search.</p>', wide=True),
 stx("Overview on a test stack", money(MONEY, test=38, sfx="t") + '<p class="quiet">The hosted development stack takes simulated payments; the note says how many orders are test mode.</p>', wide=True),
 stx("All events and activity: nothing matches", '<p class="aempty">No events match these filters.</p><p class="aempty">No activity matches these filters.</p><p class="quiet">The pager shows First page (or Newest activity) once you have gone forward.</p>'),
 stx("One event: edited, or changed meanwhile", FL("Saved.") + FL("This event changed since you opened it. Reload the page, review the current details and try again.", True) + '<p class="aempty">No races configured.</p><p class="aempty">No photo prices configured.</p>'),
 stx("Failed jobs: retried, or not", FL("Retry queued. The cleanup job is pending again.") + FL("That job was already pending; nothing changed.") + FL("That job cannot be retried now. Refresh the list to see its current state.", True)),
 stx("Failed jobs: none", '<p class="aempty">No failed or dead-lettered jobs.</p><p class="quiet">On a later page: “No failed or dead-lettered jobs on this page.”</p>'),
 stx("Payouts: recorded, or refused", FL("Payout recorded. The organizer's balance is reduced by this amount.") + FL("That payout was refused. It may be more than the amount available (balance minus pending refunds); refresh and check.", True)),
 stx("Payouts: an organization with no sales", '<p class="aempty">No sales yet.</p><p class="aempty">Nothing to pay out yet.</p><p class="aempty">No payouts yet.</p><p class="quiet">Before an organization is chosen, the page shows only the picker.</p>'),
 stx("Payouts: the simulation set to decline", FL("The payment simulation will decline the next refund request.") + sim("declined").replace('class="side2"', 'class="asim"') + FL("The payment simulation did not accept that. It may not be running on this stack.", True) + '<p class="quiet">Where the simulation does not run (live payments), the section is not shown.</p>', wide=True),
 stx("Overview: an owner invitation refused", FL("Not found, or not available to you.", True) + '<p class="quiet">The organization is suspended or closed; only pending and active ones take an owner.</p>' + FL("That conflicts with existing data (for example a duplicate web address name, code or email).", True) + '<p class="quiet">That person is already a member.</p>'),
 stx("One event: a value refused", FL("Some values are invalid. Check the form and try again.", True) + '<p class="quiet">Usually a display timezone that is not a real one, or a start time that is not a date.</p>'),
 stx("Anyone who is not a platform admin", '<p>Every admin address shows Not found, and the sidebar has no Platform admin entry.</p>'),
]
sb = f'''{ahead("Platform admin, every state", "Notices, refusals and empty states from each admin page, in the app’s own words.")}
    <div class="sgrid">{"".join(ST)}</div>'''
ashell("Overview and organizations", sb, "Platform admin, every state · fotosho", "Every state of the fotosho platform admin.", "admin-states.html")
print("ok")
