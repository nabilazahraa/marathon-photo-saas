# builds hallmark-home/orgstaff*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Staff"
exec(src)

def pages(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="orgstaff.css">')
def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
NOTEI = ico('<circle cx="10" cy="10" r="7"/><path d="M10 9v5M10 6.5v.01"/>')
CHK = ico('<path d="m5 10 3.5 3.5L15 7"/>')
PLUS = ico('<path d="M10 4v12M4 10h12"/>')
NEW = '<span class="tag tag--new">New</span>'
FL = lambda t, bad=False: f'<p class="flash{" flash--bad" if bad else ""}" role="{"alert" if bad else "status"}">{t}</p>'
PNOTE = lambda t: f'<p class="pnote" role="note">{NOTEI}<span>{t}</span></p>'
ORG = "Rivertown Runners"
DOES = {"owner": "Everything", "admin": "All but owners and admins", "photographer": "Uploads to their events", "billing": "Prices, sales and payouts", "viewer": "Sees their events"}
ROLE = {"owner": "Owner", "admin": "Admin", "photographer": "Photographer", "billing": "Billing", "viewer": "Viewer"}

LOGO = '''<svg viewBox="0 0 100 100" width="30" height="30" fill="none" aria-hidden="true"><path class="stroke-ink" d="M49.65 30A20 20 0 0 0 41.55 68.13M50.35 70A20 20 0 0 0 58.45 31.87" stroke-width="12"/><path class="stroke-ink" d="M8 36V22q0-14 14-14h14" stroke-width="12" stroke-linecap="round"/><path class="stroke-accent" d="M92 64v14q0 14-14 14H64" stroke-width="12" stroke-linecap="round"/></svg>'''
def side_org(role="Owner", who="ayesha.s@example.invalid"):
    return f'''<aside class="side">
  <div class="side__brand"><a class="lockup" href="dashboard.html" aria-label="fotosho dashboard">
          {LOGO}
          <span class="lockup__word">fotosho<span class="lockup__dot">.</span></span>
        </a></div>
  <details class="ws">
    <summary><span class="ws__tile" aria-hidden="true">RR</span><span class="ws__copy"><strong>{ORG}</strong><span>{role}</span></span><svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4"/></svg><span class="visually-hidden">Switch workspace</span></summary>
    <ul>
      <li><a href="#">Invitations</a></li>
    </ul>
  </details>
  <nav class="side__nav" aria-label="Organization">
    <ul>
      <li><a href="dashboard.html">Events</a></li>
      <li><a href="#" aria-current="page">Staff and invitations</a></li>
      <li><a href="#">Payouts</a></li>
    </ul>
  </nav>
  <div class="side__foot">
    <span class="side__who">{who}</span>
    <button type="button" class="btn btn--quiet">Sign out</button>
  </div>
</aside>'''

def shell(main, title, desc, fname, role="Owner", who="ayesha.s@example.invalid"):
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side_org(role, who)}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(pages(title, desc, body))

def phead():
    return f'''<div><p class="head__crumb">{ORG}</p>
      <div class="phead"><h1>Staff and invitations</h1>
        <p class="phead__lede">Who can sign in to {ORG}, and what each person can do. Owners and admins work on every event; photographers only on events they’re added to.</p>
        <div class="phead__acts"><a class="btn btn--plain btn--app" href="#invite">{PLUS}Invite someone</a></div></div></div>'''

def stand(cells, sfx=""):
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    return f'<section class="stand" aria-labelledby="st-t{sfx}"><h2 id="st-t{sfx}" class="visually-hidden">Your team at a glance</h2><ul class="stand__row stand__row--3">{lis}</ul></section>'
def stand_main(sfx="", waiting=2):
    return stand([("8", "Active", "Can sign in and work now", " is-key"),
                  (str(waiting), "Waiting to accept", "No access until they accept", ""),
                  ("1", "Removed", "Can be invited again", "")], sfx)

# --- waiting to accept: each invitation's path
WAIT = [(None, "m.tariq@example.invalid", "photographer", "14 Dec 2026"),
        (None, "nadia.k@example.invalid", "admin", "16 Dec 2026")]
