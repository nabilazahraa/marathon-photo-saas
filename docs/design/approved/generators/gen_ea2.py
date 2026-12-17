# builds hallmark-home/event-admin*.html from one shell
D = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\hallmark-home"
LOCKUP = '''<div class="side__brand"><a class="lockup" href="dashboard.html" aria-label="fotosho dashboard">
          <svg viewBox="0 0 100 100" width="30" height="30" fill="none" aria-hidden="true"><path class="stroke-ink" d="M49.65 30A20 20 0 0 0 41.55 68.13M50.35 70A20 20 0 0 0 58.45 31.87" stroke-width="12"/><path class="stroke-ink" d="M8 36V22q0-14 14-14h14" stroke-width="12" stroke-linecap="round"/><path class="stroke-accent" d="M92 64v14q0 14-14 14H64" stroke-width="12" stroke-linecap="round"/></svg>
          <span class="lockup__word">fotosho<span class="lockup__dot">.</span></span>
        </a></div>'''
BACK = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m12 5-5 5 5 5"/></svg>'
EXT = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M8 5H5v10h10v-3M11 4h5v5M16 4l-7 7"/></svg>'
CHECK = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3.5 3.5L15 7"/></svg>'
CUR = ' aria-current="page"'
DONE = '<span class="visually-hidden"> (done)</span>'
ON = ' class="on"'
GROUPS = [(None, ["Overview"]), ("Set up", ["Details and branding", "Races and checkpoints", "Roster", "Staff"]),
          ("Photos", ["Upload", "Photo library", "Bib match review"]),
          ("Selling", ["Prices and fees", "Gallery mode", "Sales and refunds", "Coupons"]), ("Privacy", ["Face search"])]

def nav(groups):
    out = ['<nav class="side__nav side__nav--groups" aria-label="Event">']
    for i, (label, items) in enumerate(groups):
        lis = "".join(f'<li><a href="#"{CUR if it == "Overview" else ""}>{it}</a></li>' for it in items)
        if label:
            out.append(f'<div><p class="side__group" id="ng{i}">{label}</p><ul aria-labelledby="ng{i}">{lis}</ul></div>')
        else:
            out.append(f'<ul>{lis}</ul>')
    out.append('</nav>')
    return "\n    ".join(out)

def side(status, name, date, place, groups=GROUPS, back="All events"):
    tag = {"live": "Live", "draft": "Draft", "archived": "Archived"}[status]
    lines = f'<span>{date}</span>' + (f'<span>{place}</span>' if place else '')
    return f'''<aside class="side">
  {LOCKUP}
  <div class="evcard">
    <a class="evcard__back" href="dashboard.html">{BACK}{back}</a>
    <div class="evcard__body"><span class="status status--{status}">{tag}</span><strong class="evcard__name">{name}</strong>{lines}</div>
  </div>
  {nav(groups)}
  <div class="side__foot">
    <span class="side__who">organizer@example.invalid</span>
    <button type="button" class="btn btn--quiet">Sign out</button>
  </div>
</aside>'''

