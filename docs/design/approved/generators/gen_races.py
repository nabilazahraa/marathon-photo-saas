# builds hallmark-home/races*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Races and checkpoints"
exec(src)

def page3(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="races.css">')

PLUS = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>'
ALERT = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/></svg>'
INFO = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="M10 9v4.5M10 6.5v.01"/></svg>'
MINUS = '<svg class="ico ico--open" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12"/></svg>'
OKI = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3.5 3.5L15 7"/></svg>'
LOCK = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><rect x="4.5" y="9" width="11" height="8" rx="1.5"/><path d="M7 9V6.5a3 3 0 0 1 6 0V9"/></svg>'

LOCK_SM = LOCK.replace('class="ico"', 'class="ico ico--sm"')

def kmf(m):
    if m is None:
        return "Not set"
    v = m / 1000
    return (f"{v:.1f}".rstrip("0").rstrip(".") if v < 100 else f"{v:.0f}") + " km"

def metres(m):
    return "" if m is None else f"{m:,} m"

def track(name, dist, cps):
    live = [c for c in cps if c[3] == "active"]
    if not live:
        return None
    even = any(c[1] is None for c in live) or not dist
    lis = []
    for i, (cn, cd, _o, _s) in enumerate(live):
        at = round(i / (len(live) - 1) * 100, 2) if even and len(live) > 1 else (0 if even else round(min(cd, dist) / dist * 100, 2))
        lis.append(f'<li style="--at: {at}%"><span><span class="scale__n">{cn}</span><small>{kmf(cd) if cd is not None else ""}</small></span></li>')
    ats = [float(l.split("--at: ")[1].split("%")[0]) for l in lis]
    stagger = any(b - a < 12 for a, b in zip(ats, ats[1:]))
    cls = "scale" + (" scale--even" if even else "") + (" scale--stagger" if stagger else "")
    return f'<ol class="{cls}" aria-label="Checkpoints along the {name} course">{"".join(lis)}</ol>'

def cp_rows(cps, dist, manage, editing=None):
    rows, prev, pos = [], None, 0
    for cn, cd, order, stt in cps:
        pos += 1
        if editing == cn:
            rows.append(f'''<tr class="is-editing"><td colspan="5"><form class="frow" action="#" method="post" aria-label="Edit checkpoint {cn}">
              <label class="field"><span>Checkpoint name</span><input name="name" required maxlength="120" value="{cn}"></label>
              <label class="field field--n"><span>Distance (m)</span><input name="distanceM" type="number" min="0" value="{cd if cd is not None else ""}" aria-describedby="cpd-read"></label>
              <label class="field field--xs"><span>Sort number</span><input name="sortOrder" type="number" required value="{order}"></label>
              <label class="field field--n"><span>Status</span><select name="status"><option value="active" selected>Active</option><option value="archived">Archived</option></select></label>
              <span class="frow__acts"><button type="submit" class="btn btn--secondary btn--sm">Save</button><button type="button" class="btn btn--plain btn--row">Cancel</button></span>
            </form><p class="readout" id="cpd-read">{kmf(cd)} from the start</p></td></tr>''')
            if stt == "active" and cd is not None:
                prev = cd
            continue
        if stt == "active" and cd is not None:
            if dist and cd > dist:
                gap = f'<span class="warn">{ALERT}Past the {kmf(dist)} finish</span>'
            elif prev is not None and cd < prev:
                gap = f'<span class="warn">{ALERT}Before the one above</span>'
            elif prev is None:
                gap = '<span class="gap">Start</span>' if cd == 0 else f'<span class="gap">{kmf(cd)} in</span>'
            else:
                gap = f'<span class="gap">+{kmf(cd - prev)}</span>'
            prev = cd
        elif stt == "archived":
            gap = ""
        else:
            gap = '<span class="gap">Not set</span>'
        tag = ' <span class="tag tag--archived">Archived</span>' if stt == "archived" else ""
        act = f'<button type="button" class="btn btn--plain btn--row">Edit<span class="visually-hidden"> {cn}</span></button>' if manage else ""
        trc = ' class="is-archived"' if stt == "archived" else ""
        at_txt = kmf(cd) if cd is not None else "Not set"
        rows.append(f'<tr{trc}><td>{pos}</td><td><span class="cpname">{cn}</span>{tag}</td><td class="num" data-label="At">{at_txt}</td><td class="num" data-label="Gap">{gap}</td><td>{act}</td></tr>')
    return "".join(rows)

def addcp(race, opened=False, filled=None):
    vals = filled or ("", "")
    return f'''<details class="addcp"{" open" if opened else ""}><summary>{PLUS.replace('class="ico"', 'class="ico ico--closed"')}{MINUS}Add a checkpoint<span class="visually-hidden"> to {race}</span></summary>
            <form class="frow" action="#" method="post">
              <label class="field"><span>Checkpoint name</span><input name="name" required maxlength="120" placeholder="Finish line" value="{vals[0]}"></label>
              <label class="field field--n"><span>Distance (m)</span><input name="distanceM" type="number" min="0" placeholder="Optional" value="{vals[1]}"></label>
              <button type="submit" class="btn btn--secondary btn--sm">Add checkpoint</button>
            </form><p class="hint addcp__hint">Added at the end of the list. Change its sort number to move it.</p></details>'''

def race_block(pos, name, code, dist, cps, status="active", manage=True, editing_cp=None, edit_race=False, add_open=False, add_fill=None, rid="r"):
    active = [c for c in cps if c[3] == "active"]
    arch_n = len(cps) - len(active)
    cpline = f"{len(active)} active" + (f", {arch_n} archived" if arch_n else "")
    tag = '<span class="tag tag--archived">Archived</span>' if status == "archived" else ""
    acts = f'<div class="race__acts">{tag}' + (f'<button type="button" class="btn btn--plain">Edit race<span class="visually-hidden"> {name}</span></button>' if manage and not edit_race else "") + '</div>'
    if edit_race:
        head = f'''<form class="editrace" action="#" method="post" aria-labelledby="{rid}-t">
          <div class="editrace__top"><h3 id="{rid}-t">Edit {name}</h3><span class="editrace__fixed">{LOCK_SM}Code <span class="code">{code}</span> is fixed: the roster uses it</span></div>
          <div class="frow">
            <label class="field"><span>Race name</span><input name="name" required maxlength="120" value="{name}"></label>
            <label class="field field--n"><span>Distance (m)</span><input name="distanceM" type="number" min="1" value="{dist}" aria-describedby="{rid}-km"><span class="readout" id="{rid}-km">{kmf(dist)}</span></label>
            <label class="field field--xs"><span>Sort number</span><input name="sortOrder" type="number" required value="{pos}" aria-describedby="{rid}-oh"><span class="hint" id="{rid}-oh">Lower first</span></label>
            <label class="field field--n"><span>Status</span><select name="status"><option value="active" selected>Active</option><option value="archived">Archived</option></select><span class="hint">Archived: no new checkpoints, and roster rows with its code are refused</span></label>
          </div>
          <span class="frow__acts"><button type="submit" class="btn btn--secondary btn--sm">Save race</button><button type="button" class="btn btn--plain">Cancel</button></span>
        </form>'''
    else:
        head = ""
    tr = track(name, dist, cps)
    if tr:
        trk = f'<div class="race__track">{tr}</div>'
    elif not cps:
        trk = '<p class="race__none">No checkpoints yet. Add the places along the course where photos are taken.</p>' if manage else '<p class="race__none">No checkpoints yet.</p>'
    else:
        trk = '<p class="race__none">Every checkpoint is archived.</p>'
    table = ""
    if cps:
        table = f'''<table class="cps"><caption class="visually-hidden">Checkpoints of the {name}, in order</caption>
          <thead><tr><th scope="col">Order</th><th scope="col">Checkpoint</th><th scope="col" class="num">At</th><th scope="col" class="num">Gap</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead>
          <tbody>{cp_rows(cps, dist, manage, editing_cp)}</tbody></table>'''
    add = ""
    if manage:
        add = addcp(name, add_open, add_fill) if status == "active" else '<p class="addcp__none">Archived races take no new checkpoints, and a roster import refuses rows with code {code}. Set the race to Active to change that.</p>'
    dline = f'{kmf(dist)}' if dist else 'Not set'
    return f'''<section class="race{" race--archived" if status == "archived" else ""}" aria-labelledby="{rid}">
        <div class="race__head">
          <span class="race__pos" aria-label="Order {pos}">{pos}</span>
          <div class="race__title"><h2 id="{rid}">{name}</h2>
            <dl class="race__meta"><div><dt>Code</dt><dd><span class="code">{code}</span></dd></div><div><dt>Distance</dt><dd>{dline}</dd></div><div><dt>Checkpoints</dt><dd>{cpline if cps else "None"}</dd></div></dl></div>
          {acts}
        </div>
        {head}
        {trk}
        {table}
        {add}
      </section>'''

def rhead(manage=True):
    btn = f'<a class="btn btn--secondary btn--app" href="#add">{PLUS}Add a race</a>' if manage else ""
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="rhead"><h1>Races and checkpoints</h1>
        <p class="rhead__lede">A race is a distance runners enter, such as a 10K. Checkpoints are the places along it where photos are taken.</p>
        {btn}</div></div>'''

def rsum(races_n, cps_n, arch_n, fixes):
    if fixes:
        fx = "".join(f'<li>{INFO}<span>{t}</span><a class="link" href="#{h}">{a}<span class="visually-hidden">: {t}</span></a></li>' for t, a, h in fixes)
        fl = f'<div><p class="fixes__title">Not filled in yet</p><ul class="fixes">{fx}</ul></div>'
    else:
        fl = f'<ul class="fixes fixes--clear"><li>{OKI}<span>Every active race has a distance and checkpoints.</span></li></ul>'
    return f'''<section class="rsum" aria-label="Summary">
      <dl><div><dt>Races</dt><dd>{races_n}</dd></div><div><dt>Active checkpoints</dt><dd>{cps_n}</dd></div><div><dt>Archived races</dt><dd>{arch_n}</dd></div></dl>
      {fl}
    </section>'''

def arch(items, manage=True):
    lis = "".join(f'<li><span><strong>{n}</strong><span class="code">{c}</span></span><span>{d}</span>' + (f'<button type="button" class="btn btn--plain btn--row">Edit<span class="visually-hidden"> {n}</span></button>' if manage else "<span></span>") + '</li>' for n, c, d in items)
    return f'<section class="arch" aria-labelledby="ar-t"><h2 id="ar-t">Archived races</h2><ul>{lis}</ul></section>'

def addrace(name="", code="", dist="", code_err=None, flash=None):
    inv = ' aria-invalid="true" aria-describedby="code-err code-hint"' if code_err else ' aria-describedby="code-hint"'
    ce = f'<span class="err" id="code-err">{code_err}</span>' if code_err else ""
    ro = f'<span class="readout">{kmf(int(dist))}</span>' if dist else '<span class="hint">For example 10000 for a 10K</span>'
    fl = f'<p class="flash flash--bad" role="alert">{flash}</p>' if flash else ""
    return f'''<section class="addrace" id="add" aria-labelledby="add-t">
      <div class="addrace__why"><h2 id="add-t">Add a race</h2><p>Add each distance runners can enter. Checkpoints come after, on the race.</p></div>
      <form action="#" method="post">
        {fl}
        <div class="frow">
          <label class="field"><span>Race name</span><input name="name" required maxlength="120" placeholder="10K" value="{name}"></label>
          <label class="field"><span>Short code</span><input name="code" required maxlength="40" pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="10k" value="{code}"{inv}><span class="hint" id="code-hint">Lowercase letters, digits and hyphens.</span>{ce}</label>
          <label class="field field--n"><span>Distance (m)</span><input name="distanceM" type="number" min="1" placeholder="10000" value="{dist}">{ro}</label>
        </div>
        <p class="rule">{LOCK}<span>The short code cannot be changed later. Your roster CSV uses it: race_category must match the code of an active race, in any case.</span></p>
        <span class="frow__acts"><button type="submit" class="btn btn--primary btn--app">Add race</button></span>
      </form>
    </section>'''

HALF = [("Start line", 0, 0, "active"), ("Canal bridge", 5000, 1, "active"), ("Mall Road", 10500, 2, "active"), ("Lawrence Garden", 16000, 3, "active"), ("Old stadium gate", 18500, 4, "archived"), ("Finish line", 21097, 5, "active")]
TENK = [("Start line", 0, 0, "active"), ("Canal bridge", 5000, 1, "active"), ("Canal bridge water station", 5400, 2, "active"), ("Finish line", 10000, 3, "active")]
TENK3 = [("Start line", 0, 0, "active"), ("Canal bridge", 5000, 1, "active"), ("Finish line", 10000, 2, "active")]
FIXES = [("Fun run has no distance", "Set it", "r3"), ("Fun run has no checkpoints", "Add one", "r3")]

def shell(main, title, desc, fname, manage=True):
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(page3(title, desc, body))

# ---------------- full page
shell(f'''{rhead()}
    {rsum(3, 9, 1, FIXES)}
    {race_block(1, "Half marathon", "half", 21097, HALF, rid="r1")}
    {race_block(2, "10K", "10k", 10000, TENK, rid="r2")}
    {race_block(3, "Fun run", "fun-run", None, [], rid="r3")}
    {arch([("Kids dash", "kids", "1 km, 2 checkpoints")])}
    {addrace()}''', "Races and checkpoints, City Half Marathon · fotosho", "The fotosho staff page for an event's races and checkpoints: each course drawn to scale over its checkpoints.", "races.html")

# ---------------- editing
shell(f'''{rhead()}
    <p class="flash" role="status">Saved.</p>
    {race_block(1, "Half marathon", "half", 21097, HALF, edit_race=True, editing_cp="Mall Road", rid="r1")}
    {race_block(2, "10K", "10k", 10000, TENK3, add_open=True, add_fill=("Water station", "7500"), rid="r2")}
    {addrace("Fun run", "fun-run", "3000")}''', "Editing races, City Half Marathon · fotosho", "Editing a race and a checkpoint, adding a checkpoint and a race.", "races-edit.html")

# ---------------- states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Loading races</p>'
FUN_EVEN = [("Start line", None, 0, "active"), ("Park gate", None, 1, "active"), ("Finish line", None, 2, "active")]
PAST = [("Start line", 0, 0, "active"), ("Canal bridge", 5000, 1, "active"), ("Park gate", 12000, 2, "active")]
states = [
    st("Loading", sk),
    st("No races yet, can manage", '<p class="race__none" style="width: 100%">No races yet. Add the first one below.</p>' + addrace()),
    st("No races yet, view only", '<p class="race__none" style="width: 100%">No races yet.</p>'),
    st("View only: no edit, no adding", race_block(1, "10K", "10k", 10000, TENK3, manage=False, rid="s1")),
    st("All set", rsum(2, 8, 0, [])),
    st("Saved and created", '<p class="flash" role="status">Saved.</p><p class="flash" role="status">Created.</p>'),
    st("Short code already used (proposal: the field line, checked against the codes on the page; the app sends only the notice)", addrace("10K", "10k", "10000", "Already used by a race in this event.", "That conflicts with existing data (for example a duplicate web address name, code or email).")),
    st("Short code not allowed (proposal: our wording in place of the browser’s pattern message)", '<form action="#" style="width: 100%"><label class="field"><span>Short code</span><input name="code" value="Half Marathon" aria-invalid="true" aria-describedby="c2"><span class="err" id="c2">Use lowercase letters, digits and single hyphens, for example half-marathon.</span></label></form>'),
    st("A checkpoint past the finish", race_block(2, "10K", "10k", 10000, PAST, rid="s2")),
    st("Listed out of distance order",  race_block(2, "10K", "10k", 10000, [("Start line", 0, 0, "active"), ("Canal bridge", 5000, 1, "active"), ("Finish line", 10000, 2, "active"), ("Water station", 7500, 3, "active")], rid="s5")),
    st("Checkpoints without distances: spaced evenly", race_block(3, "Fun run", "fun-run", None, FUN_EVEN, rid="s3")),
    st("An archived race", race_block(4, "Kids dash", "kids", 1000, [("Start line", 0, 0, "active"), ("Finish line", 1000, 1, "active")], status="archived", rid="s4")),
    st("Added to a race just archived", '<p class="flash flash--bad" role="alert">That status change is not allowed from the current status.</p><p>The race was archived first. Set it to Active to add checkpoints.</p>'),
    st("A crowded course: labels take two rows when checkpoints sit close; long names are cut on the course and shown whole in the table", race_block(1, "Half marathon", "half", 21097, [("Start line", 0, 0, "active"), ("Canal bridge", 5000, 1, "active"), ("Canal bridge water station", 5300, 2, "active"), ("Mall Road", 10500, 3, "active"), ("Mall Road water station", 10800, 4, "active"), ("Lawrence Garden, by the main gate on the Canal Road side", 16000, 5, "active"), ("Jinnah Garden", 18000, 6, "active"), ("Finish line", 21097, 7, "active")], manage=False, rid="s6"), wide=True),
    st("Bad values or no permission", '<p class="flash flash--bad" role="alert">Some values are invalid. Check the form and try again.</p><p class="flash flash--bad" role="alert">You don’t have permission to do that.</p>'),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Races and checkpoints, every state</h1>
  <p>Loading, no races, the view-only role, all set, saved, a code clash or bad code, a checkpoint past the finish, checkpoints with no distance, an archived race and the error notices. Wording from the app.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\races-states.html", "w", encoding="utf-8").write(page3("Races and checkpoints states · fotosho", "Every state of the fotosho races and checkpoints page.", sbody))
print("ok")
