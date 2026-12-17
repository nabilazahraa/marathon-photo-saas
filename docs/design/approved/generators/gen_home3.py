import sys
S = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad"
OUT = S + r"\fotosho-logo\project\Homepage3.dc.html"
src = open(S + r"\gen_pixels.py", encoding="utf-8").read()
src = src.replace('OUT = r"', 'OUT = r"' + S.replace("\\", "\\\\") + r'\\_tmp_home2.html"; _X = r"', 1)
g = {}; exec(src, g)
globals().update({k: v for k, v in g.items() if not k.startswith("__") and k not in ("OUT", "S", "src", "g")})
P = g["page"]
how = P[P.index('<section aria-label="How it works"'):P.index('<section id="events"')]
found = P[P.index('<section id="found"'):P.index('<section aria-label="Numbers')]
orgfoot = P[P.index('<section id="organizers"'):P.index('</footer>') + len('</footer>')]
helmet = P[P.index('<helmet>'):P.index('</helmet>')]
extra = f'''.hero3{{background-color:{INK9};background-image:radial-gradient({INK3}40 1.1px,transparent 1.2px);background-size:14px 14px}}
.h3-mosaic{{background:url({STRIDE_M}) center/cover no-repeat;-webkit-mask-image:linear-gradient(90deg,transparent 0%,#000 25%,#000 45%,transparent 75%);mask-image:linear-gradient(90deg,transparent 0%,#000 25%,#000 45%,transparent 75%)}}
.h3-photo{{background:url({STRIDE}) center/cover no-repeat;-webkit-mask-image:linear-gradient(90deg,transparent 35%,#000 72%);mask-image:linear-gradient(90deg,transparent 35%,#000 72%)}}
.c-seine{{background:url({SEINE}) center 70%/cover no-repeat}}
.c-london{{background:url({LONDON}) center 40%/cover no-repeat}}
.c-chicago{{background:url({CHICAGO}) center 60%/cover no-repeat}}
.c-paris{{background:url({PARIS}) 60% 30%/cover no-repeat}}
.ecard{{transition:box-shadow .15s,transform .15s}}.ecard:hover{{box-shadow:0 8px 24px {INK9}26;transform:translateY(-2px)}}
.ecard a.show:hover{{background:{LIME}}}
'''
helmet = helmet.replace("</style>", extra + "</style>")

def wordmark_tile(bg, html):
    return f'<div aria-hidden="true" style="height: 100%; display: flex; align-items: center; justify-content: center; background: {bg}">{html}</div>'

T_CITY = wordmark_tile("#fff", f'<div style="display: flex; flex-direction: column; align-items: flex-start; line-height: .9"><span style="font: italic 800 44px/0.9 Outfit, sans-serif; letter-spacing: -1.5px; color: {INK}">CITY HALF</span><span style="display: flex; align-items: center; gap: 8px; margin-top: 6px"><span style="font: italic 800 30px/1 Outfit, sans-serif; color: {LIME7}">21.1</span><span class="pxrow-ink" style="width: 60px; height: 6px"></span>{mono("km", MUTED, 12)}</span></div>')
T_10K = wordmark_tile("#0E0E14", f'<div style="display: flex; align-items: flex-end; gap: 10px">{dm("10", 7, 2, LIME, "#22222c", "10")}<div style="display: flex; flex-direction: column; gap: 4px"><span style="font: 800 40px/0.8 Outfit, sans-serif; color: #fff">K</span>{mono("downtown", "#9a9aa8", 11)}</div></div>')
MTN = "".join(f'<rect x="{x*10}" y="{y*10}" width="9" height="9" fill="{c}"/>' for (x, y, c) in
    [(i, 6 - h + j, LIME if j == 0 else INK3) for i, h in enumerate([1, 2, 3, 4, 5, 4, 3, 4, 5, 6, 5, 3, 2, 1]) for j in range(h)])
T_TRAIL = wordmark_tile(INK, f'<div style="display: flex; flex-direction: column; align-items: center; gap: 10px"><svg viewBox="0 0 140 60" width="168" height="72" aria-hidden="true">{MTN}</svg><span style="font: 700 15px/1 {MONO}; letter-spacing: 3px; color: #fff">HILL CLIMB 25K</span></div>')
T_TRI = wordmark_tile(LIME, f'<div style="display: flex; flex-direction: column; align-items: flex-start; gap: 4px"><span style="font: italic 800 38px/0.9 Outfit, sans-serif; letter-spacing: -1px; color: {INK9}">COASTAL</span><span style="display: flex; gap: 6px; align-items: center"><span style="font: italic 800 38px/0.9 Outfit, sans-serif; color: {INK9}">TRI</span><svg viewBox="0 0 60 24" width="60" height="24" aria-hidden="true" fill="none" stroke="{INK9}" stroke-width="3"><path d="M2 8q7-6 14 0t14 0 14 0 14 0"/><path d="M2 18q7-6 14 0t14 0 14 0 14 0"/></svg></span></div>')