CUR = ' aria-current="step"'
def path(role, when):
    last = ("On an event", "You add them") if role in ("photographer", "billing", "viewer") else ("Every event", "Once they accept")
    steps = [("done", "Invited", when), ("now", "Accepts", "Under Invitations"), ("next", last[0], last[1])]
    lis = "".join(f'<li class="path__s path__s--{s}"{CUR if s == "now" else ""}><span class="path__m" aria-hidden="true">{CHK if s == "done" else i + 1}</span><span class="path__t"><strong>{t}</strong>{f"<span>{d}</span>" if d else ""}</span></li>' for i, (s, t, d) in enumerate(steps))
    return f'<ol class="path" aria-label="Where this invitation stands">{lis}</ol>'
def who(name, email, extra=""):
    nm = name if name else '<span class="none">No name yet</span>'
    return f'<span class="pp"><span class="pp__name">{nm}{extra}</span><span class="pp__mail">{email}</span></span>'
def wait_list(rows=WAIT, new=None):
    lis = ""
    for name, email, role, when in rows:
        c = ' class="is-new"' if email == new else ""
        lis += f'''<li{c}><div class="wl__who">{who(name, email)}<span class="wl__meta">{ROLE[role]}</span></div>{path(role, when)}
          <form action="#" class="wl__act"><button type="button" class="btn btn--plain btn--sm">Change role<span class="visually-hidden">: {email}</span></button><button type="submit" class="btn btn--plain btn--danger btn--sm">Withdraw<span class="visually-hidden"> the invitation to {email}</span></button></form></li>'''
    return f'<ul class="wl">{lis}</ul>'
def wait_sec(rows=WAIT, new=None):
    n = len(rows)
    return f'''<section class="sec" aria-labelledby="wa-t"><div class="sec__head"><div><h2 id="wa-t">Waiting to accept</h2><p class="sec__note">{n} invitation{"s" if n != 1 else ""}. They can’t see any event until they sign in and accept.</p></div></div>
      {wait_list(rows, new)}</section>'''

# --- the team
TEAM = [("Ayesha Siddiq", "ayesha.s@example.invalid", "owner", "Every event", "2 Nov 2026", "me"),
        ("Kamran Yusuf", "kamran.y@example.invalid", "admin", "Every event", "2 Nov 2026", ""),
        ("Sana Iqbal", "sana.i@example.invalid", "photographer", "2 events", "18 Nov 2026", ""),
        ("Bilal Khan", "bilal.k@example.invalid", "photographer", "2 events", "18 Nov 2026", ""),
        ("Omar Farooq", "omar.f@example.invalid", "photographer", "1 event", "25 Nov 2026", ""),
        ("Zoya Mirza", "zoya.m@example.invalid", "photographer", "none", "9 Dec 2026", ""),
        ("Hira Aslam", "hira.a@example.invalid", "billing", "1 event", "20 Nov 2026", "paused"),
        ("Faisal Butt", "faisal.b@example.invalid", "viewer", "none", "1 Dec 2026", "paused")]

def editor(name, role, choice, sfx, events="2 events"):
    opts = [("photographer", "Uploads to the events they’re added to"),
            ("admin", "Works on every event and manages staff, except owners and admins"),
            ("owner", "Everything, including other owners and admins")]
    rows = ""
    if role in ("billing", "viewer"):
        rows += f'<label class="rrow is-off"><input type="radio" name="role{sfx}" disabled><span><strong>{ROLE[role]}, now</strong><span>No longer offered. Pick another role to change it.</span></span></label>'
    for r, d in opts:
        chk = " checked" if r == choice else ""
        now = ' <span class="tag tag--off">Now</span>' if r == role else ""
        rows += f'<label class="rrow"><input type="radio" name="role{sfx}" value="{r}"{chk}><span><strong>{ROLE[r]}{now}</strong><span>{d}</span></span></label>'
    off = f"Takes {name} off the {events} they’re added to." if events != "none" else ""
    then = {"admin": " As an admin they work on every event anyway.", "owner": " As an owner they work on every event anyway.", "photographer": " Add them again on each event’s Staff page."}[choice] if off else ""
    note = PNOTE(f"{off}{then} {NEW}") if off and choice != role else ""
    return f'''<form class="edit" action="#"><fieldset><legend>{name}’s role</legend><div class="rrows">{rows}</div></fieldset>{note}
        <div class="psave"><button type="submit" class="btn btn--secondary btn--app">Save role</button><button type="button" class="btn btn--plain">Cancel</button></div></form>'''

