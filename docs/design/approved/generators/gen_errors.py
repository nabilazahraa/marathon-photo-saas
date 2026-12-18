# round 36: error screens (staff, public event, a real 404) and loading screens, in the locked system
D = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\hallmark-home"
pub = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_public.py", encoding="utf-8").read()
ns_pub = {}
exec(pub[:pub.index("# ---------------- Organizers")], ns_pub)
NEW = '<span class="tag tag--new">New</span>'
LINKS = [('href="#">Photo discovery', 'href="photo-discovery.html">Photo discovery'), ('href="#">Terms', 'href="terms.html">Terms'), ('href="#">Contact', 'href="contact.html">Contact')]
def ppage(title, main):
    h = ns_pub["page"](title, "", "", main, "").replace('<link rel="stylesheet" href="public.css">', '<link rel="stylesheet" href="public.css">\n<link rel="stylesheet" href="errors.css">')
    h = h.replace('<meta name="description" content="">', '<meta name="robots" content="noindex">')
    for a, b in LINKS: h = h.replace(a, b)
    h = h.replace('<a class="btn btn--secondary" href="#">Staff sign in</a>', '<a class="btn btn--secondary" href="signin.html">Staff sign in</a>')
    return h.replace("<body>", '<body class="errpage">')

def broken(label):
    # the course bar, broken off: the signature of every error screen
    return f'<div class="brk" aria-hidden="true"><span class="brk__a"></span><span class="brk__gap"></span><span class="brk__b"></span></div>'

# ---------------- 36: page not found (public)
nf = f'''<div class="container err">
  {broken("")}
  <div class="err__body">
    <p class="err__code">Proposal: fotosho’s own 404 page {NEW}</p>
    <h1 class="err__h">Page not found</h1>
    <p class="err__p">The address may be wrong, or the event is not public yet.</p>
    <div class="err__acts"><a class="btn btn--primary" href="index.html#events">Find your event</a><a class="link" href="index.html">fotosho home</a></div>
  </div>
  <dl class="err__more">
    <div><dt>Got a link in an email?</dt><dd>Open your event from the list, then sign in with your email.</dd></div>
    <div><dt>Staff</dt><dd><a class="link" href="signin.html">Staff sign in</a> opens your dashboard.</dd></div>
  </dl>
</div>'''
open(D + r"\notfound.html", "w", encoding="utf-8").write(ppage("Page not found · fotosho", nf))

# ---------------- 36b: an event page that could not load (public)
ee = f'''<div class="container err">
  {broken("")}
  <div class="err__body">
    <p class="err__code">Proposal: the event page’s own error page, in the public header and footer {NEW}</p>
    <h1 class="err__h">Your photos could not be loaded</h1>
    <p class="err__p">The gallery is not available right now. Try again in a moment.</p>
    <div class="err__acts"><button type="button" class="btn btn--primary">Try again</button><a class="link" href="contact.html">Contact support</a></div>
  </div>
  <p class="err__note">Nothing you bought is lost. Your orders and downloads are kept. {NEW}</p>
</div>'''
open(D + r"\event-error.html", "w", encoding="utf-8").write(ppage("Your photos could not be loaded · fotosho", ee))

# ---------------- 36c: staff, something went wrong (the dashboard's own error page, no chrome)
LOGO = ns_pub["MARK"]
se = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Something went wrong · fotosho</title>
<meta name="robots" content="noindex">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Saira+Condensed:wght@800&family=Albert+Sans:wght@400;500&family=Urbanist:ital,wght@1,800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="site.css">
<link rel="stylesheet" href="errors.css">
</head>
<body class="errstaff">
<a class="skip" href="#main">Skip to content</a>
<main class="sterr" id="main">
  <section class="sterr__card" aria-labelledby="se-h">
    {broken("")}
    <h1 id="se-h" class="err__h">Something went wrong</h1>
    <p class="err__p">That did not work. Try again, or go back to the dashboard. If you were uploading a roster file, it must be under 5 MB.</p>
    <div class="err__acts"><button type="button" class="btn btn--primary">Try again</button><a class="link" href="dashboard.html">Back to the dashboard</a></div>
  </section>
