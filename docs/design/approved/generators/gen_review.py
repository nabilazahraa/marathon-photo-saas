# builds hallmark-home/review*.html; reuses the shell helpers from gen_ea2.py
import random
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Bib match review"
exec(src)

def page8(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="review.css">')
def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
TICK = ico('<path d="m5 10 3.5 3.5L15 7"/>')
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
SEARCH = ico('<circle cx="9" cy="9" r="5"/><path d="m13 13 4 4"/>')
BACK = ico('<path d="M12 5 7 10l5 5"/>')
NEXT = ico('<path d="m8 5 5 5-5 5"/>')
EXT = ico('<path d="M11 4h5v5M16 4l-7 7M14 12v4H4V6h4"/>')
FACE = ico('<circle cx="10" cy="8" r="3.2"/><path d="M4 17c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5"/>')
BIB = ico('<rect x="4" y="4" width="12" height="12" rx="1"/><path d="M7.5 8h5M7.5 11h5"/>')
HAND = ico('<path d="M7 10V4.5a1.2 1.2 0 0 1 2.4 0V9M9.4 9V3.5a1.2 1.2 0 0 1 2.4 0V9M11.8 9V4.5a1.2 1.2 0 0 1 2.4 0V11c0 3-2 6-5 6-2 0-3-1-4.5-3L3 11.5a1.2 1.2 0 0 1 2-1.3L7 12"/>')
PLUS = '<svg class="ico ico--closed" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>'
MINUS = '<svg class="ico ico--open" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12"/></svg>'
ALERTP = lambda t: f'<p class="alert" role="alert">{ALERT}<span>{t}</span></p>'
IMGS = ["bib-6331", "riverside", "bridge", "night-run", "old-town"]

def img(seed, cls="", eager=True):
    r = random.Random(seed)
    return f'<img src="img/{IMGS[r.randrange(5)]}.jpg" width="1920" height="1280" alt="" loading="eager" style="object-position: {r.choice([20,35,50,65,80])}% {r.choice([25,40,55])}%; --z: {r.choice([1.2,1.5,1.8])}">'

def search(val=""):
    v = f' value="{val}"' if val else ""
    return f'''<form class="bibfind" role="search" action="#"><label for="bib-find" class="visually-hidden">Find a runner by bib number</label>
      <input id="bib-find" name="bib" maxlength="32" placeholder="Find a bib, e.g. 0042"{v}><button type="submit" class="btn btn--plain">{SEARCH}Find</button></form>'''

def phead(val=""):
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Bib match review</h1>
        <p class="phead__lede">Photos matched to each runner. Most reach runners straight away; a number read off a person waits for you.</p>
        <div class="phead__acts">{search(val)}</div></div></div>'''

def stand(wait_p="23", wait_r="14", runners="1,284", outdated="0"):
    cells = [(wait_p, "Photos waiting for you", f"For {wait_r} runners. Runners don’t see them until you approve.", " is-key"),
             (runners, "Runners with matches", "By bib, face or staff, whatever has happened to them since.", "")]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    if outdated != "0":
        lis += f'<li class="stand__proc"><p><strong>{outdated}</strong> matches are being re-checked after a roster or bib change. Runners don’t see them until then; refresh in a few minutes.</p></li>'
    else:
        lis += '<li class="stand__proc"><p>Nothing is being re-checked. After a roster or bib change, matches are re-checked and show as out of date for a few minutes.</p></li>'
    return f'<section class="stand" aria-labelledby="st-t"><h2 id="st-t" class="visually-hidden">Where matching stands</h2><ul class="stand__row">{lis}</ul></section>'

def how():
    rows = [(BIB, "A bib read on the runner", "Shown to them straight away."),
            (FACE, "Found by face", "Shown straight away, once face search is on for the event."),
            (ALERT, "A number read off a person", "On a banner, sign or someone else. Waits for you."),
            (HAND, "The runner says “This isn’t me”", "Hidden from them. You can’t undo their choice.")]
    lis = "".join(f'<li>{i}<div><strong>{a}</strong><span>{b}</span></div></li>' for i, a, b in rows)
    return f'<section class="side2" aria-labelledby="how-t"><h2 id="how-t">How photos reach runners</h2><ul class="how">{lis}</ul><p class="side2__foot">A runner sees a matched photo only once it is published in the photo library.</p></section>'

TABS = [("waiting", "Waiting for you"), ("all", "All runners")]
def tabs(cur="waiting", wait="14", allr="1,284"):
    counts = {"waiting": wait, "all": allr}
    AC = ' aria-current="page"'
    lis = "".join(f'<li><a href="#"{AC if k == cur else ""}>{v} <span class="stabs__n{" is-hot" if k == "waiting" and wait != "0" else ""}">{counts[k]}<span class="visually-hidden"> runners</span></span></a></li>' for k, v in TABS)
    return f'<nav aria-label="Which runners"><ul class="stabs">{lis}</ul></nav>'

# one dataset: 14 runners waiting, 23 photos; page 1 holds 12 runners and 21 photos, page 2 two runners and 2 photos
ROWS = [("0100", "Bilal Ahmed", 22, 1, 0, 0), ("0142", "Sana Malik", 9, 1, 0, 0), ("0219", "Usman Raza", 7, 1, 1, 0), ("0266", "Hina Shah", 10, 2, 0, 0),
        ("0335", "Omar Farooq", 21, 1, 0, 0), ("0412", "Zara Iqbal", 27, 1, 0, 1), ("0544", "Hamza Ali", 19, 1, 0, 0), ("0618", "Mariam Butt", 9, 5, 0, 0),
        ("0731", "Fahad Qureshi", 14, 2, 1, 0), ("0867", "Noor Javed", 31, 3, 0, 0), ("0990", "Ali Hassan", 12, 1, 0, 0), ("1042", "Ayesha Khan", 24, 2, 1, 1)]
def runners(view="waiting", n=12, seed=4, start=0):
    out = []
    for k, (bib, name, photos, wait, rej, hid) in enumerate(ROWS[start:start + n]):
        out.append(dict(bib=bib, name=name, photos=photos, wait=wait, shown=photos - wait - rej - hid, rej=rej, hid=hid, outd=0, status="active", seed=seed * 100 + k))
    return out

def counts_line(rn):
    parts = []
    if rn["wait"]: parts.append(f'<span class="tag tag--wait">{rn["wait"]} waiting for you</span>')
    parts.append(f'<span>{rn["shown"]} shown</span>')
    if rn["rej"]: parts.append(f'<span>{rn["rej"]} rejected</span>')
    if rn["hid"]: parts.append(f'<span>{rn["hid"]} hidden by runner</span>')
    if rn["outd"]: parts.append(f'<span>{rn["outd"]} out of date</span>')
    return "".join(parts)

def row(rn, noload=False):
    note = {"withdrawn": '<span class="tag tag--off">Withdrawn</span>', "disputed": '<span class="tag tag--off">Disputed</span>'}.get(rn["status"], "")
    thumbs = "".join((f'<span class="rrow__th">{img(rn["seed"] * 7 + k)}</span>' if not noload else '<span class="rrow__th rrow__th--none"></span>') for k in range(3))
    more = rn["photos"] - 3
    act = f'Review {rn["wait"]}' if rn["wait"] else "Open"
    return f'''<li><a class="rrow{" is-wait" if rn["wait"] else ""}" href="#">
        <span class="bibbox"><small>Bib</small>{rn["bib"]}</span>
        <span class="rrow__main"><span class="rrow__name">{rn["name"]}{note}</span><span class="rrow__counts">{counts_line(rn)}</span></span>
        <span class="rrow__ths" aria-hidden="true">{thumbs}<span class="rrow__more">+{more}</span></span>
        <span class="rrow__go">{act}{NEXT}</span></a></li>'''

def rlist(items, pane=True, noload=False):
    ul = f'<ul class="rlist">{"".join(row(x, noload) for x in items)}</ul>'
    return f'<div class="rpane" role="region" aria-label="Runners on this page; scroll to see them all" tabindex="0">{ul}</div>' if pane else ul

def pager(label="Runners 1 to 12 of 14", prev=False, nxt=True):
    b = ('<a class="btn btn--plain" href="#">Previous</a>' if prev else "") + ('<a class="btn btn--plain" href="#">Next</a>' if nxt else "")
    return f'<div class="pager"><span>{label}</span><span class="pager__btns">{b}</span></div>'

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
    open(D + "\\" + fname, "w", encoding="utf-8").write(page8(title, desc, body))

# board 1: the runner list, waiting for you
R1 = runners("waiting", 12)
R1[4]["status"] = "withdrawn"
assert sum(r["wait"] for r in R1) == 21
shell(f'''{phead()}
    {stand()}
    <div class="rv">
      <section class="rv__main" aria-labelledby="rl-t"><h2 id="rl-t" class="visually-hidden">Runners</h2>
        {tabs()}
        <div class="lhead"><p class="stabs__note">23 photos for 14 runners, in bib order. Open a runner to approve or reject their waiting photos.</p>{pager()}</div>
        {rlist(R1)}
      </section>
      <div class="rv__side">{how()}</div>
    </div>''', "Bib match review, City Half Marathon · fotosho", "The fotosho match review: the photos waiting for a check, runner by runner.", "review.html")

# board 2: one runner
def rhead(bib="1042", name="Ayesha Khan", photos=24, wait=2, shown=20, rej=1, hid=1, note=""):
    rn = dict(wait=wait, shown=shown, rej=rej, hid=hid, outd=0)
    return f'''<div><a class="backl" href="#">{BACK}Waiting for you</a>
      <div class="rhead"><span class="bibbox bibbox--big"><small>Bib</small>{bib}</span>
        <div class="rhead__main"><h1>{name}{note}</h1><p class="rhead__counts"><span>{photos} photos</span>{counts_line(rn)}</p></div>
        <div class="rhead__acts">{search()}</div></div></div>'''

def decide(seed, read="1042", first=None, conf="62%", fix=False, face=False, can_approve=True, name="Ayesha", lime=True):
    if face:
        what = f'<p class="dcard__read">{FACE}<span>Found by face, but the match no longer stands on its own.</span></p>'
        why = "Reject it if this isn’t her. Face matches can’t be approved by hand."
    else:
        if first:
            meta = f'<span>Fixed by staff. First read as {first}' + (f', with {conf} confidence' if conf else '') + '.</span>'
        elif conf:
            meta = f'<span>Read with {conf} confidence</span>'
        else:
            meta = '<span>No confidence recorded for this reading</span>'
        what = f'<p class="dcard__read">{BIB}<span>Read as <strong class="bibtxt">{read}</strong>, not found on a person</span></p><p class="dcard__meta">{meta}</p>'
        why = f"The number may be on a banner, a sign or someone else. Approve only if this is {name}."
    if fix:
        form = f'''<form class="fixbib" action="#"><p>Read from the photo as <strong class="bibtxt">{read}</strong>. Type the bib the photo really shows; the photo moves to that runner and its matches are re-checked.</p>
          <label class="field"><span>Correct bib</span><input name="correctedBibNumber" maxlength="32" value="1024" autocomplete="off"></label>
          <label class="field"><span>Note <span class="opt">(optional)</span></span><input name="reason" maxlength="500"></label>
          <div class="dcard__acts"><button type="button" class="btn btn--secondary btn--app">Save the bib</button><button type="button" class="btn btn--plain">Cancel</button></div></form>'''
        acts = form
    else:
        bcls = "btn--primary" if lime else "btn--ink"
        appr = (f'<button type="button" class="btn {bcls} btn--app">{TICK}Approve, this is {name}</button>' if can_approve and not face else "")
        fixb = '' if face else '<button type="button" class="btn btn--plain">Fix the bib</button>'
        acts = f'''<div class="dcard__acts">{appr}<button type="button" class="btn btn--plain">Reject</button>{fixb}</div>
          <details class="fold fold--note"><summary>{PLUS}{MINUS}Add a note</summary><label class="field"><span class="visually-hidden">Note for the match history</span><input name="reason" maxlength="500" placeholder="Why? (optional)"></label></details>'''
    return f'''<li class="dcard"><figure class="dcard__img" data-slot="match-{seed}" data-alt="The matched race photo">{img(seed)}</figure>
        <div class="dcard__body"><span class="tag tag--wait">Waiting for you</span>{what}<p class="dcard__why">{why}</p>
        <a class="link dcard__big" href="#" target="_blank" rel="noopener">{EXT}Open the large preview</a>{acts}</div></li>'''

def tile(seed, state, how_="bib", unpub=False, hist=False):
    if unpub and state in ("shown", "approved"):
        pass
    lab = {"shown": ("Shown" if not unpub else "Not published", "tag--ok" if not unpub else "tag--off"), "approved": ("Approved" if not unpub else "Approved, not published", "tag--ok" if not unpub else "tag--off"), "rejected": ("Rejected", "tag--off"), "hidden": ("Hidden by runner", "tag--off"),
           "removed": ("Removed automatically", "tag--off"), "outdated": ("Out of date", "tag--off"), "gone": ("No longer matches", "tag--off")}[state]
    found = {"bib": f"{BIB}Bib on the runner", "face": f"{FACE}Found by face", "manual": f"{HAND}Added by staff", "bibx": f"{BIB}Found by bib"}[how_]
    hints = {"shown": "", "approved": "Approved by staff.", "rejected": "You or a colleague rejected it.", "hidden": "She said it isn’t her.",
             "removed": "She withdrew face search consent, or is no longer active.", "outdated": "Being re-checked after a roster or bib change.",
             "gone": "After a roster or bib change it no longer points to her."}
    act = {"shown": '<button type="button" class="btn btn--plain btn--row">Reject</button>', "approved": '<button type="button" class="btn btn--plain btn--row">Undo</button>',
           "rejected": '<button type="button" class="btn btn--plain btn--row">Undo</button>'}.get(state, "")
    if how_ in ("bib", "bibx") and state not in ("hidden", "removed"):
        act += '<a class="btn btn--plain btn--row" href="#">Fix the bib</a>'
    un = '<p class="tile__warn">The photo isn’t published, so she can’t see it.</p>' if unpub else ""
    if state in ("approved", "rejected"):
        hs = (f'<div class="hist"><a class="link hist__toggle" href="#">Hide history</a><ol><li><span>13 Dec, 18:40</span> Approved: “Clear bib on her vest”</li><li><span>13 Dec, 17:05</span> Matched</li></ol></div>' if hist
              else '<a class="link hist__toggle" href="#">History</a>')
    else:
        hs = ""
    h = hints[state]
    return f'''<li class="tile{" is-off" if lab[1] == "tag--off" else ""}"><span class="tile__img">{img(seed)}</span>
        <span class="tile__meta"><span class="tag {lab[1]}">{lab[0]}</span><span class="tile__how">{found}</span></span>
        {f'<p class="tile__hint">{h}</p>' if h else ""}{un}{hs}{f'<div class="tile__acts">{act}</div>' if act else ""}</li>'''

def actions_key():
    return '''<section class="side2" aria-labelledby="ak-t"><h2 id="ak-t">What each choice does</h2>
      <dl class="key"><div><dt>Approve</dt><dd>She sees the photo, and can buy or download it as the gallery mode allows, once it is published.</dd></div>
      <div><dt>Reject</dt><dd>She doesn’t see it. Use it when the photo isn’t her.</dd></div>
      <div><dt>Undo</dt><dd>Puts an approved or rejected photo back to how matching left it.</dd></div>
      <div><dt>Fix the bib</dt><dd>When the number was misread, including on photos already shown. The photo moves to the runner with the bib you type, and its matches are re-checked.</dd></div>
      <div><dt>Notes</dt><dd>A note on Approve, Reject or Undo is kept in the photo’s match history; a note on Fix the bib is kept with the reading.</dd></div></dl></section>'''

W2 = f'<ul class="dcards">{decide(11)}{decide(17, read="1042", first="1048", conf="48%", lime=False)}</ul>'
WITH = f'<ul class="tiles">{tile(21,"shown","bib")}{tile(22,"shown","face")}{tile(23,"approved","bibx", hist=True)}{tile(24,"shown","bib", unpub=True)}{tile(25,"shown","bib")}{tile(26,"shown","face")}{tile(27,"shown","bib")}{tile(28,"shown","bib")}{tile(29,"shown","face")}{tile(30,"shown","bib")}{tile(33,"shown","bib")}{tile(34,"shown","face")}</ul>'
NOT = f'<ul class="tiles">{tile(31,"rejected","bibx")}{tile(32,"hidden","face")}</ul>'
def runner_main(waiting=W2, withs=WITH, nots=NOT, wn=2, sn=20, nn=2, more=True):
    return f'''<div class="rv">
      <div class="rv__main">
        <section class="grp" aria-labelledby="g1"><div class="grp__head"><h2 id="g1">Waiting for you</h2><span class="grp__n">{wn}</span></div>
          <p class="grp__note">She doesn’t see these until you approve them.</p>{waiting}</section>
        <section class="grp" aria-labelledby="g2"><div class="grp__head"><h2 id="g2">Matched to her</h2><span class="grp__n">{sn}</span></div>
          <div class="lhead"><p class="grp__note">Shown straight away or approved; she sees each once it is published. Reject any that isn’t her, or fix a misread bib.</p>{pager("Photos 1 to 12 of 20", False, True) if more else ""}</div>{withs}</section>
        <section class="grp grp--quiet" aria-labelledby="g3"><div class="grp__head"><h2 id="g3">Not shown to her</h2><span class="grp__n">{nn}</span></div>{nots}</section>
      </div>
      <div class="rv__side">{actions_key()}</div>
    </div>'''
FL = '<p class="flash" role="status">Approved. Ayesha Khan sees the photo once it is published.</p>'
shell(f'''{rhead()}
    {runner_main()}''', "Bib 1042, Ayesha Khan: match review · fotosho", "One runner's matched photos in the fotosho match review: approve or reject the waiting ones.", "review-runner.html")

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
def dlg(i, title, items, lead, ok, okcls="btn--secondary"):
    lis = "".join(f"<li>{x}</li>" for x in items)
    return f'<div class="dialog" role="dialog" aria-labelledby="dl{i}" aria-modal="true"><h2 id="dl{i}">{title}</h2><p>{lead}</p><ul>{lis}</ul><div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn {okcls} btn--app">{ok}</button></div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting the matches</p>'
NOTE = lambda h, p, a="": f'<div class="note2"><h3>{h}</h3><p>{p}</p>{f"<div class=note2__acts>{a}</div>" if a else ""}</div>'
WD = dict(runners("all", 1, seed=9, start=4)[0]); WD.update(status="withdrawn")
states = [
    st("Loading", sk),
    st("No matches yet", NOTE("No matches yet", "Photos are matched to runners once they are uploaded and processed. Check back after uploading.", '<a class="btn btn--secondary btn--app" href="#">Upload photos</a>')),
    st("All caught up", tabs("waiting", "0") + NOTE("You’re all caught up", "Nothing is waiting for you. Runners already see the photos matched to them.", '<a class="btn btn--plain" href="#">Browse all runners</a>')),
    st("Re-checking after a roster or bib change", stand("0", "0", "1,284", "312") + NOTE("Re-checking matches", "Nothing is waiting for you right now, but some matches are still being re-checked. Refresh in a few minutes.", '<a class="btn btn--plain" href="#">Browse all runners</a>')),
    st("Bib search: not a bib", search("10 42") + '<p class="flash flash--bad" role="alert">That isn’t a bib number. Use letters, numbers and dashes, as on the roster.</p>'),
    st("Bib search: nobody has it", search("9999") + '<p class="flash flash--bad" role="status">No runner has bib 9999 in this event.</p>'),
    st("Past the end of the list", NOTE("No more runners", "This page is past the end of the list.", '<a class="btn btn--plain" href="#">Back to the first page</a>')),
    st("A withdrawn runner in the list", rlist([WD], pane=False)),
    st("A withdrawn runner’s page", '<p class="alert" role="status">' + ALERT + '<span>This runner is withdrawn on the roster, so their photos can’t be approved. You can still reject them.</span></p>' + f'<ul class="dcards">{decide(41, can_approve=False)}</ul>'),
    st("A face match waiting for you", f'<ul class="dcards">{decide(42, face=True)}</ul>'),
    st("Fixing a misread bib", f'<ul class="dcards">{decide(43, read="1O42", conf="48%", fix=True)}</ul>'),
    st("Bib fixed", '<p class="flash" role="status">Bib fixed. The photo moves to bib 1024 once its matches are re-checked, in a few minutes.</p>'),
    st("Fix refused: no single runner has that bib (new web code)", '<p class="flash flash--bad" role="alert">No single active runner has bib 1024. Check the number, or the roster.</p>'),
    st("Fix refused: outside this event’s bib rules (422, new web code)", '<p class="flash flash--bad" role="alert">That bib doesn’t follow this event’s bib rules.</p>'),
    st("Approved", FL),
    st("Rejected", '<p class="flash" role="status">Rejected. Ayesha Khan doesn’t see the photo.</p>'),
    st("Undone", '<p class="flash" role="status">Undone. The photo is back to how matching left it.</p>'),
    st("Refused with 409 (stale, or the reading is approved for another runner)", '<p class="flash flash--bad" role="alert">That photo or its reading changed since the page loaded, or the reading is already approved for another runner. Refresh and try again.</p>'),
    st("A reading with no confidence recorded", f'<ul class="dcards">{decide(44, conf=None)}</ul>'),
    st("Many photos waiting: 6 to a page", '<div class="lhead"><p class="grp__note">She doesn’t see these until you approve them.</p>' + pager("Waiting 1 to 6 of 30", False, True) + '</div>'),
    st("More than 100 matches", pager("Photos 1 to 12 of 100 in this batch", False, True) + '<p class="grp__note">This runner has more than 100 matches. The next batch loads after this one; waiting photos always come first in a batch.</p>'),
    st("Matched, but not published", f'<ul class="tiles">{tile(51,"shown","bib", unpub=True)}{tile(52,"approved","bibx", unpub=True)}</ul>'),
    st("Not shown to her, every reason (12 to a page)", f'<ul class="tiles">{tile(61,"rejected","bibx")}{tile(62,"hidden","face")}{tile(63,"removed","face")}{tile(64,"outdated","bibx")}{tile(65,"gone","bibx")}</ul>'),
    st("A photo’s match history", f'<ul class="tiles">{tile(71,"approved","bibx", hist=True)}</ul>'),
    st("Previews didn’t load (busy)", '<p class="flash flash--bad" role="status">Previews couldn’t load just now. Refresh to see the photos before you decide.</p>' + rlist(runners("waiting", 2, seed=8, start=1), pane=False, noload=True)),
    st("Nothing waiting for this runner", NOTE("Nothing waiting for Ayesha Khan", "Every photo matched to her is either shown to her or set aside.")),
    st("On a narrow screen", tabs() + rlist(runners("waiting", 3, seed=5), pane=False) + pager()),
    st("On a narrow screen: a waiting photo", f'<ul class="dcards">{decide(81)}</ul>'),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Bib match review, every state</h1>
  <p>Loading, nothing to review, re-checks, bib search, withdrawn runners, face matches, fixing a misread bib and what can refuse it, each choice saved, photos not published, every reason a photo isn’t shown to a runner, history, and a narrow screen. Wording from the app and the API rules.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\review-states.html", "w", encoding="utf-8").write(page8("Bib match review states · fotosho", "Every state of the fotosho match review.", sbody))
print("ok")
