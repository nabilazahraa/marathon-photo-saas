# builds hallmark-home/roster*.html; reuses the shell helpers from gen_ea2.py
src = open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_ea2.py", encoding="utf-8").read()
src = src[:src.index("ACTS_LIVE = (")].replace('if it == "Overview"', 'if it == CURRENT_NAV')
CURRENT_NAV = "Roster"
exec(src)

def page4(title, desc, body):
    return page(title, desc, body).replace('<link rel="stylesheet" href="event-admin.css">', '<link rel="stylesheet" href="event-admin.css">\n<link rel="stylesheet" href="roster.css">')

PLUS = '<svg class="ico ico--closed" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>'
MINUS = '<svg class="ico ico--open" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12"/></svg>'
ALERT = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3 2.5 16.5h15z"/><path d="M10 8v4M10 14.5v.01"/></svg>'
SEARCH = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><circle cx="9" cy="9" r="5.5"/><path d="m13 13 4 4"/></svg>'
UP = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 14V4M6 8l4-4 4 4M4 16h12"/></svg>'
XI = '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 6 8 8M14 6l-8 8"/></svg>'
RACES_ACTIVE = "half, 10k or fun-run"

def phead():
    return f'''<div>{crumbs("City Half Marathon")}
      <div class="phead"><h1>Roster</h1>
        <p class="phead__lede">The runners who can find their photos. Each signs in with their own email, so no two runners share one.</p>
        <div class="phead__acts"><a class="btn btn--secondary btn--app" href="#add">Add a runner</a></div></div></div>'''

def steps(state):
    # state: "choose", "check-ok", "check-bad"
    names = [("Choose the CSV", "Up to 5 MB, 20,000 rows"), ("Check it", "Nothing is imported yet"), ("Import", "You confirm what changes")]
    cls = {"choose": ["is-now", "", ""], "check-ok": ["is-done", "is-done", "is-now"], "check-bad": ["is-done", "is-bad", ""], "done": ["is-done", "is-done", "is-done"], "discarded": ["is-done", "is-done", "is-off"]}[state]
    out = []
    for i, ((n, sub), c) in enumerate(zip(names, cls)):
        mark = CHECK.replace('class="ico"', 'class="ico"') if c == "is-done" else ("!" if c == "is-bad" else str(i + 1))
        cur = ' aria-current="step"' if c in ("is-now", "is-bad") else ""
        vh = {"is-done": " (done)", "is-bad": " (problems found)", "is-now": " (now)", "is-off": " (discarded)"}.get(c, "")
        out.append(f'<li class="{c}"{cur}><span class="ismark" aria-hidden="true">{mark}</span><strong>{n}<span class="visually-hidden">{vh}</span></strong><span>{sub}</span></li>')
    return f'<ol class="isteps" aria-label="Importing a roster">{"".join(out)}</ol>'

SPEC_BODY = f'''
        <table><thead><tr><th scope="col">Column</th><th scope="col">Needed</th><th scope="col">What goes in it</th></tr></thead><tbody>
          <tr><td><span class="col">bib</span><span class="aka">or bib_number, bib_no</span></td><td class="req">Required</td><td>Letters, digits and hyphens, up to 32</td></tr>
          <tr><td><span class="col">email</span><span class="aka">or email_address, registered_email</span></td><td class="req">Required</td><td>One per runner: it is how they sign in</td></tr>
          <tr><td><span class="col">status</span><span class="aka">or registration_status</span></td><td class="req">Required</td><td>active or withdrawn</td></tr>
          <tr><td><span class="col">display_name</span><span class="aka">or participant_name</span></td><td>Optional</td><td>Up to 200 characters</td></tr>
          <tr><td><span class="col">race_category</span><span class="aka">or category</span></td><td>Optional</td><td>Up to 120 characters. While the event has active races, one of their codes, in any case: {RACES_ACTIVE}</td></tr>
        </tbody></table>
        <p class="spec__stop">Any other column stops the file. Columns named registration_id, guardian_reference, voucher_code, purchase_voucher_code or starting with consent are ignored.</p>
        <p>A bib already on the roster updates that runner: email and status come from the file, a blank name or race keeps theirs, and a disputed runner keeps their status.</p>'''
