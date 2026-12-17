# builds hallmark-home/organizers.html, about.html, privacy.html in the locked public chrome
D = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\hallmark-home"
MARK = '<svg viewBox="0 0 100 100" width="30" height="30" fill="none" aria-hidden="true"><path class="stroke-ink" d="M49.65 30A20 20 0 0 0 41.55 68.13M50.35 70A20 20 0 0 0 58.45 31.87" stroke-width="12"/><path class="stroke-ink" d="M8 36V22q0-14 14-14h14" stroke-width="12" stroke-linecap="round"/><path class="stroke-accent" d="M92 64v14q0 14-14 14H64" stroke-width="12" stroke-linecap="round"/></svg>'
NEW = '<span class="tag-new">New</span>'
CUR = ' aria-current="page"'
EMAIL = "hello@fotosho.co"; WA = "+92 335 3375048"; WA_URL = "https://wa.me/923353375048"
CREDIT = {"old-town": '<a href="https://commons.wikimedia.org/wiki/File:Chicago_2005_marathon_start.jpg">Richard Smith</a> (CC BY 2.0), via Wikimedia Commons',
          "riverside": '<a href="https://commons.wikimedia.org/wiki/File:Runners_along_the_Seine_in_the_2007_Paris_Marathon.jpg">gadl</a> (CC BY-SA 2.0), via Wikimedia Commons'}

def page(title, desc, cur, main, credit=""):
    links = [("Events", "index.html#events"), ("Organizers", "organizers.html"), ("About", "about.html"), ("Privacy", "privacy.html")]
    lis = "".join(f'<li><a href="{h}"{CUR if t == cur else ""}>{t}</a></li>' for t, h in links)
    foot = "".join(f'<li><a href="{h}">{t}</a></li>' for t, h in [("About", "about.html"), ("For organizers", "organizers.html"), ("Photo discovery", "#"), ("Privacy", "privacy.html"), ("Terms", "#"), ("Contact", "#")])
    cr = f'<p data-credits>Photograph: {credit}.</p>' if credit else ""
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Saira+Condensed:wght@800&family=Albert+Sans:wght@400;500&family=Urbanist:ital,wght@1,800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="site.css">
<link rel="stylesheet" href="public.css">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="pnav">
  <div class="container">
    <nav class="pill" aria-label="Main">
      <a class="lockup" href="index.html" aria-label="fotosho home">{MARK}<span class="lockup__word">fotosho<span class="lockup__dot">.</span></span></a>
      <ul class="pill__links">{lis}</ul>
      <a class="btn btn--secondary" href="#">Staff sign in</a>
    </nav>
  </div>
</header>
<main id="main">
{main}
</main>
<footer class="mast">
  <div class="container">
    <div class="mast__top">
      <a class="mast__lockup" href="index.html" aria-label="fotosho home">{MARK.replace(' width="30" height="30"', '')}<span class="mast__word">fotosho<span class="mast__dot">.</span></span></a>
      <ul class="mast__nav">{foot}</ul>
    </div>
    <div class="mast__legal"><span>© 2026 fotosho <a href="mailto:{EMAIL}">{EMAIL}</a></span>{cr}</div>
  </div>
</footer>
<script>window.hallmarkSlots = (m) => {{ for (const [k, v] of Object.entries(m)) {{ const s = document.querySelector(`[data-slot="${{k}}"]`); if (!s) continue; const im = new Image(); im.src = typeof v === 'string' ? v : v.src; im.alt = (typeof v === 'object' && v.alt) || s.dataset.alt || ''; s.querySelectorAll(':scope > img').forEach((o) => o.remove()); s.prepend(im); }} }};
document.querySelectorAll('[data-slot] img').forEach((i) => {{ if (i.complete && !i.naturalWidth) i.remove(); else i.addEventListener('error', () => i.remove(), {{ once: true }}); }});</script>
</body>
</html>'''

def talk(title, note=""):
    n = f'<p class="talk__note">{note}</p>' if note else ""
    return f'''<section class="talk" aria-labelledby="talk-h">
  <div class="ribbon ribbon--top" aria-hidden="true"></div>
  <div class="container talk__in">
    <h2 id="talk-h">{title}</h2>
    <div class="talk__ways">
      <a class="talk__mail" href="mailto:{EMAIL}">{EMAIL}</a>
      <a class="link link--on-ink" href="{WA_URL}" target="_blank" rel="noopener noreferrer">WhatsApp {WA}<span class="visually-hidden"> (opens in a new tab)</span></a>
    </div>
    {n}
  </div>
