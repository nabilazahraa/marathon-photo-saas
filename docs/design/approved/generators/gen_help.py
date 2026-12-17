# builds hallmark-home/photo-discovery.html, terms.html, contact.html (round 32) in the round 31 public chrome
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_public.py", encoding="utf-8").read()
exec(src[:src.index("# ---------------- Organizers")])
LINKS = [('href="#">Photo discovery', 'href="photo-discovery.html">Photo discovery'), ('href="#">Terms', 'href="terms.html">Terms'), ('href="#">Contact', 'href="contact.html">Contact')]
def page2(title, desc, main, credit="", cur_foot=""):
    h = page(title, desc, "", main, credit).replace('<link rel="stylesheet" href="public.css">', '<link rel="stylesheet" href="public.css">\n<link rel="stylesheet" href="help.css">')
    for a, b in LINKS: h = h.replace(a, b)
    if cur_foot: h = h.replace(f'href="{cur_foot}">', f'href="{cur_foot}"{CUR}>', 1) if False else h.replace(f'<li><a href="{cur_foot}">', f'<li><a href="{cur_foot}"{CUR}>')
    return h
BIB_CREDIT = '<a href="https://commons.wikimedia.org/wiki/File:David_Bizet_-_Marathon_de_Paris_2014.jpg">Marie-Lan Nguyen</a> (CC BY 3.0), via Wikimedia Commons'

# ---------------- Photo discovery
STEPS = [("Find your event", "Open your race."),
         ("Sign in", "Only the code sent to your registered email opens it."),
         ("See your photos", "Matched to your bib.")]
steps = "".join(f'<li class="course__s"><span class="course__m" aria-hidden="true">{i + 1}</span><h3>{t}</h3><p>{b}</p></li>' for i, (t, b) in enumerate(STEPS))
steps += '<li class="course__s course__s--fin"><span class="course__flag" aria-hidden="true"></span><h3>Your gallery</h3><p>Add a selfie for more.</p></li>'
PRIV = [("24 hours", "Your selfie", "is deleted within 24 hours."),
        ("90 days", "Face data", "goes 90 days after the event, or sooner if its gallery closes.")]
priv = "".join(f'<li><span class="keep__n">{n}</span><span class="keep__t"><strong>{a}</strong> {b}</span></li>' for n, a, b in PRIV)
pd = f'''<section class="dhero" aria-labelledby="pd-h">
  <div class="container dhero__in">
    <div class="dhero__text">
      <h1 id="pd-h">Your photos find you.</h1>
      <p class="dhero__lead">We read your bib, or your selfie where it’s turned on.</p>
      <div class="phero__acts"><a class="btn btn--primary" href="index.html#events">Find your event</a></div>
    </div>
    <figure class="read" data-slot="pd-bib" data-alt="A runner mid-race with the bib number clearly readable">
      <img src="img/bib-6331.jpg" width="1920" height="1178" alt="A runner wearing bib 6331, mid-race" fetchpriority="high">
      <span class="read__box" aria-hidden="true" data-keep></span>
      <figcaption class="read__tag" data-keep>6331, read on a runner</figcaption>
    </figure>
  </div>
  <div class="ribbon" aria-hidden="true"></div>
</section>
<section class="band" aria-labelledby="ways-h">
  <div class="container">
    <div class="shead"><h2 id="ways-h">Bib number or selfie</h2></div>
    <div class="ways">
      <div class="ways__i">
        <h3>Bib number reading</h3>
        <p>Read when each photo is uploaded.</p>
        <dl class="ways__dl">
          <div><dt>On a runner</dt><dd>Straight to their gallery once published</dd></div>
          <div><dt>On a sign, banner or marker</dt><dd>Checked by the organizer’s team first</dd></div>
        </dl>
      </div>
      <div class="ways__i">
        <h3>Selfie search</h3>
        <p>Bib hidden? A selfie finds your face.</p>
        <dl class="ways__dl">
          <div><dt>Only strong matches</dt><dd>Shown in your gallery</dd></div>
          <div><dt>Off by default</dt><dd>Until the organizer turns it on</dd></div>
        </dl>
      </div>
    </div>
  </div>
</section>
<section class="band band--tint" aria-labelledby="st-h">
  <div class="container">
    <div class="shead"><h2 id="st-h">Three steps to your gallery</h2></div>
    <ol class="course course--4">{steps}</ol>
  </div>
</section>
<section class="band" aria-labelledby="pr-h">
  <div class="container">
    <div class="shead"><h2 id="pr-h">Private by design</h2><p>Face data only finds your photos at that event. <a class="link" href="privacy.html">Privacy policy</a></p></div>
    <ul class="keep keep--flush">{priv}<li class="keep__w"><strong>Your choice</strong><span class="keep__t">Selfie search only if you agree. Bib search works without it.</span></li><li class="keep__w"><strong>Not you?</strong><span class="keep__t">Hide it with “This isn’t me”.</span></li></ul>
  </div>
</section>
<section class="go" aria-labelledby="go-h">
  <div class="ribbon ribbon--top" aria-hidden="true"></div>
  <div class="container go__in">
    <h2 id="go-h">A gallery of your photos, and nobody else’s</h2>
    <a class="btn btn--primary" href="index.html#events">Find your event</a>
  </div>
</section>'''
open(D + r"\photo-discovery.html", "w", encoding="utf-8").write(page2("Photo discovery · fotosho", "How fotosho finds your race photos: bib numbers read in every photo, and selfie search where the organizer allows it.", pd, BIB_CREDIT, "photo-discovery.html"))

