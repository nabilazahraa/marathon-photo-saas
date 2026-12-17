import sys
SRC = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\gen_pixels.py"
OUT = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\fotosho-logo\project\EventPage.dc.html"
src = open(SRC, encoding="utf-8").read()
head = src.split("page = f'''")[0].replace("OUT = ", "_HOME = ", 1)
exec(head)

def tile(cls, label, time, state="match", extra=""):
    if state == "indexing":
        return f'''<figure class="{cls}" style="margin: 0; position: relative; aspect-ratio: 3 / 2; border-radius: 4px; overflow: hidden; background-color: {INK9}" aria-label="Photo still being indexed">
<div style="position: absolute; left: 10px; bottom: 10px; padding: 4px 8px; border-radius: 3px; background: {INK9}E6">{mono("indexing ▓▓▓▓░░░░", LIME, 11)}</div></figure>'''
    if state == "hidden":
        return f'''<figure style="margin: 0; position: relative; aspect-ratio: 3 / 2; border-radius: 4px; overflow: hidden; border: 1px dashed {INK3}; background: repeating-linear-gradient(45deg, {SURF} 0 8px, #fff 8px 16px); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px">
{mono("[ hidden by you ]", MUTED, 12)}<button type="button" style="min-height: 32px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: 600 12px {MONO}; cursor: pointer">show_again</button></figure>'''
    sel = state == "selected"
    ring = f"outline: 4px solid {LIME}; outline-offset: -4px;" if sel else ""
    check = (f'<span aria-hidden="true" style="position: absolute; right: 10px; top: 10px; display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; border-radius: 3px; background: {LIME}; color: {INK}; font: 700 14px {MONO}">✓</span>'
             if sel else
             f'<span aria-hidden="true" style="position: absolute; right: 10px; top: 10px; width: 24px; height: 24px; border-radius: 3px; border: 2px solid #fff; background: {INK9}66"></span>')
    return f'''<figure class="{cls}" role="img" aria-label="{label} at {time}{', selected' if sel else ''}" style="margin: 0; position: relative; aspect-ratio: 3 / 2; border-radius: 4px; overflow: hidden; {ring}{extra}">
{check}<figcaption style="position: absolute; left: 10px; bottom: 10px; display: flex; gap: 8px; align-items: center; padding: 4px 8px; border-radius: 3px; background: {INK9}E6">{mono(label, "#fff", 11)}{mono(time, INK3, 11)}</figcaption></figure>'''

def point(name, count, km, active=False):
    bg = LIME if active else "#fff"
    return f'''<li style="display: flex; flex-direction: column; align-items: center; gap: 6px; position: relative; z-index: 1">
<span style="display: inline-flex; align-items: center; justify-content: center; width: 52px; height: 52px; border-radius: 4px; background: {bg}; border: 2px solid {INK}">{dm(str(count), 3, 1, INK, None, f"{count} photos")}</span>
{mono(name, INK, 12)}{mono(km, MUTED, 11)}</li>'''

