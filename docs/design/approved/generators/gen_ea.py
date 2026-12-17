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
          ("Selling", ["Prices and usage", "Gallery mode", "Sales and refunds", "Coupons"]), ("Privacy", ["Face search"])]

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

def head(name, sub, acts):
    return f'''<div class="head">
      <div>
        <nav aria-label="Breadcrumb"><ol class="crumbs"><li>Rivertown Runners</li><li><a href="dashboard.html">Events</a></li><li aria-current="page">{name}</li></ol></nav>
        <h1>Overview</h1>
        <p class="head__sub">{sub}</p>
      </div>
      <div class="acts">{acts}</div>
    </div>'''

def stats(items):
    cells = "".join(f'<div><dt>{l}</dt><dd class="stats__fig{" stats__fig--text" if t else ""}">{v}</dd><dd class="stats__note">{n}</dd></div>' for l, v, n, t in items)
    return f'<dl class="stats">{cells}</dl>'

def note_link(text, ctx):
    return f'<a class="link" href="#">{text}<span class="visually-hidden">, {ctx}</span></a>'

def pipeline(segs, dup, rej):
    total = sum(c for _, _, c in segs)
    lane = "".join(f'<span class="k-{k}" style="width: {round(c / total * 100, 1)}%"></span>' for k, _, c in segs if c > 0)
    leg = "".join(f'<div><dt><span class="k-{k}" aria-hidden="true"></span>{l}</dt><dd>{c:,}</dd></div>' for k, l, c in segs)
    return f'''<section class="sec" aria-labelledby="pipe-t">
          <div class="sec__head"><h2 id="pipe-t">Photo pipeline</h2><span class="sec__aside">Updates when you reload</span></div>
          <div class="lane" aria-hidden="true">{lane}</div>
          <dl class="legend">{leg}</dl>
          <p class="also">Also: {dup} duplicates skipped, {rej} rejected. <a class="link" href="#">Open photo library</a></p>
        </section>'''

def attention(items):
    if not items:
        inner = '<p class="quiet">Nothing needs you right now.</p>'
    else:
        inner = '<ul class="attn">' + "".join(f'<li class="{t}"><strong>{x}</strong><a class="link" href="#">{a}</a></li>' for t, x, a in items) + '</ul>'
    return f'''<section class="sec" aria-labelledby="attn-t">
          <div class="sec__head"><h2 id="attn-t">Needs attention</h2></div>
          {inner}
        </section>'''

def races(rs, edit=True):
    rows = []
    for name, dist, cps in rs:
        if cps:
            track = '<ol class="track" aria-label="Checkpoints, in course order">' + "".join(f'<li>{c}</li>' for c in cps) + '</ol>'
        else:
            track = '<div class="track track--none"><p>No checkpoints yet</p></div>'
        rows.append(f'<li class="race"><span class="race__name"><strong>{name}</strong><span>{dist}</span></span>{track}</li>')
    body = '<ul class="races">' + "".join(rows) + '</ul>' if rs else '<p class="quiet">No races yet. <a class="link" href="#">Add the first race</a>.</p>'
    e = '<a class="link" href="#">Edit races</a>' if edit else ''
    return f'''<section class="sec" aria-labelledby="race-t">
        <div class="sec__head"><h2 id="race-t">Races and checkpoints</h2>{e}</div>
        {body}
      </section>'''

LIVE_RACES = [("Half marathon", "21,097 m", ["Start line", "Canal bridge", "Mall Road", "Lawrence Garden", "Finish line"]),
              ("10K", "10,000 m", ["Start line", "Canal bridge", "Finish line"]),
              ("Fun run", "Distance not set", [])]
SEGS = [("published", "Published", 3120), ("processing", "Processing", 1380), ("validating", "Validating", 410), ("failed", "Failed", 12)]

# ---- live
acts = (f'<a class="btn btn--secondary btn--app" href="event.html">{EXT}View runner page<span class="visually-hidden">, opens the public event page</span></a>'
        '<button type="button" class="btn btn--plain">Unpublish</button><button type="button" class="btn btn--plain">Archive</button>')
live = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")}
<main class="main" id="main">
  <div class="main__inner">
    {head("City Half Marathon", "This event is live in the public event directory.", acts)}
    {stats([("Photos published", "3,120", note_link("Photo library", "photos published"), False),
            ("Photos processing", "1,380", note_link("Photo library", "photos processing"), False),
            ("Runners on roster", "2,340", note_link("Roster", "runners on roster"), False),
            ("Net sales", "PKR 923,000", note_link("Sales and refunds", "net sales"), True)])}
    <div class="pair">
        {pipeline(SEGS, 46, 8)}
        {attention([("warn", "12 photos failed processing", "Open the photo library"), ("off", "Face search is off", "Record the attestation to turn it on")])}
    </div>
    {races(LIVE_RACES)}
  </div>
