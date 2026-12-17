# round 34: New event (org sidebar, Events current) and Invitations (the sign-in card) in the locked system
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_orgstaff.py", encoding="utf-8").read()
exec(src[:src.index("def phead():")])
def pages(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="details.css">\n<link rel="stylesheet" href="newevent.css">')
def side_ev(role="Owner", who="ayesha.s@example.invalid"):
    s = side_org(role, who)
    s = s.replace('<li><a href="dashboard.html">Events</a></li>', '<li><a href="dashboard.html" aria-current="page">Events</a></li>')
    return s.replace('<li><a href="#" aria-current="page">Staff and invitations</a></li>', '<li><a href="#">Staff and invitations</a></li>')
def shell_ev(main, title, desc, fname):
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side_ev()}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(pages(title, desc, body))
CLOCK = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="M10 6.5V10l2.5 1.5"/></svg>'

def nhead():
    return f'''<div class="nhead"><div><p class="head__crumb">{ORG}</p><h1>New event</h1></div><a class="btn btn--secondary btn--app" href="dashboard.html">Cancel</a></div>'''

def gallery_rows(mode="paid"):
    rows = [("paid", "Paid", "Runners buy their photos.", f'fotosho keeps 20% of each <span class="nowrap">sale. {NEW}</span>'),
            ("free", "Free", "Runners get their photos at no cost.", "")]
    out = ""
    for v, t, b, x in rows:
        ck = " checked" if v == mode else ""
        xx = f'<span class="grow__x">{x}</span>' if x else ""
        out += f'<label class="grow"><input type="radio" name="galleryMode" value="{v}"{ck}><span class="grow__t"><strong>{t}</strong><span>{b}</span>{xx}</span></label>'
    return f'<div class="grows" role="radiogroup" aria-labelledby="f3">{out}</div>'

def new_form(name="Lahore Night Run 2027", slug="lahore-night-run-2027", tz="Asia/Karachi", start="2027-02-14T19:00", place="Gulberg, Lahore", readback=(f"Runners will see {NEW}", "14 Feb 2027, 19:00 (Asia/Karachi)"), slug_err=None, flash="", mode="paid"):
    se = f'<span class="err" id="slug-err">{slug_err}</span>' if slug_err else ""
    inv = ' aria-invalid="true" aria-describedby="slug-hint slug-err"' if slug_err else ' aria-describedby="slug-hint"'
    rb = f'<p class="readback" role="status">{CLOCK}<span>{readback[0]}</span><strong>{readback[1]}</strong></p>' if readback else ""
    return f'''<form action="#" method="post" class="dform">
        {flash}
        <section class="fsec" aria-labelledby="f1"><div class="fsec__head"><h2 id="f1">Name</h2><p>On the event page, the event card and runners’ emails</p></div>
          <label class="field"><span>Event name</span><input name="name" required maxlength="200" value="{name}" placeholder="City Marathon 2027"></label>
          <label class="field"><span>Web address name</span><input name="slug" required maxlength="63" pattern="[a-z0-9]+(-[a-z0-9]+)*" value="{slug}" placeholder="city-marathon-2027"{inv}><span class="hint" id="slug-hint">Lowercase letters, digits and single hyphens. No spaces.</span>{se}</label>
        </section>
        <section class="fsec" aria-labelledby="f2"><div class="fsec__head"><h2 id="f2">When and where</h2><p>A start time is required before publishing</p></div>
          <div class="pair2">
            <label class="field"><span>Timezone</span><input name="timezoneName" required maxlength="64" value="{tz}" list="timezones"><span class="hint">Start typing a city, for example “Karachi” or “London”.</span></label>
            <label class="field"><span>Start date and time</span><input name="startsAt" type="datetime-local" value="{start}"><span class="hint">In the event’s timezone. Optional for now.</span></label>
          </div>
          {rb}
          <label class="field"><span>Location</span><input name="locationLabel" maxlength="200" value="{place}" placeholder="Optional"></label>
        </section>
        <section class="fsec" aria-labelledby="f3"><div class="fsec__head"><h2 id="f3">Gallery</h2><p>Change it later under Gallery mode</p></div>
          {gallery_rows(mode)}
        </section>
        <div class="savebar"><button type="submit" class="btn btn--primary btn--app">Create draft event</button><p>Drafts are private. Nothing is public until you publish.</p></div>
      </form>'''

