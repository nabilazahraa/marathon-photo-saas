# builds hallmark-home/coupons*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Coupons"
exec(src)

def pages(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="coupons.css">')
def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
NOTEI = ico('<circle cx="10" cy="10" r="7"/><path d="M10 9v5M10 6.5v.01"/>')
DL = ico('<path d="M10 3v10M6 9l4 4 4-4M4 16h12"/>')
PLUS = ico('<path d="M10 4v12M4 10h12"/>')
WARNP = lambda t: f'<p class="pnote" role="note">{NOTEI}<span>{t}</span></p>'
ALERTP = lambda t: f'<p class="alert" role="alert">{ALERT}<span>{t}</span></p>'
FL = lambda t, bad=False: f'<p class="flash{" flash--bad" if bad else ""}" role="{"alert" if bad else "status"}">{t}</p>'
NEW = '<span class="tag tag--new">New</span>'
FEE = 20
def money(n, cur="PKR"): return f"{cur} {n:,}"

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
    open(D + "\\" + fname, "w", encoding="utf-8").write(pages(title, desc, body))

def phead():
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Coupons</h1>
        <p class="phead__lede">Codes runners type when they buy, for a percentage off. Fotosho’s 20% is taken on what they pay after the discount. {NEW}</p>
        <div class="phead__acts"><a class="btn btn--plain" href="#new">{PLUS}New coupon</a></div></div></div>'''

def stand(on=3, off=1, used=208, held=3, works=True):
    if works is True:
        proc = f'<p><strong>Coupons work now:</strong> the gallery is Paid and selling is on. {NEW}</p><p><a class="link" href="#">Sales and refunds</a></p>'
    else:
        proc = works
    cells = [(f"{on} on", "Coupons turned on", (f"{off} off. " if off else "") + "One that’s expired or used up is refused even while on.", " is-key"),
             (f"{used:,}", "Paid orders used a coupon", f"Refunded ones included. {held} unpaid orders hold one now." if held else "Refunded ones included.", "")]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    lis += f'<li class="stand__proc">{proc}</li>'
    return f'<section class="stand" aria-labelledby="st-t"><h2 id="st-t" class="visually-hidden">Where coupons stand</h2><ul class="stand__row">{lis}</ul></section>'

APPLIES = {"any": "Single photos and the all-photos package", "single": "Single photos", "pkg": "All-photos package"}
# name, pct, applies, kind, code/count, max_uses, used, reserved, expires, active, sales(disc, total) or None
CP = [
    ("Early bird", 20, "any", "shared", "EARLYBIRD", 200, 120, 3, "20 Dec 2026, 11:59 pm", True, (30000, 120000)),
    ("Running club", 10, "single", "shared", "CLUB10", None, 88, 0, None, True, (11000, 99000)),
    ("Volunteers", 100, "pkg", "single", 40, None, 0, 0, None, True, None),
    ("Launch week", 30, "any", "shared", "LAUNCH30", 50, 0, 0, "10 Dec 2026, 11:59 pm", False, None),
]
def state_of(c):
    name, pct, ap, kind, code, mx, used, res, exp, active, sales = c
    if not active: return ("Off", "off")
    if exp and exp.startswith(("10 Dec", "12 Dec")): return ("Expired", "off")
    lim = code if kind == "single" else mx
    if lim is not None and used + res >= lim: return ("Used up", "wait")
    return ("On", "ok")

def row(c, fresh=False):
    name, pct, ap, kind, code, mx, used, res, exp, active, sales = c
    if kind == "shared":
        codes = f'<code class="ccode">{code}</code><span class="meta">One code for everyone</span>'
        lim = mx
    else:
        codes = f'<span class="ccount">{code} single-use codes</span><a class="link link--dl" href="#" download>{DL}Download codes (CSV)</a>'
        lim = code
    held = f", {res} unpaid holding it" if res else ""
    if lim is not None:
        pc = min(100, round((used + res) / lim * 100, 1)) if lim else 0
        pu = round(used / lim * 100, 1)
        bar = f'<span class="cbar" role="img" aria-label="{used} used{f", {res} held" if res else ""}, of {lim}"><span class="cbar__h" style="width: {pc}%"></span><span class="cbar__u" style="width: {pu}%"></span></span>'
        uses = f'<strong>{used:,}</strong> of {lim:,}{" codes" if kind == "single" else ""}{held}'
    else:
        bar = ""; uses = f'<strong>{used:,}</strong> paid orders{held}, no use limit'
    past = bool(exp) and exp.startswith(("10 Dec", "12 Dec"))
    exp_t = f'<span class="meta">{"Expired" if past else "Expires"} {exp}</span>' if exp else '<span class="meta">No expiry</span>'
    s = f'{money(sales[1])}<span class="meta">{money(sales[0])} off</span>' if sales else '<span class="muted">No paid orders yet</span>'
    stt = state_of(c)
    btn = f'<form action="#"><button type="submit" class="btn btn--plain">{"Turn off" if active else "Turn on"}<span class="visually-hidden">: {name}</span></button></form>'
    return f'''<tr{' class="is-fresh"' if fresh else ""}><td class="cpct"><span class="cpct__n">{pct}%</span><span class="meta">off</span></td>
      <td><strong class="cname">{name}</strong><span class="meta">{APPLIES[ap]}</span>{exp_t}</td>
      <td class="ccodes">{codes}</td>
      <td class="cuses">{bar}<span class="cuses__t">{uses}</span></td>
      <td class="num">{s}</td>
      <td class="cact"><span class="tag tag--{stt[1]}">{stt[0]}</span>{btn}</td></tr>'''

def clist(rows=CP, fresh=None, empty=False):
    if empty:
        body = '<div class="note2"><h3>No coupons yet</h3><p>Make one with New coupon. Runners type the code when they buy.</p></div>'
    else:
        trs = (row(fresh, True) if fresh else "") + "".join(row(c) for c in rows)
        body = f'''<div class="opane" tabindex="0" role="region" aria-label="Coupons, scrolls"><table class="tbl tbl--cp"><thead><tr><th scope="col">Off</th><th scope="col">Coupon</th><th scope="col">Code</th><th scope="col">Used</th><th scope="col" class="num">Sales with it {NEW}</th><th scope="col"><span class="visually-hidden">Status</span></th></tr></thead><tbody>{trs}</tbody></table></div>'''
    return f'''<section class="sec" aria-labelledby="cl-t"><div class="sec__head"><div><h2 id="cl-t">Your coupons</h2><p class="sec__note">Newest first, up to 200. Used counts paid orders, refunded ones included. On each bar, dark is used and light is held by an unpaid order: for 30 minutes if checkout never starts, otherwise until the payment finishes or fails. A coupon can’t be edited or deleted: turn it off and make a new one.</p></div></div>
      {body}</section>'''

def preview(pct=20, applies="any"):
    rows = []
    if applies in ("any", "single"): rows.append(("A single photo", 500))
    if applies in ("any", "pkg"): rows.append(("The all-photos package", 2500))
    blocks = ""
    for what, p in rows:
        pay = p - p * pct // 100; fee = pay * FEE // 100
        blocks += f'''<div class="cprev__item"><p class="cprev__what">{what}, {money(p)}</p><dl class="terms">
          <div><dt>Runner pays</dt><dd>{money(pay)}</dd></div><div><dt>Fotosho’s 20%</dt><dd>{"None" if pay == 0 else "−" + money(fee)}</dd></div>
          <div class="terms__total"><dt>You get</dt><dd>{money(pay - fee)}</dd></div></dl></div>'''
    foot = "A 100% coupon takes no payment: runners get the photos straight away, there’s no fee, and nothing comes to you." if pct == 100 else f"The discount rounds down, so a runner never pays less than {100 - pct}% of the price."
    return f'''<section class="cprev" aria-labelledby="cv-t" aria-live="polite"><h3 id="cv-t">With {pct}% off</h3><p class="sec__note">{NEW} At this event’s prices. Changes as you pick the discount and what it applies to.</p>
      <div class="cprev__items">{blocks}</div><p class="sec__note">{foot}</p></section>'''

PCTS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
def form(pct=20, applies="any", kind="shared", name="", code="", mx="", count="50", exp="", errs=None, flash="", side=True):
    errs = errs or {}
    o_p = "".join(f'<option value="{p}"{" selected" if p == pct else ""}>{p}% off</option>' for p in PCTS)
    o_a = "".join(f'<option value="{k}"{" selected" if k == applies else ""}>{v}</option>' for k, v in (("any", "Single photos and all-photos package"), ("single", "Single photos"), ("pkg", "All-photos package")))
    def err(k): return f'<span class="ferr" id="e-{k}">{ALERT}{errs[k]}</span>' if k in errs else ""
    def inv(k): return f' aria-invalid="true" aria-describedby="e-{k}"' if k in errs else ""
    sh = kind == "shared"
    shared = f'''<div class="kbody"><label class="field"><span>Code <span class="muted">6 or more letters and digits, or leave empty and we make one</span></span><input name="code" maxlength="40" placeholder="RACEDAY20" autocomplete="off" value="{code}"{inv("code")}>{err("code")}</label>
          <label class="field field--n"><span>Use limit <span class="muted">optional</span></span><input name="maxUses" type="number" min="1" max="100000" inputmode="numeric" value="{mx}"></label></div>'''
    single = f'''<div class="kbody"><label class="field field--n"><span>How many codes <span class="muted">up to 1,000</span></span><input name="count" type="number" min="1" max="1000" inputmode="numeric" value="{count}"></label>
          <p class="sec__note">Each code works once. Download them as a CSV after creating the coupon, to hand out.</p></div>'''
    return f'''<section class="sec newc" id="new" aria-labelledby="nc-t"><div class="sec__head"><div><h2 id="nc-t">New coupon</h2></div></div>
      {flash}
      <div class="rv"><div class="rv__main"><form class="cform" action="#">
        <label class="field"><span>Name <span class="muted">for you, not the code</span></span><input name="name" required maxlength="80" placeholder="Finisher discount" value="{name}"></label>
        <div class="frow"><label class="pcur"><span>Discount</span><select name="percentOff">{o_p}</select></label>
          <label class="pcur pcur--grow"><span>Applies to</span><select name="appliesTo">{o_a}</select></label></div>
        <fieldset class="kinds"><legend>Codes</legend>
          <label class="kind{" is-picked" if sh else ""}"><input type="radio" name="kind" value="shared"{" checked" if sh else ""}><span><strong>One shared code</strong><span class="muted">for everyone, like a poster or a newsletter</span></span></label>
          {shared if sh else ""}
          <label class="kind{"" if sh else " is-picked"}"><input type="radio" name="kind" value="single_use"{"" if sh else " checked"}><span><strong>Single-use codes</strong><span class="muted">one per person, each works once</span></span></label>
          {"" if sh else single}
        </fieldset>
        <label class="field field--n"><span>Expires <span class="muted">optional, Asia/Karachi time</span></span><input name="expiresAt" type="datetime-local" value="{exp}"{inv("exp")}>{err("exp")}</label>
        <div class="psave"><button type="submit" class="btn btn--primary btn--app">Create coupon</button><span>Each runner can use a coupon once.</span></div>
      </form></div><div class="rv__side">{preview(pct, applies)}{howc() if side else ""}</div></div></section>'''

def howc():
    rows = [("Paid gallery only", "Runners see the code box only when the gallery is Paid and selling is on."),
            ("Once per runner", "Each runner can use a coupon once. Codes ignore capitals, spaces and hyphens."),
            ("Held while paying", "An unpaid order holds its coupon use; it’s let go after 30 minutes if checkout never starts."),
            ("Turning one off", "Runners can no longer use it; orders already placed keep their discount."),
            (f"Fotosho’s 20% {NEW}", "Taken on what the runner pays after the discount. A 100% coupon takes no payment, so no fee."),
            ("Refunds", "An order that used a coupon is refunded in full, never line by line.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="hc-t"><h2 id="hc-t">How coupons work</h2><dl class="key">{ds}</dl></section>'

def body(extra_top="", fresh=None, f=None, rows=CP):
    return f'''{phead()}
    {extra_top}
    {stand()}
    {clist(rows, fresh)}
    {f or form()}'''

shell(body(), "Coupons, City Half Marathon · fotosho", "Coupons for one fotosho event: every code, how much it is used, and a new one.", "coupons.html")

# board 2: making single-use codes for volunteers, 100% off the package
f2 = form(100, "pkg", "single", name="Marshals", count="25")
shell(body(f2 and "", f=f2), "Coupons, making single-use codes · fotosho", "Making 25 single-use codes for 100% off the all-photos package.", "coupons-new.html")

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting coupons</p>'
fresh = ("Marshals", 100, "pkg", "single", 25, None, 0, 0, None, True, None)
gen = ("Finisher discount", 20, "any", "shared", "K7MRQ2XA", None, 0, 0, None, True, None)
used_up = ("Early bird", 20, "any", "shared", "EARLYBIRD", 200, 197, 3, None, True, (49250, 197000))
expired_on = ("Weekend offer", 20, "single", "shared", "WEEKEND20", None, 14, 0, "12 Dec 2026, 11:59 pm", True, (1750, 7000))
states = [
    st("Loading", sk),
    st("No coupons yet", clist(empty=True), wide=True),
    st("Coupon created: it joins the top of the list", FL("Coupon created.") + clist([], fresh=fresh), wide=True),
    st("A shared code left empty: fotosho made one, 8 characters with no 0, O, 1 or I", clist([], fresh=gen), wide=True),
    st("Turned off", FL("Coupon turned off. Runners can no longer use it; orders already placed keep their discount.")),
    st("Turned on", FL("Coupon turned on. Runners can use it again.")),
    st("Code already taken: the page comes back with the message and an empty form", form(flash=FL("That code is already used by another coupon for this event. Choose another code.", True), side=False), wide=True),
    st(f"A code too short, or an expiry in the past: the field messages are new {NEW}", form(20, "any", "shared", name="Spring", code="SPR", exp="2026-12-01T09:00", errs={"code": "Use 6 or more letters and digits.", "exp": "Choose a time after now."}, flash=FL("Some values are invalid. Check the form and try again.", True), side=False), wide=True),
    st("Used up: 197 paid and 3 held reach the limit of 200", clist([used_up]) , wide=True),
    st("On, but past its expiry: refused to runners as expired", clist([expired_on]), wide=True),
    st("Gallery is Free or Prepaid: no one can use a coupon", stand(works='<p class="bad"><strong>Coupons don’t work now:</strong> the gallery is Free, so nothing is sold.</p><p><a class="link" href="#">Gallery mode</a></p>'), wide=True),
    st("Selling is off: no one can buy, so no one can use a coupon", stand(works='<p class="bad"><strong>Coupons don’t work now:</strong> selling is off.</p><p><a class="link" href="#">Sales and refunds</a></p>'), wide=True),
    st("What runners see when a code doesn’t work", '<ul class="rsee">' + "".join(f'<li><span class="meta">{a}</span>{b}</li>' for a, b in (
        ("Unknown or turned off", "That coupon code is not valid for this event. Check it and try again."),
        ("Expired", "That coupon has expired."),
        ("Limit reached or code used", "That coupon has been used up."),
        ("Used it before", "You have already used this coupon."),
        ("Doesn’t cover what they chose", "That coupon does not apply to what you chose."),
        ("10 wrong codes in an hour", "Too many wrong coupon codes. Try again in an hour."),
        ("Unpaid for 30 minutes", "This order’s coupon was held for 30 minutes and has lapsed. Buy the photos again with the coupon."))) + '</ul>', wide=True),
    st("A 20% coupon on the package only", preview(20, "pkg")),
    st("Single photos only, 50% off", preview(50, "single")),
    st("On a narrow screen", stand() + clist(CP[:2]), wide=True),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Coupons, every state</h1>
  <p>Loading, no coupons, a coupon just made (typed or generated), turning one off and on, what can refuse a new one, a coupon used up, when coupons can’t work, what runners see when a code fails, the money preview, and a narrow screen. Wording from the app and the API rules; anything the app doesn’t have yet is marked New. Fotosho’s 20% is on what the runner pays after the discount (owner decision, 17 Dec 2026).</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\coupons-states.html", "w", encoding="utf-8").write(pages("Coupons states · fotosho", "Every state of the fotosho coupons page.", sbody))
print("ok")