def photo_tile(cls, label):
    return f'<div class="{cls}" role="img" aria-label="{label}" style="height: 100%"></div>'

def card(tile, date, name, photos, mode):
    return f'''<article class="ecard" style="display: flex; flex-direction: column; border-radius: 4px; overflow: hidden; background: #fff; border: 1px solid {LINE}">
<a href="#events" aria-label="{name}" style="display: block; height: 170px; position: relative; text-decoration: none">{tile}</a>
<div style="flex: 1; display: flex; flex-direction: column; gap: 6px; padding: 16px 18px">{mono(date, MUTED, 12)}<h3 style="margin: 0; font: 600 16px/1.3 Outfit, sans-serif"><a href="#events" style="color: {TEXT}; text-decoration: none">{name}</a></h3><div style="display: flex; gap: 10px; flex-wrap: wrap">{mono(photos, LIME8, 11)}{mono(mode, MUTED, 11)}</div></div>
<a class="show" href="#events" aria-label="Show photos from {name}" style="display: flex; align-items: center; justify-content: center; min-height: 48px; border-top: 1px solid {LINE}; color: {INK}; font: 700 13px {MONO}; letter-spacing: .6px; text-decoration: none">SHOW_PHOTOS -&gt;</a>
</article>'''

cards = [
 card(T_CITY, "13/12/2026", "City Half Marathon 2026", "12,480 photos", "bib + selfie"),
 card(photo_tile("c-seine", "Runners along a tree-lined river"), "06/12/2026", "Riverside Autumn Marathon 2026", "18,902 photos", "bib + selfie"),
 card(T_10K, "29/11/2026", "Downtown 10K 2026", "6,315 photos", "bib search"),
 card(photo_tile("c-london", "Runners crossing a bridge"), "22/11/2026", "Bridge Run 2026", "9,744 photos", "bib + selfie"),
 card(T_TRAIL, "15/11/2026", "Hill Climb Trail 25K", "3,208 photos", "bib search"),
 card(photo_tile("c-chicago", "A packed start line downtown"), "08/11/2026", "Old Town Half Marathon 2026", "14,117 photos", "bib + selfie"),
 card(T_TRI, "01/11/2026", "Coastal Sprint Triathlon", "4,560 photos", "bib search"),
 card(photo_tile("c-paris", "A runner mid-race with his bib"), "25/10/2026", "Night Run 5K 2026", "2,931 photos", "free gallery"),
]

nav_a = f"color: #E6E6F2; text-decoration: none"
page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Fotosho homepage, events first</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
{helmet}</helmet>
<div style="min-height: 100vh; background: {SURF}; color: {TEXT}; font-family: Inter, system-ui, sans-serif; font-size: 15px; line-height: 1.55">

<section aria-labelledby="hero-title" class="hero3" style="position: relative; overflow: hidden; color: #fff">
<div class="h3-mosaic" aria-hidden="true" style="position: absolute; top: 0; right: 0; height: 100%; aspect-ratio: 3 / 2"></div>
<div class="h3-photo" role="img" aria-label="A runner in mid-stride on a dark road between lane lines, in black and white" style="position: absolute; top: 0; right: 0; height: 100%; aspect-ratio: 3 / 2"></div>
<svg viewBox="0 0 100 100" width="230" height="230" fill="none" aria-hidden="true" style="position: absolute; right: 230px; top: 22px"><path d="M8 36V22q0-14 14-14h14" stroke="#fff" stroke-width="5" stroke-linecap="round"/><path d="M92 64v14q0 14-14 14H64" stroke="{LIME}" stroke-width="5" stroke-linecap="round"/></svg>
<div style="position: relative; z-index: 1; max-width: 1240px; margin: 0 auto; padding: 0 24px">
<nav aria-label="Utility" style="display: flex; gap: 20px; padding-top: 14px; font: 600 11px {MONO}; letter-spacing: .6px"><a href="#top" style="color: {INK3}; text-decoration: none">CONTACT</a><a href="#top" style="color: {INK3}; text-decoration: none">PRIVACY</a><a href="#top" style="color: {INK3}; text-decoration: none">TERMS</a><a href="#top" style="color: {INK3}; text-decoration: none">FAQ</a></nav>
<header style="display: flex; align-items: center; gap: 36px; min-height: 72px; flex-wrap: wrap">
{lockup("#fff", LIME, 26, 34)}
<nav aria-label="Main" style="display: flex; gap: 28px; flex-wrap: wrap; font: 600 13px {MONO}; letter-spacing: .4px"><a href="#events" style="{nav_a}">EVENTS</a><a href="#organizers" style="{nav_a}">ORGANIZERS</a><a href="#organizers" style="{nav_a}">PHOTOGRAPHERS</a><a href="#top" style="{nav_a}">ABOUT</a></nav>
<a href="#top" style="margin-left: auto; display: inline-flex; align-items: center; min-height: 40px; padding: 0 16px; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">sign in</a>
</header>
<div style="padding: 34px 0 46px; display: flex; flex-direction: column; gap: 22px; max-width: 640px">
<p style="margin: 0">{mono("[ RACE PHOTOS · FOUND BY BIB OR SELFIE ]", LIME, 12)}</p>
<h1 id="hero-title" style="margin: 0; font: italic 800 60px/1 Outfit, sans-serif; letter-spacing: -1.6px; text-transform: uppercase">The race ends.<br>The story <span style="color: {LIME}">stays.</span></h1>
<form action="#events" method="get" role="search" aria-label="Search for an event" style="display: flex; max-width: 520px; border-radius: 4px; overflow: hidden; background: #fff; box-shadow: 0 0 0 3px {INK9}66">
<label for="ev-q" style="position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0)">Search for event</label>
<input id="ev-q" type="search" name="q" placeholder="Search for event" style="flex: 1; min-width: 0; min-height: 56px; padding: 0 18px; border: 0; font: 500 17px Inter, sans-serif; color: {TEXT}; background: #fff">
<button type="submit" style="min-width: 120px; border: 0; background: {LIME}; color: {INK}; font: 700 13px {MONO}; cursor: pointer">SEARCH -&gt;</button>
</form>
<p style="margin: 0; font-size: 13px; color: {INK1}">Open your event, then search by bib number or selfie. Selfies are deleted within 24 hours.</p>
</div>
</div>
<div class="pxrow" aria-hidden="true" style="position: relative; height: 8px"></div>
</section>