STEPS = [("Event details", "Name, start date and time, and timezone"),
         ("Races and checkpoints", "At least one race with a checkpoint"),
         ("Roster", "Import the runners CSV so runners can sign in with their email"),
         ("Photographers", "Assign the staff who will upload"),
         ("Prices or free gallery", "Set photo prices, or switch the gallery to free"),
         ("Branding", "Logo, cover image and brand colour (optional)")]
def after_panel():
    lis = "".join(f'<li><span class="todo__mark" aria-hidden="true">{i + 1}</span><span><strong>{t}</strong><span>{x}</span></span></li>' for i, (t, x) in enumerate(STEPS))
    return f'''<aside class="aside" aria-label="After you create it">
        <section class="panel" aria-labelledby="af-t"><div class="panel__head"><h2 id="af-t">After you create it</h2></div>
          <p class="quiet">You land on the event’s overview as a private draft, with these steps to get ready for race day.</p>
          <ol class="nsteps">{lis}</ol>
          <p class="nwho">Owners and admins can create events.</p>
        </section>
      </aside>'''

main = f'''{nhead()}
    <div class="dgrid">
      {new_form()}
      {after_panel()}
    </div>'''
shell_ev(main, "New event · fotosho", "Create a draft event in fotosho: name, web address name, timezone, start, location and gallery.", "newevent.html")

# ---------------- New event, every state
def stx(label, inner, wide=False):
    return f'<section class="state{" state--wide" if wide else ""}" aria-label="{label}"><p class="state__l">{label}</p>{inner}</section>'
EMPTY = new_form(name="", slug="", tz="Asia/Karachi", start="", place="", readback=None)
states = f'''<div class="nhead"><div><p class="head__crumb">{ORG}</p><h1>New event, every state</h1></div></div>
    <div class="sgrid">
      {stx("Just opened: Asia/Karachi filled in, Paid chosen", EMPTY, True)}
      {stx("Web address name already used", FL("That conflicts with existing data (for example a duplicate web address name, code or email).", True) + '<p class="quiet">The form opens again empty, with Asia/Karachi and Paid; what was typed is gone.</p><p class="snew">Proposal: keep what was typed and mark the field ' + NEW + '</p><label class="field"><span>Web address name</span><input value="city-half-marathon" aria-invalid="true" aria-describedby="e1"><span class="err" id="e1">Another event already uses this web address name.</span></label>')}
      {stx("A value the server refused", FL("Some values are invalid. Check the form and try again.", True) + '<p class="quiet">The browser checks the required fields and the web address name first, so this is usually a timezone that is not in the list, such as “Lahore”.</p><p class="snew">Proposal for the timezone hint ' + NEW + '</p><p class="hint">Pick a timezone from the list, for example Asia/Karachi.</p>')}
      {stx("No start time yet", '<p class="readback" role="status">' + CLOCK + '<span>Runners will see ' + NEW + '</span><strong>Not scheduled. Add a start date before publishing.</strong></p>' + '<p class="quiet">The draft is created without a start; the Event details step stays open until it has one, and it is needed to publish.</p>')}
      {stx("Not allowed, or the service is down", FL("You don't have permission to do that.", True) + FL("This feature is not available right now.", True) + FL("Something went wrong. Try again.", True))}
      {stx("Photographer, billing or viewer", '<p>The New event page is not offered: the events list has no New event button for them, and the address shows Not found.</p>')}
      {stx("Created", FL("Created.") + '<p class="quiet">Shown at the top of the new event’s overview, where the draft opens with its setup steps.</p>')}
    </div>'''
shell_ev(states, "New event, every state · fotosho", "Every state of the fotosho New event page.", "newevent-states.html")