</section>'''

# ---------------- Organizers
STAGES = [("Set up your event", "Your logo, colours and runner list."),
          ("Invite your photographers", "They upload to events you assign."),
          ("fotosho finds each runner", "Bibs read from every photo. Selfies if allowed."),
          ("Publish", "Runners sign in with an emailed code.")]
FEATS = [("Runner list", "Import a CSV and correct anyone later."),
         ("Photographers and uploads", "Assign events and open uploads."),
         ("Bib and selfie matching", "Bibs on a runner match at once."),
         ("Your branding", "Your logo and colours on every gallery."),
         ("Prices and sales", "Free or paid, with coupons and refunds."),
         ("Payouts", "Every sale adds to your balance, paid by bank transfer.")]
def course():
    lis = "".join(f'<li class="course__s"><span class="course__m" aria-hidden="true">{i + 1}</span><h3>{t}</h3><p>{b}</p></li>' for i, (t, b) in enumerate(STAGES))
    lis += '<li class="course__s course__s--fin"><span class="course__flag" aria-hidden="true"></span><h3>Every runner has their photos</h3><p>Their own, privately.</p></li>'
    return f'<ol class="course">{lis}</ol>'
org = f'''<section class="phero" aria-labelledby="org-h">
  <figure class="phero__photo" data-slot="org-hero" data-alt="The start line of a race, runners packed shoulder to shoulder"><img src="img/old-town.jpg" width="1920" height="1440" alt="" fetchpriority="high"></figure>
  <div class="container phero__in">
    <h1 id="org-h">Give every runner their photos.</h1>
    <p class="phero__lead">Your race-day photos, sorted so each runner finds theirs in seconds.</p>
    <div class="phero__acts"><a class="btn btn--primary" href="mailto:{EMAIL}">Talk to us</a><a class="btn btn--secondary btn--on-ink" href="#">How photos are found</a></div>
  </div>
  <div class="ribbon" aria-hidden="true"></div>
</section>
<section class="band" aria-labelledby="how-h">
  <div class="container">
    <div class="shead"><h2 id="how-h">From the start line to every runner</h2></div>
    {course()}
  </div>
</section>
<section class="band band--tint" aria-labelledby="pv-h">
  <div class="container">
    <div class="shead"><h2 id="pv-h">Built to protect your runners</h2><p><a class="link" href="privacy.html">Read the privacy policy</a></p></div>
    <ul class="facts">
      <li><h3>Each organizer’s runner data is kept apart</h3></li>
      <li><h3>A bib number alone opens nothing</h3></li>
      <li><h3>Original photos are never public</h3></li>
      <li><h3>Selfie search stays off until you turn it on</h3></li>
    </ul>
  </div>
</section>
<section class="band" aria-labelledby="fee-h">
  <div class="container fee">
    <div class="fee__big" aria-hidden="true">20%</div>
    <div class="fee__body">
      <h2 id="fee-h">One fee, only when you sell</h2>
      <p class="fee__tag">{NEW}</p>
      <ul class="fee__list">
        <li>Taken from what the runner paid, after any coupon.</li>
        <li>A refund returns its fee.</li>
        <li>No charge per upload, photo or runner.</li>
        <li>Free and Prepaid galleries: still being decided.</li>
      </ul>
    </div>
  </div>
</section>
<section class="band band--tint" aria-labelledby="ws-h">
  <div class="container">
    <div class="shead"><h2 id="ws-h">In your workspace</h2></div>
    <ul class="idx">{"".join(f'<li><h3>{t}</h3><p>{b}</p></li>' for t, b in FEATS)}</ul>
  </div>
</section>
{talk("Run your next race with us")}'''
open(D + r"\organizers.html", "w", encoding="utf-8").write(page("For organizers · fotosho", "fotosho for race organizers: one workspace for runners, photographers, uploads, sales and payouts.", "Organizers", org, CREDIT["old-town"]))

# ---------------- About
about = f'''<section class="ahero" aria-labelledby="ab-h">
  <div class="container ahero__in">
    <h1 id="ab-h">Every finish deserves to be remembered.</h1>
    <div class="ahero__side">
      <p class="ahero__lead">We help every runner find, buy and keep their race photos.</p>
      <div class="phero__acts"><a class="btn btn--primary" href="index.html#events">Find your event</a><a class="btn btn--secondary" href="organizers.html">For organizers</a></div>
    </div>
  </div>
  <div class="ribbon" aria-hidden="true"></div>
</section>
<section class="band" aria-labelledby="ro-h">
  <div class="container">
    <div class="shead"><h2 id="ro-h">One platform, three roles</h2></div>
    <ul class="roles">
      <li><h3>Runners</h3><p>Found by your bib, or a selfie where allowed. Sign in with an emailed code.</p><a class="link" href="#">How photo discovery works</a></li>
      <li><h3>Organizers</h3><p>One workspace for runners, photographers, uploads, prices and payouts.</p><a class="link" href="organizers.html">See how it works</a></li>
      <li><h3>Photographers</h3><p>Upload from the browser. We make the previews and read the bibs.</p></li>
    </ul>
  </div>