SPEC = f'<aside class="spec" aria-labelledby="spec-t"><h3 id="spec-t">What the file needs</h3>{SPEC_BODY}</aside>'
SPEC_FOLD = f'<details class="addrun specfold"><summary>{PLUS}{MINUS}What the file needs</summary><div class="spec">{SPEC_BODY}</div></details>'

def import_choose():
    return f'''<section class="sec" id="import" aria-labelledby="imp-t">
      <div class="sec__head"><h2 id="imp-t">Import a CSV</h2><p>The whole file is checked first</p></div>
      <div class="imp"><div class="imp__main">
        {steps("choose")}
        <form class="drop" action="#" method="post">
          <label class="field"><span>Roster CSV file</span><input type="file" name="file" accept=".csv,text/csv" required></label>
          <button type="submit" class="btn btn--primary btn--app">Check file</button>
          <p class="drop__note">One row with a problem stops the whole file, and the check lists every problem so you can fix them all at once.</p>
        </form></div>
        {SPEC}
      </div></section>'''

def ledger(rows):
    lis = []
    for row in rows:
        n, what, then, warn = row[:4]
        sub = len(row) > 4 and row[4]
        c = ("is-warn" if warn and n else ("is-zero" if n == 0 else "")) + (" is-sub" if sub else "")
        lis.append(f'<li class="{c}"><span class="ledger__n">{n:,}</span><span class="ledger__what">{what}</span><span class="ledger__then">{then}</span></li>')
    return f'<ul class="ledger" aria-label="What importing this file does">{"".join(lis)}</ul>'

PREVIEW = [(2, "1001", "amna.r@example.invalid", "Amna Rashid", "half", "active"), (3, "1002", "bilal.k@example.invalid", "Bilal Khan", "half", "active"),
           (4, "1003", "c.mendes@example.invalid", None, "10k", "active"), (5, "1004", "dana.o@example.invalid", "Dana Okafor", "10k", "withdrawn"),
           (6, "1005", "ehsan.q@example.invalid", "Ehsan Qureshi", None, "active"), (7, "1006", "farah.n@example.invalid", "Farah Naqvi", "fun-run", "active")]

def preview_tbl():
    NG = '<span class="none">Not given</span>'
    rows = "".join(f'<tr><td>{r}</td><td>{b}</td><td>{e}</td><td>{n or NG}</td><td>{rc or NG}</td><td>{st}</td></tr>' for r, b, e, n, rc, st in PREVIEW)
    return f'''<div class="wrap"><table class="tbl preview"><caption>The first rows of the file</caption><thead><tr><th scope="col">Row</th><th scope="col">Bib</th><th scope="col">Email</th><th scope="col">Name</th><th scope="col">Race</th><th scope="col">Status</th></tr></thead><tbody>{rows}</tbody></table></div>'''

LEDGER_OK = ledger([(1240, "new runners", "Added to the roster. Active ones can sign in with their email.", False),
                 (86, "runners changed", "Already on the roster. Email and status come from the file; a blank name or race keeps theirs.", False),
                 (3, "of these change email", "Each is signed out, sign-in codes already sent stop working, their face search consent and enrolled face are cleared, and photos found by face are hidden until they enrol again.", True, True),
                 (2, "of these are withdrawn", "Active runners who can no longer sign in, and whose enrolled face stops working.", True, True),
                 (4, "already up to date", "On the roster and unchanged by the file.", False)])

