# builds hallmark-home/payouts*.html; org sidebar from gen_orgstaff.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_orgstaff.py", encoding="utf-8").read()
src = src[:src.index("def phead():")]
exec(src)
def pages(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="payouts.css">')

def side_nav(billing=False):
    s = side_org("Billing" if billing else "Owner", "hira.a@example.invalid" if billing else "ayesha.s@example.invalid")
    s = s.replace('<li><a href="#" aria-current="page">Staff and invitations</a></li>', '' if billing else '<li><a href="#">Staff and invitations</a></li>')
    return s.replace('<li><a href="#">Payouts</a></li>', '<li><a href="#" aria-current="page">Payouts</a></li>')

def shell(main, title, desc, fname, billing=False):
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side_nav(billing)}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(pages(title, desc, body))

def m(v, cur="PKR"):
    neg = v < 0
    return f'{"−" if neg else ""}{cur} {abs(v):,}'

def phead():
    return f'''<div><p class="head__crumb">{ORG}</p>
      <div class="phead"><h1>Payouts</h1>
        <p class="phead__lede">What fotosho owes {ORG}, and every transfer made so far. Runners pay fotosho; we keep 20% of each sale and send you the rest by bank transfer. {NEW}</p></div></div>'''

# the books: one currency
B = dict(sales=1184000, refunded=41000, paid=700000, pending=6000)
def calc(b):
    net = b["sales"] - b["refunded"]; fee = net // 5
    owed = net - fee - b["paid"]; can = max(owed - b["pending"], 0)
    return net, fee, owed, can

def stand(cells, sfx=""):
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    return f'<section class="stand" aria-labelledby="st-t{sfx}"><h2 id="st-t{sfx}" class="visually-hidden">Where your money stands</h2><ul class="stand__row stand__row--3">{lis}</ul></section>'
def stand_main(b=B, cur="PKR", last=("PKR 300,000", "15 Dec 2026"), sfx=""):
    net, fee, owed, can = calc(b)
    owed_t = "After fotosho’s 20%, refunds and payouts" if owed >= 0 else "A refund went through after a payout. It comes off your next payout."
    can_t = f"{m(b['pending'], cur)} is held for refunds still in progress" if b["pending"] else "Nothing is held back for refunds"
    if owed - b["pending"] <= 0: can_t = "Nothing can be paid until refunds in progress settle" if owed > 0 else "Nothing can be paid until the balance is back above zero"
    return stand([(m(owed, cur), f"Owed to you {NEW}", owed_t, " is-key" + (" is-neg" if owed < 0 else "")),
                  (m(can, cur) if owed - b["pending"] > 0 else "Nothing yet", f"Can be paid now {NEW}", can_t, ""),
                  (last[0], f"Last payout {NEW}", f"Paid {last[1]}" if last[1] else "No payouts yet", "")], sfx)

NEG = ' class="is-neg"'
def bar(b=B, cur="PKR"):
    net, fee, owed, can = calc(b)
    if net <= 0: return ""
    if owed < 0:
        return PNOTE(f"Fotosho has paid you {m(-owed, cur)} more than your share, because a refund went through after the last payout. It comes off your next payout.")
    segs = [("paid", "Paid out to you", b["paid"]), ("owed", "Still owed to you", owed), ("fee", "Fotosho’s 20%", fee)]
    whole = max(net, b["paid"] + fee + max(owed, 0))
    spans = "".join(f'<span class="mbar__s mbar__s--{k}" style="--w: {v / whole * 100:.2f}%"></span>' for k, _, v in segs if v > 0)
    keys = "".join(f'<li{NEG if v < 0 else ""}><span class="mbar__k mbar__k--{k}" aria-hidden="true"></span><span>{t}</span><strong>{round(v / net * 100)}%</strong></li>' for k, t, v in segs)
    return f'''<figure class="mbar"><div class="mbar__bar" aria-hidden="true">{spans}</div>
        <figcaption><span class="visually-hidden">Shares of {m(net, cur)} in net sales: </span><ul class="mbar__keys">{keys}</ul></figcaption></figure>'''