</section>
<section class="band band--tint" aria-labelledby="mi-h">
  <div class="container"><div class="mission">
    <h2 id="mi-h">Our mission</h2>
    <p class="mission__big">Months of training, one unforgettable morning.</p>
    <p class="mission__text">Every runner should get the photos from it, and every organizer a fair, simple way to deliver them.</p>
  </div></div>
</section>
<section class="band" aria-labelledby="va-h">
  <div class="container">
    <div class="shead"><h2 id="va-h">What we stand for</h2></div>
    <ul class="idx idx--values">
      <li><h3>Privacy first</h3><p>A bib alone never opens a gallery. Selfies are deleted within 24 hours.</p></li>
      <li><h3>Respect for the work</h3><p>Watermarked previews. Clean copies go only to the runner in the photo.</p></li>
      <li><h3>Fair to organizers</h3><p>We keep 20% of each sale and pay out the rest. {NEW}</p></li>
      <li><h3>Ready for race day</h3><p>Whole batches upload at once. Runners see photos the moment they’re published.</p></li>
    </ul>
  </div>
</section>
<section class="band band--tint" aria-labelledby="why-h">
  <div class="container why">
    <figure class="why__photo" data-slot="about-why" data-alt="A pack of marathon runners along a river, too many faces to search one by one"><img src="img/riverside.jpg" width="1920" height="1440" alt="" loading="lazy"></figure>
    <div class="why__text">
      <h2 id="why-h">Built for a problem every runner knows</h2>
      <p>A big race can mean tens of thousands of photos, and runners scrolling for hours to find themselves.</p>
      <p>fotosho sorts them by runner and tracks every sale.</p>
    </div>
  </div>
</section>
{talk("Let’s talk about your next race", "For a question about a photo from your race, please ask your event’s organizer first.")}'''
open(D + r"\about.html", "w", encoding="utf-8").write(page("About us · fotosho", "fotosho is a race photo platform: we help organizers share their event photos and every runner find, buy and keep their own.", "About", about, CREDIT["riverside"]))

# ---------------- Privacy
KEEP = [("24 hours", "Selfies", "are deleted within 24 hours."),
        ("90 days", "Face data", "goes 90 days after the event, or sooner if its gallery closes."),
        ("10 minutes", "Sign-in codes", "expire after 10 minutes."),
        ("2 hours", "Sessions", "end after 2 hours.")]
SECS = [("who", "Who handles your data", '<p>fotosho runs race photo galleries for event organizers. The organizer of your event decides which runners and photos are in its gallery; we process that data on the organizer’s behalf.</p>'),
        ("what", "What we use", '<ul><li>Your registration from the organizer: bib number and registered email address.</li><li>Event photos taken by the organizer’s photographers, and the bib numbers read from them.</li><li>Sign-in records: one-time codes (stored only in a protected, non-reversible form) and session records.</li><li>If you choose selfie search and the organizer has enabled it: your selfie and face data, used only to find your photos at that event.</li></ul>'),
        ("keep", "How long we keep it", '<ul><li>Selfies are deleted within 24 hours.</li><li>Face data for an event is deleted when its gallery closes or 90 days after the event, whichever comes first.</li><li>Sign-in codes expire after 10 minutes and sessions after 2 hours.</li></ul>'),
        ("see", "Who can see your photos", '<p>Only you, signed in with a one-time code sent to your registered email, see your personal gallery. A bib number on its own never gives access. Galleries show watermarked previews; original photos are never shown in the gallery.</p>'),
        ("choices", "Your choices", f'<p>To ask about your data or a photo of you, <a class="link" href="#">contact us</a> or the organizer of your event.</p>')]
keep = "".join(f'<li><span class="keep__n">{n}</span><span class="keep__t"><strong>{a}</strong> {b}</span></li>' for n, a, b in KEEP)
rows = "".join(f'<details class="pol" id="{i}"><summary><h3>{t}</h3></summary><div class="pol__b">{b}</div></details>' for k, (i, t, b) in enumerate(SECS))
priv = f'''<section class="dhead" aria-labelledby="pp-h">
  <div class="container">
    <h1 id="pp-h">Privacy policy</h1>
    <p class="dhead__lead">How we handle runners’ data, and how long we keep it.</p>
    <ul class="keep" aria-label="How long we keep it, in short">{keep}</ul>
  </div>
</section>
<section class="doc" aria-labelledby="full-h">
  <div class="container doc__in">
    <div class="doc__main">
      <h2 id="full-h">The policy in full</h2>
      <div class="pols">{rows}</div>
    </div>
    <aside class="doc__ask" aria-labelledby="ask-h"><h2 id="ask-h">Questions about your data?</h2><p>Write to <a class="link" href="mailto:{EMAIL}">{EMAIL}</a>, or ask the organizer of your event.</p></aside>
  </div>
</section>'''
open(D + r"\privacy.html", "w", encoding="utf-8").write(page("Privacy · fotosho", "How fotosho handles runners’ data in race photo galleries, and how long it is kept.", "Privacy", priv))
print("ok")