def page(title, desc, body):
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="robots" content="noindex">
<meta name="description" content="{desc}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Saira+Condensed:wght@800&family=Albert+Sans:wght@400;500&family=Urbanist:ital,wght@1,800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="site.css">
<link rel="stylesheet" href="dashboard.css">
<link rel="stylesheet" href="event-admin.css">
</head>
{body}
</html>
'''


CAL = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><rect x="3.5" y="4.5" width="13" height="12" rx="1.5"/><path d="M3.5 8.5h13M7 3v3M13 3v3"/></svg>'
PIN = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 17s5.5-5 5.5-9a5.5 5.5 0 0 0-11 0c0 4 5.5 9 5.5 9z"/><circle cx="10" cy="8" r="2"/></svg>'
GAL = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="4" width="14" height="12" rx="1.5"/><path d="m3 13 4-4 4 4 2-2 4 4"/></svg>'
LIVE = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="M3.5 10h13M10 3.5c2 2 2 11 0 13M10 3.5c-2 2-2 11 0 13"/></svg>'

def crumbs(name):
    return f'<nav aria-label="Breadcrumb"><ol class="crumbs"><li>Rivertown Runners</li><li><a href="dashboard.html">Events</a></li><li aria-current="page">{name}</li></ol></nav>'

def evhead(name, cover, facts, acts):
    fig = (f'<figure class="evhead__cover" data-slot="cover-{cover}" data-alt="The event’s cover photo"><img src="img/{cover}.jpg" width="1920" height="1280" alt="" fetchpriority="high" style="object-position: 50% 40%"></figure>'
           if cover else '<span class="evhead__cover evhead__cover--none">No cover yet</span>')
    fs = "".join(f'<div><dt>{ico}<span class="visually-hidden">{lab}</span></dt><dd>{val}</dd></div>' for ico, lab, val in facts)
    return f'''<div>
      {crumbs(name)}
      <div class="evhead">
        {fig}
        <div><h1>{name}</h1><dl class="facts">{fs}</dl></div>
        <div class="acts">{acts}</div>
      </div>
    </div>'''

def journey(stages, label="Where this event is", fill=None):
    lis = []
    for st, name, line, sub in stages:
        if name == "Gallery closes":
            mark = '<span class="jmark jmark--finish" aria-hidden="true"></span>'
        else:
            mark = f'<span class="jmark" aria-hidden="true">{CHECK if st == "done" else ""}</span>'
        state = {"done": "Done", "now": "Now", "next": "Next"}[st]
        now = '<span class="jnow">Now</span>' if st == "now" else ""
        sty = f' style="--fill: {fill}"' if st == "now" and fill else ""
        subhtml = f'<span class="jsub">{sub}</span>' if sub else ""
        lis.append(f'<li class="is-{st}"{sty}>{mark}<span class="jstage">{name}<span class="visually-hidden">, {state}</span></span>{now}<span class="jline">{line}</span>{subhtml}</li>')
    return f'<section aria-labelledby="jt"><h2 class="visually-hidden" id="jt">{label}</h2><ol class="journey">{"".join(lis)}</ol></section>'

def needs(items, sub):
    if not items:
        return f'<section class="needs" aria-labelledby="nt"><div class="needs__head"><h2 id="nt">Needs you</h2></div><p class="clear" role="status">Nothing needs you right now.</p></section>'
    lis = "".join(f'<li class="need need--{t}"><span class="need__n">{n}</span><strong>{x}</strong><a class="link" href="#">{a}</a></li>' for t, n, x, a in items)
    return f'<section class="needs" aria-labelledby="nt"><div class="needs__head"><h2 id="nt">Needs you</h2><span>{sub}</span></div><ul>{lis}</ul></section>'

def panel(pid, title, link, body, extra=""):
    l = f'<a class="link" href="#">{link}</a>' if link else ""
    return f'<section class="panel{extra}" aria-labelledby="{pid}"><div class="panel__head"><h2 id="{pid}">{title}</h2>{l}</div>{body}</section>'

def funnel(rows):
    top = rows[0][1]
    lis = "".join(f'<li><span class="funnel__name">{n}</span><span class="funnel__bar" aria-hidden="true"><span style="width: {round(c / top * 100, 1)}%"></span></span><span class="funnel__n">{c:,}</span><span class="funnel__note">{note}</span></li>' for n, c, note in rows)
    return f'<ol class="funnel" aria-label="Photos from upload to published">{lis}</ol>'

def meter(label, used, of, note, tone=""):
    pct = min(100, round(used / of * 100, 1))
    nh = '<p class="meter__note">' + note + '</p>' if note else ''
    return f'<div class="meter{tone}"><dt>{label}<b>{used:,} of {of:,}</b></dt><dd><div class="meter__track" role="img" aria-label="{used:,} of {of:,}"><span style="width: {pct}%"></span></div>{nh}</dd></div>'

def kv(rows):
    return '<dl class="kv">' + "".join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k, v in rows) + '</dl>'

def km(m):
    return f"{m / 1000:.1f} km".replace(".0 km", " km") if m else "0 km"

def courses(rs):
    if not rs:
        return '<p class="quiet">No races yet. <a class="link" href="#">Add the first race</a>.</p>'
    out = []
    for name, dist, cps in rs:
        d = f"{km(dist)}, {len(cps)} checkpoints" if dist else "Distance not set"
        if not cps:
            track = '<p class="course2__none">No checkpoints yet. <a class="link" href="#">Add checkpoints</a></p>'
        else:
            even = any(c[1] is None for c in cps) or not dist
            lis = []
            for i, (cn, cd) in enumerate(cps):
                at = round(i / (len(cps) - 1) * 100, 2) if even else round(cd / dist * 100, 2)
                lis.append(f'<li style="--at: {at}%"><span>{cn}<small>{km(cd) if cd is not None else ""}</small></span></li>')
            track = f'<ol class="scale{" scale--even" if even else ""}" aria-label="Checkpoints along the {name} course">{"".join(lis)}</ol>'
        out.append(f'<li class="course2"><span class="course2__name"><strong>{name}</strong><span>{d}</span></span>{track}</li>')
    return '<ul class="courses">' + "".join(out) + '</ul>'

ACTS_LIVE = (f'<a class="btn btn--secondary btn--app" href="event.html">{EXT}View runner page<span class="visually-hidden">, opens the public event page</span></a>'
             '<button type="button" class="btn btn--plain">Unpublish</button><button type="button" class="btn btn--plain">Archive</button>')
RACES = [("Half marathon", 21097, [("Start line", 0), ("Canal bridge", 5000), ("Mall Road", 10500), ("Lawrence Garden", 16000), ("Finish line", 21097)]),
         ("10K", 10000, [("Start line", 0), ("Canal bridge", 5000), ("Finish line", 10000)]),
         ("Fun run", None, [])]

# ---------------- live
live_body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")}
<main class="main" id="main">
  <div class="main__inner">
    {evhead("City Half Marathon", "bib-6331", [(CAL, "Race day", "13 Dec 2026, 6:00 am (Asia/Karachi)"), (PIN, "Place", "Liberty Market, Lahore"), (GAL, "Gallery", "Paid gallery"), (LIVE, "Status", "Live since 1 Dec 2026")], ACTS_LIVE)}
    {journey([("done", "Set up", "All 6 steps done", ""),
              ("done", "Published", "1 Dec 2026", ""),
              ("done", "Race day", "13 Dec 2026, 3 days ago", ""),
              ("now", "Photos and sales", "Gallery open", ""),
              ("next", "Gallery closes", "When you archive the event", "Event face data is deleted then, or after 90 days")])}
    {needs([("bad", "12", "photos failed processing", "Open photo library"),
            ("warn", "488", "included photos left on your plan", "See prices and fees"),
            ("off", "Off", "Face search: runners can only find photos by bib", "Record the attestation")], "3 things")}
    <div class="grid grid--a">
      {panel("pt", "Photos", "Open photo library",
        '<div class="lead"><strong>63%</strong><span>of uploaded photos are live for runners</span></div>'
        + funnel([("Uploaded", 4986, "None still uploading. 14 uploads abandoned"),
                  ("Passed checks", 4512, "410 still being checked. 64 set aside: 46 duplicates, 8 rejected, 10 failed checks"),
                  ("Live for runners", 3120, "1,380 processing now. <b>12 failed processing</b>")])
        + '<p class="quiet">Updates when you reload.</p>')}
      {panel("plt", "Plan and usage", "Prices and fees",
        '<dl class="meters">'
        + meter("Runners on roster", 2340, 3000, "")
        + meter("Included photos used", 4512, 5000, "488 left, then PKR 20 for each extra photo.", " meter--warn")
        + '</dl>' + kv([("Plan fee", "PKR 150,000"), ("Each extra photo", "PKR 20"), ("Estimated extra fee", "None so far")]))}
    </div>
    <div class="grid grid--b">
      {panel("st", "Sales", "Sales and refunds",
        '<div class="lead lead--text"><strong>PKR 923,000</strong><span>net sales</span></div>'
        + kv([("Each photo", "PKR 500"), ("All of a runner’s photos", "PKR 2,500"), ("Gallery", "Paid"), ("Coupons", '<a class="link" href="#">Manage</a>')]))}
      {panel("tt", "Team and privacy", "Staff",
        '<div class="lead"><strong>4</strong><span>photographers assigned</span></div>'
        + kv([("Bib match review", '<a class="link" href="#">Open</a>'), ("Face search", '<span class="tag tag--off">Off</span>'), ("Selfies deleted", "Within 24 hours")]))}
      {panel("lt", "Runner page", "Details and branding",
        '<p class="quiet">What runners see on the event page.</p>'
        + kv([("Cover photo", "Set"), ("Logo", "Set"), ("Brand colour", '<span class="swatch" aria-hidden="true"></span>Set')]))}
    </div>
    {panel("ct", "Courses and checkpoints", "Edit races", courses(RACES) , "")}
  </div>
</main>
</body>'''
open(D + r"\event-admin.html", "w", encoding="utf-8").write(page("Overview, City Half Marathon · fotosho", "The fotosho staff event overview: where the event is, what needs you, photos, plan, sales and the courses.", live_body))