# ---------------- Terms
TERMS = [("Using the gallery", "Sign in only with the email address you registered with, using the one-time code we send to it, and never share your code. Do not try to reach other runners’ photos or data, or to get around the limits on sign-in attempts."),
         ("Photos", "Gallery previews are watermarked and are for viewing. Photos remain the property of the event organizer or its photographers; download and use rights, where offered, are set out when you get a photo."),
         ("Availability", "A gallery is open while its event is published. The organizer can close it, and photos can be removed at any time.")]
rows = "".join(f'<div class="term"><span class="term__n" aria-hidden="true">{i + 1}</span><div class="term__b"><h2>{t}</h2><p>{b}</p></div></div>' for i, (t, b) in enumerate(TERMS))
terms = f'''<section class="dhead dhead--gap" aria-labelledby="tu-h">
  <div class="container">
    <h1 id="tu-h">Terms of use</h1>
    <p class="dhead__lead">The rules for using a race photo gallery.</p>
  </div>
</section>
<section class="terms" aria-label="The terms">
  <div class="container">
    {rows}
    <div class="term term--ask"><span class="term__n" aria-hidden="true">4</span><div class="term__b"><h2>Questions</h2><p>See the <a class="link" href="privacy.html">privacy policy</a> or <a class="link" href="contact.html">contact us</a>.</p></div></div>
  </div>
</section>'''
open(D + r"\terms.html", "w", encoding="utf-8").write(page2("Terms · fotosho", "The terms for using a fotosho race photo gallery.", terms, "", "terms.html"))

# ---------------- Contact and support
contact = f'''<section class="dhead" aria-labelledby="cs-h">
  <div class="container">
    <h1 id="cs-h">Contact and support</h1>
    <p class="dhead__lead">Runners, start with your event’s organizer. Everyone else, write to us.</p>
  </div>
</section>
<section class="band band--tight" aria-labelledby="ru-h">
  <div class="container"><div class="runners">
    <div class="runners__who">
      <h2 id="ru-h">Runners</h2>
      <p>For a missing or wrong photo, a sign-in problem or a question about your data, ask your event’s organizer, named on the event page.</p>
      <p class="runners__note">Include the event name and your bib. Never share your code.</p>
    </div>
    <dl class="fixes">
      <div><dt>No code arrived</dt><dd>Check your spam folder, then ask for a new code on the event page.</dd></div>
      <div><dt>Too many attempts</dt><dd>Sign-in pauses after repeated wrong codes. Try again later.</dd></div>
    </dl>
  </div></div>
</section>
<section class="talk" id="contact-us" aria-labelledby="talk-h">
  <div class="ribbon ribbon--top" aria-hidden="true"></div>
  <div class="container talk__in">
    <div class="talk__head">
      <h2 id="talk-h">Contact fotosho</h2>
      <p class="talk__lead">Questions, partnerships, or running your event with us.</p>
    </div>
    <div class="talk__ways">
      <a class="talk__mail" href="mailto:{EMAIL}">{EMAIL}</a>
      <a class="link link--on-ink" href="{WA_URL}" target="_blank" rel="noopener noreferrer">WhatsApp {WA}<span class="visually-hidden"> (opens in a new tab)</span></a>
    </div>
    <p class="talk__note">Never send us your sign-in code. Organizers: see <a class="link link--on-ink" href="organizers.html">how it works for organizers</a>.</p>
  </div>
</section>'''
open(D + r"\contact.html", "w", encoding="utf-8").write(page2("Contact and support · fotosho", "Help with fotosho: runners start with their event's organizer; everyone else can email or WhatsApp us.", contact, "", "contact.html"))
print("ok")
