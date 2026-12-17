# builds hallmark-home/sales*.html; reuses the shell helpers from gen_ea2.py
import random
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Sales and refunds"
exec(src)

def pages(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="sales.css">')
def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
NOTEI = ico('<circle cx="10" cy="10" r="7"/><path d="M10 9v5M10 6.5v.01"/>')
SEARCH = ico('<circle cx="9" cy="9" r="5"/><path d="m13 13 4 4"/>')
BACK = ico('<path d="M12 5 7 10l5 5"/>')
NEXT = ico('<path d="m8 5 5 5-5 5"/>')
DL = ico('<path d="M10 3v10M6 9l4 4 4-4M4 16h12"/>')
WARNP = lambda t: f'<p class="pnote" role="note">{NOTEI}<span>{t}</span></p>'
ALERTP = lambda t: f'<p class="alert" role="alert">{ALERT}<span>{t}</span></p>'
FL = lambda t, bad=False: f'<p class="flash{" flash--bad" if bad else ""}" role="{"alert" if bad else "status"}">{t}</p>'
FEE = 20
NEW = '<span class="tag tag--new">New</span>'
def money(n, cur="PKR"):
    return f"{cur} {n:,}"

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

def find(owner=True, val=""):
    ph = "Name, bib, order number or email" if owner else "Name, bib or order number"
    v = f' value="{val}"' if val else ""
    return f'''<label class="ofind"><span>Find an order</span><input type="search" name="q" maxlength="100" placeholder="{ph}"{v}></label>'''

def phead(owner=True):
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Sales and refunds</h1>
        <p class="phead__lede">What runners paid, what is yours after fotosho’s 20%, and every order, with refunds.</p>
        </div></div>'''

def stand(selling="on", yours=738400, ready=True):
    if selling == "on":
        c1 = ("On", "Selling, in PKR", "Runners pay fotosho. After its 20%, each sale is added to your balance.")
        act = '<form action="#"><button type="submit" class="btn btn--plain">Turn selling off</button></form><p>To charge in another currency, change it on the <a class="link" href="#">Prices page</a>.</p>'
    else:
        c1 = ("Off", "Selling", "Runners can’t start new purchases for this event.")
        dis = "" if ready else " disabled"
        act = f'''<form class="sellon" action="#"><label class="pcur"><span>Currency</span><select name="currency"><option selected>PKR</option><option>USD</option><option>EUR</option><option>GBP</option><option>AED</option><option>SAR</option></select></label><button type="submit" class="btn btn--primary btn--app"{dis}>Turn selling on</button></form>'''
        if not ready:
            act += '<p class="stand__then">Payments are not set up on this server yet, so selling can’t be turned on.</p>'
    cells = [c1 + (" is-key",), (money(yours), f"Yours so far, after 20% {NEW}", "All time, after refunds. Paid out by bank transfer.", "")]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    lis += f'<li class="stand__proc">{act}<p><a class="link" href="#">Your balance and payouts</a></p></li>'
    return f'<section class="stand" aria-labelledby="st-t"><h2 id="st-t" class="visually-hidden">Selling</h2><ul class="stand__row">{lis}</ul></section>'

PRESETS = ["Last 7 days", "Last 30 days", "Last 90 days", "All time"]
def rangebar(cur="All time", frm="", to="", wrap=True):
    AC = ' aria-current="page"'
    lis = "".join(f'<li><a href="#"{AC if p == cur else ""}>{p}</a></li>' for p in PRESETS)
    inner = f'''<div class="rbar"><ul class="stabs" aria-label="Quick date ranges">{lis}</ul>
      <form class="rbar__dates" action="#" aria-label="Date range"><label class="dfield"><span>From</span><input type="date" name="from" value="{frm}"></label><label class="dfield"><span>To</span><input type="date" name="to" value="{to}"></label><button type="submit" class="btn btn--plain">Show</button></form></div>
      <p class="sec__note">The range sets both the sales and the orders below. All time, in Asia/Karachi. Sales count on the day an order was paid; refunds once the payment provider confirms them, against that same day.</p>'''
    return f'<section class="range" aria-label="Date range">{inner}</section>' if wrap else inner

def ledger(paid, refunded, cur, orders):
    net = paid - refunded; f = net * FEE // 100
    return f'''<dl class="terms">
        <div><dt>Paid by runners, {orders:,} orders</dt><dd>{money(paid, cur)}</dd></div>
        <div><dt>Refunded</dt><dd>−{money(refunded, cur)}</dd></div>
        <div><dt>Net sales</dt><dd>{money(net, cur)}</dd></div>
        <div><dt>Fotosho’s fee, {FEE}% {NEW}</dt><dd>−{money(f, cur)}</dd></div>
        <div class="terms__total"><dt>Yours {NEW}</dt><dd>{money(net - f, cur)}</dd></div>
      </dl>
      <p class="sec__note">New: the fee and what’s yours need new figures from the API. 20% of what each runner paid, after any coupon; a refund returns its fee.</p>'''

import math
def many_days(n, start=18):
    out = []
    for i in range(n - 5):
        d = start + i; mon = "Nov" if d <= 30 else "Dec"; d = d if d <= 30 else d - 30
        out.append((f"{d} {mon}", 0, 0))
    return out + DAYS
DAYS = [("13 Dec", 212000, 290), ("14 Dec", 341500, 488), ("15 Dec", 198000, 281), ("16 Dec", 121000, 172), ("17 Dec", 75500, 111)]
def chart(days=DAYS, cur="PKR", per="day"):
    top = max(d[1] for d in days); many = len(days) > 7
    vh = ' visually-hidden' if many else ''
    bars = "".join(f'<li><span class="bars__v{vh}">{money(a, cur)}</span><span class="bars__col" aria-hidden="true"><span style="--v: {round(a / top * 100, 1)}%"></span></span><span class="bars__l{vh}">{d}</span><span class="bars__o{vh}">{o:,} orders</span></li>' for d, a, o in days)
    axis = ""
    if many:
        pk = max(days, key=lambda d: d[1])
        axis = f'<p class="bars__axis" aria-hidden="true"><span>{days[0][0]}</span><span>{days[-1][0]}</span></p><p class="sec__note">Highest: {pk[0]}, {money(pk[1], cur)} from {pk[2]:,} orders.</p>'
    return f'''<figure class="chart" aria-labelledby="ch-t"><figcaption id="ch-t">Sales per {per}, in {cur}<span>What runners paid, before refunds.</span></figcaption><ol class="bars{" bars--many" if many else ""}">{bars}</ol>{axis}</figure>'''

def split(ps=743, pm=371500, ks=247, km=617500, cur="PKR"):
    whole = pm + km; a = round(pm / whole * 100)
    return f'''<section class="part" aria-labelledby="sp-t"><h3 id="sp-t">What sold</h3>
      <div class="split" role="img" aria-label="Single photos {a}%, all-photo packages {100 - a}%"><span class="split__a" style="width: {a}%"></span><span class="split__b" style="width: {100 - a}%"></span></div>
      <dl class="terms"><div><dt><span class="sw sw--a" aria-hidden="true"></span>Single photos, {ps:,} sold</dt><dd>{money(pm, cur)}, {a}%</dd></div><div><dt><span class="sw sw--b" aria-hidden="true"></span>All-photo packages, {ks:,} sold</dt><dd>{money(km, cur)}, {100 - a}%</dd></div></dl>
      <p class="sec__note">At list price, before coupon discounts.</p></section>'''

def coupons(rows=(("Early bird", 20, 120, 30000, 120000), ("Running club", 10, 88, 11000, 99000)), cur="PKR"):
    if not rows:
        body = '<p class="sec__note">No paid orders used a coupon in this range.</p>'
    else:
        trs = "".join(f'<tr><td>{n} <span class="muted">({p}% off)</span></td><td class="num">{o}</td><td class="num">{money(d, cur)}</td><td class="num">{money(s, cur)}</td></tr>' for n, p, o, d, s in rows)
        body = f'<div class="twrap"><table class="tbl"><thead><tr><th scope="col">Coupon</th><th scope="col" class="num">Orders</th><th scope="col" class="num">Discount given</th><th scope="col" class="num">Sales</th></tr></thead><tbody>{trs}</tbody></table></div>'
    return f'<section class="part" aria-labelledby="cp-t"><h3 id="cp-t">Coupons used</h3>{body}</section>'

def figures(cur="PKR", orders=1342, avg=706, disc=41000):
    return f'''<dl class="figs"><div><dt>Paid orders</dt><dd>{orders:,}</dd></div><div><dt>Average order</dt><dd>{money(avg, cur)}</dd></div><div><dt>Coupon discounts</dt><dd>{money(disc, cur)}</dd></div></dl>'''

def moneysec(cur="PKR", paid=948000, refunded=25000, orders=1342, full=True):
    inner = f'''<div class="msec__top"><div class="msec__books">{ledger(paid, refunded, cur, orders)}</div>{chart(cur=cur) if full else ""}</div>
      {figures(cur, orders) if full else ""}
      {f'<div class="msec__two">{split(cur=cur)}{coupons(cur=cur)}</div>' if full else ""}'''
    return f'<section class="part msec" aria-labelledby="m-{cur}"><h3 id="m-{cur}" class="msec__h">In {cur}</h3>{inner}</section>'

def buyers(b=1284, r=2340):
    return f'''<section class="part" aria-labelledby="by-t"><h3 id="by-t">Runners who bought</h3><p class="big"><strong>{b:,}</strong> of {r:,} registered runners, {round(b / r * 100)}%</p>
      <p class="sec__note">Runners with a paid order, including orders a coupon made free and orders later refunded. Registered counts everyone active on the roster today.</p></section>'''

CO = [("Paid", "ok", 1310), ("Partly refunded", "off", 12), ("Refunded", "off", 20), ("Not paid", "wait", 52), ("Payment failed", "bad", 19), ("Cancelled", "off", 8)]
def checkouts(rows=CO):
    placed = sum(r[2] for r in rows); unpaid = sum(r[2] for r in rows if r[0] in ("Not paid", "Payment failed", "Cancelled"))
    lis = "".join(f'<li><span class="tag tag--{t}">{n}</span><span class="num">{c:,}</span></li>' for n, t, c in rows)
    return f'''<section class="part" aria-labelledby="co-t"><h3 id="co-t">Checkouts</h3><p class="big"><strong>{placed:,}</strong> orders placed; {unpaid} not paid. <a class="link" href="#">See them</a></p>
      <ul class="cobar">{lis}</ul><p class="sec__note">Not paid means the runner started a checkout but the payment didn’t complete.</p></section>'''

NAMES = ["Ayesha Khan", "Bilal Ahmed", "Sana Malik", "Usman Raza", "Hina Shah", "Omar Farooq", "Zara Iqbal", "Hamza Ali", "Mariam Siddiqui", "Fahad Butt", "Noor Fatima", "Ali Hassan", "Amna Tariq", "Saad Qureshi", "Iqra Javed", "Danish Mirza", "Rabia Aslam", "Kamran Sheikh", "Maha Rizvi", "Talha Anwar", "Sobia Nadeem", "Junaid Akhtar", "Hira Saleem", "Waqas Latif", "Fiza Haider"]
def orders_rows(n=25, owner=True, seed=3):
    r = random.Random(seed); out = []
    for i in range(n):
        name = NAMES[i % len(NAMES)]
        bib = f"{r.randrange(100, 2400):04d}" if i else "1042"
        st = r.choices(["Paid", "Partly refunded", "Refunded", "Not paid", "Payment failed"], [80, 5, 4, 8, 3])[0]
        if i == 0: st = "Paid"
        kind = r.choice(["p", "p", "k", "pk"])
        if kind == "p":
            k = r.randrange(1, 6); items = f"{k} photo{'s' if k > 1 else ''}"; amt = 500 * k
        elif kind == "k":
            items, amt = "1 package", 2500
        else:
            k = r.randrange(1, 3); items = f"{k} photo{'s' if k > 1 else ''}, 1 package"; amt = 2500 + 500 * k
        if i == 0: items, amt = "4 photos", 2000
        cp = ""
        if r.random() < 0.15:
            amt = amt * 8 // 10; cp = '<span class="meta">Coupon Early bird (20% off)</span>'
        refd = ""
        if st == "Refunded": refd = f'<span class="meta">−{money(amt)} refunded</span>'
        if st == "Partly refunded": refd = f'<span class="meta">−{money(500)} refunded</span>'
        tone = {"Paid": "ok", "Partly refunded": "off", "Refunded": "off", "Not paid": "wait", "Payment failed": "bad"}[st]
        email = f'<span class="meta">Bib {bib}{", " + name.split()[0].lower() + "." + name.split()[1].lower() + "@example.invalid" if owner else ""}</span>'
        ref = "MP-" + "".join(r.choice("0123456789ABCDEF") for _ in range(16))
        day = 17 - i // 6; hr = 11 - (i % 6)
        out.append(f'<tr><td><a class="oref" href="#"><code>{ref}</code></a></td><td><span class="who">{name}</span>{email}</td><td>{items}{cp}</td><td class="num">{money(amt)}{refd}</td><td><span class="tag tag--{tone}">{st}</span></td><td>{day} Dec 2026, {hr}:{r.randrange(10, 59)} am</td></tr>')
    return "".join(out)

def pager(label="Orders 1 to 25 of 1,421", prev=False, nxt=True):
    p = f'<a class="btn btn--plain" href="#">{BACK}Newer</a>' if prev else ""
    n = f'<a class="btn btn--plain" href="#">Older{NEXT}</a>' if nxt else ""
    return f'<nav class="pager" aria-label="Order pages"><span>{label}</span><span class="pager__btns">{p}{n}</span></nav>'

STATUSES = ["All orders", "Paid", "Refunded", "Not paid"]
def orders(owner=True, rows=None, cur="All orders", empty=None, label="Orders 1 to 25 of 1,421", q="", rng="at any time", qv=""):
    opts = "".join(f'<option{" selected" if s == cur else ""}>{s}</option>' for s in STATUSES)
    csv = "" if empty else f'<a class="btn btn--plain" href="#" download>{DL}Download CSV</a>'
    tool = f'''<div class="otool"><form class="otool__f" role="search" action="#orders" aria-label="Find and filter orders">{find(owner, qv)}<label class="pcur pcur--inline"><span>Status</span><select name="status">{opts}</select></label><button type="submit" class="btn btn--plain">{SEARCH}Show</button></form>
      {csv}</div>'''
    if empty:
        body = f'<div class="note2"><h3>{empty[0]}</h3><p>{empty[1]}</p></div>'
    else:
        body = f'''<div class="lhead">{pager(label)}</div>
      <div class="opane" tabindex="0" role="region" aria-label="Orders, scrolls"><table class="tbl tbl--orders"><thead><tr><th scope="col">Order</th><th scope="col">Runner</th><th scope="col">Items</th><th scope="col" class="num">Amount</th><th scope="col">Status</th><th scope="col">Placed</th></tr></thead><tbody>{rows or orders_rows(owner=owner)}</tbody></table></div>'''
    return f'''<section class="sec" id="orders" aria-labelledby="or-t"><div class="sec__head"><div><h2 id="or-t">Orders</h2><p class="sec__note">Placed {rng}{q}, newest first. Open an order to see its photos and payments, and to refund it.</p></div></div>
      {tool}{body}</section>'''

def insights(extra=""):
    return f'''<section class="sec" aria-labelledby="in-t"><div class="sec__head"><div><h2 id="in-t">Sales</h2></div></div>{moneysec()}{extra}</section>'''

def main_body(owner=True):
    return f'''{phead(owner)}
    {stand()}
    {rangebar()}
    {insights(f'<div class="two">{buyers()}{checkouts()}</div>')}
    {orders(owner)}'''

shell(main_body(), "Sales and refunds, City Half Marathon · fotosho", "Sales, what is yours after the 20% fee, and every order of one fotosho event.", "sales.html")

# board 2: one order, refunding two photos
def img(seed):
    r = random.Random(seed)
    return f'<img src="img/{["bib-6331", "riverside", "bridge", "night-run", "old-town"][r.randrange(5)]}.jpg" width="1920" height="1280" alt="Purchased photo" loading="eager" style="object-position: {r.choice([20,35,50,65,80])}% {r.choice([25,40,55])}%">'
def line(seed, ticked=False, refunded=False, owner=True, kind="p", price=500):
    th = f'<a class="lthumb" href="#">{img(seed)}</a>' if owner else ""
    box = f'<input type="checkbox" name="line"{" checked" if ticked else ""}{" disabled" if refunded else ""} aria-label="Choose this single photo, PKR {price}, to refund">'
    st = '<span class="tag tag--off">Refunded or requested</span>' if refunded else '<span class="muted">Not refunded</span>'
    what = "Single photo" if kind == "p" else "All event photos (package)"
    cls = "oline" + (" is-ticked" if ticked else "") + (" is-off" if refunded else "")
    return f'<li class="{cls}"><label class="oline__tick">{box}</label>{th}<div class="oline__what"><strong>{what}</strong>{st}</div><span class="oline__p">{money(price)}</span></li>'

def ohead(ref="MP-3FA91C0D7B22E405", status=("Paid", "ok")):
    return f'''<div><a class="backl" href="#">{BACK}All orders</a>{crumbs("City Half Marathon")}
      <div class="rhead2"><h1>Order {ref}</h1><span class="tag tag--{status[1]} tag--big">{status[0]}</span>
        <p class="phead__lede">Placed 17 Dec 2026, 11:42 am, paid 11:44 am.</p></div></div>'''

def bought(owner=True, coupon=False, refunded=0):
    rows = [("Runner", "Ayesha Khan"), ("Bib", "1042")]
    if owner: rows.append(("Email", "ayesha.khan<wbr>@example.invalid"))
    rows.append(("Paid", "PKR 2,000" + (f" ({money(refunded)} refunded)" if refunded else "")))
    if coupon: rows.append(("Coupon", "Early bird (20% off, PKR 500 discount)"))
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="sec" aria-labelledby="bb-t"><div class="sec__head"><div><h2 id="bb-t">Bought by</h2></div></div><dl class="bfacts">{ds}</dl></section>'

def confirm(amount=1000, n=2):
    you = amount - amount * FEE // 100
    return f'''<section class="rconf" aria-labelledby="rc-t"><h2 id="rc-t">Refund {money(amount)}?</h2>
      <p>To Ayesha Khan (bib 1042), for these {n} lines:</p>
      <ol class="rconf__lines"><li><span>Single photo</span><span>PKR 500</span></li><li><span>Single photo</span><span>PKR 500</span></li></ol>
      <ul><li>The runner loses access to these photos once the payment provider confirms the refund.</li><li>Fotosho returns its 20% of the refund, so your balance goes down by {money(you)}. {NEW}</li><li>This can’t be undone.</li></ul>
      <div class="psave"><button type="submit" class="btn btn--danger-solid btn--app">Refund {money(amount)}</button><a class="btn btn--plain" href="#">Cancel</a></div></section>'''

def lines_sec(ticks=(True, True, False, False), refunded=(False,) * 4, owner=True, coupon=False, can=True, confirming=False):
    lis = "".join(line(40 + i, t, rf, owner) for i, (t, rf) in enumerate(zip(ticks, refunded)))
    if coupon:
        acts = '<div class="psave"><a class="btn btn--plain" href="#">Refund in full…</a><span>Orders that used a coupon are refunded in full, for the amount paid.</span></div>'
        lis = lis.replace('<input type="checkbox"', '<input type="checkbox" hidden')
    elif confirming:
        lis = lis.replace('<input type="checkbox" name="line"', '<input type="checkbox" name="line" disabled')
        acts = '<p class="sec__note">Confirm or cancel the refund above to change which lines are ticked.</p>'
    elif can:
        acts = '<div class="psave"><a class="btn btn--plain" href="#">Refund ticked lines…</a><a class="btn btn--plain" href="#">Refund all remaining lines…</a></div>'
    else:
        acts = ""
    return f'<section class="sec" aria-labelledby="wb-t"><div class="sec__head"><div><h2 id="wb-t">What was bought</h2><p class="sec__note">Tick photos to refund some of them, or refund all that remain.</p></div></div><ul class="olines">{lis}</ul>{acts}</section>'

def payments(rows=(("17 Dec 2026, 11:42 am", "Paid", 2000, 2000),), note=None):
    if note:
        b = f'<p class="sec__note">{note}</p>'
    else:
        trs = "".join(f'<tr><td>{a}</td><td>{s}</td><td class="num">{money(m)}</td><td class="num">{money(c)}</td></tr>' for a, s, m, c in rows)
        b = f'<div class="twrap"><table class="tbl tbl--pay"><thead><tr><th scope="col">Started</th><th scope="col">Status</th><th scope="col" class="num">Amount</th><th scope="col" class="num">Received</th></tr></thead><tbody>{trs}</tbody></table></div>'
    return f'<section class="part" aria-labelledby="pm-t"><h3 id="pm-t">Payments</h3>{b}</section>'

def refunds(rows=()):
    if not rows:
        b = '<p class="sec__note">No refunds.</p>'
    else:
        trs = "".join(f'<tr><td>{a}</td><td>{s}</td><td class="num">{money(m)}</td><td class="num">{n}</td></tr>' for a, s, m, n in rows)
        b = f'<div class="twrap"><table class="tbl"><thead><tr><th scope="col">Requested</th><th scope="col">Status</th><th scope="col" class="num">Amount</th><th scope="col" class="num">Lines</th></tr></thead><tbody>{trs}</tbody></table></div>'
    return f'<section class="part" aria-labelledby="rf-t"><h3 id="rf-t">Refunds</h3>{b}</section>'

def howref():
    rows = [("Each line at what was paid", "Single photos and packages are refunded at the price on the order."),
            ("Coupon orders in full", "An order that used a coupon is refunded whole, for what was paid. One a coupon made free took no payment, so it can’t be refunded."),
            ("Confirmed by the payment provider", "The order and the runner’s access change only once the provider confirms the refund."),
            (f"Your balance {NEW}", "A refunded sale’s fee is returned with it, so your balance goes down by 80% of the refund."),
            ("Can’t be undone", "The runner would have to buy the photos again.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="hr-t"><h2 id="hr-t">How refunds work</h2><dl class="key">{ds}</dl></section>'

def order_body(main_extra="", ticks=(True, True, False, False), refunded=(False,) * 4, owner=True, conf=True, status=("Paid", "ok"), coupon=False, pays=None, refs=(), flash="", can=True):
    return f'''{ohead(status=status)}
    {flash}
    <div class="rv">
      <div class="rv__main">
        {bought(owner, coupon)}
        {confirm() if conf else ""}
        {lines_sec(ticks, refunded, owner, coupon, can, confirming=conf)}
        {payments(**(pays or {}))}{refunds(refs)}
      </div>
      <div class="rv__side">{howref()}</div>
    </div>'''

shell(order_body(), "Order MP-3FA91C0D7B22E405: refund · fotosho", "One order on fotosho, with two photos ticked to refund and the confirmation.", "sales-order.html")

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting sales</p>'
states = [
    st("Loading", sk),
    st("Selling is off", stand("off", 0), wide=True),
    st("Selling off, payments not set up on this server", stand("off", 0, ready=False), wide=True),
    st(f"Selling turned on: new wording {NEW}", FL("Selling is on. Runners pay fotosho; after its 20%, each sale is added to your balance.")),
    st("Selling turned off", FL("Selling is off. Runners can no longer start new purchases for this event.")),
    st("Selling refused", FL("Selling could not be turned on. Payments may not be set up on this server yet, or the event’s prices are in another currency: change the currency on the Prices page.", True)),
    st("No paid orders in this range", '<div class="note2"><h3>No paid orders in this range yet</h3><p>Try a longer range, or All time.</p></div>'),
    st("Sales in two currencies: one section each", moneysec("USD", 1240, 60, 96, full=False), wide=True),
    st("No coupons used", coupons(())),
    st("Last 30 days: a bar a day; nothing sold before race day", chart(many_days(30)), wide=True),
    st("Last 90 days: over 62 days the bars become weeks", chart([(f"Week of {d} {m}", a, o) for (d, m, a, o) in ((14, 'Sep', 0, 0), (21, 'Sep', 0, 0), (28, 'Sep', 0, 0), (5, 'Oct', 0, 0), (12, 'Oct', 0, 0), (19, 'Oct', 0, 0), (26, 'Oct', 0, 0), (2, 'Nov', 0, 0), (9, 'Nov', 0, 0), (16, 'Nov', 0, 0), (23, 'Nov', 0, 0), (30, 'Nov', 0, 0), (7, 'Dec', 212000, 290), (14, 'Dec', 736000, 1052))], per="week"), wide=True),
    st("Orders in a range", orders(rows=orders_rows(3), label="Orders 1 to 25 of 212", rng="from 11 Dec 2026 to 17 Dec 2026"), wide=True),
    st("No orders placed in this range", '<section class="part"><h3>Checkouts</h3><p class="sec__note">No orders placed in this range.</p></section>'),
    st("Search with no match: no CSV", orders(empty=("No orders match this search", "Check the name, bib or order number."), cur="Paid", q=" matching “Sara 9999”", qv="Sara 9999"), wide=True),
    st("Past the last page", '<div class="note2"><h3>This page is past the last order</h3><p><a class="link" href="#">Go to the newest orders</a></p></div>'),
    st("No orders yet", '<div class="note2"><h3>No orders yet</h3><p>Orders show here once runners start buying.</p></div>'),
    st("Billing staff: no runner emails and no photo thumbnails", orders(owner=False, rows=orders_rows(4, owner=False)) + lines_sec(owner=False), wide=True),
    st("Refund requested", FL("Refund requested. The order and the runner’s access change once the payment provider confirms it.")),
    st("Refund refused", FL("That refund could not be requested. The order may have changed (lines already refunded or a refund still waiting), a coupon order can only be refunded in full, or payments are not available right now. Refresh the order and try again.", True)),
    st("No line ticked", FL("Tick at least one line that has not been refunded.", True)),
    st("Waiting for the payment provider", refunds((("17 Dec 2026, 12:05 pm", "Waiting for the payment provider", 1000, 2),))),
    st("Refund confirmed by the provider", refunds((("17 Dec 2026, 12:05 pm", "Refunded", 1000, 2),))),
    st("A refund that failed", refunds((("17 Dec 2026, 12:05 pm", "Failed", 1000, 2),)) + '<p class="sec__note">The lines can be refunded again.</p>'),
    st("Partly refunded", lines_sec((False, False, False, False), (True, True, False, False)), wide=True),
    st("A coupon order: refunded in full only", lines_sec((False,) * 4, coupon=True), wide=True),
    st("A coupon made it free: nothing to refund", payments(note="No payment was needed.") + '<p class="sec__note">This order can’t be refunded.</p>'),
    st("Not paid: the runner hasn’t started paying", payments(note="The runner has not started paying.")),
    st("Not paid: a payment started and not finished", payments(rows=(("17 Dec 2026, 11:42 am", "Started, not paid", 2000, 0),))),
    st("Order heads: refunded, payment failed, not paid", ohead(status=("Refunded", "off")) + ohead(status=("Payment failed", "bad")) + ohead(status=("Not paid", "wait")), wide=True),
    st("On a narrow screen", stand() + rangebar()),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Sales and refunds, every state</h1>
  <p>Loading, selling on and off and what can refuse it, empty ranges, two currencies, the order list empty or searched, billing staff’s view, each step of a refund and what can refuse it, coupon and unpaid orders, and a narrow screen. Wording from the app and the API rules; anything the app doesn’t have yet is marked New. The 20% fee is the owner’s decision of 17 Dec 2026. The fee is taken on what the runner paid, after any coupon, and a refund returns its fee. The old Platform usage section is removed: the 20% replaces the plan. Money with thousands commas (PKR 948,000) is new too; the app prints PKR 948000.00 today.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\sales-states.html", "w", encoding="utf-8").write(pages("Sales and refunds states · fotosho", "Every state of the fotosho sales and refunds page.", sbody))
print("ok")