page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Fotosho event page, City Half Marathon</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Urbanist:ital,wght@1,800&family=Outfit:wght@500;600;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500;700&display=swap" rel="stylesheet">
<style>
body{{margin:0}}
a{{color:{LIME7}}}a:hover{{color:{LIME8}}}
.dotgrid{{background-color:{INK};background-image:radial-gradient({INK3}55 1.2px,transparent 1.3px);background-size:14px 14px}}
.dotgrid-light{{background-color:{SURF};background-image:radial-gradient({INK3}66 1.1px,transparent 1.2px);background-size:14px 14px}}
.pxrow{{background:repeating-linear-gradient(90deg,{LIME} 0 8px,transparent 8px 12px)}}
.cover-mosaic{{background:url({STRIDE_M}) center/cover no-repeat}}
.cover-photo{{background:url({STRIDE}) center/cover no-repeat;-webkit-mask-image:linear-gradient(90deg,transparent 0%,#000 60%);mask-image:linear-gradient(90deg,transparent 0%,#000 60%)}}
.t1{{background:url({LONDON}) 30% 40%/cover no-repeat}}
.t2{{background:url({LONDON}) 75% 45%/220% no-repeat}}
.t3{{background:url({PARIS}) 60% 35%/cover no-repeat}}
.t4{{background:url({SEINE}) center 70%/cover no-repeat}}
.t5{{background:url({CHICAGO}) center 60%/cover no-repeat}}
.t6{{background:url({PARIS}) 55% 30%/190% no-repeat}}
.t7{{background:url({LONDON}) 15% 50%/240% no-repeat}}
.t8{{background:url({SEINE}) 30% 60%/200% no-repeat}}
.t9{{background:url({CHICAGO}) 70% 55%/210% no-repeat}}
.t10{{background:url({LONDON_M}) 40% 40%/cover no-repeat}}
.t11{{background:url({PARIS_M}) center/cover no-repeat}}
.course{{background:repeating-linear-gradient(90deg,{INK} 0 10px,transparent 10px 16px)}}
</style>
</helmet>
<div style="min-height: 100vh; background: {SURF}; color: {TEXT}; font-family: Inter, system-ui, sans-serif; font-size: 15px; line-height: 1.55">

<header style="background: {INK9}; color: #F2F2F8; border-bottom: 1px solid {INK7}">
<div style="max-width: 1240px; margin: 0 auto; padding: 0 24px; min-height: 64px; display: flex; align-items: center; gap: 28px; flex-wrap: wrap">
{lockup("#fff", LIME, 23, 30)}
<nav aria-label="Breadcrumb" style="font: 500 12px {MONO}; color: {INK3}"><a href="#top" style="color: {INK3}; text-decoration: none">/events</a> / <span style="color: #fff" aria-current="page">city-half-2027</span></nav>
<nav aria-label="Main" style="margin-left: auto; display: flex; gap: 22px; flex-wrap: wrap; font: 500 13px {MONO}"><a href="#top" style="color: #C0BFDC; text-decoration: none">/find</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/organizers</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/about</a></nav>
<a href="#top" style="display: inline-flex; align-items: center; min-height: 40px; padding: 0 16px; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">sign in</a>
</div>
</header>

<section aria-labelledby="event-title" class="dotgrid" style="color: #F2F2F8">
<div style="max-width: 1240px; margin: 0 auto; padding: 0 24px; display: flex; flex-wrap: wrap; align-items: stretch">
<div style="flex: 1 1 460px; min-width: 0; display: flex; flex-direction: column; justify-content: center; gap: 20px; padding: 56px 40px 56px 0">
<p style="margin: 0">{mono("[ EVENT · HOSTED BY CITY RUNS ]", LIME, 12)}</p>
<h1 id="event-title" style="margin: 0; font: 700 54px/1.04 Outfit, sans-serif; letter-spacing: -1.3px; color: #fff">City Half<br>Marathon <span style="font-family: Georgia, 'Times New Roman', serif; font-weight: 400; font-style: italic">2027.</span></h1>
<dl style="margin: 0; display: grid; grid-template-columns: repeat(3, minmax(0, auto)); justify-content: start; gap: 6px 32px">
<div><dt>{mono("date", INK3, 11)}</dt><dd style="margin: 0">{mono("2027-03-14 · 07:30", "#fff", 14)}</dd></div>
<div><dt>{mono("distance", INK3, 11)}</dt><dd style="margin: 0">{mono("21.1 km", "#fff", 14)}</dd></div>
<div><dt>{mono("course", INK3, 11)}</dt><dd style="margin: 0">{mono("Tower Bridge → riverside", "#fff", 14)}</dd></div>
</dl>
<div style="display: flex; gap: 10px; flex-wrap: wrap">{mono("[ gallery open ]", LIME, 12)}{mono("closes 2027-06-12", INK3, 12)}{mono("bib + selfie search", INK3, 12)}</div>
</div>
<div style="flex: 1 1 520px; min-width: 0; position: relative; min-height: 400px">
<div style="position: absolute; inset: 24px 0; border-radius: 4px; overflow: hidden; background: {INK9}">
<div class="cover-mosaic" aria-hidden="true" style="position: absolute; inset: 0"></div>
<div class="cover-photo" role="img" aria-label="A runner in mid-stride on a dark road between lane lines, in black and white, resolving from a pixel mosaic" style="position: absolute; inset: 0"></div>
{bracket(180, "44%", "-3%")}
<div style="position: absolute; left: 16px; bottom: 16px; display: flex; align-items: center; gap: 14px; padding: 12px 14px; border-radius: 4px; background: {INK9}F2">{dm("12480", 4, 1, LIME, INK7, "12,480")}<div style="display: flex; flex-direction: column">{mono("photos in this gallery", "#fff", 12)}{mono("4 photographers · 5 course points", INK3, 11)}</div></div>
</div>
</div>
</div>
<div class="pxrow" aria-hidden="true" style="height: 8px"></div>
</section>

<section aria-label="Find your photos in this event" style="background: #fff; border-bottom: 1px solid {LINE}">
<div style="max-width: 1240px; margin: 0 auto; padding: 24px; display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-end">
<form action="#gallery" method="get" role="search" aria-label="Search this event by bib" style="display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; flex: 1 1 520px">
<label style="display: flex; flex-direction: column; gap: 4px; flex: 0 1 200px; min-width: 0">{mono("bib_number", MUTED, 11)}<input type="text" name="bib" value="29604" inputmode="numeric" style="min-height: 44px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; font: 700 18px {MONO}; color: {TEXT}; background: {SURF}"></label>
<button type="submit" style="min-height: 44px; padding: 0 18px; border: 0; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; cursor: pointer">find_my_photos -&gt;</button>
<span style="font: 500 12px {MONO}; color: {MUTED}; align-self: center">or</span>
<button type="button" style="min-height: 44px; padding: 0 16px; border: 1px solid {INK}; border-radius: 4px; background: #fff; color: {INK}; font: 600 13px {MONO}; cursor: pointer">search_with_selfie</button>
</form>
<p style="margin: 0; flex: 1 1 300px; font-size: 13px; color: {MUTED}">Selfies are deleted within 24 hours. This event's face data is removed when the gallery closes on 12 June 2027.</p>
</div>
</section>

<section id="gallery" aria-labelledby="gallery-title" class="dotgrid-light">
<div style="max-width: 1240px; margin: 0 auto; padding: 44px 24px 40px; display: flex; flex-direction: column; gap: 20px">
<div style="display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 20px">
<div style="display: flex; align-items: center; gap: 18px">
<span style="display: inline-flex; padding: 10px 12px; border-radius: 4px; background: {INK9}">{dm("29604", 5, 1, LIME, INK7, "bib 29604")}</span>
<div><p style="margin: 0 0 2px">{mono("// YOUR PHOTOS · BIB 29604", LIME7, 12)}</p><h2 id="gallery-title" style="margin: 0; font: 700 34px/1.1 Outfit, sans-serif; letter-spacing: -0.7px; color: {INK}">14 photos found. <span style="font-family: Georgia, 'Times New Roman', serif; font-weight: 400; font-style: italic">All yours.</span></h2></div>
</div>
<div role="tablist" aria-label="Filter by course point" style="display: flex; flex-wrap: wrap; gap: 6px; font: 600 12px {MONO}">
<button role="tab" aria-selected="true" style="min-height: 36px; padding: 0 12px; border: 0; border-radius: 4px; background: {INK}; color: #fff; font: inherit">all 14</button>
<button role="tab" aria-selected="false" style="min-height: 36px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">start 2</button>
<button role="tab" aria-selected="false" style="min-height: 36px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">bridge 5</button>
<button role="tab" aria-selected="false" style="min-height: 36px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">riverside 1</button>
<button role="tab" aria-selected="false" style="min-height: 36px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">km10 3</button>
<button role="tab" aria-selected="false" style="min-height: 36px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">finish 3</button>
</div>
</div>
<div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px">
{tile("t1", "start", "07:31", "selected")}
{tile("t2", "bridge", "07:48")}
{tile("t3", "finish", "09:12", "selected")}
{tile("t4", "riverside", "08:20")}
{tile("t5", "start", "07:30")}
{tile("t6", "finish", "09:13", "selected")}
{tile("t7", "bridge", "07:49")}
{tile("t8", "km10", "08:24", "hidden")}
{tile("t9", "km10", "08:26")}
{tile("t10", "", "", "indexing")}
{tile("t11", "", "", "indexing")}
{tile("t2", "bridge", "07:50")}
</div>
<div style="position: sticky; bottom: 16px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 14px; padding: 14px 16px; border-radius: 4px; background: {INK9}; color: #fff">
<div style="display: flex; align-items: center; gap: 14px">{dm("3", 4, 1, LIME, INK7, "3")}<div style="display: flex; flex-direction: column">{mono("photos selected", "#fff", 12)}{mono("full size · no watermark · yours to keep", INK3, 11)}</div></div>
<div style="display: flex; gap: 10px; flex-wrap: wrap"><button type="button" style="min-height: 44px; padding: 0 16px; border: 1px solid {INK3}; border-radius: 4px; background: transparent; color: #fff; font: 600 13px {MONO}; cursor: pointer">select_all 14</button><button type="button" style="min-height: 44px; padding: 0 18px; border: 0; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; cursor: pointer">buy_selected -&gt;</button></div>
</div>
<p style="margin: 0; font-size: 13px; color: {MUTED}">Two photos are still being indexed and will come into focus when they are ready. Hide any photo you do not want shown, no approval needed.</p>
</div>
</section>

<section aria-labelledby="course-title" style="background: #fff; border-top: 1px solid {LINE}; border-bottom: 1px solid {LINE}">
<div style="max-width: 1240px; margin: 0 auto; padding: 44px 24px; display: flex; flex-direction: column; gap: 24px">
<div><p style="margin: 0 0 4px">{mono("// ON THE COURSE", LIME7, 12)}</p><h2 id="course-title" style="margin: 0; font: 700 28px/1.15 Outfit, sans-serif; letter-spacing: -0.5px; color: {INK}">Where the cameras caught you</h2></div>
<div style="position: relative">
<div class="course" aria-hidden="true" style="position: absolute; left: 6%; right: 6%; top: 25px; height: 3px"></div>
<ol style="margin: 0; padding: 0; list-style: none; display: flex; justify-content: space-between">
{point("start", 2, "km 0")}
{point("bridge", 5, "km 2", True)}
{point("riverside", 1, "km 6")}
{point("km10", 3, "km 10")}
{point("finish", 3, "km 21.1")}
</ol>
</div>
</div>
</section>

<section aria-labelledby="org-title">
<div style="max-width: 1240px; margin: 0 auto; padding: 44px 24px">
<div style="display: flex; flex-wrap: wrap; align-items: center; gap: 28px; padding: 28px; border-radius: 4px; background: {INK1}; border-left: 8px solid {INK}">
<span aria-hidden="true" style="flex: none; display: inline-flex; align-items: center; justify-content: center; width: 72px; height: 72px; border-radius: 4px; background: {INK}; color: #fff; font: 700 18px {MONO}">CR</span>
<div style="flex: 1 1 380px; min-width: 0"><p style="margin: 0 0 4px">{mono("// HOSTED BY", LIME7, 12)}</p><h2 id="org-title" style="margin: 0 0 6px; font: 700 24px/1.15 Outfit, sans-serif; letter-spacing: -0.4px; color: {INK}">City Runs</h2><p style="margin: 0; font-size: 15px; color: {MUTED}">Organizer of the City Half Marathon. Questions about the race, results or your entry go to the organizer. Questions about photos go to fotosho.</p></div>
<div style="display: flex; gap: 10px; flex-wrap: wrap"><a href="#top" style="display: inline-flex; align-items: center; min-height: 44px; padding: 0 16px; border-radius: 4px; border: 1px solid {INK}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">contact_organizer</a><a href="#top" style="display: inline-flex; align-items: center; min-height: 44px; padding: 0 16px; border-radius: 4px; background: {INK}; color: #fff; font: 600 13px {MONO}; text-decoration: none">more_events -&gt;</a></div>
</div>
</div>
</section>

<footer style="background: {INK9}; color: #C0BFDC">
<div class="pxrow" aria-hidden="true" style="height: 8px"></div>
<div style="max-width: 1240px; margin: 0 auto; padding: 32px 24px 26px; display: flex; flex-direction: column; gap: 20px">
<div style="display: flex; flex-wrap: wrap; align-items: center; gap: 24px">
<div style="display: flex; align-items: center; gap: 14px">{pixmark(32)}{lockup("#fff", LIME, 19, 26)}</div>
<nav aria-label="Footer" style="margin-left: auto; display: flex; flex-wrap: wrap; gap: 18px; font: 500 13px {MONO}"><a href="#top" style="color: #C0BFDC; text-decoration: none">/about</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/organizers</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/contact</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/privacy</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/terms</a></nav>
</div>
<div style="display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; padding-top: 16px; border-top: 1px dashed {INK7}; font-size: 12px; color: {INK3}">
<span>© 2026 fotosho.</span>
<span style="max-width: 760px">Mock photos, to be replaced with fotosho event photos: hero runner is a stock photo, to be licensed before launch; 2021 London Marathon by DanHuddleston (CC BY-SA 4.0); Runners along the Seine, 2007 Paris Marathon by gadl (CC BY-SA 2.0); Chicago 2005 marathon start by Richard Smith (CC BY 2.0); David Bizet, Marathon de Paris 2014 by Marie-Lan Nguyen (CC BY 3.0), all via Wikimedia Commons.</span>
</div>
</div>
</footer>

</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{{"$preview":{{"width":1440,"height":HEIGHT}}}}'>
class Component extends DCLogic {{
  renderVals() {{ return {{}}; }}
}}
</script>
</body>
</html>
'''
h = sys.argv[1] if len(sys.argv) > 1 else "2400"
page = page.replace("HEIGHT", h)
open(OUT, "w", encoding="utf-8").write(page)
# local preview with local files
P = r"<design-scratchpad>/photos/"
loc = page
for blob, f in [(LONDON_M, "out/london-mosaic-72.png"), (PARIS_M, "out/paris-bizet-mosaic-56.png"), (LONDON, "london.jpg"), (PARIS, "paris-bizet.jpg"), (SEINE, "paris-seine.jpg"), (CHICAGO, "chicago-start.jpg"), (STRIDE_M, "../stock/out/stride-road-mosaic-60.png"), (STRIDE, "../stock/stride-road.jpg")]:
    loc = loc.replace(blob, "file:///" + P + f)
loc = loc.replace('<script src="./support.js"></script>', "")
open(r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\event_preview.html", "w", encoding="utf-8").write(loc)
print(len(page))