def import_ok():
    return f'''<section class="sec" id="import" aria-labelledby="imp-t">
      <div class="sec__head"><h2 id="imp-t">Import a CSV</h2><p>Nothing has changed yet</p></div>
      <div class="imp imp--check"><div class="imp__main">
        {steps("check-ok")}
        <div class="checkhead"><h3>The file is ready: 1,330 rows accepted, none rejected</h3></div>
        {LEDGER_OK}
        {preview_tbl()}
        <form class="decide" action="#" method="post">
          <button type="submit" class="btn btn--primary btn--app" name="intent" value="commit">Import 1,330 rows</button>
          <button type="button" class="btn btn--plain">Discard</button>
          <p>Nothing has changed yet. If the roster changes before you import, check the file again.</p>
        </form>
        {SPEC_FOLD}</div>
      </div></section>'''

PROBS = [("Race is not an active race code", "51, 52, 53 and 37 more", f"Use one of the active race codes ({RACES_ACTIVE}), in any case, or leave race_category blank."),
         ("Email used twice in this file", "14, 215", "Each runner needs their own email."),
         ("Another runner on the roster has this email", "388", "Correct that runner’s email below, or give this row another one."),
         ("Status is not active or withdrawn", "902", "Write active or withdrawn."),
         ("Email is not a valid address", "902", "Check for spaces or a missing @."),
         ("No bib", "1207", "Every row needs a bib.")]

def import_bad():
    rows = "".join(f'<tr><td>{p}</td><td>{r}</td><td>{f}</td></tr>' for p, r, f in PROBS)
    allrows = [(14, "Email used twice in this file"), (51, "Race is not an active race code"), (52, "Race is not an active race code"), (53, "Race is not an active race code"), (215, "Email used twice in this file"), (388, "Another runner on the roster has this email"), (902, "Status is not active or withdrawn; email is not a valid address"), (1207, "No bib")]
    allrows = allrows[:6] + [(n, "Race is not an active race code") for n in (60, 61)] + allrows[6:]
    ar = "".join(f'<tr><td>{n}</td><td>{p}</td></tr>' for n, p in allrows)
    return f'''<section class="sec" id="import" aria-labelledby="imp-t">
      <div class="sec__head"><h2 id="imp-t">Import a CSV</h2><p>Nothing was imported</p></div>
      <div class="imp imp--check"><div class="imp__main">
        {steps("check-bad")}
        <div class="checkhead"><h3>45 rows have problems, so nothing was imported</h3><p>1,285 rows were fine. A row can have more than one problem.</p></div>
        <table class="probs"><caption class="visually-hidden">Problems in the file, grouped</caption><thead><tr><th scope="col">Problem</th><th scope="col">Rows</th><th scope="col">How to fix it</th></tr></thead><tbody>{rows}</tbody></table>
        <details class="addrun"><summary>{PLUS}{MINUS}Every row with a problem (45)</summary><p class="hint">The first 1,000 rows with problems are listed.</p><div class="wrap"><table class="tbl"><thead><tr><th scope="col" style="width: 6rem">Row</th><th scope="col">Problem</th></tr></thead><tbody>{ar}</tbody></table></div></details>
        <form class="drop" action="#" method="post">
          <label class="field"><span>The fixed CSV file</span><input type="file" name="file" accept=".csv,text/csv" required></label>
          <button type="submit" class="btn btn--primary btn--app">Check file</button>
        </form>
        {SPEC_FOLD}</div>
      </div></section>'''

