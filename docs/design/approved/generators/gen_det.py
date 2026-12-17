# builds hallmark-home/details*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Details and branding"
exec(src)

def page2(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="details.css">')

def dhead(tab):
    t1 = ' aria-current="page"' if tab == "details" else ""
    t2 = ' aria-current="page"' if tab == "branding" else ""
    return f'''<div class="dhead">
      <div>{crumbs("City Half Marathon")}<h1>Details and branding</h1></div>
      <nav aria-label="Details and branding"><ul class="tabs"><li><a href="details.html"{t1}>Event details</a></li><li><a href="details-branding.html"{t2}>Branding</a></li></ul></nav>
    </div>'''

def cover(slot, cls, extra=""):
    extra = extra.replace("<span class=", "<span data-keep class=")
    return f'<figure class="{cls}" data-slot="{slot}" data-alt="The event’s cover photo"><img src="img/bib-6331.jpg" width="1920" height="1280" alt="" loading="lazy" style="object-position: 50% 40%">{extra}</figure>'

TILE_SM = '<span class="tile tile--sm" aria-hidden="true">CH</span>'

def ecard(name="City Half Marathon", date="13 Dec 2026, 06:00", place="Liberty Market, Lahore"):
    pl = f'<span>{place}</span>' if place else ""
    return f'<div class="ecard">{cover("pv-card", "ecard__media", TILE_SM)}<strong>{name}</strong><span>{date}</span>{pl}<span>By Rivertown Runners</span></div>'

def preview(view="page", btn="brandbtn"):
    cls = "pv pv--phone" if view == "phone" else "pv"
    return f'''<div class="{cls}">{cover("pv-cover", "pv__cover", '<span class="pv__title"><span class="tile tile--sm" aria-hidden="true">CH</span>City Half Marathon</span>')}
          <div class="pv__find"><strong>Find your race photos</strong><span class="pv__input" aria-hidden="true"></span><span class="{btn}">Email me a code</span></div></div>'''

def seg(view):
    return '<div class="seg" role="group" aria-label="Preview">' + "".join(f'<button type="button" aria-pressed="{"true" if k == view else "false"}">{l}</button>' for k, l in (("page", "Event page"), ("card", "Event card"), ("phone", "Phone"))) + '</div>'

CLOCK = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="M10 6.5V10l2.5 1.5"/></svg>'

PEEK = '<div class="peek" aria-hidden="true">' + '<figure data-slot="peek" data-alt=""><img src="img/bib-6331.jpg" width="1920" height="1280" alt="" loading="lazy" style="object-position: 50% 40%"></figure>' + '<div><strong>City Half Marathon</strong><span>13 Dec 2026, 06:00. Liberty Market, Lahore</span></div></div>'

def details_form(name="City Half Marathon", slug="city-half-marathon", start="2026-12-13T06:00", tz="Asia/Karachi", place="Liberty Market, Lahore", readback=("Runners see", "13 Dec 2026, 06:00 (Asia/Karachi)", ""), slug_err=None, saved=None):
    rb_cls = "readback readback--warn" if readback[2] else "readback"
    se = f'<span class="err" id="slug-err">{slug_err}</span>' if slug_err else ""
    inv = ' aria-invalid="true" aria-describedby="slug-err"' if slug_err else ' aria-describedby="slug-hint"'
    fl = f'<p class="flash" role="status">{saved}</p>' if saved else ""
    return f'''<form action="#" method="post" class="dform">
        {PEEK}
        {fl}
        <section class="fsec" aria-labelledby="f1"><div class="fsec__head"><h2 id="f1">Name</h2><p>On the event page, the event card and runners’ emails</p></div>
          <label class="field"><span>Event name</span><input name="name" required maxlength="200" value="{name}"></label>
          <label class="field"><span>Web address name</span><input name="slug" required maxlength="63" pattern="[a-z0-9]+(-[a-z0-9]+)*" value="{slug}"{inv}><span class="hint" id="slug-hint">Lowercase letters, digits and single hyphens. No spaces.</span>{se}</label>
        </section>
        <section class="fsec" aria-labelledby="f2"><div class="fsec__head"><h2 id="f2">When</h2><p>Required before publishing</p></div>
          <div class="pair2">
            <label class="field"><span>Start date and time</span><input name="startsAt" type="datetime-local" value="{start}"><span class="hint">In the event’s timezone.</span></label>
            <label class="field"><span>Timezone</span><input name="timezoneName" required maxlength="64" value="{tz}"><span class="hint">An IANA name, for example Asia/Karachi or Europe/London.</span></label>
          </div>
          <p class="{rb_cls}" role="status">{CLOCK}<span>{readback[0]}</span><strong>{readback[1]}</strong></p>
        </section>
        <section class="fsec" aria-labelledby="f3"><div class="fsec__head"><h2 id="f3">Where</h2><p>Optional</p></div>
          <label class="field"><span>Location</span><input name="locationLabel" maxlength="200" value="{place}" placeholder="Optional"><span class="hint">Shown under the name on the event page and the event card.</span></label>
        </section>
        <div class="savebar"><button type="submit" class="btn btn--primary btn--app">Save details</button><p>Runners see changes as soon as you save.</p></div>
      </form>'''

SRC_DET = details_form()
aside_det = f'''<aside class="aside" aria-label="What runners see">
        {panel("pv-t", "How runners see it", None, ecard() + '<p class="quiet">The event card in the event directory, from the fields on the left and your branding.</p>')}
        {panel("br-t", "Branding", "Open branding", '<ul class="srows"><li>' + cover("thumb", "", "") + '<b>Cover image</b><span class="tag tag--on">Set</span></li><li><span class="tile" aria-hidden="true">CH</span><b>Logo</b><span class="tag tag--on">Set</span></li><li><span class="sw" aria-hidden="true"></span><b>Brand colour #1D4ED8</b><span class="tag tag--on">Set</span></li></ul>')}
        {panel("gm-t", "Gallery mode", "Open gallery mode", '<p><strong>Paid.</strong> <span class="quiet">Free, prepaid or paid is set on the gallery mode page by owners, admins and billing members.</span></p>')}
      </aside>'''

# ---------------- Event details tab
det_body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")}
<main class="main" id="main">
  <div class="main__inner">
    {dhead("details")}
    <div class="dgrid">
      {SRC_DET}
      {aside_det}
    </div>
  </div>
</main>
</body>'''
open(D + r"\details.html", "w", encoding="utf-8").write(page2("Event details, City Half Marathon · fotosho", "The fotosho staff event details: name, web address name, start date and timezone, location, with what runners see.", det_body))

# ---------------- Branding tab
def swatches(selected="a", low=False):
    items = [("a", "swa", "#1D4ED8"), ("b", "swb2 swb--dark", "#F5C400"), ("c", "swc", "#151447"), ("d", "swd", "#C8102E"), ("e", "swe", "#111827")]
    if low: items.append(("l", "swl swb--dark", "#7A7A7A"))
    btns = "".join(f'<button type="button" class="swb {c}" aria-pressed="{"true" if k == selected else "false"}" aria-label="Use {h}"></button>' for k, c, h in items)
    val = dict((k, h) for k, c, h in items).get(selected, "")
    return f'''<div class="swatches" role="group" aria-label="Suggested colours"><span class="swatches__label">The first two are suggested from your logo, then presets</span>{btns}
            <label class="hex"><span class="visually-hidden">Brand colour (hex)</span><input name="brandPrimaryColor" value="{val}" maxlength="7" pattern="#[0-9A-Fa-f]{{6}}" placeholder="#151447" spellcheck="false" autocomplete="off"></label></div>'''

def check(ok=True):
    if ok:
        return '<div class="check" role="status"><span class="check__ratio"><span class="tag tag--on">Readable</span><strong>6.7:1</strong></span><p>Button text will be <strong>white</strong> on this colour.</p><span class="brandbtn">Email me a code</span></div>'
    return '<div class="check" role="status"><span class="check__ratio"><span class="tag tag--bad">Low contrast</span><strong>4.4:1</strong></span><p>Button text will be <strong>near-black</strong> on this colour, below the 4.5:1 runners need. Pick a darker or lighter colour.</p><span class="brandbtn brandbtn--low">Email me a code</span></div>'

COVER_STEP = f'''<section class="step step--done" aria-labelledby="s1"><div class="step__head"><span class="step__n" aria-hidden="true">{CHECK}</span><h2 id="s1">Cover image</h2></div>
          {cover("cover-edit", "frame", '<span class="frame__phone" aria-hidden="true"><span>Phone</span></span>')}
          <p class="hint">The dashed lines show what a phone keeps. A wide photo of your race or city, any size: JPEG, PNG or WebP.</p>
          <div class="acts"><button type="button" class="btn btn--secondary btn--app">Change picture</button><button type="button" class="btn btn--plain">Adjust position</button><button type="button" class="btn--remove">Remove<span class="visually-hidden"> cover image</span></button></div>
        </section>'''
LOGO_STEP = f'''<section class="step step--done" aria-labelledby="s2"><div class="step__head"><span class="step__n" aria-hidden="true">{CHECK}</span><h2 id="s2">Logo</h2></div>
          <div class="logos">
            <div class="cap"><div class="logos__white" data-slot="logo" data-alt="The event logo"><span class="tile tile--lg" aria-hidden="true">CH</span></div><p>On its white tile</p></div>
            <div class="cap">{cover("logo-cover", "logos__cover", '<span class="tile" aria-hidden="true">CH</span>')}<p class="hint">On the cover, as runners see it</p></div>
          </div>
          <p class="hint">Shown on a white tile, so it reads on any photo. Any size: PNG, JPEG or WebP; transparent PNG works best.</p>
          <div class="acts"><button type="button" class="btn btn--secondary btn--app">Change logo</button><button type="button" class="btn btn--plain">Adjust logo</button><button type="button" class="btn--remove">Remove<span class="visually-hidden"> logo</span></button></div>
        </section>'''
def colour_step(selected="a", ok=True, low=False):
    return f'''<section class="step step--done" aria-labelledby="s3"><div class="step__head"><span class="step__n" aria-hidden="true">{CHECK}</span><h2 id="s3">Brand colour</h2></div>
          <form action="#" method="post" class="field">{swatches(selected, low)}</form>
          {check(ok)}
          <div class="savebar"><button type="submit" class="btn btn--primary btn--app">Save branding</button><button type="button" class="btn btn--plain">Use fotosho indigo</button><p>Changes show on the public page as soon as you save.</p></div>
        </section>'''

br_body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")}
<main class="main" id="main">
  <div class="main__inner">
    {dhead("branding")}
    <div class="dgrid">
      <div>
        {COVER_STEP}
        {LOGO_STEP}
        {colour_step()}
      </div>
      <aside class="aside" aria-label="Live preview">
        <section class="panel" aria-labelledby="pv-t"><div class="panel__head"><h2 id="pv-t">Live preview</h2></div>
          {seg("page")}
          {preview("page")}
          <p class="quiet">The preview uses your saved images and the colour on the left, before you save it.</p>
        </section>
      </aside>
    </div>
  </div>
</main>
</body>'''
open(D + r"\details-branding.html", "w", encoding="utf-8").write(page2("Branding, City Half Marathon · fotosho", "The fotosho staff branding tab: cover, logo and brand colour with a live preview of what runners see.", br_body))

# ---------------- States
def st(label, inner, cls="state"):
    return f'<div class="flow__step"><p>{label}</p><div class="{cls}">{inner}</div></div>'
states = [
    st("Saved", '<p class="flash" role="status">Saved.</p><p class="quiet">The same message after saving details, a picture or the colour.</p>'),
    st("Web address name taken", '<label class="field" style="width: 100%"><span>Web address name</span><input value="city-half-marathon" aria-invalid="true" aria-describedby="e1"><span class="err" id="e1">That conflicts with existing data (for example a duplicate web address name, code or email).</span></label>'),
    st("No start date yet", f'<p class="readback readback--warn" role="status">{CLOCK}<span>Runners see</span><strong>Not scheduled. Add a start date before publishing.</strong></p>'),
    st("Preview: event card", seg("card") + ecard()),
    st("Preview: phone", seg("phone") + preview("phone")),
    st("Colour with low contrast", swatches("l", low=True) + check(False)),
    st("Adjusting the cover", cover("cover-adjust", "frame", '<span class="frame__phone" aria-hidden="true"><span>Phone</span></span>') + '<p class="hint">Drag to move the picture and zoom to fill the frame. Keep faces and text inside the phone guide.</p><label class="zoom">Zoom<input type="range" min="1" max="3" step="0.01" value="1.4"></label><div class="acts"><button type="button" class="btn btn--primary btn--app">Save cover</button><button type="button" class="btn btn--plain">Cancel</button></div>'),
    st("No cover, no logo", '<div class="frame frame--brand" style="width: 100%" role="img" aria-label="No cover yet: runners see the brand colour with the event’s initials"><span class="tile" aria-hidden="true">CH</span></div><p class="hint">No cover yet: runners see the brand colour and the initials.</p><div class="acts"><button type="button" class="btn btn--secondary btn--app">Choose a picture</button></div><p class="hint">No logo yet: runners see the event’s initials. Any size: PNG, JPEG or WebP; transparent PNG works best.</p><div class="acts"><button type="button" class="btn btn--secondary btn--app">Choose a logo</button></div>'),
    st("Picture refused", '<p class="flash flash--bad" role="alert">That image is over 2 MB. Choose a smaller image, or save it at a smaller size and try again.</p><p class="flash flash--bad" role="alert">Choose a PNG, JPEG or WebP image.</p><p class="flash flash--bad" role="alert">The picture could not be saved. Check your connection and try again.</p><button type="button" class="btn btn--plain">Try again</button>'),
    st("Removed", '<p class="flash" role="status">Removed. Runners no longer see it.</p>'),
    st("No colour saved: the fotosho indigo", swatches("none") + '<div class="check" role="status"><span class="check__ratio"><span class="tag tag--on">Readable</span><strong>17.2:1</strong></span><p>Button text will be <strong>white</strong> on this colour (the fotosho indigo, used when no colour is set).</p></div><div class="acts"><button type="submit" class="btn btn--primary btn--app">Save branding</button></div>'),
    st("Adjusting the logo", '<div class="logos__white" style="width: 100%"><span class="tile tile--lg" aria-hidden="true">CH</span></div><p class="hint">Drag to move the logo and zoom to fill the tile. Transparent areas stay transparent.</p><label class="zoom">Zoom<input type="range" min="1" max="3" step="0.01" value="1.2"></label><div class="acts"><button type="button" class="btn btn--primary btn--app">Save logo</button><button type="button" class="btn btn--plain">Cancel</button></div>'),
    st("A saved picture that will not load", '<p class="flash flash--bad" role="alert">The saved cover could not be loaded. Reload the page and try again.</p>'),
    st("Saving a picture", '<div class="acts"><button type="button" class="btn btn--primary btn--app" aria-busy="true" disabled>Saving…</button></div><p class="quiet">The button stays busy until the picture is stored.</p>'),
]
st_body = f'''<body>
<main class="flow" id="main">
  <h1>Details and branding, every state</h1>
  <p>Saved, a taken web address name, no start date, the card and phone previews, a low-contrast colour, adjusting the cover, no pictures yet, refused pictures, removed, no colour saved, adjusting the logo, a picture that will not load and saving. Wording from the app.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\details-states.html", "w", encoding="utf-8").write(page2("Details and branding states · fotosho", "Every state of the fotosho staff details and branding pages.", st_body))
print("ok")
_p = D + r"\details.html"
_h = open(_p, encoding="utf-8").read().replace('<a class="link" href="#">Open branding</a>', '<a class="link" href="details-branding.html">Open branding</a>')
open(_p, "w", encoding="utf-8").write(_h)