<section id="events" aria-labelledby="events-title" style="background: {SURF}">
<div style="max-width: 1240px; margin: 0 auto; padding: 32px 24px 44px; display: flex; flex-direction: column; gap: 20px">
<div style="display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 16px">
<div><p style="margin: 0 0 4px">{mono("// LATEST EVENTS", LIME7, 12)}</p><h2 id="events-title" style="margin: 0; font: 700 28px/1.1 Outfit, sans-serif; letter-spacing: -0.5px; color: {INK}">Find your <span style="font-family: Georgia, 'Times New Roman', serif; font-weight: 400; font-style: italic">event.</span></h2></div>
<div role="tablist" aria-label="Filter events" style="display: flex; flex-wrap: wrap; gap: 6px; font: 600 12px {MONO}">
<button role="tab" aria-selected="true" style="min-height: 34px; padding: 0 12px; border: 0; border-radius: 4px; background: {INK}; color: #fff; font: inherit">all</button>
<button role="tab" aria-selected="false" style="min-height: 34px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">marathon</button>
<button role="tab" aria-selected="false" style="min-height: 34px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">half</button>
<button role="tab" aria-selected="false" style="min-height: 34px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">10k · 5k</button>
<button role="tab" aria-selected="false" style="min-height: 34px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">trail</button>
<button role="tab" aria-selected="false" style="min-height: 34px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; background: #fff; color: {INK}; font: inherit">triathlon</button>
</div>
</div>
<div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 20px">
{"".join(cards)}
</div>
<div style="display: flex; justify-content: center"><a href="#events" style="display: inline-flex; align-items: center; min-height: 44px; padding: 0 20px; border-radius: 4px; border: 1px solid {INK}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">view_all_events -&gt;</a></div>
</div>
</section>

{how}
{found}
{orgfoot}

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
page = page.replace("HEIGHT", sys.argv[1] if len(sys.argv) > 1 else "2400")
open(OUT, "w", encoding="utf-8").write(page)
loc = page
PP = "file:///<design-scratchpad>/"
for b, f in [("20cb768c1612896d2de3b8f9c262a0a7","stock/out/stride-road-mosaic-60.png"),("a973da848deaaf35ab0799c02f1f397f","stock/stride-road.jpg"),("7715e13b68d5993278e9aba1cfc24d2b","photos/out/london-mosaic-72.png"),("0872a0e0446b2eb898b630f69dae2f92","photos/london.jpg"),("91425a1ca752dd6db178df924fb64018","photos/out/paris-bizet-mosaic-56.png"),("de00a3b06b9274b90dd8474c27478745","photos/paris-bizet.jpg"),("1063fc79779193654793ab6185c19af1","photos/paris-seine.jpg"),("392d37b4f6224b9507f6a34566ccd301","photos/chicago-start.jpg")]:
    loc = loc.replace("/_blob/" + b, PP + f)
open(S + r"\home3_preview.html", "w", encoding="utf-8").write(loc.replace('<script src="./support.js"></script>', ""))
print(len(page))