RUNNERS = [("1001", "Amna Rashid", "amna.r@example.invalid", "half", "active"), ("1002", "Bilal Khan", "bilal.k@example.invalid", "half", "active"),
           ("1003", None, "c.mendes@example.invalid", "10k", "active"), ("1004", "Dana Okafor", "dana.o@example.invalid", "10k", "withdrawn"),
           ("1005", "Ehsan Qureshi", "ehsan.q@example.invalid", None, "active"), ("1006", "Farah Naqvi", "farah.n@example.invalid", "fun-run", "active"),
           ("1007", "Gul Mir", "gul.mir@example.invalid", "half", "active"), ("1008", "Hassan Ali", "hassan.a@example.invalid", "half", "active"),
           ("1009", "Iqra Siddiqui", "iqra.s@example.invalid", "10k", "disputed"), ("1010", "Junaid Shah", "junaid.s@example.invalid", "half", "active"),
           ("1011", "Khadija Malik", "khadija.m@example.invalid", "10k", "active"), ("1012", "Luis Ortega", "luis.o@example.invalid", "half", "active"),
           ("1013", "Maha Javed", "maha.j@example.invalid", "fun-run", "active"), ("1014", None, "n.osei@example.invalid", "10k", "active"),
           ("1015", "Omar Farooq", "omar.f@example.invalid", "half", "withdrawn"), ("1016", "Parisa Rahimi", "parisa.r@example.invalid", "half", "active"),
           ("1017", "Qasim Raza", "qasim.r@example.invalid", "10k", "active"), ("1018", "Rabia Anwar", "rabia.a@example.invalid", "half", "active"),
           ("1019", "Saad Iqbal", "saad.i@example.invalid", None, "active"), ("1020", "Tooba Hassan", "tooba.h@example.invalid", "fun-run", "active")]

def panel_runner(bib, name, email, race, st):
    stt = {"active": "Active", "withdrawn": "Withdrawn", "disputed": "Disputed"}[st]
    return f'''<aside class="rpanel" id="runner-panel" aria-labelledby="rp-t">
          <div class="rpanel__head"><div><h3 id="rp-t" class="rpanel__bib">Bib {bib}</h3><p>{name or "No name"}</p></div>
            <a class="btn btn--plain btn--icon" href="#" aria-label="Close the runner’s details">{XI}</a></div>
          <dl class="rpanel__facts"><div><dt>Email</dt><dd>{email}</dd></div><div><dt>Race</dt><dd>{race or "No race"}</dd></div><div><dt>Status</dt><dd>{stt}</dd></div></dl>
          <form class="rpanel__part" action="#" method="post"><h4>Correct the email</h4>
            <p>Correcting it signs the runner out, stops sign-in codes already sent, clears their face search consent and enrolled face, and hides photos found by face until they enrol again.</p>
            <label class="field"><span>New email for bib {bib}</span><input type="email" name="email" required maxlength="320" autocomplete="off"></label>
            <div><button type="submit" class="btn btn--secondary btn--sm">Save email</button></div>
          </form>
          <form class="rpanel__part" action="#" method="post"><h4>Clear the enrolled face</h4>
            <p>Only when the runner asks. Their selfie face stops working for face search and is deleted by the cleanup job, and they can enrol a new one. Their consent and the photos already found stay.</p>
            <div><button type="submit" class="btn btn--plain btn--danger">Clear enrolled face<span class="visually-hidden"> for bib {bib}</span></button></div>
          </form>
        </aside>'''

def runner_rows(rows, open_bib=None, new_bib=None):
    out = []
    for bib, name, email, race, st in rows:
        cls = []
        if st in ("withdrawn", "deleted"): cls.append("is-off")
        if bib == open_bib: cls.append("is-sel")
        if bib == new_bib: cls.append("is-new")
        c = f' class="{" ".join(cls)}"' if cls else ""
        nm = name if name else '<span class="none">No name</span>'
        rc = f'<span class="tag tag--race">{race}</span>' if race else '<span class="none">No race</span>'
        stt = {"active": "Active", "withdrawn": '<span class="tag tag--off2">Withdrawn</span>', "deleted": '<span class="tag tag--off2">Deleted</span>', "disputed": '<span class="tag tag--warn2">Disputed</span>'}[st]
        if st == "deleted":
            act = '<span class="none">No changes</span>'
        else:
            exp = "true" if bib == open_bib else "false"
            act = f'<button type="button" class="btn btn--plain btn--row" aria-expanded="{exp}" aria-controls="runner-panel">Manage<span class="visually-hidden"> bib {bib}</span></button>'
        out.append(f'<tr{c}><td class="bib">{bib}</td><td>{nm}</td><td>{email}</td><td>{rc}</td><td>{stt}</td><td>{act}</td></tr>')
    return "".join(out)