def team_rows(rows=TEAM, viewer="owner", open_=None, choice="admin"):
    out = ""
    for name, email, role, works, added, flag in rows:
        extra = ' <span class="tag tag--plain">You</span>' if flag == "me" else ""
        if flag == "paused": extra += ' <span class="tag tag--off">No longer offered</span>'
        if works == "none":
            w = f'<span class="tm__none">No events yet</span><a class="link link--in" href="#">Add to an event</a>'
        else:
            w = f'<span>{works}</span>'
        manage = viewer == "owner" or role not in ("owner", "admin")
        if flag == "me":
            act = f'<span class="tm__why">Can’t change yourself {NEW}</span>'
        elif not manage:
            act = f'<span class="tm__why">Only an owner can change this {NEW}</span>'
        else:
            act = f'''<button type="button" class="btn btn--plain btn--sm" aria-expanded="{"true" if open_ == name else "false"}">Change role<span class="visually-hidden">: {name}</span></button><button type="button" class="btn btn--plain btn--danger btn--sm">Remove<span class="visually-hidden"> {name}</span></button>'''
        c = ' class="is-open"' if open_ == name else ""
        out += f'<tr{c}><td>{who(name, email, extra)}</td><td><span class="tm__role">{ROLE[role]}<span>{DOES[role]}</span></span></td><td class="tm__works">{w}</td><td class="tm__added">{added}</td><td><div class="tm__acts">{act}</div></td></tr>'
        if open_ == name:
            out += f'<tr class="tm__edit"><td colspan="5">{editor(name, role, choice, "-" + name.split()[0].lower(), works)}</td></tr>'
    return out
def team_sec(rows=TEAM, viewer="owner", open_=None, choice="admin", sfx=""):
    return f'''<section class="sec" aria-labelledby="tm-t{sfx}"><div class="sec__head"><div><h2 id="tm-t{sfx}">Team</h2><p class="sec__note">{len(rows)} active. Billing and Viewer aren’t offered for new people any more; those who have them keep them. Event counts are new {NEW}</p></div></div>
      <div class="opane opane--team" tabindex="0" role="region" aria-label="Team, scrolls"><table class="tbl tbl--team"><caption class="visually-hidden">Active members of {ORG}</caption><thead><tr><th scope="col">Person</th><th scope="col">Role</th><th scope="col">Works on</th><th scope="col">Added</th><th scope="col"><span class="visually-hidden">Changes</span></th></tr></thead>
        <tbody>{team_rows(rows, viewer, open_, choice)}</tbody></table></div>
      {removed_fold()}</section>'''

def removed_fold(open_=False):
    return f'''<details class="fold"{" open" if open_ else ""}><summary>{ico('<path d="m7 5 5 5-5 5"/>', "ico ico--closed")}{ico('<path d="m5 8 5 5 5-5"/>', "ico ico--open")}Removed (1)</summary>
      <ul class="rm"><li>{who("Danish Rauf", "danish.r@example.invalid")}<span class="rm__was">Was a photographer. Access removed.</span><a class="btn btn--plain btn--sm" href="#invite">Invite again<span class="visually-hidden">: Danish Rauf</span></a> {NEW}</li></ul></details>'''

