# builds hallmark-home/upload*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Upload"
exec(src)

def page6(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="upload.css">')

def ico(paths, cls="ico"):
    return f'<svg class="{cls}" viewBox="0 0 20 20" aria-hidden="true">{paths}</svg>'
UPI = ico('<path d="M10 14V4M6 8l4-4 4 4M4 16h12"/>')
OPEN = ico('<rect x="4" y="9" width="12" height="8" rx="1"/><path d="M7 9V6a3 3 0 0 1 5.8-1"/>')
SHUT = ico('<rect x="4" y="9" width="12" height="8" rx="1"/><path d="M7 9V6a3 3 0 0 1 6 0v3"/>')
ALERT = ico('<path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/>')
REF = ico('<path d="M16 10a6 6 0 1 1-2-4.5M16 4v3.5h-3.5"/>')
PLUS = '<svg class="ico ico--closed" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>'
MINUS = '<svg class="ico ico--open" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12"/></svg>'

PHOTOG_GROUPS = [(None, ["Overview"]), ("Photos", ["Upload"])]

def phead(photog=False):
    who = "Choose up to 2,000 at a time; they upload from this browser."
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Upload</h1>
        <p class="phead__lede">Add race photos to City Half Marathon. {who}</p></div></div>'''

def winbar(open_=True, owner=True):
    if open_:
        txt = "Photographers added to this event, owners and admins can upload now." if owner else "You can upload to this event now."
        btn = '<button type="button" class="btn btn--plain btn--sm">Close upload window</button>' if owner else ""
        return f'<div class="winbar"><p class="winbar__state">{OPEN}<strong>Upload window open</strong><span>{txt}</span></p>{btn}</div>'
    txt = "Nobody can start a batch or send photos, owners and admins included. You can still finish a batch, cancel uploads and refresh results." if owner else "Nobody can start a batch or send photos. Ask the event’s organizer to open it. You can still finish your batch, cancel uploads and refresh results."
    btn = '<button type="button" class="btn btn--primary btn--app">Open upload window</button>' if owner else ""
    return f'<div class="winbar winbar--shut"><p class="winbar__state">{SHUT}<strong>Upload window closed</strong><span>{txt}</span></p>{btn}</div>'

def steps(state):
    names = [("Choose photos", "Up to 2,000 a batch"), ("Upload", "Keep this tab open"), ("Finish the batch", "Checking carries on after")]
    cls = {"choose": ["is-now", "", ""], "upload": ["is-done", "is-now", ""], "finish": ["is-done", "is-done", "is-now"], "done": ["is-done", "is-done", "is-done"]}[state]
    out = []
    for i, ((n, sub), c) in enumerate(zip(names, cls)):
        mark = CHECK if c == "is-done" else str(i + 1)
        cur = ' aria-current="step"' if c == "is-now" else ""
        vh = {"is-done": " (done)", "is-now": " (now)"}.get(c, "")
        out.append(f'<li class="{c}"{cur}><span class="ismark" aria-hidden="true">{mark}</span><strong>{n}<span class="visually-hidden">{vh}</span></strong><span>{sub}</span></li>')
    return f'<ol class="isteps" aria-label="Uploading a batch">{"".join(out)}</ol>'

def drop(used=1500, compact=True, disabled=False):
    d = " disabled" if disabled else ""
    head = "Add more photos to this batch" if compact else "Choose the photos for this batch"
    return f'''<form class="drop{' drop--big' if not compact else ''}" action="#">
          <div class="drop__copy"><strong>{head}</strong><span>Drop JPEG or MPO photos here, or choose them. Up to 50 MB and 40 megapixels each.</span></div>
          <label class="btn btn--secondary btn--app drop__pick"><input type="file" accept="image/jpeg,image/mpo,.jpg,.jpeg,.mpo" multiple class="visually-hidden"{d}>Choose photos</label>
          <p class="drop__cap">{used:,} of 2,000 places used in this batch</p>
        </form>'''

def sendbar(done, of, sent, total, pct, running=True, needs=0):
    need = f'<a class="needs-you" href="#f-t">{ALERT}{needs} photos to fix</a>' if needs else ""
    acts = ('<button type="button" class="btn btn--plain btn--sm">Pause all</button>' if running
            else '<button type="button" class="btn btn--primary btn--app">Start uploading</button>')
    return f'''<div class="send">
          <p class="send__n"><span class="send__big">{done:,}</span><span>of {of:,} photos uploaded</span></p>
          <div class="bar" role="progressbar" aria-label="Photos uploaded in this batch" aria-valuemin="0" aria-valuemax="{of}" aria-valuenow="{done}"><span style="--pct: {pct/100:.3f}"></span></div>
          <p class="send__sub">{sent} of {total} sent. Uploading is only sending; each photo is checked after it arrives.</p>
          <div class="send__acts">{acts}{need}</div>
        </div>'''

def ledger(rows, label="What happened to the photos that arrived"):
    lis = []
    for n, what, then, cls in rows:
        lis.append(f'<li class="{cls}"><span class="ledger__n">{n:,}</span><span class="ledger__what">{what}</span><span class="ledger__then">{then}</span></li>')
    return f'<ul class="ledger" aria-label="{label}">{"".join(lis)}</ul>'

RES_LIVE = [(1102, "Accepted", "In the event. They go to the photo library once prepared.", ""),
            (170, "Being checked", "Refresh results to see how they did; this page doesn’t update on its own.", ""),
            (9, "Already in this event", "The same photo was uploaded before. Nothing to do.", "is-zero2"),
            (3, "Rejected", "Not a usable photo; see the reasons in the files below.", "is-warn"),
            (0, "Check didn’t finish", "Upload these again in a new batch.", "is-zero")]

FILES = [("CHM_0398.jpg", "14.2 MB", "retry", "The connection dropped. Retry asks for a fresh link."),
         ("CHM_0377.jpg", "11.8 MB", "rejected", "Not a readable JPEG. Export it again as JPEG and upload it in a new batch."),
         ("CHM_0412.jpg", "12.6 MB", "uploading", 63), ("CHM_0413.jpg", "13.1 MB", "uploading", 21),
         ("CHM_0414.jpg", "12.9 MB", "queued", ""), ("CHM_0350.jpg", "10.4 MB", "duplicate", "Already in this event."),
         ("CHM_0349.jpg", "12.2 MB", "checking", ""), ("CHM_0301.jpg", "13.7 MB", "accepted", ""), ("CHM_0300.jpg", "12.0 MB", "accepted", "")]


# a full page of 50 for the scroll pane: to fix first, then sending, waiting, checking, done
import random
random.seed(7)
PAGE50 = FILES[:2] + [("CHM_0412.jpg", "12.6 MB", "uploading", 63), ("CHM_0413.jpg", "13.1 MB", "uploading", 21), ("CHM_0415.jpg", "11.9 MB", "uploading", 4)]
PAGE50 += [(f"CHM_{n:04d}.jpg", f"{random.uniform(9.8, 14.6):.1f} MB", "queued", "") for n in range(416, 428)]
PAGE50 += [(f"CHM_{n:04d}.jpg", f"{random.uniform(9.8, 14.6):.1f} MB", "checking", "") for n in range(340, 349)]
PAGE50 += [("CHM_0350.jpg", "10.4 MB", "duplicate", "Already in this event.")]
PAGE50 += [(f"CHM_{n:04d}.jpg", f"{random.uniform(9.8, 14.6):.1f} MB", "accepted", "") for n in range(300, 300 + 50 - len(PAGE50))]

def file_rows(rows):
    out = []
    for name, size, st, extra in rows:
        if st == "uploading":
            stc = f'<span class="fst">Uploading, {extra}%</span><span class="bar bar--sm" role="progressbar" aria-label="{name} sent" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{extra}"><span style="--pct: {extra/100:.2f}"></span></span>'
            act = f'<button type="button" class="btn btn--plain btn--row">Pause<span class="visually-hidden"> {name}</span></button>'
        elif st == "queued":
            stc = '<span class="fst fst--muted">Waiting its turn</span>'; act = f'<button type="button" class="btn btn--plain btn--row">Cancel<span class="visually-hidden"> {name}</span></button>'
        elif st == "retry":
            stc = f'<span class="fst fst--bad">{ALERT}Didn’t upload</span><span class="fwhy">{extra}</span>'
            act = f'<button type="button" class="btn btn--plain btn--row">Retry<span class="visually-hidden"> {name}</span></button>'
        elif st == "rejected":
            stc = f'<span class="fst fst--bad">{ALERT}Rejected</span><span class="fwhy">{extra}</span>'; act = ""
        elif st == "duplicate":
            stc = '<span class="fst fst--muted">Already in this event</span>'; act = ""
        elif st == "checking":
            stc = '<span class="fst">Uploaded, being checked</span>'; act = ""
        elif st == "accepted":
            stc = f'<span class="fst fst--ok">{CHECK}Accepted</span>'; act = ""
        elif st == "paused":
            stc = f'<span class="fst">Paused</span><span class="fwhy">{extra}</span>'; act = f'<button type="button" class="btn btn--plain btn--row">Resume<span class="visually-hidden"> {name}</span></button>'
        elif st == "expired":
            stc = f'<span class="fst fst--bad">{ALERT}Ran out of time</span><span class="fwhy">It started more than 24 hours ago. Upload it again in a new batch.</span>'; act = ""
        elif st == "cancelled":
            stc = '<span class="fst fst--muted">Cancelled</span>'; act = ""
        else:
            stc = st; act = ""
        cls = ' class="is-bad"' if st in ("retry", "rejected") else ""
        out.append(f'<tr{cls}><td class="fname">{name}</td><td class="fsize">{size}</td><td><div class="fcell">{stc}</div></td><td>{act}</td></tr>')
    return "".join(out)

FHEADS = '<tr><th scope="col">Photo</th><th scope="col">Size</th><th scope="col">Status</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr>'
def files_pane(rows, caption="Photos in this batch"):
    return f'''<div class="fcol"><div class="fhead" aria-hidden="true"><table class="tbl files"><thead>{FHEADS}</thead></table></div>
          <div class="flist" role="region" aria-label="Photos on this page; scroll to see them all" tabindex="0"><table class="tbl files"><caption class="visually-hidden">{caption}</caption><thead class="srhead">{FHEADS}</thead><tbody>{file_rows(rows)}</tbody></table></div></div>'''

def files_tbl(rows, caption="Photos in this batch"):
    return f'''<div class="wrap"><table class="tbl files"><caption class="visually-hidden">{caption}</caption>
          <thead><tr><th scope="col">Photo</th><th scope="col">Size</th><th scope="col">Status</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead>
          <tbody>{file_rows(rows)}</tbody></table></div>'''

def filters(cur="all", counts=(2, 214, 1284, 1500)):
    att, left, done, allc = counts
    items = [("att", f"To fix ({att})"), ("left", f"Still to upload ({left})"), ("done", f"Uploaded ({done:,})"), ("all", f"All ({allc:,})")]
    btns = "".join(f'<button type="button" class="chip" aria-pressed="{"true" if k == cur else "false"}">{t}</button>' for k, t in items)
    return f'<div class="chips" role="group" aria-label="Show photos">{btns}</div>'

def files_sec(rows=None, cur="all", counts=(2, 214, 1284, 1500), pager="Photos 1 to 50 of 1,500, the ones to fix first"):
    return f'''<section class="sec" aria-labelledby="f-t">
        <div class="sec__head"><h2 id="f-t">Photos in this batch</h2></div>
        {filters(cur, counts)}
        <div class="pager"><span>{pager}. Scroll the list to see all 50.</span><span class="pager__btns"><a class="btn btn--plain btn--sm" href="#">Next 50</a></span></div>
        {files_pane(rows or PAGE50)}
      </section>'''

def results_block(rows=RES_LIVE, refresh=True):
    rb = f'<button type="button" class="btn btn--plain btn--sm">{REF}Refresh results</button>' if refresh else ""
    return f'''<div class="res"><div class="res__head"><h3>What happened to the photos that arrived</h3>{rb}</div>
          {ledger(rows)}</div>'''

def event_aside():
    rows = [(4812, "photos accepted", "", ""), (3950, "in the gallery", "", ""), (850, "being prepared", "", ""), (12, "couldn’t be prepared", '<a class="link" href="#">See them in the photo library</a>', "is-warn")]
    lis = "".join(f'<li class="{c}"><span class="ledger__n">{n:,}</span><span class="ledger__what">{w}</span>{f"<span class=ledger__then>{t}</span>" if t else ""}</li>' for n, w, t, c in rows)
    return f'''<section class="side2" aria-labelledby="ev-t"><h2 id="ev-t">This event so far</h2>
          <p>Every batch, from every photographer. As of 10:42; Refresh results updates it too.</p>
          <ul class="ledger ledger--mini">{lis}</ul></section>'''

def rules_aside(owner=True):
    return f'''<section class="side2 side2--quiet" aria-labelledby="ru-t"><h2 id="ru-t">What a photo needs</h2>
          <ul class="rules">
            <li>JPEG or MPO originals, up to 50 MB and 40 megapixels each.</li>
            <li>Up to 2,000 photos a batch. Finish one, then start the next.</li>
            <li>Keep this tab open while photos send. Pausing keeps your place.</li>
            <li>If the page reloads, choose the same photos again: parts already sent are reused.</li>
            <li>An upload must finish within 24 hours of starting.</li>
          </ul></section>'''

PREV = [("13 Dec 2026, 18:40", 2000, 1971, 0, 22, 6, 1, "Not a readable JPEG: 4. Too big: 2. Check didn’t finish: 1."),
        ("13 Dec 2026, 15:05", 1312, 1290, 11, 9, 2, 0, "Not a supported JPEG: 2.")]
def prev_sec(rows=PREV):
    trs = ""
    for w, n, a, chk, d, r, f, why in rows:
        bad = r + f
        reason = f'<details class="why"><summary>{PLUS}{MINUS}Why ({bad})</summary><p>{why}</p></details>' if bad else '<span class="none">None</span>'
        trs += f'<tr><td>{w}</td><td>{n:,}</td><td>{a:,}</td><td>{chk:,}</td><td>{d}</td><td>{"<span class=bad>" + str(r) + "</span>" if r else r}</td><td>{f}</td><td>{reason}</td></tr>'
    return f'''<section class="sec" aria-labelledby="pv-t">
      <div class="sec__head"><h2 id="pv-t">Earlier batches</h2><button type="button" class="btn btn--plain btn--sm">{REF}Refresh</button></div>
      <p class="sec__note">A batch moves here when you start the next one; this browser keeps the last 5 for 7 days. Their photos keep being checked, so refresh to see the latest.</p>
      <div class="wrap"><table class="tbl prev"><caption class="visually-hidden">Earlier batches from this browser</caption>
        <thead><tr><th scope="col">Moved here</th><th scope="col">Photos</th><th scope="col">Accepted</th><th scope="col">Being checked</th><th scope="col">Already here</th><th scope="col">Rejected</th><th scope="col">Check didn’t finish</th><th scope="col">Not accepted</th></tr></thead>
        <tbody>{trs}</tbody></table></div></section>'''


def prev_side(rows=PREV):
    lis = ""
    for w, n, a, chk, d, r, f, why in rows:
        bad = r + f
        reason = f'<details class="why"><summary>{PLUS}{MINUS}Why {bad} weren’t accepted</summary><p>{why}</p></details>' if bad else ""
        chk_t = f", {chk:,} being checked" if chk else ""
        lis += f'<li><p class="pb__when">{w}</p><p class="pb__n"><strong>{a:,}</strong> of {n:,} accepted</p><p class="pb__rest">{d} already here, <span class="{"bad" if r else ""}">{r} rejected</span>, {f} check didn’t finish{chk_t}</p>{reason}</li>'
    return f'''<section class="side2 side2--quiet" aria-labelledby="pv-t"><div class="side2__head"><h2 id="pv-t">Earlier batches</h2><button type="button" class="btn btn--plain btn--sm">{REF}Refresh</button></div>
          <p>A batch moves here when you start the next one. This browser keeps the last 5 for 7 days, and their photos keep being checked.</p>
          <ul class="pbs">{lis}</ul></section>'''

def batch_sec(inner, sub="Started on this browser"):
    return f'''<section class="sec" aria-labelledby="b-t">
      <div class="sec__head"><h2 id="b-t">This batch</h2><p>{sub}</p></div>
      {inner}</section>'''

def shell(main, title, desc, fname, photog=False):
    sd = side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore", groups=PHOTOG_GROUPS if photog else GROUPS, back="Assigned events" if photog else "All events")
    if photog: sd = sd.replace("organizer@example.invalid", "photographer@example.invalid")
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{sd}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(page6(title, desc, body))

# board 1: an owner, mid-upload
shell(f'''{phead()}
    {winbar(True, True)}
    <div class="up">
      <div class="up__main">
        {batch_sec(steps("upload") + sendbar(1284, 1500, "1.8 GB", "2.1 GB", 85.6, needs=2) + results_block() + drop())}
      </div>
      <div class="up__side">{event_aside()}{rules_aside()}{prev_side()}</div>
    </div>
    {files_sec()}''', "Upload, City Half Marathon · fotosho", "The fotosho upload page: sending a batch of race photos and seeing what happened to them.", "upload.html")

# board 2: a photographer, batch ready to finish then finished
RES_DONE = [(1480, "Accepted", "In the event. They go to the photo library once prepared.", ""),
            (14, "Already in this event", "The same photo was uploaded before. Nothing to do.", "is-zero2"),
            (5, "Rejected", "Not usable; the reasons are below.", "is-warn"),
            (1, "Check didn’t finish", "Upload it again in a new batch.", "is-warn")]
PROBS = [("Not a readable JPEG", "CHM_0377.jpg, CHM_1022.jpg", "Export them again as JPEG."),
         ("Too big", "CHM_0811.jpg, CHM_0812.jpg, CHM_0813.jpg", "Over 40 megapixels, or saved in too many passes. Export them again as standard JPEGs of 40 megapixels or less."),
         ("Check didn’t finish", "CHM_1190.jpg", "Upload it again in a new batch.")]
def probs():
    rows = "".join(f'<tr><td>{p}</td><td>{r}</td><td>{f}</td></tr>' for p, r, f in PROBS)
    return f'<table class="probs"><caption class="visually-hidden">Photos that weren’t accepted, grouped by reason</caption><thead><tr><th scope="col">Why</th><th scope="col">Photos</th><th scope="col">What to do</th></tr></thead><tbody>{rows}</tbody></table>'
DONE_INNER = f'''{steps("done")}
        <div class="checkhead"><h3>Batch finished: all 1,500 photos arrived</h3><p>Finished 14 Dec 2026, 09:12. The last of them were still being checked when you finished; these are the results now.</p></div>
        {results_block(RES_DONE)}
        {probs()}
        <div class="decide"><button type="button" class="btn btn--primary btn--app">Start a new batch</button><p>This batch is closed to new photos. Starting a new batch moves this one to Earlier batches.</p></div>'''
shell(f'''{phead(True)}
    {winbar(True, False)}
    <div class="up">
      <div class="up__main">
        {batch_sec(DONE_INNER, "Finished on this browser")}
      </div>
      <div class="up__side">{rules_aside(False)}{prev_side()}</div>
    </div>''', "Upload, batch finished, City Half Marathon · fotosho", "The fotosho upload page for a photographer: a finished batch and what happened to its photos.", "upload-done.html", photog=True)

# ---------------- states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
def dlg(i, title, items, lead, ok, okcls="btn--secondary"):
    lis = "".join(f"<li>{x}</li>" for x in items)
    ul = f"<ul>{lis}</ul>" if items else ""
    return f'<div class="dialog" role="dialog" aria-labelledby="dl{i}" aria-modal="true"><h2 id="dl{i}">{title}</h2><p>{lead}</p>{ul}<div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn {okcls} btn--app">{ok}</button></div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Getting the upload ready</p>'
ALERTP = lambda t: f'<p class="alert" role="alert">{ALERT}<span>{t}</span></p>'
CODES = [("Didn’t upload: the connection dropped or its link expired", "Retry asks for a fresh link.", "storage"),
         ("Upload service busy", "Pause and try again in a few minutes.", "unavailable"),
         ("The window closed, or the batch changed", "Refresh results, then retry.", "conflict"),
         ("This isn’t the same photo", "Choose the exact original you started with.", "mismatch"),
         ("This batch is full", "A batch holds 2,000, cancelled ones included. Finish it and start a new one.", "capacity"),
         ("Your browser can’t save your place", "Uploading paused. Allow this site to store data, then retry.", "persistence"),
         ("You no longer have access to this event", "Your role or event assignment may have changed. Ask the organizer.", "permission"),
         ("You’ve been signed out", "Sign in again, then come back to this event.", "authentication"),
         ("The request couldn’t be checked", "Refresh the page.", "invalid"),
         ("Storage didn’t confirm the upload", "Retry. If it keeps happening, tell support.", "etag")]
VCODES = [("invalid_image", "Not a readable JPEG", "Export it again as JPEG."),
          ("unsupported_format", "Not a supported JPEG", "Export as a standard JPEG (greyscale, RGB or CMYK)."),
          ("image_too_large", "Too big", "Over 40 megapixels, or saved in too many passes. Export it again as a standard JPEG of 40 megapixels or less."),
          ("duplicate", "Already in this event", "Nothing to do."),
          ("authority_revoked", "Your access to this event changed before it was checked", "Ask the organizer to add you again, then upload it again."),
          ("missing_original", "The upload went missing before it was checked", "Upload it again."),
          ("object_changed", "The file changed while it was being checked", "Upload it again."),
          ("processing_failed, retries_exhausted, transport_exhausted", "Check didn’t finish", "Upload it again; tell support if it keeps happening.")]
CTBL = '<table class="probs codes"><thead><tr><th scope="col">Problem</th><th scope="col">What to do</th><th scope="col">Code</th></tr></thead><tbody>' + "".join(f'<tr><td>{p}</td><td>{f}</td><td><span class="col">{c}</span></td></tr>' for p, f, c in CODES) + '</tbody></table>'
VTBL = '<table class="probs codes"><thead><tr><th scope="col">Code</th><th scope="col">Why it wasn’t accepted</th><th scope="col">What to do</th></tr></thead><tbody>' + "".join(f'<tr><td><span class="col">{c}</span></td><td>{p}</td><td>{f}</td></tr>' for c, p, f in VCODES) + '</tbody></table>'

states = [
    st("Loading", sk),
    st("A new batch: nothing chosen yet", steps("choose") + drop(0, compact=False), wide=True),
    st("Checking the chosen photos", '<p class="flash" role="status">Checking 1,500 photos before they upload. Large selections take a little while.</p>' + drop(0, compact=False, disabled=True).replace("Choose photos</label>", "Choose photos</label>", 1)),
    st("Some photos weren’t added", '<p class="flash" role="status">1,497 photos added.</p>' + ALERTP('3 photos weren’t added: <strong>IMG_2210.heic</strong> isn’t JPEG or MPO; <strong>CHM_0999.jpg</strong> is over 50 MB; <strong>CHM_0412.jpg</strong> is already in this batch.')),
    st("Chosen, not started: the one lime button", sendbar(0, 1500, "0 MB", "2.1 GB", 0, running=False)),
    st("Ready to finish: every photo sent", steps("finish") + '<div class="decide"><button type="button" class="btn btn--primary btn--app">Finish this batch</button><p>Finishing closes the batch to new photos. Photos still being checked carry on, and you can start the next batch straight away.</p></div>', wide=True),
    st("Upload window closed, owner or admin", winbar(False, True), wide=True),
    st("Upload window closed, photographer", winbar(False, False), wide=True),
    st("Close the upload window, confirm", dlg(1, "Close the upload window?", ["Photos being sent stop, yours and every photographer’s, and can’t be sent until it opens again.", "Photos already uploaded stay, and checking carries on. Batches can still be finished.", "It doesn’t change whether the event is published."], "Nobody, owners and admins included, can start a batch or send photos while it’s closed.", "Close upload window", "btn--plain btn--danger")),
    st("Window opened or closed", '<p class="flash" role="status">Upload window opened. Uploads can start now.</p><p class="flash" role="status">Upload window closed. Nobody can start or finish an upload until it is opened again.</p>'),
    st("Cancel one photo, confirm", dlg(2, "Cancel CHM_0414.jpg?", ["It still takes one of the batch’s 2,000 places."], "Its upload stops and the part already sent is thrown away.", "Cancel upload", "btn--plain btn--danger")),
    st("After a reload: carry on where you left off", '<div class="note2"><h3>Your last batch is saved on this browser</h3><p>Choose the same photos again to carry on. Parts already sent are reused, and photos already uploaded are skipped.</p><div class="note2__acts"><label class="btn btn--secondary btn--app"><input type="file" multiple class="visually-hidden">Choose the same photos</label><button type="button" class="btn btn--plain btn--sm">Forget this batch here</button></div><p class="hint">Forgetting only clears this browser’s note; uploads already on the server stay.</p></div>', wide=True),
    st("Paused, cancelled and expired photos", files_tbl([("CHM_0420.jpg", "12.1 MB", "paused", "Choose it again if the page reloaded."), ("CHM_0421.jpg", "12.4 MB", "cancelled", ""), ("CHM_0422.jpg", "12.0 MB", "expired", "")])),
    st("Uploads from another tab or device", f'<details class="fold" open><summary>{PLUS}{MINUS}12 uploads started in another tab or on another device</summary><p>They take places in this batch. Finish them there, or cancel the ones that haven’t finished.</p></details>'),
    st("The batch is full", ALERTP('This batch holds 2,000 photos, cancelled ones included. Finish it, then start a new batch for the rest.')),
    st("More than 2,000 chosen at once", ALERTP('You chose 2,500 photos; a batch takes 2,000, so none were added. Choose 2,000 or fewer.')),
    st("Can’t save your place in this browser", ALERTP('This browser won’t let fotosho save your place, so uploading can’t start. Allow this site to store data, then reload.')),
    st("Upload can’t be checked (signed out or unavailable)", '<div class="checkhead"><h3>Upload isn’t available right now</h3></div><p>Your session has ended. Sign in again.</p><p>Or: upload access couldn’t be checked. Refresh the page, or ask the event’s organizer.</p>'),
    st("Upload problems, worded (the raw code stays for support)", CTBL, wide=True),
    st("Why a photo wasn’t accepted, for every check code", VTBL, wide=True),
    st("On a narrow screen: the list scrolls in its own pane", steps("upload") + sendbar(1284, 1500, "1.8 GB", "2.1 GB", 85.6, needs=2) + files_pane(PAGE50[:14])),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Upload, every state</h1>
  <p>Loading, choosing and checking photos, starting, finishing a batch, the upload window for owners and photographers, reloads, other tabs, a full batch, and every problem worded. Wording from the app and the API rules.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\upload-states.html", "w", encoding="utf-8").write(page6("Upload states · fotosho", "Every state of the fotosho upload page.", sbody))
print("ok")