HEADS = '<tr><th scope="col">Bib</th><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Race</th><th scope="col">Status</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr>'

def runners_split(rows, open_bib=None, new_bib=None):
    # the visible heads sit above the scroll pane; the table keeps its own heads for screen readers
    return f'''<div class="runhead" aria-hidden="true"><table class="tbl runners"><thead>{HEADS}</thead></table></div>
        <div class="runlist" role="region" aria-label="Runners on this page; scroll to see them all" tabindex="0"><table class="tbl runners"><caption class="visually-hidden">Runners on the roster, by bib</caption><thead class="srhead">{HEADS}</thead><tbody>{runner_rows(rows, open_bib, new_bib)}</tbody></table></div>'''

def runners_tbl(rows, open_bib=None, new_bib=None):
    return f'''<div class="wrap"><table class="tbl runners"><caption class="visually-hidden">Runners on the roster, by bib</caption><thead><tr><th scope="col">Bib</th><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Race</th><th scope="col">Status</th><th scope="col"><span class="visually-hidden">Actions</span></th></tr></thead><tbody>{runner_rows(rows, open_bib, new_bib)}</tbody></table></div>'''

def addrun(opened=False):
    return f'''<details class="addrun" id="add"{" open" if opened else ""}><summary>{PLUS}{MINUS}Add a runner</summary>
          <form action="#" method="post">
            <p>For a runner missing from the roster. The same checks as a CSV row apply; a bib already on the roster is refused.</p>
            <div class="frow frow--end">
              <label class="field field--n"><span>Bib</span><input name="bibNumber" required maxlength="32" pattern="[A-Za-z0-9][A-Za-z0-9\-]{{0,31}}" autocomplete="off"></label>
              <label class="field"><span>Email</span><input type="email" name="email" required maxlength="320" autocomplete="off"></label>
              <label class="field"><span>Name (optional)</span><input name="displayName" maxlength="200" autocomplete="off"></label>
              <label class="field field--n"><span>Race (optional)</span><input name="raceCategory" maxlength="120" autocomplete="off" placeholder="half"></label>
              <label class="field field--n"><span>Status</span><select name="status"><option value="active" selected>Active</option><option value="withdrawn">Withdrawn</option></select></label>
              <button type="submit" class="btn btn--secondary btn--sm">Add runner</button>
            </div>
          </form></details>'''

PAGER2 = '<div class="pager"><span>Bibs 1101 to 1200, 100 a page, in bib order</span><span class="pager__btns"><a class="btn btn--plain" href="#">First page</a><a class="btn btn--plain" href="#">Next page</a></span></div>'

def runlist(rows, open_bib=None, new_bib=None):
    pan = ""
    if open_bib:
        r = next(x for x in rows if x[0] == open_bib)
        pan = panel_runner(*r)
    cls = "runwrap runwrap--open" if open_bib else "runwrap"
    return f'''<div class="{cls}">
        <div class="runcol">{runners_split(rows, open_bib, new_bib)}</div>
        {pan}
      </div>'''

