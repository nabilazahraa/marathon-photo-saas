# builds hallmark-home/face*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Face search"
exec(src)

def pages(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="face.css">')
def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
NOTEI = ico('<circle cx="10" cy="10" r="7"/><path d="M10 9v5M10 6.5v.01"/>')
CHK = ico('<path d="m5 10 3.5 3.5L15 7"/>')
WARNP = lambda t: f'<p class="pnote" role="note">{NOTEI}<span>{t}</span></p>'
FL = lambda t, bad=False: f'<p class="flash{" flash--bad" if bad else ""}" role="{"alert" if bad else "status"}">{t}</p>'
NEW = '<span class="tag tag--new">New</span>'
VER = "2026-12-07.1"
POINTS = ["We have told this event’s registered runners that event photos are scanned for faces so that a runner can find their own photos with a selfie, and how long that face data is kept.",
          "Taking part is each runner’s choice: a runner’s photos are searched by face only after they upload a selfie and give their own consent, and they can withdraw.",
          "We are allowed to use this event’s photos in this way.",
          "This event’s face data is deleted when the gallery closes or 90 days after the event, whichever comes first. Turning face search off deletes it sooner and cannot be undone."]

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
      <div class="phead"><h1>Face search</h1>
        <p class="phead__lede">Lets a registered runner find their own photos with a selfie. Photos are scanned for faces only while it’s on, so turn it on before uploading.</p></div></div>'''

def stand(cells, proc, sfx="", four=False):
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    lis += f'<li class="stand__proc">{proc}</li>'
    return f'<section class="stand" aria-labelledby="st-t{sfx}"><h2 id="st-t{sfx}" class="visually-hidden">Where face search stands</h2><ul class="stand__row{" stand__row--4" if four else ""}">{lis}</ul></section>'

def stand_off():
    return stand([("Off", "Runners find photos by bib only", "Face search stays off until you confirm the statement below.", " is-key"),
                  ("13 Mar 2027", "Face data would be deleted by", "90 days after race day, or sooner when the gallery closes.", "")],
                 f'<p><strong>4,512 photos have already passed checks</strong> and won’t be scanned. {NEW}</p><p>Only photos that pass checks after you turn it on are scanned.</p>')
def stand_on(open_=True, sfx=""):
    return stand([("On", "Face search", f"Confirmed on 10 Dec 2026, statement {VER}.", " is-key"),
                  ("Open" if open_ else "Paused", "Runner selfie search", "Runners can find their photos with a selfie." if open_ else f"Runners can’t search with a selfie, and photos found by face are hidden, until you reopen it. {NEW}", ""),
                  ("13 Mar 2027", "Face data deleted by", "In 86 days, or sooner when the gallery closes.", "")],
                 '<p>Photos are scanned as they pass checks.</p>', sfx, True)

# the signature: the life of this event's face data
def life(stages, title="This event’s face data, from on to deleted", note="", sfx=""):
    lis = ""
    for i, (st, when, what, detail) in enumerate(stages):
        cur = ' aria-current="step"' if st == "now" else ""
        mark = CHK if st == "done" else f'<span>{i + 1}</span>'
        lis += f'<li class="life__s life__s--{st}"{cur}><span class="life__m" aria-hidden="true">{mark}</span><strong>{what}</strong><span class="life__when">{when}</span><span class="life__d">{detail}</span></li>'
    return f'''<section class="sec" aria-labelledby="lf-t{sfx}"><div class="sec__head"><div><h2 id="lf-t{sfx}">{title}</h2>{f'<p class="sec__note">{note}</p>' if note else ""}</div></div>
      <ol class="life">{lis}</ol></section>'''
LIFE_OFF = [("next", "When you turn it on", "You confirm", "The statement below, for this event, on behalf of the organizer."),
            ("next", "From then on", "Photos are scanned", "Each photo that passes checks from then on is scanned for faces. Earlier ones aren’t."),
            ("next", "When a runner chooses", "Runner opts in", "They upload a selfie and agree twice: to enrol it, and to search. The picture isn’t kept, only a face template."),
            ("next", "Straight away", "Matches show", "Strong matches appear in the runner’s gallery; weak ones are dropped. No staff review."),
            ("next", "By 13 Mar 2027", "Face data is deleted", "When the gallery closes or 90 days after race day, whichever comes first.")]
LIFE_ON = [("done", "10 Dec 2026", "Confirmed", f"Statement {VER}, on behalf of the organizer."),
           ("now", "Since 10 Dec", "Photos are scanned", "Each photo that has passed checks since then, race day included."),
           ("now", "Now", "Runner opts in", "Each uploads a selfie and agrees twice: to enrol it, and to search. The picture isn’t kept."),
           ("now", "Now", "Matches show", "Strong matches appear in their gallery straight away; weak ones are dropped."),
           ("next", "By 13 Mar 2027", "Face data is deleted", "When the gallery closes or 90 days after race day, whichever comes first.")]

def statement(confirm=True, err=False, ver=VER):
    lis = "".join(f'<li>{p}</li>' for p in POINTS)
    if confirm:
        bad = ' aria-invalid="true" aria-describedby="at-e"' if err else ""
        e = f'<span class="ferr" id="at-e">{ALERT}Tick the box to confirm the statement.</span>' if err else ""
        return f'''<section class="sec" aria-labelledby="sm-t"><div class="sec__head"><div><h2 id="sm-t">Confirm to turn it on</h2><p class="sec__note">Owners and admins only. Fotosho records who confirmed which wording, and when. Wording version {ver}.</p></div></div>
        <form class="attest" action="#"><p class="attest__lead">On behalf of the event organizer, I confirm that:</p><ol class="attest__list">{lis}</ol>
          <label class="attest__tick{" is-bad" if err else ""}"><input type="checkbox" name="attest" value="yes" required{bad}><span>I confirm the statement above for this event.</span></label>{e}
          <div class="psave"><button type="submit" class="btn btn--primary btn--app">Turn face search on</button><span>Runner selfie search opens at the same time; you can pause it later.</span></div></form></section>'''
    return f'''<details class="fold"><summary>{ico('<path d="m7 5 5 5-5 5"/>', "ico ico--closed")}{ico('<path d="m5 8 5 5 5-5"/>', "ico ico--open")}What was confirmed on 10 Dec 2026, version {ver}</summary><div class="fold__body fold__body--plain"><p>On behalf of the event organizer, I confirm that:</p><ol class="attest__list">{lis}</ol></div></details>'''

def runners_see():
    return f'''<section class="side2" aria-labelledby="rs-t"><h2 id="rs-t">What runners agree to</h2>
      <p class="side2__foot">Each runner sees these on their own page and ticks each one. Taking part is their choice; they can withdraw any time.</p>
      <dl class="key"><div><dt>Enrol my selfie</dt><dd>“We use your selfie to create a face template for this event only. The picture itself is not kept. The template is deleted when you withdraw, when the gallery closes or 90 days after the event, whichever comes first. You can enrol one selfie per registration.”</dd></div>
        <div><dt>Search event photos with my face</dt><dd>“We compare your enrolled face with this event’s photos. Strong matches appear in your gallery straight away; weak matches are dropped. Every search is recorded. You can withdraw at any time, which hides your face matches and deletes your face template.”</dd></div></dl></section>'''

def howf(sfx=""):
    rows = [("Off by default", "Face search stays off for each event until an owner or admin confirms the statement."),
            ("Scanning", "A photo is scanned when it passes checks with face search on. Turning it on later doesn’t scan photos already checked."),
            ("Pausing", "Stops runners searching with a selfie and hides photos found by face until you reopen it. Photos that pass checks meanwhile are still scanned."),
            ("Turning it off", "Deletes all this event’s face data. It can’t be turned on again for this event."),
            ("One runner’s face", "To clear one runner’s enrolled face, use Roster.")]
    ds = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    return f'<section class="side2" aria-labelledby="hf-t{sfx}"><h2 id="hf-t{sfx}">What each switch does</h2><dl class="key">{ds}</dl></section>'

def controls(open_=True, sfx=""):
    pause = ("Pause runner selfie search", f"Runners can’t search with a selfie, and photos found by face are hidden from them, until you reopen it. Photos that pass checks meanwhile are still scanned. {NEW}") if open_ else ("Reopen runner selfie search", "Runners can search with a selfie again, and photos found by face show again.")
    return f'''<section class="sec" aria-labelledby="ch-t{sfx}"><div class="sec__head"><div><h2 id="ch-t{sfx}">Change face search</h2></div></div>
      <ul class="fctl">
        <li><div><strong>{pause[0]}</strong><p>{pause[1]}</p></div><form action="#"><button type="submit" class="btn btn--plain">{pause[0]}</button></form></li>
        <li class="fctl--danger"><div><strong>Turn face search off and delete face data</strong><p>All this event’s face data is deleted, and face search can’t be turned on again for this event. You’re asked to confirm first.</p></div><form action="#"><button type="submit" class="btn btn--plain btn--danger">Turn off and delete</button></form></li>
      </ul>{statement(False)}</section>'''

def body_off():
    return f'''{phead()}
    {stand_off()}
    <div class="rv">
      <div class="rv__main">{life(LIFE_OFF, "If you turn it on today")}{statement()}</div>
      <div class="rv__side">{runners_see()}{howf()}</div>
    </div>'''
def body_on(open_=True, flash=""):
    return f'''{phead()}
    {flash}
    {stand_on(open_)}
    <div class="rv">
      <div class="rv__main">{life(LIFE_ON)}{controls(open_)}</div>
      <div class="rv__side">{runners_see()}{howf()}</div>
    </div>'''

shell(body_off(), "Face search, City Half Marathon · fotosho", "Face search for one fotosho event: what it does, what you confirm, and when face data is deleted.", "face.html")
shell(body_on(), "Face search on, City Half Marathon · fotosho", "Face search turned on for one fotosho event, with runner selfie search open.", "face-on.html")

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting face search</p>'
def offnote(h, p, extra=""):
    return f'<div class="note2"><h3>{h}</h3><p>{p}</p>{extra}</div>'
states = [
    st("Loading", sk),
    st("Turned on", FL("Saved.")),
    st("A draft event racing 1 Jan 2027, before any upload: every photo will be scanned", stand([("Off", "Runners find photos by bib only", "Face search stays off until you confirm the statement below.", " is-key"), ("1 Apr 2027", "Face data would be deleted by", "90 days after race day, or sooner when the gallery closes.", "")], '<p><strong>No photos uploaded yet.</strong> Turn it on now and every photo is scanned.</p>', "-d"), wide=True),
    st("Runner selfie search paused", stand_on(False, "-p") + controls(False, "-p"), wide=True),
    st(f"Box not ticked: the field message is new {NEW} (today the browser stops the form, or the page comes back with the message)", FL("Some values are invalid. Check the form and try again.", True) + statement(err=True), wide=True),
    st(f"Turn off: the confirmation, as a page dialog {NEW} (today the browser’s own confirm box shows this text)", '<div class="dialog" role="dialog" aria-labelledby="d1" aria-modal="true"><h2 id="d1">Turn face search off?</h2><p>Turn face search off for this event? All its face data will be deleted and face search cannot be turned on again for this event.</p><div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn btn--danger-solid btn--app">Turn off and delete</button></div></div>'),
    st("Turned off", FL("Face search is off. This event’s face data is being deleted.")),
    st("Off for good: face data being deleted", offnote("Face search is off", "Face search was turned off for this event and its face data is being deleted. It cannot be turned on again.")),
    st("Off for good: deletion confirmed", offnote("Face search is off", "Face search was turned off for this event and its face data is being deleted. It cannot be turned on again.", "<p>Face data deletion is confirmed.</p>")),
    st("Not available: gallery closed or past the 90 days", offnote("Face search is off", "Face search is not available for this event, for example because its gallery is closed or the 90-day face data period has passed.")),
    st("The statement wording changed", offnote("Face search is off", "The confirmation statement has changed. Refresh the page to see the current wording.")),
    st("Refused", FL("That status change is not allowed from the current status.", True) + FL("Some values are invalid. Check the form and try again.", True)),
    st("Who sees this page", '<p class="sec__note">Owners and admins. Billing staff and photographers don’t have Face search in the sidebar, and the overview’s Face search card shows only to owners and admins.</p>'),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Face search, every state</h1>
  <p>Loading, turning it on and what can refuse it, runner selfie search paused, turning it off with its confirmation, off for good while face data is deleted, not available, a changed statement and who can see the page. Wording from the app and the API rules; anything the app doesn’t have yet is marked New. Retention and showing strong matches without staff review are the owner’s decisions of 7 Dec 2026.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\face-states.html", "w", encoding="utf-8").write(pages("Face search states · fotosho", "Every state of the fotosho face search page.", sbody))
print("ok")