# ---------------- draft
steps = [("Event details", "Name, start date and time, and timezone", "Edit", True),
         ("Races and checkpoints", "At least one race with a checkpoint", "Add races", True),
         ("Roster", "Import the runners CSV so runners can sign in with their email", "Import CSV", False),
         ("Photographers", "Assign the staff who will upload", "Assign", True),
         ("Prices or free gallery", "Set photo prices, or switch the gallery to free", "Set prices", False),
         ("Branding", "Logo, cover image and brand colour (optional)", "Upload", False)]
done = sum(1 for s in steps if s[3])
lis = "".join(
    f'<li class="todo__item{" todo__item--done" if d else ""}"><span class="todo__mark" aria-hidden="true">{CHECK if d else i + 1}</span>'
    f'<strong>{t}{DONE if d else ""}</strong><span>{x}</span>'
    f'<a class="link" href="#">{a}<span class="visually-hidden">: {t}</span></a></li>' for i, (t, x, a, d) in enumerate(steps))
prog = "".join(f'<span{ON if s[3] else ""}></span>' for s in sorted(steps, key=lambda s: not s[3]))
draft_body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("draft", "New Year 5K", "1 Jan 2027", "Lakeside Promenade")}
<main class="main" id="main">
  <div class="main__inner">
    {evhead("New Year 5K", None, [(CAL, "Race day", "1 Jan 2027, 7:00 am (Asia/Karachi)"), (PIN, "Place", "Lakeside Promenade"), (GAL, "Gallery", "Paid gallery"), (LIVE, "Status", "Private draft")], '<button type="button" class="btn btn--primary btn--app">Publish event</button>')}
    {journey([("now", "Set up", f"{done} of 6 steps done", ""),
              ("next", "Published", "Not yet", ""),
              ("next", "Race day", "1 Jan 2027, in 16 days", ""),
              ("next", "Photos and sales", "After race day", ""),
              ("next", "Gallery closes", "When you archive the event", "Event face data is deleted then, or after 90 days")], fill=f"{round(done / 6 * 100)}%")}
    <section class="panel" aria-labelledby="ck-t">
      <div class="panel__head"><div><h2 id="ck-t">Get ready for race day</h2><p class="quiet">{done} of {len(steps)} done. This event is a private draft. Publishing lists it in the public event directory; a start time is required first.</p></div>
      <span class="progress" style="--steps: {len(steps)}" role="img" aria-label="{done} of {len(steps)} steps done">{prog}</span></div>
      <ol class="todo">{lis}</ol>
    </section>
    <div class="grid grid--a">
      {panel("pt", "Photos", "Upload", '<div class="lead lead--text"><strong>No photos yet</strong></div><p class="quiet">Photos arrive after race day. 2 photographers are assigned and can upload from Upload.</p>')}
      {panel("plt", "Plan and usage", "Prices and fees", '<dl class="meters">' + meter("Runners on roster", 0, 1000, "Import the roster CSV. Your plan covers up to 1,000 runners.") + meter("Included photos used", 0, 2000, "Then PKR 20 for each extra photo.") + '</dl>')}
    </div>
    {panel("ct", "Courses and checkpoints", "Edit races", courses([("5K", 5000, [("Start line", 0), ("Promenade turn", 2500), ("Finish line", 5000)])]))}
  </div>