</main>
</body>'''
open(D + r"\event-admin.html", "w", encoding="utf-8").write(page("Overview, City Half Marathon · fotosho", "The fotosho staff event overview: status, figures, the photo pipeline, what needs attention and the race courses.", live))

# ---- draft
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
meter = "".join(f'<span{ON if s[3] else ""}></span>' for s in sorted(steps, key=lambda s: not s[3]))
draft = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("draft", "New Year 5K", "1 Jan 2027", "Lakeside Promenade")}
<main class="main" id="main">
  <div class="main__inner">
    {head("New Year 5K", "This event is a private draft. Publishing lists it in the public event directory; a start time is required first.", '<button type="button" class="btn btn--primary btn--app">Publish event</button>')}
    <section class="sec" aria-labelledby="ck-t">
      <div class="sec__head"><div><h2 id="ck-t">Get ready for race day</h2><p class="sec__aside">{done} of {len(steps)} done.</p></div>
      <span class="meter" style="--steps: {len(steps)}" role="img" aria-label="{done} of {len(steps)} steps done">{meter}</span></div>
      <ol class="todo">{lis}</ol>
    </section>
    {stats([("Photos published", "0", note_link("Photo library", "photos published"), False),
            ("Photos processing", "0", note_link("Photo library", "photos processing"), False),
            ("Runners on roster", "0", note_link("Roster", "runners on roster"), False),
            ("Net sales", "None yet", note_link("Sales and refunds", "net sales"), True)])}
    <div class="pair">
        <section class="sec" aria-labelledby="pipe-t">
          <div class="sec__head"><h2 id="pipe-t">Photo pipeline</h2><span class="sec__aside">Updates when you reload</span></div>
          <p class="quiet">No photos yet. Photographers upload from Upload once the event has them assigned.</p>
        </section>
        {attention([("off", "Face search is off", "Record the attestation to turn it on")])}
    </div>
    {races([("5K", "5,000 m", ["Start line", "Promenade turn", "Finish line"])])}
  </div>
</main>
</body>'''
open(D + r"\event-admin-draft.html", "w", encoding="utf-8").write(page("Overview, New Year 5K · fotosho", "The fotosho staff event overview for a draft event: the setup checklist before publishing.", draft))

# ---- states
def st(label, inner):
    return f'<div class="flow__step"><p>{label}</p><div class="state">{inner}</div></div>'
sk = '<div class="sk sk--stats"><span></span><span></span><span></span><span></span></div><div class="sk sk--sec"><span></span><span></span></div><div class="sk sk--lane"><span></span></div><p class="visually-hidden" role="status">Loading the overview</p>'
states = [
    st("Loading", sk),
    st("A figure that could not load", '<dl class="stats" style="grid-template-columns: repeat(2, minmax(0, 1fr))"><div><dt>Runners on roster</dt><dd class="stats__fig stats__fig--text">Not loaded</dd><dd class="stats__note">Reload to try again</dd></div><div><dt>Net sales</dt><dd class="stats__fig stats__fig--text">PKR 923,000</dd><dd class="stats__note"><a class="link" href="#">Sales and refunds</a></dd></div></dl><p>One figure failing never stops the page.</p>'),
    st("After a status change", '<p class="flash" role="status">Status updated.</p><p class="flash flash--bad" role="alert">That status change is not allowed from the current status.</p>'),
    st("Publish needs a start date", '<div class="acts"><button type="button" class="btn btn--primary btn--app" disabled aria-describedby="why1">Publish event</button><span class="acts__why" id="why1">Set a start date first. <a class="link" href="#">Add it in Details</a></span></div>'),
    st("Unpublish, confirm", '<div class="dialog" role="dialog" aria-labelledby="d1" aria-modal="true"><h2 id="d1">Unpublish this event?</h2><p>It will disappear from the public event directory until you publish it again.</p><div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn btn--secondary btn--app">Unpublish</button></div></div>'),
    st("Archive, confirm", '<div class="dialog" role="dialog" aria-labelledby="d2" aria-modal="true"><h2 id="d2">Archive this event?</h2><p>It will be removed from the public event directory.</p><div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn btn--secondary btn--app">Archive</button></div></div>'),
    st("Photographer: upload only", '<section class="sec callout" aria-labelledby="up-t"><div><h2 id="up-t">Upload photos</h2><p class="quiet">Add your photos for this event. They are checked and processed before anyone sees them.</p></div><a class="btn btn--primary btn--app" href="#">Open upload</a></section><p class="quiet">Photographers see Overview and Upload in the sidebar, and no figures.</p>'),
    st("Nothing needs attention", attention([])),
    st("No races yet", races([])),
    st("Archived event", '<div class="head"><div><p class="head__sub">This event is archived and no longer listed publicly.</p></div></div><p class="quiet">No status actions and no runner page link: the gallery is closed.</p>'),
    st("Net sales in two currencies", '<dl class="stats" style="grid-template-columns: minmax(0, 1fr)"><div><dt>Net sales</dt><dd class="stats__fig stats__fig--text stats__fig--lines"><span>PKR 923,000</span><span>USD 1,240</span></dd><dd class="stats__note"><a class="link" href="#">Sales and refunds</a></dd></div></dl><p class="quiet">One line per currency, never joined into one string.</p>'),
    '<div class="flow__step"><p>Event card: archived, no date, a photographer</p><div class="state state--ink">'
    + '<div class="evcard"><div class="evcard__body"><span class="status status--archived">Archived</span><strong class="evcard__name">Night Run 5K</strong><span>1 Nov 2026</span><span>Old Town</span></div></div>'
    + '<div class="evcard"><div class="evcard__body"><span class="status status--draft">Draft</span><strong class="evcard__name">Spring Half Marathon</strong><span>Date not set</span></div></div>'
    + f'<div class="evcard"><a class="evcard__back" href="#">{BACK}All assigned events</a></div></div></div>',
]
body = f'''<body>
<main class="flow" id="main">
  <h1>Event overview, every state</h1>
  <p>The organizer’s event overview while it loads, when a figure fails, after a status change, before publishing, the two confirmations, the photographer’s view, an archived event, the event card’s variants and the empty sections. Wording from the app.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\event-admin-states.html", "w", encoding="utf-8").write(page("Event overview states · fotosho", "Every state of the fotosho staff event overview.", body))
print("ok", done)