# --- invite
def invite_sec(viewer="owner", err=False, email="", sfx=""):
    opts = [("photographer", "Photographer", "Uploads to the events you add them to, while the upload window is open.")]
    if viewer == "owner":
        opts += [("admin", "Admin", "Works on every event and manages staff and payouts, except owners and admins."),
                 ("owner", "Owner", "Everything, including other owners and admins.")]
    rows = "".join(f'<label class="rrow"><input type="radio" name="role{sfx}" value="{r}"{" checked" if r == "photographer" else ""}><span><strong>{n}</strong><span>{d}</span></span></label>' for r, n, d in opts)
    only = f'<p class="sec__note">Only owners can invite owners and admins.</p>' if viewer != "owner" else ""
    bad = f' aria-invalid="true" aria-describedby="em-e{sfx}"' if err else ""
    e = f'<span class="ferr" id="em-e{sfx}">{ALERT}Enter an email address, like name@example.com. {NEW}</span>' if err else ""
    return f'''<section class="sec" id="invite{sfx}" aria-labelledby="iv-t{sfx}"><div class="sec__head"><div><h2 id="iv-t{sfx}">Invite someone</h2><p class="sec__note">They sign in with this email address and accept before they get access.</p></div></div>
      <form class="inv" action="#">
        <label class="field field--wide"><span>Email address</span><input type="email" name="email" required maxlength="320" placeholder="name@example.com" value="{email}" autocomplete="off"{bad}>{e}</label>
        <fieldset><legend>Role</legend>{only}<div class="rrows">{rows}</div></fieldset>
        <div class="psave"><button type="submit" class="btn btn--primary btn--app">Send invitation</button></div>
      </form></section>'''

