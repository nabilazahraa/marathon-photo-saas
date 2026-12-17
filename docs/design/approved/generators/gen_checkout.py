# round 33: runner checkout pages (Payment, Returning from payment, Your photo orders, every state) in the public chrome
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_public.py", encoding="utf-8").read()
exec(src[:src.index("# ---------------- Organizers")])
LINKS = [('href="#">Photo discovery', 'href="photo-discovery.html">Photo discovery'), ('href="#">Terms', 'href="terms.html">Terms'), ('href="#">Contact', 'href="contact.html">Contact')]
def page3(title, main, credit=""):
    h = page(title, "", "", main, credit).replace('<link rel="stylesheet" href="public.css">', '<link rel="stylesheet" href="public.css">\n<link rel="stylesheet" href="checkout.css">')
    h = h.replace('<meta name="description" content="">', '<meta name="description" content="Paying for and downloading your race photos on fotosho.">\n<meta name="robots" content="noindex">')
    for a, b in LINKS: h = h.replace(a, b)
    return h.replace("<p data-credits>Photograph: ", "<p data-credits>Photographs: ")
CREDITS = '<a href="https://commons.wikimedia.org/wiki/File:2021_London_Marathon.jpg">DanHuddleston</a> (CC BY-SA 4.0) and <a href="https://commons.wikimedia.org/wiki/File:Human_running_gait_-_terminal_swing_to_heel_strike_(runner_with_Asics_Metaspeed_Edge_Paris_-_2024_Ljubljana_Marathon).jpg">Petar Milošević</a> (CC BY-SA 4.0), via Wikimedia Commons'
REF = "MP-3FA91C0D7B22E405"; REF2 = "MP-9B04E7D21C6A8F13"
BACK = '<a class="link" href="event-gallery.html">Back to your photos</a>'
def thumb(img, pos, alt, n=None, tot=None):
    return f'<span class="thumb"><img src="img/{img}.jpg" width="1920" height="1280" alt="{alt}" style="object-position: {pos}"><span class="thumb__mark" aria-hidden="true">fotosho preview</span></span>'
def trip(cur, done_last=False):
    steps = [("Check your order", "Here, on fotosho."), ("Pay", "On the payment provider’s page."), ("Come back", "We wait for the provider to confirm.")]
    lis = ""
    for i, (t, b) in enumerate(steps):
        st = "is-done" if i < cur else ("is-now" if i == cur else "")
        aria = ' aria-current="step"' if i == cur else ""
        lis += f'<li class="trip__s {st}"{aria}><span class="trip__m" aria-hidden="true">{i + 1}</span><span class="trip__t"><strong>{t}</strong> {b}</span></li>'
    lis += '<li class="trip__s trip__s--fin"><span class="trip__flag" aria-hidden="true"></span><span class="trip__t"><strong>Your photos are ready</strong> Once the payment is confirmed.</span></li>'
    return f'<ol class="trip" aria-label="Paying for your photos">{lis}</ol>'

# ---------------- Payment
pay = f'''<div class="container co">
  <div class="co__main">
    <h1 class="co__h">Payment</h1>
    <section class="rcpt" aria-labelledby="pay-h">
      <h2 id="pay-h">Continue to the payment page</h2>
      <p class="rcpt__sum">You are paying <strong class="rcpt__total">PKR 1,000</strong> for 2 photos.</p>
      <ul class="rcpt__photos" aria-label="Photos in this order"><li>{thumb("bridge", "50% 40%", "Photo 1 of 2 in this order")}</li><li>{thumb("night-run", "45% 60%", "Photo 2 of 2 in this order")}</li></ul>
      <p class="rcpt__ref">Order {REF} <span class="tag-new">New: previews and order number</span></p>
      <form class="rcpt__acts" action="#" method="post"><button class="btn btn--primary" type="submit">Continue to payment</button>{BACK}</form>
      <p class="rcpt__note">Changed your mind? Cancel on the payment page. A payment you leave unfinished ends by itself.</p>
    </section>
  </div>
  <aside class="co__side" aria-labelledby="next-h"><h2 id="next-h">What happens next</h2>{trip(0)}</aside>
</div>'''
open(D + r"\pay.html", "w", encoding="utf-8").write(page3("Payment · fotosho", pay, CREDITS))

# ---------------- Returning from payment
ret = f'''<div class="container co">
  <div class="co__main">
    <h1 class="co__h">Confirming your payment</h1>
    <section class="rcpt" aria-label="Order {REF}">
      <p class="rcpt__wait" role="status">We are waiting for the payment provider to confirm. This usually takes a few seconds; the page moves on by itself.</p>
      <a class="btn btn--secondary" href="#">Check again now</a>
      <p class="rcpt__note">If you did not pay, nothing is charged and the order ends by itself.</p>
    </section>
  </div>
  <aside class="co__side" aria-labelledby="next-h"><h2 id="next-h">Where you are</h2>{trip(2)}</aside>
</div>'''
open(D + r"\pay-return.html", "w", encoding="utf-8").write(page3("Confirming your payment · fotosho", ret))