# ---------------- Invitations (the sign-in card)
FOOT = open(D + r"\signin.html", encoding="utf-8").read()
HEAD_END = FOOT.index("<body")
HEAD = FOOT[:HEAD_END].replace('<link rel="stylesheet" href="signin.css">', '<link rel="stylesheet" href="signin.css">\n<link rel="stylesheet" href="invites.css">')
FOOTER = FOOT[FOOT.index('<footer class="foot">'):FOOT.index("</footer>") + 9]
SIDE = FOOT[FOOT.index('<header class="auth__side">'):FOOT.index("</header>") + 9]
def inv_page(title, panel, back=True):
    side = SIDE if back else SIDE.replace('<a class="auth__back" href="index.html#events">Back to events</a>', '')
    side = side.replace('<a class="auth__back" href="index.html#events">Back to events</a>', '<a class="auth__back" href="dashboard.html">Back to dashboard</a>')
    head = HEAD.replace(HEAD[HEAD.index("<title>"):HEAD.index("</title>") + 8], f"<title>{title}</title>")
    return f'''{head}<body class="auth-page">
<a class="skip" href="#main">Skip to content</a>
<div class="auth" id="top">
  <div class="auth__card">
    {side}
    <main class="auth__main" id="main">
      <div class="auth__panel">
        {panel}
      </div>
    </main>
  </div>
</div>
{FOOTER}
</body>
</html>'''
IDOES = {"photographer": "Uploads to the events they add you to", "admin": "Runs every event; can’t change owners or admins", "billing": "Prices, sales and payouts"}
def invite(org, tile, role, rev=3, mid="m1", first=True):
    btn = "btn--primary" if first else "btn--ink"
    return f'''<li class="inv"><span class="inv__tile" aria-hidden="true">{tile}</span><div class="inv__b"><h2>{org}</h2><p>You are invited as <strong>{ROLE[role]}</strong>. <span class="inv__does">{IDOES[role]}. {NEW}</span></p></div>
          <form action="#" method="post"><input type="hidden" name="membershipId" value="{mid}"><input type="hidden" name="invitationRevision" value="{rev}"><button type="submit" class="btn {btn}">Accept invitation</button></form></li>'''
SIGNOUT = f'<div class="inv__out"><span>Signed in as bilal.k@example.invalid {NEW}</span><button type="button" class="btn btn--secondary">Sign out</button></div>'
def inv_panel(items, flash=""):
    if items:
        body = f'<p class="inv__lede">Accepting an invitation gives you that role’s access in the organization.</p><ul class="invs">{"".join(items)}</ul>'
    else:
        body = '<div class="inv__none"><h2>No invitations waiting</h2><p>When an organization invites this email address, the invitation appears here.</p></div>'
    return f'<h1>Invitations</h1>{flash}{body}{SIGNOUT}'
open(D + r"\invitations.html", "w", encoding="utf-8").write(inv_page("Invitations · fotosho", inv_panel([invite(ORG, "RR", "photographer")]), back=False))
# states as a sheet of panels in the same card
def ist(label, inner):
    inner = inner.replace("<h2>", "<h3>").replace("</h2>", "</h3>").replace("<h1>Invitations</h1>", "<h2>Invitations</h2>")
    return f'<section class="istate" aria-label="{label}"><p class="istate__l">{label}</p>{inner}</section>'
BACK = '<a class="link inv__back" href="dashboard.html">Back to dashboard</a>'
ISTATES = [ist("Two organizations at once, already on the dashboard", BACK + inv_panel([invite(ORG, "RR", "photographer"), invite("Demo Sports Pakistan", "DS", "admin", 1, "m2", first=False)])),
           ist("Nothing waiting", inv_panel([])),
           ist("The invitation changed meanwhile", inv_panel([invite(ORG, "RR", "billing", 4)], FL("That conflicts with existing data (for example a duplicate web address name, code or email).", True)) + f'<p class="istate__n">The list reloads with the current invitation. Proposal: “This invitation changed. Check it and accept again.” {NEW}</p>'),
           ist("The invitation was withdrawn, or the organization closed", inv_panel([], FL("Not found, or not available to you.", True)) + '<p class="istate__n">That organization is gone from the reloaded list.</p>'),
           ist("Accepted", FL("Invitation accepted.") + '<p class="istate__n">Usually accepting opens the events list of the first organization you belong to, with this message on top. Only with nowhere to land does it come back here, the list empty.</p>')]
sheet = f'''{HEAD.replace(HEAD[HEAD.index("<title>"):HEAD.index("</title>") + 8], "<title>Invitations, every state · fotosho</title>")}<body class="auth-page">
<a class="skip" href="#main">Skip to content</a>
<main class="isheet" id="main"><h1 class="isheet__h">Invitations, every state</h1><div class="isheet__grid">{"".join(ISTATES)}</div></main>
{FOOTER}
</body>
</html>'''
open(D + r"\invitations-states.html", "w", encoding="utf-8").write(sheet)
print("ok")
