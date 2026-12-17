# builds hallmark-home/library*.html; reuses the shell helpers from gen_ea2.py
import random
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Photo library"
exec(src)

def page7(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="library.css">')

def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
TICK = ico('<path d="m5 10 3.5 3.5L15 7"/>')
EYEOFF = ico('<path d="M3 3l14 14M8.5 8.6a2 2 0 0 0 2.9 2.8M6 6.3C4.4 7.3 3.2 8.6 2.5 10c1.4 3 4.4 5 7.5 5 1.3 0 2.6-.3 3.7-.9M10 5c3.1 0 6.1 2 7.5 5-.4.9-1 1.8-1.7 2.5"/>')
PAUSE = ico('<circle cx="10" cy="10" r="7"/><path d="M10 6.5V10l2.5 1.5"/>')
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
UPI = ico('<path d="M10 14V4M6 8l4-4 4 4M4 16h12"/>')
EXT = ico('<path d="M11 4h5v5M16 4l-7 7M14 12v4H4V6h4"/>')
PLUS = '<svg class="ico ico--closed" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>'
MINUS = '<svg class="ico ico--open" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12"/></svg>'
ALERTP = lambda t: f'<p class="alert" role="alert">{ALERT}<span>{t}</span></p>'

def phead():
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Photo library</h1>
        <p class="phead__lede">Every photo accepted for City Half Marathon. Runners see a photo only once it is published and matched to them.</p>
        <div class="phead__acts"><a class="btn btn--secondary btn--app" href="#">{UPI}Upload photos</a></div></div></div>'''

# where the photos stand (pipeline-progress: accepted, published, processing, processing failed; usage)
def stand(pub="9,120", unpub="3,200", proc="214", failed="6", accepted="12,320", plan=True):
    cells = [(pub, "Live for runners", "Runners matched to them can see them.", ""),
             (unpub, "Not published", "Hidden or in review. Nothing goes live by itself.", " is-key")]
    lis = "".join(f'<li class="stand__c{c}"><span class="stand__n">{n}</span><span class="stand__what">{w}</span><span class="stand__then">{t}</span></li>' for n, w, t, c in cells)
    fl = f' A processing step failed on <strong class="bad">{failed}</strong>.' if failed != "0" else ""
    proc_li = f'<li class="stand__proc"><p><strong>{proc}</strong> still processing: previews, bib reading or face search.{fl}</p><p>A photo can be published once its preview is ready, even while the rest runs.</p></li>'
    planl = f' Your plan includes 15,000 photos; {accepted} are counted so far.' if plan else ""
    return f'''<section class="stand" aria-labelledby="st-t"><h2 id="st-t" class="visually-hidden">Where the photos stand</h2>
      <ul class="stand__row">{lis}{proc_li}</ul>
      <p class="stand__foot">{accepted} photos accepted in all.{planl} Counts are from 10:42 and update when you reload.</p></section>'''

# 48 tiles, a page (one thumbnail request; P6-014 batch limit)
IMGS = ["bib-6331", "riverside", "bridge", "night-run", "old-town"]
random.seed(21)
def make_tiles(n=48, mix=("pub",) * 30 + ("hid",) * 10 + ("rev",) * 3 + ("prep",) * 2, seed=21):
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        st = rnd.choice(mix)
        h, m, s = 7 + rnd.randint(0, 3), rnd.randint(0, 59), rnd.randint(0, 59)
        out.append(dict(i=i, st=st, img=IMGS[rnd.randrange(5)], x=rnd.choice([15, 30, 45, 55, 70, 85]), y=rnd.choice([25, 35, 45, 55, 65]),
                        z=rnd.choice([1.2, 1.5, 1.8, 2.2]), t=f"{h:02d}:{m:02d}", ts=f"{h:02d}:{m:02d}:{s:02d}"))
    return out
TAGS = {"pub": f'<span class="tag tag--pub">{TICK}Published</span>', "hid": f'<span class="tag tag--hid">{EYEOFF}Hidden</span>',
        "rev": '<span class="tag tag--rev">In review</span>', "prep": f'<span class="tag tag--hid">{EYEOFF}Hidden</span>',
        "fail": f'<span class="tag tag--fail">{ALERT}Failed</span>', "noload": '<span class="tag tag--hid">Hidden</span>'}

def tile(t, sel=False, cur=False, noload=False):
    st = t["st"]
    lab = f'photo taken 13 Dec, {t["ts"]}' if t["t"] else "photo with no time taken"
    if st == "prep":
        face = '<span class="tile__none">No preview yet</span>'
    elif noload:
        face = '<span class="tile__none">Preview didn’t load</span>'
    else:
        face = f'<img src="img/{t["img"]}.jpg" width="1920" height="1280" alt="" loading="eager" style="object-position: {t["x"]}% {t["y"]}%; --z: {t["z"]}">'
    cls = "tile" + (" is-sel" if sel else "") + (" is-cur" if cur else "") 
    chk = " checked" if sel else ""
    curattr = ' aria-current="true"' if cur else ""
    return (f'<li class="{cls}"><button type="button" class="tile__open"{curattr} aria-label="Show details of {lab}">{face}</button>'
            f'<label class="tile__pick"><input type="checkbox" name="photoId"{chk}><span class="visually-hidden">Select {lab}</span></label>'
            f'<span class="tile__meta">{TAGS[st]}<span class="tile__time">{t["t"] or "No time"}</span></span></li>')

def grid(tiles, sel=(), cur=None, noload=False, pane=True, label="Photos on this page"):
    lis = "".join(tile(t, t["i"] in sel, t["i"] == cur, noload) for t in tiles)
    ul = f'<ul class="tiles">{lis}</ul>'
    if not pane: return ul
    return f'<div class="tpane" role="region" aria-label="{label}; scroll to see them all" tabindex="0">{ul}</div>'

# the action bar over the photos: select the page, the count, what to do
def toolbar(n=0, ready=None, allp=False, of=48, note_over=None):
    chk = " checked" if allp else ""
    if n == 0:
        count = '<span class="tbar__n">None selected</span>'
        acts = ('<button type="button" class="btn btn--primary btn--app" disabled>Publish</button>'
                '<button type="button" class="btn btn--plain" disabled>Move to review</button>'
                '<button type="button" class="btn btn--plain" disabled>Hide</button>'
                '<button type="button" class="btn btn--plain btn--danger" disabled>Delete</button>')
        note = '<p class="tbar__note">Tick photos to publish, hide or delete them, up to a page at a time.</p>'
    else:
        ready = n if ready is None else ready
        left = n - ready
        count = f'<span class="tbar__n"><strong>{n}</strong> selected</span>'
        pub = (f'<button type="button" class="btn btn--primary btn--app">Publish {ready}</button>' if ready
               else '<button type="button" class="btn btn--primary btn--app" disabled>Publish</button>')
        acts = (pub + '<button type="button" class="btn btn--plain">Move to review</button>'
                '<button type="button" class="btn btn--plain">Hide</button>'
                '<button type="button" class="btn btn--plain btn--danger">Delete</button>'
                '<button type="button" class="btn btn--plain btn--clear">Clear</button>')
        if left and ready:
            note = f'<p class="tbar__note">{left} {"has" if left == 1 else "have"} no preview yet and {"is" if left == 1 else "are"} left out of Publish. Only photos with a preview can go live.</p>'
        elif left:
            note = '<p class="tbar__note">None of these can be published yet: they have no preview.</p>'
        else:
            note = ""
    if note_over is not None: note = f'<p class="tbar__note">{note_over}</p>'
    return f'''<div class="tbar"><label class="tbar__all"><input type="checkbox"{chk}> Select all {of} on this page</label>
        {count}<div class="tbar__acts">{acts}</div>{note}</div>'''

TABS = [("all", "All"), ("hid", "Hidden"), ("rev", "In review"), ("pub", "Published")]
TNOTE = {"all": "", "hid": "New photos arrive here. Runners don’t see them.",
         "rev": "Set aside for a second look. Runners don’t see them.", "pub": "Live: a runner matched to one can see it."}
def tabs(cur="all", counts=None):
    counts = counts or {"pub": "9,120"}
    AC = ' aria-current="page"'
    def cnt(k): return f' <span class="stabs__n">{counts[k]}</span>' if k in counts else ""
    lis = "".join(f'<li><a href="#"{AC if k == cur else ""}>{v}{cnt(k)}</a></li>' for k, v in TABS)
    note = f'<p class="stabs__note">{TNOTE[cur]}</p>' if TNOTE[cur] else ""
    return f'<nav aria-label="Show photos by status"><ul class="stabs">{lis}</ul></nav>{note}'

def pager(first=False, nxt=True, label="Photos 1 to 48"):
    b = ""
    if first: b += '<a class="btn btn--plain" href="#">First page</a>'
    if nxt: b += '<a class="btn btn--plain" href="#">Next 48</a>'
    return f'<div class="pager"><span>{label}</span><span class="pager__btns">{b}</span></div>'

def details(t, kind="pub", back=False, notime=False):
    img = (f'<figure class="det__img" data-slot="photo-{t["i"]}" data-alt="The selected race photo"><img src="img/{t["img"]}.jpg" width="1920" height="1280" alt="Selected photo, taken 13 Dec 2026 at {t["ts"]}" style="object-position: {t["x"]}% {t["y"]}%"></figure>'
           if kind != "prep" else '<div class="det__img det__img--none">No preview yet</div>')
    status = {"pub": f'{TAGS["pub"]}<span>since 13 Dec 2026, 11:02</span>', "hid": TAGS["hid"], "prep": f'{TAGS["hid"]}<span>No preview yet</span>'}[kind]
    taken = "Not recorded by the camera" if notime else f"13 Dec 2026, {t['ts']}"
    rows = [("Status", status), ("Taken", taken), ("Uploaded", "13 Dec 2026, 10:15"),
            ("Size", "12.6 MB"), ("Pixels", "6,000 × 4,000 (24 megapixels)")]
    dl = "".join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in rows)
    big = (f'<a class="link det__big" href="#" target="_blank" rel="noopener">{EXT}Open the large preview</a><p class="det__hint">Watermarked, as runners see it.</p>'
           if kind in ("pub", "hid") else "")
    if kind == "pub":
        acts = '<button type="button" class="btn btn--plain">Hide</button><button type="button" class="btn btn--plain">Move to review</button><button type="button" class="btn btn--plain btn--danger">Delete</button>'
        why = ""
    elif kind == "hid":
        acts = '<button type="button" class="btn btn--plain">Publish this photo</button><button type="button" class="btn btn--plain">Move to review</button><button type="button" class="btn btn--plain btn--danger">Delete</button>'
        why = ""
    else:
        acts = '<button type="button" class="btn btn--plain">Move to review</button><button type="button" class="btn btn--plain btn--danger">Delete</button>'
        why = '<p class="det__why">It can be published once its preview is ready; reload to check. If no preview ever appears, fotosho support can look at why.</p>'
    bk = '<a class="link det__back" href="#ph">Back to the photos</a>' if back else ""
    return f'''<section class="det{' det--back' if back else ''}" id="det" aria-labelledby="det-t">{bk}<h2 id="det-t">Photo details</h2>
        {img}{big}{why}<dl class="det__dl">{dl}</dl><div class="det__acts">{acts}</div></section>'''

def key():
    return '''<section class="side2 side2--quiet" aria-labelledby="key-t"><h2 id="key-t">What the statuses mean</h2>
        <dl class="key"><div><dt>Hidden</dt><dd>Where new photos arrive. Runners don’t see it.</dd></div>
        <div><dt>In review</dt><dd>Set aside for a second look. Runners don’t see it either.</dd></div>
        <div><dt>Published</dt><dd>A runner matched to it, by bib or face, can see it, and buy or download it as the gallery mode allows. Only photos with a preview can be published.</dd></div>
        <div><dt>Taking one back</dt><dd>Hiding a published photo, or moving it to review, also stops runners who already have it, bought or free, from downloading it until it is published again.</dd></div></dl></section>'''

def delall(open_=False):
    o = " open" if open_ else ""
    return f'''<details class="fold fold--danger"{o}><summary>{PLUS}{MINUS}Delete every photo in this event</summary>
      <div class="fold__body"><p>Deletes every photo in City Half Marathon, whatever its status or page, for good. Runners who had photos lose them. Large events are deleted in rounds; if some remain, run it again.</p>
      <label class="field"><span>Type <code>DELETE ALL</code> to confirm</span><input name="confirmDeleteAll" autocomplete="off"></label>
      <div><button type="button" class="btn btn--plain btn--danger">Delete every photo</button></div></div></details>'''

def lib(tiles, cur_tab="all", sel=(), cur=None, ready=None, allp=False, det=None, flash="", pg=None, counts=None):
    n = len(sel)
    return f'''<section class="sec sec--flat" aria-labelledby="ph-t" id="ph"><h2 id="ph-t" class="visually-hidden">Photos</h2>
      {tabs(cur_tab, counts)}
      {flash}
      <div class="lib">
        <div class="lib__main">{toolbar(n, ready, allp)}{grid(tiles, sel, cur)}{pg or pager()}</div>
        <div class="lib__side">{det}{key()}{delall()}</div>
      </div>
    </section>'''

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
    open(D + "\\" + fname, "w", encoding="utf-8").write(page7(title, desc, body))

# board 1: an owner on race day evening, All, three ticked (one still being prepared), a published photo open
T1 = make_tiles()
def force(tiles, i, st):
    tiles[i]["st"] = st
for j, t in enumerate(T1):
    if t["st"] in ("prep", "fail"): t["st"] = "pub"
force(T1, 6, "prep"); force(T1, 30, "prep"); T1[13]["t"] = None
prep_i = next(t["i"] for t in T1 if t["st"] == "prep")
pubs = [t["i"] for t in T1 if t["st"] == "pub"]
hids = [t["i"] for t in T1 if t["st"] == "hid"]
SEL1 = (hids[0], hids[1], prep_i)
CUR1 = pubs[2]
shell(f'''{phead()}
    {stand()}
    {lib(T1, "all", SEL1, CUR1, ready=2, det=details(T1[CUR1], "pub"))}''', "Photo library, City Half Marathon · fotosho", "The fotosho photo library: what is live for runners, and publishing, hiding and deleting photos.", "library.html")

# board 2: the morning after, Hidden, a whole page ticked to publish
T2 = make_tiles(mix=("hid",), seed=7)
force(T2, 9, "prep"); force(T2, 33, "prep")
ALL2 = tuple(t["i"] for t in T2)
r2 = sum(1 for t in T2 if t["st"] != "prep")
hid2 = [t["i"] for t in T2 if t["st"] == "hid"]
FL2 = '<p class="flash" role="status">48 photos published. Runners matched to them can see them now.</p>'
shell(f'''{phead()}
    {stand(pub="48", unpub="12,272", proc="214", failed="0", accepted="12,320")}
    {lib(T2, "hid", ALL2, hid2[3], ready=r2, allp=True, det=details(T2[hid2[3]], "hid"), flash=FL2, counts={"pub": "48"})}''', "Photo library, publishing new photos · fotosho", "Publishing a page of new photos in the fotosho photo library.", "library-publish.html")

# states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
def dlg(i, title, items, lead, ok, okcls="btn--secondary", extra=""):
    lis = "".join(f"<li>{x}</li>" for x in items)
    ul = f"<ul>{lis}</ul>" if items else ""
    return f'<div class="dialog" role="dialog" aria-labelledby="dl{i}" aria-modal="true"><h2 id="dl{i}">{title}</h2><p>{lead}</p>{ul}{extra}<div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn {okcls} btn--app">{ok}</button></div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting the photos</p>'
small = make_tiles(8, seed=3)
NOLOAD = make_tiles(6, mix=("hid",), seed=9)
states = [
    st("Loading", sk),
    st("No photos yet", '<div class="note2"><h3>No photos yet</h3><p>Photos appear here once they are uploaded and pass the checks. They arrive hidden, ready for you to publish.</p><div class="note2__acts"><a class="btn btn--secondary btn--app" href="#">' + UPI + 'Upload photos</a></div></div>'),
    st("A status with nothing in it", tabs("rev") + '<div class="note2"><h3>No photos in review</h3><p>Try another status above.</p></div>'),
    st("The end of the list", '<div class="note2"><h3>No more photos</h3><p>You have reached the end of the list.</p><div class="note2__acts"><a class="btn btn--plain" href="#">First page</a></div></div>'),
    st("Nothing ticked yet", toolbar(0)),
    st("Ticked photos with no preview yet", toolbar(5, 3)),
    st("Only photos with no preview yet", toolbar(2, 0)),
    st("Published", '<p class="flash" role="status">46 photos published. Runners matched to them can see them now.</p>'),
    st("Publish refused (409 or a stale page)", '<p class="flash flash--bad" role="alert">Nothing was published. One of the photos wasn’t ready, or changed since the page loaded. Refresh and try again.</p>'),
    st("Hiding published photos", dlg(1, "Hide 3 published photos?", ["Runners stop seeing them, including runners matched to them.", "Runners who already have them, bought or free, can’t download them until you publish them again.", "Nothing is deleted. You can publish them again at any time."], "Before they go:", "Hide 3 photos")),
    st("Moving published photos to review", dlg(2, "Move 2 published photos to review?", ["Runners stop seeing them while they are in review.", "Runners who already have them, bought or free, can’t download them until you publish them again."], "Before they go:", "Move 2 to review")),
    st("Hidden or moved", '<p class="flash" role="status">3 photos hidden. Runners don’t see them now.</p>'),
    st("Deleting ticked photos", dlg(3, "Delete 3 photos for good?", ["They disappear from this library, match review and runners’ galleries.", "Runners who had them, bought or free, lose them.", "Their files are removed by the clean-up job, within 24 hours while its schedule is on.", "Photos already counted against your plan stay counted.", "This can’t be undone."], "Deleting is permanent:", "Delete 3 photos", "btn--plain btn--danger", '<label class="check"><input type="checkbox"> I understand these photos will be deleted for good</label>')),
    st("Deleted", '<p class="flash" role="status">Photos deleted. They are gone everywhere now; their files are removed by the clean-up.</p>'),
    st("Delete every photo", delall(True), wide=False),
    st("Delete every photo: some remain", '<p class="flash flash--bad" role="status">A round of photos was deleted, but more remain. Run Delete every photo again to finish.</p>'),
    st("Plan: 80% used", ALERTP("Photo usage is at 80% or more of the photos your plan includes.")),
    st("Plan: all used", ALERTP("Photo usage has reached the photos your plan includes. Extra photos are charged at the price in your plan.")),
    st("Plan: over", ALERTP("Photo usage is over the photos your plan includes. Extra photos are charged at the price in your plan; see Prices and fees.")),
    st("Previews didn’t load (busy)", '<p class="flash flash--bad" role="status">Previews couldn’t load just now. Refresh the page to try again.</p>' + toolbar(2, 0, note_over="Without previews the page can’t tell which photos are ready, so Publish waits until you refresh.") + grid(NOLOAD, noload=True, pane=False)),
    st("No plan on this event", stand(plan=False)),
    st("A photo with no preview yet", details(make_tiles(1, mix=("prep",), seed=2)[0], "prep")),
    st("No time taken in the photo", details(small[2], "pub", notime=True)),
    st("The details panel for a hidden photo", details(small[1], "hid")),
    st("On a narrow screen: the page scrolls, not the grid", f'{tabs("all")}{toolbar(2)}{grid(small, sel=(small[0]["i"], small[3]["i"]), cur=small[1]["i"], pane=False)}{pager()}', wide=False),
    st("On a narrow screen: tapping a photo jumps to its details", details(small[1], "pub", back=True)),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Photo library, every state</h1>
  <p>Loading, empty lists, ticking photos, publishing, hiding and deleting with what each one does, the plan warnings, previews that didn’t load, photos with no preview yet, and a narrow screen. Wording from the app and the API rules.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\library-states.html", "w", encoding="utf-8").write(page7("Photo library states · fotosho", "Every state of the fotosho photo library.", sbody))
print("ok")
