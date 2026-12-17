# builds hallmark-home/gallery*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Gallery mode"
exec(src)

def pageg(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="gallery.css">')
def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
NOTEI = ico('<circle cx="10" cy="10" r="7"/><path d="M10 9v5M10 6.5v.01"/>')
WARNP = lambda t: f'<p class="pnote" role="note">{NOTEI}<span>{t}</span></p>'
FL = lambda t, bad=False: f'<p class="flash{" flash--bad" if bad else ""}" role="{"alert" if bad else "status"}">{t}</p>'

def shell(main, title, desc, fname):
    sd = side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{sd}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(pageg(title, desc, body))

def phead():
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Gallery mode</h1>
        <p class="phead__lede">How runners get their photos from this event: they buy them, they get them free, or they come with the race entry.</p></div></div>'''

LABEL = {"paid": "Paid", "free": "Free", "prepaid": "Prepaid"}
def stand(mode="paid", bought="1,284", runners="2,340", selling="on", prices=True):
    now = {"paid": ("Runners buy their photos", "At your prices: PKR 500 a photo, or PKR 2,500 for all of them." if prices else "No prices yet, so nothing can be bought."),
           "free": ("Runners get their photos free", "Each one taps Get my photos once and gets all of them."),
           "prepaid": ("Photos come with the race entry", "Race vouchers aren’t available yet, so no runner can get photos.")}[mode]
    cells = [(LABEL[mode], now[0], now[1], " is-key"),
             (bought, "Runners have bought photos", f"Of {runners} registered.", "")]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    sell = {"on": "<strong>Selling is on</strong> in PKR.", "off": "<strong>Selling is off.</strong>"}[selling]
    lis += f'<li class="stand__proc"><p>{sell}</p><p><a class="link" href="#">Prices and fees</a></p></li>'
    return f'<section class="stand" aria-labelledby="st-t"><h2 id="st-t" class="visually-hidden">How runners get photos now</h2><ul class="stand__row">{lis}</ul></section>'

def sees(mode, prices=True):
    if mode == "paid":
        if not prices:
            return '<p class="sees__line">Previews only: nothing is for sale until you set prices.</p>'
        return '<p class="sees__line">PKR 500 each, or all your photos for PKR 2,500</p><span class="sees__btn">Buy all my photos</span>'
    if mode == "free":
        return '<p class="sees__line">The organizer has made this event’s photos free for every runner.</p><span class="sees__btn">Get my photos</span>'
    return '<p class="sees__line">Photos for this event are prepaid. Access comes with your race voucher.</p>'

def opt(mode, checked, current, prices=True):
    what = {"paid": "Runners buy single photos or all their photos at your prices.",
            "free": "Every registered runner gets all their photos at no charge, including any added later.",
            "prepaid": "Photos are included in the race entry. Runners get access through vouchers; nothing is sold here."}[mode]
    fact = {"paid": "Fotosho takes 20% of each sale.",
            "free": "Nothing is sold, so there is no fee.",
            "prepaid": '<span class="bad">Race vouchers aren’t available yet, so in this mode no runner can get photos.</span>'}[mode]
    cur = '<span class="tag tag--now">Now</span>' if current else ""
    ch = " checked" if checked else ""
    cls = "opt" + (" is-picked" if checked else "")
    return f'''<li class="{cls}">
        <label class="opt__pick"><input type="radio" name="mode" value="{mode}"{ch}><span class="opt__name">{LABEL[mode]}</span>{cur}</label>
        <div class="opt__body"><p class="opt__what">{what}</p><p class="opt__fact">{fact}</p></div>
        <div class="sees"><span class="sees__h">Runners see</span>{sees(mode, prices)}</div>
      </li>'''

def options(current="paid", picked=None, prices=True):
    picked = picked or current
    lis = "".join(opt(m, m == picked, m == current, prices) for m in ("paid", "free", "prepaid"))
    return f'''<fieldset class="opts"><legend class="visually-hidden">Gallery mode</legend><ul class="optlist">{lis}</ul></fieldset>'''

CHANGES = {
    ("paid", "free"): ["The 1,284 runners who bought photos keep them. Switching doesn’t refund anyone; refunds are on Sales and refunds.",
                       "Every registered runner can tap Get my photos and get all their photos, including any added later.",
                       "A runner who hasn’t started paying is told “The organizer changed how this gallery is sold. Reload the page.”",
                       "A runner already on the payment page can still finish paying. Refund them on Sales and refunds if you need to.",
                       "Coupons stop working. Nothing is sold, so there is no fee.",
                       "If you switch back to Paid later, runners who got photos free keep them."],
    ("paid", "prepaid"): ["The 1,284 runners who bought photos keep them. Switching doesn’t refund anyone.",
                          "Runners see “Photos for this event are prepaid. Access comes with your race voucher.” but no voucher can be used yet, so nobody else gets photos.",
                          "A runner who hasn’t started paying is told the gallery changed; one already on the payment page can still finish. Coupons stop working."],
    ("free", "paid-off"): ["Runners who already tapped Get my photos keep all their photos.",
                       "Selling is off, so everyone else sees previews only until you turn it on in Sales and refunds."],
    ("free", "paid"): ["Runners who already tapped Get my photos keep all their photos.",
                       "Everyone else buys at your prices: PKR 500 a photo, or PKR 2,500 for all of them.",
                       "Fotosho takes 20% of each sale."],
}
def change(frm="paid", to="free", extra="", variant=""):
    lis = "".join(f"<li>{x}</li>" for x in CHANGES[(frm, to + variant)])
    return f'''<section class="chg" aria-labelledby="chg-t"><h2 id="chg-t">Switching from {LABEL[frm]} to {LABEL[to]}</h2>{extra}<ul>{lis}</ul>{save(frm, to)}</section>'''

def save(frm="paid", to=None):
    if to and to != frm:
        return f'<div class="psave"><button type="submit" class="btn btn--primary btn--app">Switch to {LABEL[to]}</button><button type="reset" class="btn btn--plain">Keep {LABEL[frm]}</button></div>'
    return '<p class="sec__note">Pick another mode to see what changes for runners before you switch.</p>'

def key():
    rows = [("What runners bought stays theirs", "Photos already paid for, or got free, stay with the runner in every mode."),
            ("Orders not yet paying are checked again", "An order whose payment hasn’t started is refused after a switch, and the runner is asked to reload. A payment already started can finish."),
            ("Prices and selling stay", "Changing the mode doesn’t change prices or turn selling on or off."),
            ("Coupons", "Work only while the gallery is Paid."),
            ("Who can change it", "Owners, admins and billing staff on this event.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="k-t"><h2 id="k-t">Before you switch</h2><dl class="key">{ds}</dl></section>'

def body(stand_=None, opts_=None, below="", save_=None, side_=None, flash=""):
    return f'''{phead()}
    {flash}{stand_ or stand()}
    <form class="rv" action="#">
      <div class="rv__main">
        <section class="sec" aria-labelledby="o-t"><div class="sec__head"><div><h2 id="o-t">How runners get photos</h2><p class="sec__note">One mode for the whole event.</p></div></div>
          {opts_ or options()}</section>
        {save_ if save_ is not None else save()}
      </div>
      <div class="rv__side">{below or side_ or key()}</div>
    </form>'''

shell(body(), "Gallery mode, City Half Marathon · fotosho", "How runners get this event's photos: paid, free or prepaid.", "gallery.html")
shell(body(opts_=options("paid", "free"), below=change("paid", "free"), save_=""),
      "Gallery mode, switching to Free · fotosho", "What changes for runners when a paid gallery switches to free.", "gallery-switch.html")

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting the gallery mode</p>'
states = [
    st("Loading", sk),
    st("Saved", FL("Saved.")),
    st("Refused: not a mode", FL("Some values are invalid. Check the form and try again.", True)),
    st("A free gallery now", stand("free", "1,284") + options("free"), wide=True),
    st("Switching from Free to Paid", options("free", "paid") + change("free", "paid"), wide=True),
    st("Switching from Free to Paid while selling is off", change("free", "paid", variant="-off")),
    st("Switching from Paid to Prepaid: race vouchers aren’t available yet", options("paid", "prepaid") + change("paid", "prepaid"), wide=True),
    st("Paid, but no prices yet", stand("paid", "0", prices=False) + WARNP('Nothing is for sale yet: runners see previews only. <a class="link" href="#">Set prices</a>'), wide=True),
    st("Paid, but selling is off", stand("paid", "1,284", selling="off") + WARNP('Runners can’t buy until selling is on. <a class="link" href="#">Sales and refunds</a>'), wide=True),
    st("An event that isn’t published (draft, closed or archived)", WARNP("This event isn’t published, so runners can’t get or download photos, whichever mode you choose.")),
    st("Runners see, as the app prints it today (the boards propose this wording)", '<div class="sees"><span class="sees__h">Paid, in the gallery</span><p class="sees__line">PKR 500.00 each, or all your photos for PKR 2500.00 (today joined by a middle dot)</p><span class="sees__h">Free: the gallery button says Get my photos; the orders page says Get all my photos</span></div>'),
    st("On a narrow screen", stand() + options()),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Gallery mode, every state</h1>
  <p>Loading, saving and what can refuse it, each mode as the current one, switching between them with what changes for runners, Paid without prices or with selling off, an event that isn’t published, and a narrow screen. Wording from the app and the API rules; the comma-and-thousands money format is a proposal.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\gallery-states.html", "w", encoding="utf-8").write(pageg("Gallery mode states · fotosho", "Every state of the fotosho gallery mode page.", sbody))
print("ok")