</main>
</body>
</html>'''
open(D + r"\staff-error.html", "w", encoding="utf-8").write(se)

# ---------------- 36d: loading an event section (the event sidebar and the title stay)
ea = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
ea = ea[:ea.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
ns = {"CURRENT_NAV": "Sales and refunds"}
exec(ea, ns)
def lpage(title, body):
    return ns["page"](title, "", body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="loading.css">')
def bone(w, h="sm", extra=""):
    return f'<span class="bone bone--{h}" style="--w: {w}"{extra}></span>'
def tiles():
    lis = "".join(f'<li>{bone("44%", "xs")}{bone("34%", "lg")}{bone("62%", "xs")}</li>' for _ in range(4))
    return f'<ul class="btiles">{lis}</ul>'
def rows(n=6):
    out = ""
    for i in range(n):
        out += f'<li>{bone("40px", "sq")}<span class="brow__l">{bone(f"{64 - (i % 3) * 12}%", "sm")}{bone(f"{38 - (i % 2) * 10}%", "xs")}</span>{bone("76px", "btn")}</li>'
    return f'<div class="bcard">{bone("26%", "md")}{bone("44%", "xs")}<ul class="brows">{out}</ul></div>'
def region(inner):
    return f'<div class="bregion" role="status"><span class="visually-hidden">Loading page</span><div aria-hidden="true">{inner}</div></div>'
side = ns["side"]("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")
le = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side}
<main class="main" id="main">
  <div class="main__inner">
    <div><p class="head__crumb">City Half Marathon</p><div class="phead"><h1>Sales and refunds</h1></div></div>
    {region(tiles() + rows(5))}
  </div>
</main>
</body>'''
open(D + r"\loading-event.html", "w", encoding="utf-8").write(lpage("Loading · fotosho", le))

# ---------------- 36e: every loading case, and the slow link
def mini(side_kind, head=True, tiles_=True, nrows=4, label=""):
    if side_kind == "event":
        sd = '<div class="mshell__side"><span class="mshell__logo"></span><span class="mshell__card"></span>' + "".join(f'<span class="mshell__nav" style="--w: {w}%"></span>' for w in (70, 54, 62, 48, 66, 58)) + '</div>'
    elif side_kind == "bones":
        sd = '<div class="mshell__side mshell__side--bones"><span class="mshell__logo"></span><span class="mshell__card"></span>' + "".join(f'<span class="mshell__nav" style="--w: {w}%"></span>' for w in (82, 64, 74, 58, 70, 62, 78, 54)) + '</div>'
    else:
        sd = '<div class="mshell__side"><span class="mshell__logo"></span><span class="mshell__card"></span>' + "".join(f'<span class="mshell__nav" style="--w: {w}%"></span>' for w in (76, 52, 44, 58, 66)) + '</div>'
    if side_kind == "org":
        sd = '<div class="mshell__side"><span class="mshell__logo"></span><span class="mshell__card"></span>' + "".join(f'<span class="mshell__nav" style="--w: {w}%"></span>' for w in (48, 76, 52)) + '</div>'
    hd = f'<div class="mshell__head">{bone("120px", "xs")}{bone("200px", "lg")}</div>' if head else '<div class="mshell__head mshell__head--real"><span class="mshell__crumb">Rivertown Runners</span><strong>Payouts</strong></div>'
    tl = tiles() if tiles_ else ""
    return f'<div class="mshell" aria-hidden="true">{sd}<div class="mshell__main">{hd}{tl}{rows(nrows)}</div></div>'
def stx(label, note, inner, wide=False):
    return f'<section class="lstate{" lstate--wide" if wide else ""}" aria-label="{label}"><h2>{label}</h2><p>{note}</p>{inner}</section>'
slow = '''<div class="slow" aria-hidden="true"><span class="slow__bar"></span>
      <div class="slow__row"><a class="slow__tab slow__tab--cur" href="#">All orders</a><a class="slow__tab" href="#">Paid</a><a class="slow__tab slow__tab--busy" href="#">Refunded</a><a class="slow__tab" href="#">Not paid</a></div>
      <div class="slow__page">''' + rows(2).replace('class="bcard"', 'class="bcard bcard--dim"') + '</div></div>'
ST = [
 stx("An organization page", "Events, staff or payouts: the organization sidebar stays; the heading, the figures and the rows load.", mini("org")),
 stx("Arriving in the dashboard", "From an event to the organization, or from outside: the sidebar loads too, its shapes faint on ink.", mini("bones")),
 stx("A platform admin page", "The admin navigation stays (the round 35 sidebar, being built in P6-039); the heading and six rows load, no figures.", mini("admin", tiles_=False, nrows=6)),
 stx("A slow tab, filter or link", f"Tabs, filters, pagers and the All events and Events links keep the page on screen until the next one arrives. Loads under 0.12 seconds show nothing; after that the clicked link dims and a thin bar runs along the top of the window. Proposal: the bar holds still, in ink, and sidebar links dim like the rest instead of showing a spinner. {NEW}", slow),
 stx("Still, for everyone", f"Screen readers hear “Loading page” once. Proposal: the reduced-motion version the app already has (flat shapes, a still bar, no spinner) becomes the version for everyone, as the system asks. {NEW}", '<div class="bswatch" aria-hidden="true">' + bone("100%", "lg") + bone("70%", "sm") + bone("46%", "xs") + '</div>', wide=True),
]
ls = f'''<body class="app app--sheet">
<a class="skip" href="#main">Skip to content</a>
<main class="lsheet" id="main">
  <h1>Loading, every case</h1>
  <p class="lsheet__lede">What staff see in the moment after a click, before the page arrives. The event section is on its own board.</p>
  <div class="lgrid">{"".join(ST)}</div>
</main>
</body>'''
open(D + r"\loading-states.html", "w", encoding="utf-8").write(lpage("Loading, every case · fotosho", ls))
print("ok")