def runners_sec(rows, open_bib=None, q="", pager=True, opened_add=False, count="2,340 runners", new_bib=None):
    clear = '<a class="btn btn--plain" href="#">Clear search</a>' if q else ""
    pg = '<div class="pager"><span>Bibs 1001 to 1100: 100 runners on this page, in bib order. The list scrolls.</span><span class="pager__btns"><a class="btn btn--plain" href="#">Next page</a></span></div>' if pager else ""
    return f'''<section class="sec" aria-labelledby="run-t">
      <div class="sec__head"><h2 id="run-t">Runners</h2><p>{count}</p></div>
      <form class="tools" action="#" method="get" role="search">
        <label class="search2"><span>Search by bib, name or email</span><input type="search" name="q" maxlength="100" autocomplete="off" value="{q}">{SEARCH}</label>
        <button type="submit" class="btn btn--secondary btn--sm">Search</button>{clear}
      </form>
      {addrun(opened_add)}
      {pg}
      {runlist(rows, open_bib, new_bib)}
    </section>'''

def shell(main, title, desc, fname):
    body = f'''<body class="app">
<a class="skip" href="#main">Skip to content</a>
{side("live", "City Half Marathon", "13 Dec 2026", "Liberty Market, Lahore")}
<main class="main" id="main">
  <div class="main__inner">
    {main}
  </div>
</main>
</body>'''
    open(D + "\\" + fname, "w", encoding="utf-8").write(page4(title, desc, body))

shell(f'''{phead()}
    {import_choose()}
    {runners_sec(RUNNERS, open_bib="1007")}''', "Roster, City Half Marathon · fotosho", "The fotosho staff roster page: importing a CSV and finding and fixing runners.", "roster.html")

shell(f'''{phead()}
    <p class="flash" role="status">File validated. Review the preview, then import or discard.</p>
    {import_ok()}
    {runners_sec(RUNNERS[:5])}''', "Roster import check, City Half Marathon · fotosho", "The roster import check: what importing the file will do.", "roster-check.html")

shell(f'''{phead()}
    <p class="flash flash--bad" role="alert">The file has errors. Nothing was imported; see the report below.</p>
    {import_bad()}
    {runners_sec(RUNNERS[:5])}''', "Roster import problems, City Half Marathon · fotosho", "The roster import check with problems, grouped.", "roster-failed.html")

# ---------------- states
def st(label, inner, cls="state", wide=False):
    w = " flow__step--wide" if wide else ""
    return f'<div class="flow__step{w}"><p>{label}</p><div class="{cls}">{inner}</div></div>'
sk = '<div class="sk sk--head"><span></span><span></span></div><div class="sk"><span></span></div><div class="sk sk--panels"><span></span><span></span></div><p class="visually-hidden" role="status">Loading the roster</p>'
def dlg(i, title, items, lead, ok, okcls="btn--secondary"):
    lis = "".join(f"<li>{x}</li>" for x in items)
    ul = f"<ul>{lis}</ul>" if items else ""
    return f'<div class="dialog" role="dialog" aria-labelledby="dl{i}" aria-modal="true"><h2 id="dl{i}">{title}</h2><p>{lead}</p>{ul}<div class="dialog__acts"><button type="button" class="btn btn--plain">Cancel</button><button type="button" class="btn {okcls} btn--app">{ok}</button></div></div>'