# ---------------- Your photo orders
def dl(img, pos, n):
    return f'<li class="own">{thumb(img, pos, f"Your photo {n} of 2")}<form action="#" method="post"><button class="btn btn--secondary btn--sm" type="submit" aria-label="Download photo {n} of 2">Download</button></form></li>'
orders = f'''<div class="container ord">
  <div class="ord__head">
    <h1 class="co__h">Your photo orders</h1>
    {BACK}
  </div>
  <p class="flash flash--fin" role="status"><span class="trip__flag" aria-hidden="true"></span>Payment received. Your photos are ready to download.</p>
  <section class="ord__sec" aria-labelledby="dl-h">
    <div class="ord__shead"><h2 id="dl-h">Your downloads</h2><p>Full quality, no watermark, until the gallery closes.</p></div>
    <div class="owns__row">
      <ul class="owns">{dl("bridge", "50% 40%", 1)}{dl("night-run", "45% 60%", 2)}</ul>
      <aside class="more" aria-labelledby="more-h"><h3 id="more-h">Buy your photos</h3><p>Single photos cost PKR 500 each. Tick the ones you want in your gallery.</p><a class="btn btn--secondary" href="event-gallery.html">Choose photos in your gallery</a></aside>
    </div>
    <p class="ord__note">A download link works for two minutes; click Download again for a new one. Previews also expire after a few minutes: reload the page if one stops showing.</p>
  </section>
  <section class="ord__sec" aria-labelledby="or-h">
    <div class="ord__shead"><h2 id="or-h">Orders</h2></div>
    <ul class="olist">
      <li><span class="olist__ref">Order {REF}</span><span class="olist__what">2 photos</span><span class="olist__amt">PKR 1,000</span><span class="olist__st olist__st--ok">Paid</span></li>
      <li><span class="olist__ref">Order {REF2}</span><span class="olist__what">1 photo</span><span class="olist__amt">PKR 500</span><span class="olist__st">Cancelled</span></li>
    </ul>
  </section>
</div>'''
open(D + r"\orders.html", "w", encoding="utf-8").write(page3("Your photo orders · fotosho", orders, CREDITS))

# ---------------- Every state
def panel(label, body, wide=False):
    return f'<section class="st{" st--wide" if wide else ""}" aria-label="{label}"><p class="st__l">{label}</p>{body}</section>'
P = [panel("Payment: first arrival, the page posts by itself", '<h2>Taking you to the payment page</h2><p>You are paying <strong>PKR 1,000</strong> for 2 photos. Payment happens on the payment provider’s page; you come back here afterwards and your photos are ready once the payment is confirmed.</p><div class="st__acts"><button class="btn btn--primary" type="button">Continue to payment</button>' + BACK + '</div>'),
     panel("Payment: all your photos, or a preview that did not load", '<h2>Continue to the payment page</h2><p>You are paying <strong>PKR 2,500</strong> for all your photos.</p><ul class="rcpt__photos rcpt__photos--st" aria-label="Photos in this order"><li><span class="thumb thumb--none">Photo 1</span></li><li><span class="thumb thumb--none">Photo 2</span></li></ul><div class="st__acts"><button class="btn btn--primary" type="button">Continue to payment</button>' + BACK + '</div>'),
     panel("Payment, development stack only: an order that cannot be reopened", '<h2>This payment cannot be continued</h2><p>This payment cannot be reopened here. Nothing more is charged: the order ends by itself within about 20 minutes of when you started paying, and then you can choose your photos again.</p><div class="st__acts">' + BACK + '</div>'),
     panel("Payment: an order that is paid, ended or cancelled", '<h2>Payment</h2><p>This order does not need payment now.</p><div class="st__acts">' + BACK + '</div>'),
     panel("Payment or return: not this runner’s order, or signed out", '<h2>Payment</h2><p>This order is not available. Sign in again or go back to your photos.</p><div class="st__acts">' + BACK + '</div>'),
     panel("Return: the first arrival from the provider", '<h2>Returning from the payment page</h2><p>One moment.</p><div class="st__acts"><a class="btn btn--secondary" href="#">Continue</a></div>'),
     panel("Return: still no confirmation after a minute", '<h2>Still confirming your payment</h2><p>The payment provider has not confirmed yet. You can leave this page: if you paid, your photos become ready as soon as the confirmation arrives. If you did not pay, the order ends by itself and nothing is charged.</p><div class="st__acts">' + BACK + '</div>')]