def books(b=B, cur="PKR"):
    net, fee, owed, can = calc(b)
    rows = [("", "Runners paid", m(b["sales"], cur), "Paid orders, at what the runner paid after any coupon", ""),
            ("−", "Refunded", m(b["refunded"], cur), "Refunds the payment provider confirmed", ""),
            ("=", "Net sales", m(net, cur), "", " is-sub"),
            ("−", f"Fotosho’s 20% {NEW}", m(fee, cur), "Refunds return their fee", ""),
            ("−", "Paid out to you", m(b["paid"], cur), "Every transfer below", ""),
            ("=", "Owed to you", m(owed, cur), "", " is-total" + (" is-neg" if owed < 0 else "")),
            ("−", "Refunds in progress", m(b["pending"], cur), "Promised back to runners, so held back", ""),
            ("=", f"Can be paid now {NEW}", m(owed - b["pending"], cur) if owed - b["pending"] > 0 else "Nothing yet", "", " is-sub")]
    lis = "".join(f'<div class="bk__r{c}"><dt><span class="bk__op" aria-hidden="true">{op}</span><span class="bk__l"><span class="bk__t">{t}</span>{f"<small>{n}</small>" if n else ""}</span></dt><dd>{v}</dd></div>' for op, t, v, n, c in rows)
    return f'<dl class="bk">{lis}</dl>'

def books_sec(b=B, cur="PKR", sfx="", title="How your balance adds up"):
    return f'''<section class="sec" aria-labelledby="bk-t{sfx}"><div class="sec__head"><div><h2 id="bk-t{sfx}">{title}</h2><p class="sec__note">All your events together, since your first sale. In {cur}. Taking fotosho’s 20% here is new {NEW}</p></div></div>
      {bar(b, cur)}{books(b, cur)}</section>'''

PAYOUTS = [("15 Dec 2026", 300000, "IBFT 2026121500419", "PKR"), ("1 Dec 2026", 250000, "IBFT 2026120100877", "PKR"), ("17 Nov 2026", 150000, "IBFT 2026111700213", "PKR")]
def payouts_sec(rows=PAYOUTS, sfx="", paid=None):
    if not rows:
        inner = '<div class="note2"><h3>No payouts yet</h3><p>Fotosho pays by bank transfer and records each payout here with the bank’s reference.</p></div>'
    else:
        trs = "".join(f'<tr><td class="po__date">{d}</td><td class="num" data-l="Amount">{m(a, c)}</td><td class="po__ref" data-l="Reference">{r}</td></tr>' for d, a, r, c in rows)
        tots = {}
        for _, a, _, c in rows: tots[c] = tots.get(c, 0) + a
        total = "<br>".join(m(v, c) for c, v in (paid or tots).items())
        inner = f'''<div class="opane opane--po" tabindex="0" role="region" aria-label="Payouts, scrolls"><table class="tbl tbl--po"><caption class="visually-hidden">Payouts to {ORG}, newest first</caption>
          <thead><tr><th scope="col">Paid on</th><th scope="col" class="num">Amount</th><th scope="col">Reference</th></tr></thead><tbody>{trs}</tbody>
          <tfoot><tr><th scope="row">Paid out in all</th><td class="num">{total}</td><td></td></tr></tfoot></table></div>'''
    return f'''<section class="sec" aria-labelledby="po-t{sfx}"><div class="sec__head"><div><h2 id="po-t{sfx}">Payouts to you</h2><p class="sec__note">Newest first. Check each bank reference against your statement.</p></div></div>
      {inner}</section>'''

EVENTS = [("City Half Marathon", "13 Dec 2026", 923000), ("Autumn 10K", "26 Oct 2026", 220000)]
def events_sec(sfx=""):
    trs = "".join(f'<tr><td class="ev__n"><a class="link link--in" href="#">{n}</a><span class="ev__d">{d}</span></td><td class="num" data-l="Net sales">{m(v)}</td><td class="num" data-l="Fotosho’s 20%">{m(v // 5)}</td><td class="num" data-l="Yours"><strong>{m(v - v // 5)}</strong></td></tr>' for n, d, v in EVENTS)
    return f'''<section class="sec sec--quiet" aria-labelledby="ev-t{sfx}"><div class="sec__head"><div><h2 id="ev-t{sfx}">By event</h2><p class="sec__note">Net sales after refunds; each event’s orders are on its Sales and refunds page. This table is new {NEW}</p></div></div>
      <div class="twrap"><table class="tbl tbl--ev"><caption class="visually-hidden">Net sales by event</caption><thead><tr><th scope="col">Event</th><th scope="col" class="num">Net sales</th><th scope="col" class="num">Fotosho’s 20%</th><th scope="col" class="num">Yours</th></tr></thead><tbody>{trs}</tbody></table></div></section>'''