CODES = [("file.encoding", "The file is not UTF-8 text", "Save it as CSV UTF-8 and check it again."),
         ("file.malformed", "The file is not a readable CSV", "Save it again as CSV and check it again."),
         ("file.empty", "The file is empty", "Choose the file with your runners in it."),
         ("file.unknown_column", "A column name is not one we know", "Remove or rename it; see What the file needs."),
         ("file.duplicate_column", "A column appears twice", "Keep one of them."),
         ("file.missing_column", "A required column is missing", "The file needs bib, email and status columns."),
         ("file.no_rows", "The file has no runners", "Add a row for each runner under the headings."),
         ("file.too_many_rows", "More than 20,000 rows", "Split it into smaller files."),
         ("file too large (web check)", "The file is over 5 MB", "Split it into smaller files."),
         ("row.malformed", "The row has the wrong number of cells", "Check for stray commas or quotes."),
         ("event_id.mismatch", "The row is for another event", "Remove the row or fix its event_id."),
         ("bib_number.missing", "No bib", "Every row needs a bib."),
         ("bib_number.invalid", "The bib has characters we don’t accept", "Letters, digits and hyphens, up to 32."),
         ("bib_number.duplicate_in_file", "Bib used twice in this file", "Each runner needs their own bib."),
         ("bib_number.deleted_in_event", "That runner was deleted for privacy", "Their bib can’t be imported again."),
         ("email.missing", "No email", "Every runner signs in with their email."),
         ("email.invalid", "Email is not a valid address", "Check for spaces or a missing @."),
         ("email.duplicate_in_file", "Email used twice in this file", "Each runner needs their own email."),
         ("email.exists_in_event", "Another runner on the roster has this email", "Correct that runner’s email, or give this row another one."),
         ("status.missing", "No status", "Write active or withdrawn."),
         ("status.invalid", "Status is not active or withdrawn", "Write active or withdrawn."),
         ("display_name.too_long", "Name over 200 characters", "Shorten it."),
         ("race_category.too_long", "Race over 120 characters", "Shorten it."),
         ("race_category.unknown", "Race is not an active race code", "Use an active race code, or leave it blank.")]