O = [panel("Orders: signed out or session ended", '<h2>Your photo orders</h2><p class="flash flash--error" role="alert">Your session has ended. Sign in again.</p><p>Sign in with the code we email to your registered address to see and buy your photos.</p><div class="st__acts"><a class="btn btn--primary" href="index.html#events">Find your event</a></div>'),
     panel("Orders: no orders yet", '<h2>Orders</h2><p>You have no orders yet.</p>'),
     panel("Orders: a free gallery, before and after claiming", '<h2>Your photos are free</h2><p>The organizer has made this event’s photos free for every runner.</p><div class="st__acts"><button class="btn btn--primary" type="button">Get all my photos</button></div><p role="status">After: You have access to all your photos.</p>'),
     panel("Orders: a prepaid gallery", '<h2>Photos are prepaid</h2><p>Access comes with your race voucher. There is nothing to buy here.</p>'),
     panel("Orders: payments not set up", '<h2>Purchases are not open yet</h2><p>The organizer has not set up payments for this event. Try again later.</p>'),
     panel("Orders: only the package on sale, or nothing", '<h2>Buy your photos</h2><p>All your photos cost PKR 2,500. Buy them in your gallery.</p><p>Or, with no prices set: Nothing is on sale right now.</p>'),
     panel("Orders: all your photos bought (the offer, then the downloads)", '<h2>Buy your photos</h2><p role="status">You own all your photos from this event.</p><h2>Your downloads</h2><p>You own all your photos from this event, including any added later.</p>'),
     panel("Orders: downloads not in yet", '<h2>Your downloads</h2><p>With all your photos bought: Your photos will appear here as soon as they are in your gallery.</p><p>With single photos: Your photos will appear here once they are ready.</p>'),
     panel("Orders: the gallery has closed", '<h2>Your downloads</h2><p>This gallery is closed, so downloads are no longer available.</p>'),
     panel("Any page: the session names no event", '<p>Every way back becomes Your orders instead of Back to your photos.</p><div class="st__acts"><a class="link" href="orders.html">Your orders</a></div>'),
     panel("Orders: unpaid, waiting behind a payment, and waiting for payment", f'<ul class="olist olist--st"><li><span class="olist__ref">Order {REF}</span><span class="olist__what">2 photos</span><span class="olist__amt">PKR 900</span><span class="olist__st">Not paid</span><span class="olist__x">PKR 1,000 less PKR 100 with coupon RUN10 <button class="btn btn--secondary btn--sm" type="button">Continue to payment</button></span></li><li><span class="olist__ref">Order MP-5D20AE8C41F7B936</span><span class="olist__what">1 photo</span><span class="olist__amt">PKR 500</span><span class="olist__st">Not paid</span><span class="olist__x">This order waits until the payment you already started is finished or cancelled.</span></li><li><span class="olist__ref">Order {REF2}</span><span class="olist__what">1 photo</span><span class="olist__amt">PKR 500</span><span class="olist__st">Waiting for payment</span><span class="olist__x">Waiting for payment. Your photos are ready once payment is confirmed. <a class="link" href="pay.html">Go to payment</a></span></li></ul>', True),
     panel("Orders: the other order states", f'<ul class="olist olist--st"><li><span class="olist__ref">Order MP-7C1E93B0A2D45F68</span><span class="olist__what">All your photos</span><span class="olist__amt">PKR 2,500</span><span class="olist__st">Payment failed</span></li><li><span class="olist__ref">Order MP-0A6F2B9D83E1C574</span><span class="olist__what">2 photos</span><span class="olist__amt">PKR 1,000</span><span class="olist__st">Refunded</span></li><li><span class="olist__ref">Order MP-E48B1D06F9A3C2B7</span><span class="olist__what">All your photos and 1 photo</span><span class="olist__amt">PKR 3,000</span><span class="olist__st">Partly refunded</span></li></ul>', True),
     panel("Orders and gallery: every notice", '<p class="flash" role="status">Order created. Continue to payment when you are ready.</p><p class="flash" role="status">Order created. It replaces an earlier unpaid order with the same photo, which was cancelled; check your orders below.</p><p class="flash" role="status">Order created. It also covers single photos you already own; you will not get them twice.</p><p class="flash" role="status">Checkout started. Your photos are ready once payment is confirmed.</p><p class="flash" role="status">You now have access to all your photos.</p><p class="flash" role="status">Coupon applied. Your photos are ready to download.</p><p class="flash" role="status">Payment cancelled. Nothing was charged.</p><p class="flash flash--error" role="alert">The payment did not complete, so nothing was bought.</p><p class="flash flash--error" role="alert">We couldn’t load all your photos just now. Reload the page to try again.</p>', True)]
states = f'''<div class="container sts">
  <h1 class="co__h">Every state of checkout</h1>
  <section class="sts__g" aria-labelledby="g1"><h2 id="g1" class="sts__h">Payment and returning from it</h2><div class="sts__grid">{"".join(P)}</div></section>
  <section class="sts__g" aria-labelledby="g2"><h2 id="g2" class="sts__h">Your photo orders</h2><div class="sts__grid">{"".join(O)}</div></section>
</div>'''
open(D + r"\checkout-states.html", "w", encoding="utf-8").write(page3("Checkout, every state · fotosho", states))
print("ok")