def how_side():
    rows = [("Who collects", "Runners pay fotosho, and every sale is yours."),
            ("How you’re paid", "By bank transfer. Fotosho records each one here with the bank’s reference."),
            ("Refunds", "One in progress is held back. One that goes through after a payout comes off the next."),
            (f"The 20% {NEW}", "On what the runner paid, after any coupon. Free and Prepaid galleries have none."),
            ("Who sees this", "Owners, admins and billing members.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="hw-t"><h2 id="hw-t">How payouts work</h2><dl class="key">{ds}</dl></section>'

def body(flash=""):
    return f'''{phead()}
    {flash}
    {stand_main()}
    <div class="rv">
      <div class="rv__main">{books_sec()}{payouts_sec()}{events_sec()}</div>
      <div class="rv__side">{how_side()}</div>
    </div>'''

shell(body(), f"Payouts, {ORG} · fotosho", "What fotosho owes a fotosho organization and every payout made so far.", "payouts.html")


# second board: a billing member's view, two currencies, PKR below zero
BN = dict(sales=1184000, refunded=45000, paid=915200, pending=0)
BU = dict(sales=1200, refunded=0, paid=900, pending=0)
P2 = [("15 Dec 2026", 215200, "IBFT 2026121500419", "PKR"), ("10 Dec 2026", 900, "SWIFT RRN-88213", "USD"),
      ("1 Dec 2026", 550000, "IBFT 2026120100877", "PKR"), ("17 Nov 2026", 150000, "IBFT 2026111700213", "PKR")]
def body2():
    netp, feep, owedp, canp = calc(BN); netu, feeu, owedu, canu = calc(BU)
    st2 = stand([(m(owedp), f"Owed to you in PKR {NEW}", "A refund went through after the last payout. It comes off your next payout.", " is-key is-neg"),
                 (m(owedu, "USD"), f"Owed to you in USD {NEW}", "After fotosho’s 20% and payouts", ""),
                 ("PKR 215,200", f"Last payout {NEW}", "Paid 15 Dec 2026", "")], "-2")
    return f'''{phead()}
    {st2}
    <div class="rv">
      <div class="rv__main">{books_sec(BN, "PKR", "-p", "Your PKR balance")}{books_sec(BU, "USD", "-u", "Your USD balance")}{payouts_sec(P2, "-2")}</div>
      <div class="rv__side">{how_side()}</div>
    </div>'''
shell(body2(), f"Payouts in two currencies, {ORG} · fotosho", "A billing member's view of fotosho payouts in two currencies, with a balance below zero.", "payouts-two.html", billing=True)

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting your payouts</p>'
HELD = dict(sales=40000, refunded=0, paid=30000, pending=4000)
states = [
    st("Loading", sk),
    st("No sales yet", '<div class="note2"><h3>No sales yet</h3><p>Your balance appears here after the first runner pays. Turn selling on from an event’s Sales and refunds page.</p></div>' + f'<p class="sec__note">Today the app says “No sales yet.” and “No payouts yet.” The wording above is new {NEW}</p>'),
    st("Sales, but no payouts yet", stand_main(dict(sales=40000, refunded=0, paid=0, pending=0), last=("None yet", ""), sfx="-s"), wide=True),
    st("Refunds in progress cover what’s owed: nothing can be paid yet", stand_main(HELD, last=("PKR 30,000", "1 Dec 2026"), sfx="-h") + books(HELD), wide=True),
    st("Payouts list, no payouts yet", payouts_sec([], "-e")),
    st("Who sees this page", '<p class="sec__note">Owners, admins and billing members. Photographers don’t have Payouts in the sidebar. Billing members see Events and Payouts only.</p>'),
    st("Couldn’t load the balance", FL("Something went wrong. Try again.", True)),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Payouts, every state</h1>
  <p>Loading, no sales, sales with no payouts, refunds holding back the whole balance, an empty payouts list, who can see the page and a failed load. The 20% fee isn’t in the app’s balance yet (today it says platform photo fees are invoiced separately), so every line that takes it is marked New. Money is shown in whole units with thousands commas, as on the locked event pages; the app shows cents without commas today, so that format is a proposal too.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\payouts-states.html", "w", encoding="utf-8").write(pages("Payouts states · fotosho", "Every state of the fotosho payouts page.", sbody))
print("ok")
