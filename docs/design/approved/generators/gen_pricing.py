# builds hallmark-home/pricing*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Prices and fees"
exec(src)

def page9(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="pricing.css">')
def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
TICK = ico('<path d="m5 10 3.5 3.5L15 7"/>')
NOTEI = ico('<circle cx="10" cy="10" r="7"/><path d="M10 9v5M10 6.5v.01"/>')
ALERTP = lambda t, role="alert": f'<p class="alert" role="{role}">{ALERT}<span>{t}</span></p>'
WARNP = lambda t: f'<p class="pnote" role="note">{NOTEI}<span>{t}</span></p>'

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
    open(D + "\\" + fname, "w", encoding="utf-8").write(page9(title, desc, body))

def phead():
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Prices and fees</h1>
        <p class="phead__lede">What runners pay for their photos, and what you keep. Fotosho takes 20% of each sale; the rest is added to your balance.</p></div></div>'''

def money(n, cur="PKR"):
    return f"{cur} {n:,}"
FEE = 20
def keep(n):
    return n - n * FEE // 100

# the strip: what runners pay, the plan, whether it is selling
def stand(single=500, allp=2500, cur="PKR", selling="on", mode="paid"):
    if single and allp:
        c1 = (money(single, cur), "Each photo", f"Or {money(allp, cur)} for all of a runner’s photos.")
    elif single:
        c1 = (money(single, cur), "Each photo", "All of a runner’s photos isn’t for sale.")
    elif allp:
        c1 = (money(allp, cur), "All of a runner’s photos", "Single photos aren’t for sale.")
    else:
        c1 = ("None", "Nothing for sale yet", "Tick a product below and give it a price.")
    if single or allp:
        first = single or allp
        rest = f" All photos: you get {money(keep(allp), cur)}." if single and allp else ""
        c2 = (money(keep(first), cur), "You get from each photo" if single else "You get from each sale", f"Fotosho keeps {FEE}%, {money(first - keep(first), cur)}.{rest}")
    else:
        c2 = (f"{100 - FEE}%", "Of each sale is yours", f"Fotosho keeps {FEE}% of what each runner pays.")
    if mode == "free":
        c1 = ("Free", "Not charged", "Your saved prices stay, for if you switch the gallery to Paid.")
        c2 = ("No fee", "Nothing is sold", f"Fotosho’s {FEE}% applies only to sales.")
    elif mode == "prepaid":
        c1 = ("Prepaid", "Not charged here", "Your saved prices stay, for if you switch the gallery to Paid.")
        c2 = ("No fee", "Nothing is sold here", f"Fotosho’s {FEE}% applies only to sales.")
    cells = [c1 + (" is-key",), c2 + ("",)]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    modes = {"paid": "The gallery is Paid, so runners buy at these prices.",
             "free": "The gallery is Free, so these prices aren’t charged: every registered runner gets all their photos at no charge.",
             "prepaid": "The gallery is Prepaid: photos come with the race entry and nothing is sold here."}
    sell = {"on": f"<strong>Selling is on</strong> in {cur}.",
            "off": "<strong>Selling is off.</strong> Runners can’t buy until you turn it on in Sales and refunds.",
            "unknown": "Selling status didn’t load. Saving still checks it."}[selling]
    if mode != "paid":
        sell = ""
    elif not single and not allp and selling == "on":
        sell, modes["paid"] = f"<strong>Selling is on</strong> in {cur}, but nothing is for sale:", "runners see previews of their photos only."
    lis += f'<li class="stand__proc"><p>{sell} {modes[mode]}</p><p><a class="link" href="#">{"Gallery mode" if mode != "paid" else "Sales and refunds"}</a></p></li>'
    return f'<section class="stand" aria-labelledby="st-t"><h2 id="st-t" class="visually-hidden">Where selling stands</h2><ul class="stand__row">{lis}</ul></section>'

CURS = ["PKR", "USD", "EUR", "GBP", "AED", "SAR"]
def cursel(cur="PKR"):
    opts = "".join(f'<option{" selected" if c == cur else ""}>{c}</option>' for c in CURS)
    return f'<label class="pcur"><span>Currency</span><select name="currency">{opts}</select></label>'

def beats(single, allp):
    if not single or not allp:
        return ""
    n = allp // single + 1
    same = allp // single
    if same == 0:
        return "Costs less than one single photo, so every runner with a photo is offered it, and their gallery says it costs less from the first photo they tick."
    ph = "photo" if same == 1 else "photos"
    eq = f"Costs the same as {same} single {ph}" if allp % single == 0 else f"Costs less than {same + 1} single photos"
    return f'{eq}, so it is offered only to runners with {n} or more photos they don’t have yet. Once one ticks {n}, their gallery says it costs less to buy all of them.'

def prow(field, label, detail, amount, cur="PKR", on=True, then="", err=None, get=None):
    cls = "prow" + ("" if on else " is-off")
    inv = ' aria-invalid="true" aria-describedby="e-' + field + '"' if err else ""
    val = f' value="{amount}"' if amount else ""
    dis = "" if on else " disabled"
    chk = " checked" if on else ""
    e = f'<p class="prow__err" id="e-{field}">{ALERT}<span>{err}</span></p>' if err else ""
    t = f'<p class="prow__then">{then}</p>' if then and on else ""
    return f'''<li class="{cls}">
        <label class="prow__tick"><input type="checkbox" name="{field}Offered"{chk}><span class="prow__what"><strong>{label}</strong><span>{detail if on else "Not for sale"}</span></span></label>
        <div class="prow__price"><label class="prow__amt"><span class="visually-hidden">{label} price in {cur}</span><span class="prow__cur" aria-hidden="true">{cur}</span><input name="{field}Amount" inputmode="decimal" autocomplete="off" placeholder="0"{val}{dis}{inv} aria-describedby="g-{field}"></label>
        <p class="prow__get" id="g-{field}">{f"You get <strong>{money(keep(get), cur)}</strong> a sale, after {FEE}%" if (get and on) else "&nbsp;"}</p></div>
        {t}{e}</li>'''

def prices(single=500, allp=2500, cur="PKR", notes="", errs=None, flash=""):
    errs = errs or {}
    s = prow("singlePhoto", "Single photo", "Runners buy their photos one at a time.", f"{single}" if single else "", cur, bool(single) or "singlePhoto" in errs, err=errs.get("singlePhoto"), get=single)
    a = prow("allEventPhotos", "All event photos", "One price for every photo of the runner at this event, including any added later.", f"{allp}" if allp else "", cur, bool(allp) or "allEventPhotos" in errs, then=beats(single, allp), err=errs.get("allEventPhotos"), get=allp)
    return f'''<section class="sec" aria-labelledby="pr-t">
        <form class="pform" action="#">
          <div class="sec__head"><div><h2 id="pr-t">Photo prices</h2><p class="sec__note">What runners pay, in one currency. Amounts like 500 or 1,250.50.</p></div>{cursel(cur)}</div>
          {flash}{notes}
          <ul class="prows">{s}{a}</ul>
          <div class="psave"><button type="submit" class="btn btn--primary btn--app">Save prices</button><span>Untick a product to stop selling it.</span></div>
        </form></section>'''

def fee(paid=948000, refunded=25000, cur="PKR", orders=1342, extra=None, none=False, failed=False):
    head = f'''<div class="sec__head"><div><h2 id="fe-t">Fotosho’s fee</h2><p class="sec__note">Taken from each sale before it is added to your balance. No other charges for this event.</p></div></div>'''
    big = f'''<div class="fee__rate"><span class="fee__n">{FEE}%</span><span class="fee__what">of what each runner pays</span><span class="fee__then">The other {100 - FEE}% is yours, paid out by bank transfer; see Your balance and payouts.</span></div>'''
    if failed:
        body = '<p class="sec__note">This event’s sales didn’t load. Prices still save; see Sales and refunds.</p>'
    elif none:
        body = '<p class="sec__note">No sales yet. Once runners buy, this shows what they paid, the fee and what is yours.</p>'
    else:
        def ledger(paid, refunded, cur, orders):
            net = paid - refunded
            f = net * FEE // 100
            return f'''<dl class="terms">
            <div><dt>Paid by runners, {orders:,} orders</dt><dd>{money(paid, cur)}</dd></div>
            <div><dt>Refunded</dt><dd>−{money(refunded, cur)}</dd></div>
            <div><dt>Net sales</dt><dd>{money(net, cur)}</dd></div>
            <div><dt>Fotosho’s fee, {FEE}%</dt><dd>−{money(f, cur)}</dd></div>
            <div class="terms__total"><dt>Yours</dt><dd>{money(net - f, cur)}</dd></div>
          </dl>'''
        body = f'<div class="fee__books"><h3 class="fee__h">So far, in {cur}</h3>{ledger(paid, refunded, cur, orders)}</div>'
        if extra:
            body += f'<div class="fee__books"><h3 class="fee__h">So far, in {extra[2]}</h3>{ledger(*extra)}</div>'
    return f'''<section class="sec" aria-labelledby="fe-t">
        {head}
        <div class="fee">{big}<div class="fee__side">{body}</div></div></section>'''

def runners_see(single=500, allp=2500, cur="PKR"):
    if single and allp:
        n = allp // single + 1
        few = f'<p class="shop__line shop__line--beats"><span class="shop__when">A runner with {n - 1} photos or fewer</span>{money(single, cur)} each</p>' if n > 1 else ""
        line = f'{few}<p class="shop__line shop__line--beats"><span class="shop__when">{"Any runner with a photo" if n == 1 else f"With {n} or more"}</span>{money(single, cur)} each, or all your photos for {money(allp, cur)}</p>'
        more = f'<p class="shop__line shop__line--beats"><span class="shop__when">{"From the first photo they tick" if n == 1 else f"Once they tick {n} or more"}</span>Costs less: all your photos for {money(allp, cur)}</p>'
    elif single:
        line, more = f'<p class="shop__line">Tick the photos you want. {money(single, cur)} each.</p>', ""
    elif allp:
        line, more = f'<p class="shop__line">All your photos for {money(allp, cur)}, including any added later</p>', ""
    else:
        line, more = '<p class="shop__line">Nothing to buy: runners see previews of their photos only.</p>', ""
    return f'''<section class="side2" aria-labelledby="rs-t"><h2 id="rs-t">What runners see</h2>
        <div class="shop">{line}{more}</div>
        <p class="side2__foot">In each runner’s gallery, above their photos, once selling is on. Runners can enter a code from your Coupons page for a percentage off.</p></section>'''

def fee_key():
    rows = [(f"{FEE}% of what the runner pays", "After any coupon: a PKR 500 photo bought with 20% off is a PKR 400 sale, and the fee is PKR 80."),
            ("Refunds", "When a sale is refunded, its fee is returned with it."),
            ("Free and prepaid galleries", "Nothing is sold, so there is no fee."),
            ("Nothing else", "No charge for uploads, photos or runners.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="ck-t"><h2 id="ck-t">How the fee works</h2><dl class="key">{ds}</dl></section>'

def body(stand_=None, prices_=None, plan_=None, side_=None):
    return f'''{phead()}
    {stand_ or stand()}
    <div class="rv">
      <div class="rv__main">
        {prices_ or prices()}
        {plan_ or fee()}
      </div>
      <div class="rv__side">{side_ or (runners_see() + fee_key())}</div>
    </div>'''

shell(body(), "Prices and fees, City Half Marathon · fotosho", "Photo prices and plan usage for one fotosho event.", "pricing.html")

# board 2: switching to USD, with sales in both currencies
sw = WARNP("Runners now pay in PKR. Saving switches selling to USD: it pauses for a moment, then turns back on.")
shell(body(stand(500, 2500, "PKR"), prices(5, 25, "USD", notes=sw), fee(948000, 25000, "PKR", 1342, extra=(1240, 60, "USD", 96)), runners_see(500, 2500, "PKR") + fee_key()),
      "Prices and fees, switching currency · fotosho", "Switching prices to another currency, with sales already in two currencies.", "pricing-over.html")

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting prices and fees</p>'
FL = lambda t, bad=False: f'<p class="flash{" flash--bad" if bad else ""}" role="{"alert" if bad else "status"}">{t}</p>'
states = [
    st("Loading", sk),
    st("Nothing for sale yet", stand(0, 0) + prices(0, 0), wide=True),
    st("Only single photos", prices(500, 0) + runners_see(500, 0), wide=True),
    st("Only all event photos", prices(0, 2500) + runners_see(0, 2500), wide=True),
    st("A package price that isn’t a multiple", prices(600, 2500), wide=True),
    st("A package priced at one single photo or less", prices(500, 400) + runners_see(500, 400), wide=True),
    st("Money as the app prints it today (the boards propose thousands commas and no .00)", '<div class="shop"><p class="shop__line">PKR 500.00 each, or all your photos for PKR 2500.00</p><p class="shop__line">You get PKR 400.00 a sale</p></div>'),
    st("Saved", FL("Saved.")),
    st("Saved in a new currency", FL("Prices saved. Selling is on in the new currency.")),
    st("Switching currency while selling is on", WARNP("Runners now pay in PKR. Saving switches selling to USD: it pauses for a moment, then turns back on.")),
    st("An older price list in two currencies", WARNP("Your saved prices are in PKR and USD. Saving puts every price in PKR: check each amount first.")),
    st("A ticked product with no price (the browser stops it first; the server message, today)", FL("Enter a price for each product you sell, or untick the ones you don’t.", True)),
    st("A price that isn’t an amount (the server message, today)", FL("Enter prices as plain amounts, like 500 or 1250.50.", True)),
    st("Proposal: the server says which price is wrong", prices(500, 2500, errs={"singlePhoto": "Enter a plain amount, like 500 or 1250.50."}, flash=FL("Enter prices as plain amounts, like 500 or 1250.50.", True)), wide=True),
    st("A price that is too large", FL("That price is too large. Prices can be at most 10,000,000.", True)),
    st("Can’t switch currency: payments not set up", FL("Selling can’t switch to a new currency on this server because payments are not set up. Turn selling off on the Sales page, then save your prices.", True)),
    st("Saved, but selling stayed off", FL("Prices were saved in the new currency, but selling could not be turned back on. Turn it on from the Sales page.", True)),
    st("Not saved, and selling stayed off", FL("Prices were not saved, and selling could not be turned back on. Turn it on from the Sales page, then try again.", True)),
    st("Selling is off", stand(selling="off"), wide=True),
    st("Selling status didn’t load", stand(selling="unknown"), wide=True),
    st("Free gallery", stand(selling="off", mode="free"), wide=True),
    st("Prepaid gallery", stand(selling="off", mode="prepaid"), wide=True),
    st("No sales yet", fee(none=True), wide=True),
    st("Sales in two currencies: the fee in each", fee(948000, 25000, "PKR", 1342, extra=(1240, 60, "USD", 96)), wide=True),
    st("Sales didn’t load (prices still save)", fee(failed=True), wide=True),
    st("On a narrow screen", stand() + prices()),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Prices and fees, every state</h1>
  <p>Loading, what can be for sale and what you get from it, each save and what can refuse it, currency switches, selling and gallery modes, the fee with no sales, two currencies or sales not loaded, and a narrow screen. Wording from the app and the API rules; states marked Proposal need a web change.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\pricing-states.html", "w", encoding="utf-8").write(page9("Prices and fees states · fotosho", "Every state of the fotosho prices and fees page.", sbody))
print("ok")