</main>
</body>'''
open(D + r"\event-admin-draft.html", "w", encoding="utf-8").write(page("Overview, New Year 5K · fotosho", "The fotosho staff event overview for a draft event: the journey and the setup checklist.", draft_body))

# ---------------- states
def st(label, inner, cls="state"):
    return f'<div class="flow__step"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Loading the overview</p>'
states = [
    st("Loading", sk),
    st("Nothing needs you", needs([], "")),
    st("After a status change", '<p class="flash" role="status">Status updated.</p><p class="flash flash--bad" role="alert">That status change is not allowed from the current status.</p>'),
    st("Archived: the journey reaches the finish", journey([("done", "Set up", "Done", ""), ("done", "Published", "1 Nov", ""), ("done", "Race day", "1 Nov", ""), ("done", "Photos and sales", "Ended", ""), ("done", "Gallery closes", "Closed", "")]) + '<p class="quiet">This event is archived and no longer listed publicly. No status actions, no runner page link.</p>'),
    st("Plan: over the included photos", '<dl class="meters" style="width: 100%">' + meter("Included photos used", 5340, 5000, "340 over, at PKR 20 each. Estimated extra fee PKR 6,800.", " meter--over") + '</dl>'),
    st("Plan: no fee contract yet", panel("nf", "Plan and usage", "Prices and fees", '<p class="quiet">No fee contract for this event yet. Runners on roster: 2,340.</p>')),
    st("Publish needs a start date", '<div class="acts"><button type="button" class="btn btn--primary btn--app" disabled aria-describedby="why1">Publish event</button><span class="acts__why" id="why1">Set a start date first. <a class="link" href="#">Add it in Details</a></span></div>'),
    st("Unpublish, confirm", '<div class="dialog" role="dialog" aria-labelledby="d1" aria-modal="true"><h2 id="d1">Unpublish this event?</h2><p>It will disappear from the public event directory until you publish it again.</p><div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn btn--secondary btn--app">Unpublish</button></div></div>'),
    st("Archive, confirm", '<div class="dialog" role="dialog" aria-labelledby="d2" aria-modal="true"><h2 id="d2">Archive this event?</h2><p>It will be removed from the public event directory.</p><div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn btn--secondary btn--app">Archive</button></div></div>'),
    st("Photographer: upload only", panel("up", "Upload photos", None, '<p class="quiet">Add your photos for this event. They are checked and processed before anyone sees them.</p><a class="btn btn--primary btn--app" href="#" style="align-self: flex-start">Open upload</a>') + '<p class="quiet">Photographers see the event head, Overview and Upload, and no figures.</p>'),
    st("A figure that could not load", panel("fl", "Sales", "Sales and refunds", '<div class="lead lead--text"><strong>Not loaded</strong><span>Reload to try again</span></div><p class="quiet">One panel failing never stops the page.</p>')),
    st("Checkpoints without distances", '<div class="panel" style="width: 100%">' + courses([("Fun run", None, [("Start line", None), ("Park gate", None), ("Finish line", None)])]) + '<p class="quiet">Spaced evenly until distances are set.</p></div>'),
    st("Sales in two currencies", panel("sc", "Sales", "Sales and refunds", kv([("Net sales, PKR", "PKR 923,000"), ("Net sales, USD", "USD 1,240")]))),
    st("Staff without billing or manage rights", '<div class="mini"><span class="mini--wide">Needs you, without the face search card</span><span class="mini--wide">Photos, full width</span><span>Team and privacy</span><span>Runner page</span><span class="mini--wide">Courses and checkpoints</span></div><p class="quiet">No plan, sales or prices panels: those figures are not loaded for this role.</p>'),
    st("No races yet", panel("nr", "Courses and checkpoints", "Edit races", courses([]))),
    '<div class="flow__step"><p>Event card: archived, no date, a photographer</p><div class="state state--ink">'
    + '<div class="evcard"><div class="evcard__body"><span class="status status--archived">Archived</span><strong class="evcard__name">Night Run 5K</strong><span>1 Nov 2026</span><span>Old Town</span></div></div>'
    + '<div class="evcard"><div class="evcard__body"><span class="status status--draft">Draft</span><strong class="evcard__name">Spring Half Marathon</strong><span>Date not set</span></div></div>'
    + f'<div class="evcard"><a class="evcard__back" href="#">{BACK}All assigned events</a></div></div></div>',
]
states_body = f'''<body>
<main class="flow" id="main">
  <h1>Event overview, every state</h1>
  <p>Loading, nothing to do, status messages, an archived event, the plan over its limit or without a contract, publishing blocked, the two confirmations, the photographer’s view, a role without billing, a failed panel, courses without distances, two currencies and no races. Wording from the app.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\event-admin-states.html", "w", encoding="utf-8").write(page("Event overview states · fotosho", "Every state of the fotosho staff event overview.", states_body))
print("ok")