CODES_TBL = '<table class="probs codes"><thead><tr><th scope="col">Code</th><th scope="col">Problem</th><th scope="col">How to fix it</th></tr></thead><tbody>' + "".join(f'<tr><td><span class="col">{c}</span></td><td>{p}</td><td>{f}</td></tr>' for c, p, f in CODES) + '</tbody></table>'
states = [
    st("Loading", sk),
    st("No runners yet", '<h2>No runners yet</h2><p>Import a roster CSV or add a runner above to add this event’s registered runners.</p>'),
    st("No runners match", '<form class="tools" action="#" role="search"><label class="search2"><span>Search by bib, name or email</span><input type="search" name="q" value="zara">' + SEARCH + '</label></form><h2>No runners match</h2><p>Try part of the bib, name or email, or clear the search.</p>'),
    st("Search results, one page", '<div class="wrap">' + runners_tbl([("1002", "Bilal Khan", "bilal.k@example.invalid", "half", "active"), ("2214", "Bilal Ahmed", "b.ahmed@example.invalid", "10k", "active")]) + '</div><a class="btn btn--plain" href="#">Clear search</a>'),
    st("Runner added: shown by bib", '<p class="flash" role="status">Runner added to the roster.</p>' + runners_tbl([("1450", "Kiran Yousaf", "kiran.y@example.invalid", "10k", "active")], new_bib="1450")),
    st("Bib or email already on the roster", '<p class="flash flash--bad" role="alert">That bib or email is already on the roster. Each runner needs their own email. Search for it below to correct the email, or re-import the CSV to update that runner.</p>'),
    st("Import, confirm (email changes or withdrawals)", dlg(1, "Import this file?", ["3 runners’ emails change: each is signed out, sign-in codes already sent stop working, their face search consent and enrolled face are cleared, and photos found by face are hidden until they enrol again.", "2 active runners are withdrawn: they can no longer sign in and their enrolled face stops working."], "1,240 new runners, 86 changed. Of those changed:", "Import 1,330 rows", "btn--primary")),
    st("Discard, confirm", dlg(2, "Discard this file?", [], "Nothing from it will be imported.", "Discard")),
    st("After importing: the check stays as the record", '<div class="sec" style="width: 100%">' + steps("done") + '<div class="checkhead"><h3>Imported: 1,330 rows</h3></div><p>Check another file to change the roster again.</p></div>'),
    st("After discarding (the API marks it failed; show it as discarded)", '<div class="sec" style="width: 100%">' + steps("discarded") + '<div class="checkhead"><h3>Discarded: nothing from this file was imported</h3></div></div>'),
    st("Imported or discarded", '<p class="flash" role="status">Roster imported. New runners were added and runners already on the roster were updated.</p><p class="flash" role="status">Import discarded.</p>'),
    st("The roster changed since the check: the check runs again", '<p class="flash flash--bad" role="alert">This file was not imported: it was already finished, or the roster changed since the check. Review the check below again before importing.</p><div class="wrap">' + ledger([(1238, "new runners", "Added to the roster.", False), (88, "runners changed", "Counted again against the roster as it is now.", False), (3, "of these change email", "Signed out, codes stop working, face data cleared.", True, True)]) + '</div>'),
    st("Too many changes for one import", '<p class="alert" role="alert">' + ALERT + '<span>This file changes the email or status of more than 1,000 runners already on the roster, which is more than one import may do. Discard it and split it into smaller files.</span></p><div class="decide" style="width: 100%"><button type="button" class="btn btn--plain">Discard</button></div>'),
    st("A problem with the whole file", '<div class="checkhead"><h3>The file could not be read, so nothing was imported</h3></div><table class="probs"><thead><tr><th scope="col">Problem</th><th scope="col">How to fix it</th></tr></thead><tbody><tr><td>The file is not UTF-8 text</td><td>Save it as CSV UTF-8 and check it again.</td></tr><tr><td>A required column is missing</td><td>The file needs bib, email and status columns.</td></tr></tbody></table>'),
    st("Correct email, confirm", dlg(3, "Correct this email?", ["The runner is signed out, and any sign-in codes already sent stop working.", "Their face search consent and enrolled face are cleared.", "Photos found by face are hidden until the runner enrols again."], "New email: gul.m@example.invalid", "Save email")),
    st("Clear enrolled face, confirm", dlg(4, "Clear this runner’s enrolled face?", [], "Do this only when the runner asks. Their selfie face stops working for face search and is deleted by the cleanup job, and they can enrol a new one; their consent and photos already found stay.", "Clear enrolled face", "btn--plain btn--danger")),
    st("After a correction or clearing", '<p class="flash" role="status">Email corrected. The runner’s open sign-in codes were cancelled and they were signed out; new codes go to the corrected email. Any face search consent and enrolled face were cleared, and photos found by face are hidden until the runner enrols again.</p><p class="flash" role="status">Enrolled face cleared. It no longer works for face search, the cleanup job deletes the stored face, and the runner can enrol a new selfie. Their consent and photos already found stay.</p><p class="flash" role="status">This runner has no enrolled face to clear. Nothing changed.</p>'),
    st("Adding a runner", '<div class="wrap">' + addrun(True) + '</div>'),
    st("A later page", '<div class="wrap">' + PAGER2 + '</div>'),
    st("Withdrawn, disputed and privacy-deleted runners", runners_tbl([("1004", "Dana Okafor", "dana.o@example.invalid", "10k", "withdrawn"), ("1009", "Iqra Siddiqui", "iqra.s@example.invalid", "10k", "disputed"), ("1188", '<span class="none">Not shown</span>', '<span class="none">Not shown</span>', None, "deleted")]) + '<p>A withdrawn runner can’t sign in. A disputed runner keeps that status through imports. A privacy-deleted runner’s bib can’t be imported again.</p>'),
    st("Problem wording for every code (raw code shown when a code is new)", CODES_TBL, wide=True),
    st("A runner opened, on a narrow screen: the details come under the list", runlist(RUNNERS[5:8], open_bib="1007"), wide=False),
]
sbody = f'''<body>
<main class="flow" id="main">
  <h1>Roster, every state</h1>
  <p>Loading, an empty roster, searching, adding a runner, the import confirmations and outcomes, too many changes, a file that can’t be read, correcting an email, clearing a face, and withdrawn and deleted runners. Wording from the app.</p>
  <div class="flow__grid">
    {"".join(states)}
  </div>
</main>
</body>'''
open(D + r"\roster-states.html", "w", encoding="utf-8").write(page4("Roster states · fotosho", "Every state of the fotosho roster page.", sbody))
print("ok")
