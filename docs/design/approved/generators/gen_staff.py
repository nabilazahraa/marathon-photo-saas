# builds hallmark-home/staff*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Staff"
exec(src)

def page5(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="staff.css">')

def ico(paths):
    return f'<svg class="ico" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
CAM = ico('<path d="M3 7h3l1.5-2h5L14 7h3v9H3z"/><circle cx="10" cy="11.5" r="2.8"/>')
EYE = ico('<path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z"/><circle cx="10" cy="10" r="2.3"/>')
TILL = ico('<path d="M5 3h10v14l-2-1.3-1.5 1.3L10 15.7 8.5 17 7 15.7 5 17z"/><path d="M8 7h4M8 10h4"/>')
KEY = ico('<circle cx="7" cy="12" r="3.2"/><path d="m9.3 9.7 6.2-6.2M13 6l2 2M11.5 7.5l1.5 1.5"/>')
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
SEARCH = ico('<circle cx="9" cy="9" r="5.5"/><path d="m13 13 4 4"/>')
OUT = ico('<path d="M8 4H4v12h12v-4"/><path d="M11 3h6v6M17 3l-8 8"/>')

CAN = {
    "photographer": [(CAM, "Upload photos"), (EYE, "See the event")],
    "billing": [(TILL, "Run prices and sales"), (EYE, "See the event")],
    "viewer": [(EYE, "See the event")],
}
ADDS = {
    "photographer": "Upload photos here",
    "billing": "Run this event’s prices, coupons and refunds",
    "viewer": "See this event’s details",
}
ROLE = {"photographer": "Photographer", "billing": "Billing", "viewer": "Viewer", "owner": "Owner", "admin": "Admin"}

ON = [("Sana Iqbal", "sana.i@example.invalid", "photographer"), ("Bilal Khan", "bilal.k@example.invalid", "photographer"),
      ("Omar Farooq", "omar.f@example.invalid", "photographer"), ("Hira Aslam", "hira.a@example.invalid", "billing")]
OFF = [("Danish Rauf", "danish.r@example.invalid", "photographer", "removed"), ("Zoya Mirza", "zoya.m@example.invalid", "photographer", ""),
       ("Faisal Butt", "faisal.b@example.invalid", "viewer", ""), (None, "m.tariq@example.invalid", "photographer", "invited")]
ALWAYS = [("Ayesha Siddiq", "ayesha.s@example.invalid", "owner"), ("Kamran Yusuf", "kamran.y@example.invalid", "admin")]

def who(name, email, extra=""):
    nm = name if name else '<span class="none">No name yet</span>'
    return f'<td><span class="who"><span class="who__name">{nm}{extra}</span><span class="who__mail">{email}</span></span></td>'

def can_list(role):
    return '<ul class="can">' + "".join(f'<li>{i}{t}</li>' for i, t in CAN[role]) + '</ul>'

def on_rows(rows, new=None):
    out = []
    for name, email, role in rows:
        c = ' class="is-new"' if name == new else ""
        out.append(f'<tr{c}>{who(name, email)}<td>{ROLE[role]}</td><td>{can_list(role)}</td>'
                   f'<td><button type="button" class="btn btn--plain btn--row">Remove<span class="visually-hidden"> {name} from this event</span></button></td></tr>')
    return "".join(out)

def on_tbl(rows, new=None):
    return f'''<div class="wrap"><table class="tbl people"><caption class="visually-hidden">People added to this event</caption>
        <thead><tr><th scope="col">Person</th><th scope="col">Organization role</th><th scope="col">What they can do here</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead>
        <tbody>{on_rows(rows, new)}</tbody></table></div>'''

def off_rows(rows):
    out = []
    for name, email, role, flag in rows:
        extra, then = "", ADDS[role]
        if flag == "removed": extra = '<span class="tag tag--off2">Was on this event</span>'
        if flag == "invited":
            extra = '<span class="tag tag--warn2">Invitation not accepted</span>'
            then = ADDS[role] + ', once they accept'
        label = name or email
        out.append(f'<tr>{who(name, email, extra)}<td>{ROLE[role]}</td><td class="then">{then}</td>'
                   f'<td><button type="button" class="btn btn--secondary btn--sm">Add to event<span class="visually-hidden">: {label}</span></button></td></tr>')
    return "".join(out)

def off_tbl(rows):
    return f'''<div class="wrap"><table class="tbl people"><caption class="visually-hidden">People in your organization who are not on this event</caption>
        <thead><tr><th scope="col">Person</th><th scope="col">Organization role</th><th scope="col">Adding lets them</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead>
        <tbody>{off_rows(rows)}</tbody></table></div>'''

def access(lines):
    lis = "".join(f'<li class="{c}"><span class="ledger__n">{n}</span><span class="ledger__what">{i}{w}</span><span class="ledger__then">{t}</span></li>' for n, i, w, t, c in lines)
    return f'<ul class="ledger" aria-label="Who can do what on this event">{lis}</ul>'

WIN_OPEN = '<span class="win">Upload window open: they can upload now</span>'
WIN_SHUT = '<span class="win win--shut">Upload window closed: nobody can upload now, owners and admins included. <a class="link link--in" href="#">Open it on the Upload page</a></span>'
def access_lines(up_names, win, bill="Hira Aslam, plus your 2 owners and admins", bn=3, un=5, en=6, see="Everyone above", up_cls=""):
    return access([
        (un, CAM, "Upload photos", up_names + win, up_cls),
        (bn, TILL, "Run prices and sales", bill + '<span class="sub">Prices, gallery mode, coupons, refunds and payment settings</span>', ""),
        (en, EYE, "See the event", see, ""),
        (2, KEY, "Change the event", 'Ayesha Siddiq (owner) and Kamran Yusuf (admin), on every event<span class="sub">Details, races, roster, matches and staff</span>', ""),
    ])
ACCESS = access_lines("Sana Iqbal, Bilal Khan and Omar Farooq, plus your 2 owners and admins", WIN_OPEN)

HOW = f'''<aside class="how" aria-labelledby="how-t"><h3 id="how-t">How access works</h3>
        <ul>
          <li><strong>Owners and admins</strong> work on every event. Nobody adds them.</li>
          <li><strong>Photographers</strong> upload only to events they are added to.</li>
          <li><strong>Billing members</strong> run an added event’s prices, gallery mode, coupons and refunds.</li>
          <li><strong>Viewers</strong> see an added event’s details, and change nothing.</li>
          <li><strong>Nobody</strong> uploads while the event’s upload window is closed, owners and admins included.</li>
        </ul>
        <p>Changing someone’s role in Staff and invitations takes them off every event; add them again here.</p></aside>'''

def phead():
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Staff</h1>
        <p class="phead__lede">Who can work on this event. Owners and admins always can; photographers and other members need adding here.</p>
        <div class="phead__acts"><a class="btn btn--secondary btn--app" href="#">Invite someone</a></div></div></div>'''

def access_sec(ledger=ACCESS):
    return f'''<section class="sec" aria-labelledby="acc-t">
      <div class="sec__head"><h2 id="acc-t">Who can do what here</h2><p>Worked out from the people below and your owners and admins</p></div>
      {ledger}</section>'''

def picker(rows=OFF):
    groups = {}
    for name, email, role, flag in rows:
        tail = {"removed": ", was on this event", "invited": ", invitation not accepted"}.get(flag, "")
        groups.setdefault(role, []).append(f'<option>{name or email}{" (" + email + ")" if name else ""}{tail}</option>')
    glabel = {"photographer": "Photographers: can upload photos", "billing": "Billing: can run prices and sales", "viewer": "Viewers: can see the event"}
    og = "".join(f'<optgroup label="{glabel[r]}">{"".join(o)}</optgroup>' for r, o in groups.items())
    return f'''<form class="addto" action="#" method="post">
        <label class="field"><span>Add someone to this event</span><select name="membershipId" required><option value="">Choose a person</option>{og}</select></label>
        <button type="submit" class="btn btn--secondary btn--sm">Add to event</button>
        <p class="hint">Active and invited members of your organization who are not on this event. Invited people get access once they accept.</p>
      </form>'''

def on_sec(rows=ON, new=None, count=None):
    count = count or f"{len(rows)} people added"
    return f'''<section class="sec" aria-labelledby="on-t">
      <div class="sec__head"><h2 id="on-t">On this event</h2><p>{count}</p></div>
      {picker()}
      {on_tbl(rows, new)}</section>'''

def off_sec(rows=OFF, extra=""):
    return f'''<section class="sec" aria-labelledby="off-t">
      <div class="sec__head"><h2 id="off-t">Not on this event</h2><p>Active and invited members of your organization</p></div>
      {extra}{off_tbl(rows)}</section>'''

def always_sec():
    lis = "".join(f'<li><span class="who"><span class="who__name">{n}</span><span class="who__mail">{e}</span></span><span class="tag tag--role">{ROLE[r]}</span></li>' for n, e, r in ALWAYS)
    return f'''<section class="sec sec--quiet" aria-labelledby="al-t">
      <div class="sec__head"><h2 id="al-t">Always on every event</h2><a class="link" href="#">Change roles in Staff and invitations</a></div>
      <div class="acc"><ul class="always">{lis}</ul>{HOW}</div></section>'''

def shell(main, title, desc, fname):
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(page5(title, desc, body))

shell(f'''{phead()}
    {access_sec()}
    {on_sec()}''', "Staff, City Half Marathon · fotosho", "The fotosho event staff page: who can work on the event and what each person can do.", "staff.html")

# ---------------- states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
def dlg(i, title, items, lead, ok, okcls="btn--secondary"):
    lis = "".join(f"<li>{x}</li>" for x in items)
    ul = f"<ul>{lis}</ul>" if items else ""
    return f'<div class="dialog" role="dialog" aria-labelledby="dl{i}" aria-modal="true"><h2 id="dl{i}">{title}</h2><p>{lead}</p>{ul}<div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn {okcls} btn--app">{ok}</button></div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Loading the event staff</p>'

ACCESS_NONE = access_lines("Only your 2 owners and admins. Add photographers below so they can upload.", WIN_OPEN, bill="Your 2 owners and admins", bn=2, un=2, en=2, see="Your 2 owners and admins", up_cls="is-warn")
ACCESS_SHUT = access_lines("Sana Iqbal, Bilal Khan and Omar Farooq, plus your 2 owners and admins", WIN_SHUT, up_cls="is-warn")
FIND = f'<form class="tools" action="#" role="search"><label class="search2"><span>Find a person by name or email</span><input type="search" name="q" value="ali" autocomplete="off">{SEARCH}</label></form>'
states = [
    st("Loading", sk),
    st("Nobody added yet: the upload line warns", '<div class="wrap">' + ACCESS_NONE + '</div><h2>Nobody is on this event yet</h2><p>Only owners and admins can work on it. Add photographers from the list below so they can upload on race day.</p>', wide=True),
    st("The picker, open: grouped by what adding them allows", picker()),
    st("Nobody to add: the picker is replaced", f'<h2>No one to add yet</h2><p>Invite photographers or other staff to your organization first. They can be added here as soon as you invite them.</p><a class="btn btn--secondary btn--app" href="#">Invite someone</a>'),
    st("Everyone is already on this event: the picker is replaced", '<h2>Everyone is on this event</h2><p>Everyone in your organization is on this event. Invite someone new to add more.</p>'),
    st("Person added: shown in On this event", '<p class="flash" role="status">Zoya Mirza added. They can upload photos to this event while the upload window is open.</p>' + on_tbl([("Zoya Mirza", "zoya.m@example.invalid", "photographer")], new="Zoya Mirza")),
    st("Invited person added: access waits for them", '<p class="flash" role="status">m.tariq@example.invalid added. They can upload photos here once they accept their invitation.</p>'),
    st("Remove a photographer, confirm", dlg(1, "Remove Bilal Khan from this event?", ["Uploads they started and have not finished stop.", "Photos already in the photo library stay. Photos still being checked are dropped.", "You can add them again later."], "They can no longer upload photos to this event or see it.", "Remove from event", "btn--plain btn--danger")),
    st("Remove a billing member, confirm", dlg(2, "Remove Hira Aslam from this event?", ["You can add them again later."], "They can no longer change this event’s prices, coupons or refunds, or see its sales or the event.", "Remove from event", "btn--plain btn--danger")),
    st("Remove a viewer, confirm", dlg(3, "Remove Faisal Butt from this event?", ["You can add them again later."], "They can no longer see this event.", "Remove from event", "btn--plain btn--danger")),
    st("Upload window closed: the upload line warns", '<div class="wrap">' + ACCESS_SHUT + '</div>', wide=True),
    st("Person removed: they move back into the picker", '<p class="flash" role="status">Bilal Khan removed from this event.</p>' + picker([("Bilal Khan", "bilal.k@example.invalid", "photographer", "removed")])),
    st("Removed from the organization since the page loaded", '<p class="flash flash--bad" role="alert">This person was removed from your organization, so they can’t be added. Invite them again from Staff and invitations.</p>'),
    st("Other errors, worded", '<p class="flash flash--bad" role="alert">You don’t have access to change this event’s staff.</p><p class="flash flash--bad" role="alert">That person or event could not be found. Refresh the page.</p><p class="flash flash--bad" role="alert">Something went wrong. Try again.</p>'),
    st("Their organization role changed since the page loaded", '<p class="flash flash--bad" role="alert">Their role changed since the page loaded, so nothing was saved. Refresh the page and try again.</p>'),
    st("On a narrow screen: each person stacks", picker() + on_tbl(ON[:2])),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Staff, every state</h1>
  <p>Loading, nobody added, the add picker, nobody to add, adding and removing people, the confirmations, errors, and the narrow layout. Wording from the app and the API rules.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\staff-states.html", "w", encoding="utf-8").write(page5("Staff states · fotosho", "Every state of the fotosho event staff page.", sbody))
print("ok")