def roles_side():
    rows = [("Owner", "Every event. Everything, including staff, payouts and other owners and admins."),
            ("Admin", "Every event. Everything an owner can, except inviting or changing owners and admins."),
            ("Photographer", "Uploads to the events they’re added to while the upload window is open, and sees those events."),
            ("Billing, no longer offered", "Prices, gallery mode, sales and coupons for the events they’re added to, and the organization’s payouts."),
            ("Viewer, no longer offered", "Sees the events they’re added to and changes nothing.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="rl-t"><h2 id="rl-t">What each role can do</h2><dl class="key">{ds}</dl></section>'
def next_side():
    return f'''<section class="side2" aria-labelledby="nx-t"><h2 id="nx-t">After you invite</h2><ol class="attest__list">
      <li>New to fotosho? They get an email with a temporary password. Already have a sign-in? No email is sent, so tell them yourself.</li>
      <li>They sign in and accept under Invitations. Until then they can’t see anything.</li>
      <li>Photographers: add them to an event on its Staff page.</li></ol></section>'''
def rules_side():
    rows = [("Changing a role or removing someone", "Takes them off every event they were added to."),
            ("Your own role", "You can’t change it or remove yourself. Ask another owner."),
            ("The last owner", "Can’t be removed or given another role. Make someone else an owner first."),
            ("Removed people", "Can be invited again. An email that’s already active or invited can’t be.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="gk-t"><h2 id="gk-t">Before you change someone</h2><dl class="key">{ds}</dl></section>'

def body(viewer="owner", open_=None, choice="admin", flash="", wait=WAIT, new=None):
    return f'''{phead()}
    {flash}
    {stand_main(waiting=len(wait))}
    {team_sec(TEAM, viewer, open_, choice)}
    <div class="rv">
      <div class="rv__main">{wait_sec(wait, new)}{invite_sec(viewer)}</div>
      <div class="rv__side">{next_side()}{rules_side()}</div>
    </div>'''

shell(body(), f"Staff and invitations, {ORG} · fotosho", "Everyone who can sign in to a fotosho organization, the invitations waiting, and inviting someone new.", "orgstaff.html")
W2 = [(None, "riz.a@example.invalid", "photographer", "17 Dec 2026")] + WAIT
shell(body(open_="Bilal Khan", choice="admin", flash=FL("Invitation recorded. Staff must sign in and explicitly accept it before receiving access."), wait=W2, new="riz.a@example.invalid"),
      f"Staff and invitations, changing a role · fotosho", "A fotosho organization's staff page just after an invitation, with one person's role being changed.", "orgstaff-change.html")

# --- states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
def dlg(i, title, lead, items, ok):
    lis = "".join(f"<li>{x}</li>" for x in items)
    return f'<div class="dialog" role="dialog" aria-labelledby="dl{i}" aria-modal="true"><h2 id="dl{i}">{title}</h2><p>{lead}</p>{f"<ul>{lis}</ul>" if items else ""}<div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn btn--danger-solid btn--app">{ok}</button></div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting your staff</p>'
ADMIN_TEAM = TEAM[:3]
states = [
    st("Loading", sk),
    st("Invited", FL("Invitation recorded. Staff must sign in and explicitly accept it before receiving access.")),
    st("Role changed or access removed", FL("Saved.")),
    st(f"Remove someone: the confirmation, as a page dialog {NEW} (today the browser’s own confirm box says “Remove bilal.k@example.invalid from this organization? They lose access immediately.”)",
       dlg(1, "Remove Bilal Khan?", "They lose access to Rivertown Runners immediately.", ["They come off the 2 events they’re added to.", "Uploads they started and haven’t finished stop.", "You can invite them again later."], "Remove access")),
    st(f"Withdraw an invitation: the confirmation {NEW}", dlg(2, "Withdraw this invitation?", "m.tariq@example.invalid won’t see it under Invitations any more.", ["You can invite them again later."], "Withdraw invitation")),
    st("A role that’s no longer offered: Hira Aslam’s editor", editor("Hira Aslam", "billing", "photographer", "-h", "1 event"), wide=True),
    st(f"An admin’s view: owners and admins can’t be changed, and only Photographer can be invited", '<div class="opane"><table class="tbl tbl--team"><caption class="visually-hidden">Team, as an admin sees it</caption><thead><tr><th scope="col">Person</th><th scope="col">Role</th><th scope="col">Works on</th><th scope="col">Added</th><th scope="col"><span class="visually-hidden">Changes</span></th></tr></thead><tbody>' + team_rows([TEAM[0][:5] + ("",), TEAM[1][:5] + ("me",), TEAM[2]], viewer="admin") + '</tbody></table></div>' + invite_sec("admin", sfx="-a"), wide=True),
    st(f"Email not valid: the field message is new {NEW}", FL("Some values are invalid. Check the form and try again.", True) + invite_sec(err=True, email="riz.a@example", sfx="-e"), wide=True),
    st(f"Email already active or invited: today’s message, then the proposed wording {NEW}", FL("That conflicts with existing data (for example a duplicate web address name, code or email).", True) + FL("That email is already on your team or has an invitation waiting.", True)),
    st(f"The last owner: today’s message, then the proposed wording {NEW}", FL("That conflicts with existing data (for example a duplicate web address name, code or email).", True) + FL("Rivertown Runners needs an owner. Make someone else an owner first.", True)),
    st("Your own row, today: it shows Save role and Remove access, and the API refuses with this", FL("You don’t have permission to do that.", True)),
    st("Inviting isn’t available (sign-in setup off), or something else failed", FL("This feature is not available right now.", True) + FL("Something went wrong. Try again.", True)),
    st("Already removed by someone else since the page loaded: today’s message", FL("That conflicts with existing data (for example a duplicate web address name, code or email).", True)),
    st("Nobody waiting to accept", '<div class="note2"><h3>No invitations waiting</h3><p>Everyone you invited has accepted or been removed.</p></div>'),
    st("Just you so far", '<div class="note2"><h3>Only you so far</h3><p>Invite photographers so they can upload on race day, or an admin to share the work.</p><div class="note2__acts"><a class="btn btn--plain btn--app" href="#">Invite someone</a></div></div>'),
    st(f"Removed, opened: invite again fills the form {NEW}", removed_fold(True)),
    st("Who sees this page", '<p class="sec__note">Owners and admins. Photographers see only Assigned events in the sidebar; billing members see Events and Payouts.</p>'),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Staff and invitations, every state</h1>
  <p>Loading, inviting, changing a role and removing someone with their confirmations, a role no longer offered, an admin’s view, what can refuse a change, empty lists, the removed list and who can see the page. Wording from the app and the API rules; anything the app doesn’t have yet is marked New.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\orgstaff-states.html", "w", encoding="utf-8").write(pages("Staff and invitations states · fotosho", "Every state of the fotosho staff and invitations page.", sbody))
print("ok")
