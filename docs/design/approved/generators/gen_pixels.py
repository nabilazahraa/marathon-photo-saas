OUT = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\fotosho-logo\project\Homepage2.dc.html"

LONDON = "/_blob/0872a0e0446b2eb898b630f69dae2f92"; LONDON_M = "/_blob/7715e13b68d5993278e9aba1cfc24d2b"
PARIS = "/_blob/de00a3b06b9274b90dd8474c27478745"; PARIS_M = "/_blob/91425a1ca752dd6db178df924fb64018"
SEINE = "/_blob/1063fc79779193654793ab6185c19af1"; CHICAGO = "/_blob/392d37b4f6224b9507f6a34566ccd301"
CROWD = "/_blob/ac438d283393818bac2a7d6d7f8ae246"
STRIDE = "/_blob/a973da848deaaf35ab0799c02f1f397f"; STRIDE_M = "/_blob/20cb768c1612896d2de3b8f9c262a0a7"

INK = "#2D2A8C"; INK9 = "#151447"; INK7 = "#211E69"; INK1 = "#E2E1EF"; INK3 = "#9694C6"
LIME = "#D4FF4F"; LIME7 = "#5C8A00"; LIME1 = "#F9FFE6"; LIME8 = "#416600"
SURF = "#F4F4FA"; TEXT = "#1B1A3F"; MUTED = "#5F5F7A"; LINE = "#DDDDEA"
MONO = "'JetBrains Mono', ui-monospace, Menlo, monospace"

FONT = {
 "0": ["01110","10001","10011","10101","11001","10001","01110"],
 "1": ["00100","01100","00100","00100","00100","00100","01110"],
 "2": ["01110","10001","00001","00010","00100","01000","11111"],
 "3": ["11111","00010","00100","00010","00001","10001","01110"],
 "4": ["00010","00110","01010","10010","11111","00010","00010"],
 "5": ["11111","10000","11110","00001","00001","10001","01110"],
 "6": ["00110","01000","10000","11110","10001","10001","01110"],
 "7": ["11111","00001","00010","00100","01000","01000","01000"],
 "8": ["01110","10001","10001","01110","10001","10001","01110"],
 "9": ["01110","10001","10001","01111","00001","00010","01100"],
 ":": ["00000","00100","00000","00000","00000","00100","00000"],
 " ": ["00000"]*7,
}

def dm(text, px=4, gap=1, on=LIME, off=None, label=None):
    """dot-matrix digits: each cell px square with gap; off cells optional dim"""
    cell = px + gap
    cols = sum(5 for _ in text) + (len(text) - 1)
    w = cols * cell - gap; h = 7 * cell - gap
    rects = []
    x = 0
    for ch in text:
        g = FONT.get(ch, FONT[" "])
        for r, row in enumerate(g):
            for c, bit in enumerate(row):
                if bit == "1":
                    rects.append(f'<rect x="{(x + c) * cell}" y="{r * cell}" width="{px}" height="{px}" fill="{on}"/>')
                elif off:
                    rects.append(f'<rect x="{(x + c) * cell}" y="{r * cell}" width="{px}" height="{px}" fill="{off}"/>')
        x += 6
    aria = f' role="img" aria-label="{label or text}"'
    return f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}"{aria} style="display: block">{"".join(rects)}</svg>'

PIX = [
 "11110000000000",
 "10000000000000",
 "10000000000000",
 "10000011110000",
 "00000111111000",
 "00001110011100",
 "00001100001100",
 "00001100001100",
 "00001110011100",
 "00000111111000",
 "00000011110022",
 "00000000000022",
 "00000000000022",
 "00000000022222",
]
def pixmark(size, ink="#fff", acc=LIME):
    n = len(PIX[0]); cell = size / n; r = []
    for y, row in enumerate(PIX):
        for x, ch in enumerate(row):
            if ch == "0": continue
            r.append(f'<rect x="{x*cell:.2f}" y="{y*cell:.2f}" width="{cell*0.86:.2f}" height="{cell*0.86:.2f}" fill="{acc if ch=="2" else ink}"/>')
    return f'<svg viewBox="0 0 {size} {size}" width="{size}" height="{size}" fill="none" aria-hidden="true">{"".join(r)}</svg>'

def mark(ink, acc, size, stride=True):
    ring = (f'<path d="M49.65 30A20 20 0 0 0 41.55 68.13M50.35 70A20 20 0 0 0 58.45 31.87" stroke="{ink}" stroke-width="12"/>'
            if stride else f'<circle cx="50" cy="50" r="20" stroke="{ink}" stroke-width="12"/>')
    return (f'<svg viewBox="0 0 100 100" width="{size}" height="{size}" fill="none" aria-hidden="true">{ring}'
            f'<path d="M8 36V22q0-14 14-14h14" stroke="{ink}" stroke-width="12" stroke-linecap="round"/>'
            f'<path d="M92 64v14q0 14-14 14H64" stroke="{acc}" stroke-width="12" stroke-linecap="round"/></svg>')

def bracket(size, left, top, acc=LIME):
    return (f'<svg viewBox="0 0 100 100" width="{size}" height="{size}" fill="none" aria-hidden="true" style="position: absolute; left: {left}; top: {top}">'
            f'<path d="M8 36V22q0-14 14-14h14" stroke="#fff" stroke-width="7" stroke-linecap="round"/>'
            f'<path d="M92 64v14q0 14-14 14H64" stroke="{acc}" stroke-width="7" stroke-linecap="round"/></svg>')

def mono(txt, color=LIME7, size=12):
    return f'<span style="font: 500 {size}px/1.4 {MONO}; letter-spacing: 0.4px; color: {color}">{txt}</span>'

def lockup(ink, acc, px, size):
    return (f'<a href="#top" aria-label="Fotosho home" style="display: inline-flex; align-items: center; gap: 9px; color: {ink}; text-decoration: none">{mark(ink, acc, size)}'
            f'<span style="font: italic 800 {px}px/1 Urbanist, sans-serif; letter-spacing: -0.6px">fotosho<span style="color: {acc}">.</span></span></a>')

def event_card(cls, initials, tilebg, tilefg, name, mode, date, place, org, logo=None):
    tile = (f'<img src="{logo}" alt="{org} logo" style="position: absolute; left: 14px; bottom: -18px; width: 162px; height: 44px; object-fit: cover; border-radius: 4px; border: 3px solid #fff; background: {tilebg}">'
            if logo else
            f'<span style="position: absolute; left: 14px; bottom: -18px; display: inline-flex; align-items: center; justify-content: center; width: 44px; height: 44px; border-radius: 4px; background: {tilebg}; color: {tilefg}; font: 700 13px {MONO}; border: 3px solid #fff">{initials}</span>')
    return f'''
<article style="display: flex; flex-direction: column; border-radius: 4px; overflow: hidden; background: #fff; border: 1px solid {LINE}">
<a href="#events" class="{cls}" aria-label="{name}" style="display: block; height: 190px; position: relative"><span class="pxcorner" aria-hidden="true" style="position: absolute; right: 10px; top: 10px; width: 36px; height: 36px"></span>{tile}</a>
<div style="display: flex; flex-direction: column; gap: 8px; padding: 28px 16px 16px"><div style="display: flex; gap: 10px; align-items: center">{mono("[ published ]", LIME8, 11)}{mono(mode, MUTED, 11)}</div><h3 style="margin: 0; font: 600 19px/1.25 Outfit, sans-serif"><a href="#events" style="color: {TEXT}; text-decoration: none">{name}</a></h3>{mono(date, TEXT, 12)}<p style="margin: 0; font-size: 14px; color: {MUTED}">{place}</p><div style="display: flex; align-items: center; justify-content: space-between; padding-top: 10px; border-top: 1px dashed {LINE}; font-size: 13px; color: {MUTED}"><span>By {org}</span><a href="#events" aria-label="View {name}" style="color: {INK}; font: 600 13px {MONO}; text-decoration: none">view -&gt;</a></div></div>
</article>'''

page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Fotosho homepage, pixel edition</title>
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
.pxrow-ink{{background:repeating-linear-gradient(90deg,{INK} 0 8px,transparent 8px 12px)}}
.pxcorner{{background:conic-gradient(from 90deg at 50% 50%,{LIME} 25%,transparent 0),conic-gradient(from 90deg at 50% 50%,{LIME} 25%,transparent 0) 12px 12px,conic-gradient(from 90deg at 50% 50%,{LIME} 25%,transparent 0) 24px 24px;background-size:36px 36px;background-repeat:no-repeat}}
.hero-mosaic{{background:url({STRIDE_M}) center/cover no-repeat}}
.hero-photo{{background:url({STRIDE}) center/cover no-repeat;-webkit-mask-image:linear-gradient(90deg,transparent 0%,#000 55%);mask-image:linear-gradient(90deg,transparent 0%,#000 55%)}}
.found-mosaic{{background:url({PARIS_M}) center/cover no-repeat}}
.found-photo{{background:url({PARIS}) 62% center/cover no-repeat;-webkit-mask-image:radial-gradient(ellipse 34% 60% at 64% 50%,#000 55%,transparent 100%);mask-image:radial-gradient(ellipse 34% 60% at 64% 50%,#000 55%,transparent 100%)}}
.ev-london{{background:url({LONDON}) center/cover no-repeat}}
.ev-seine{{background:url({SEINE}) center 70%/cover no-repeat}}
.ev-chicago{{background:url({CHICAGO}) center 60%/cover no-repeat}}
.crowd{{background:{INK9} url({CROWD}) center/cover no-repeat}}
</style>
</helmet>
<div style="min-height: 100vh; background: {SURF}; color: {TEXT}; font-family: Inter, system-ui, sans-serif; font-size: 15px; line-height: 1.55">

<header style="background: {INK9}; color: #F2F2F8; border-bottom: 1px solid {INK7}">
<div style="max-width: 1240px; margin: 0 auto; padding: 0 24px; min-height: 64px; display: flex; align-items: center; gap: 28px; flex-wrap: wrap">
{lockup("#fff", LIME, 23, 30)}
{mono("v2.0 · pixel edition", INK3, 11)}
<nav aria-label="Main" style="margin-left: auto; display: flex; gap: 22px; flex-wrap: wrap; font: 500 13px {MONO}"><a href="#events" style="color: #C0BFDC; text-decoration: none">/find</a><a href="#organizers" style="color: #C0BFDC; text-decoration: none">/organizers</a><a href="#organizers" style="color: #C0BFDC; text-decoration: none">/photographers</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/about</a></nav>
<a href="#top" style="display: inline-flex; align-items: center; min-height: 40px; padding: 0 16px; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">sign in</a>
</div>
</header>

<section aria-labelledby="hero-title" class="dotgrid" style="color: #F2F2F8">
<div style="max-width: 1240px; margin: 0 auto; padding: 0 24px; display: flex; flex-wrap: wrap; align-items: stretch">
<div style="flex: 1 1 440px; min-width: 0; display: flex; flex-direction: column; justify-content: center; gap: 22px; padding: 64px 40px 64px 0">
<p style="margin: 0">{mono("[ FOR EVERY RUNNER · EVERY MILE ]", LIME, 12)}</p>
<h1 id="hero-title" style="margin: 0; font: 700 58px/1.04 Outfit, sans-serif; letter-spacing: -1.4px; color: #fff">The race ends.<br>The story <span style="font-family: Georgia, 'Times New Roman', serif; font-weight: 400; font-style: italic">stays.</span></h1>
<p style="margin: 0; font-size: 17px; line-height: 1.5; color: {INK1}; max-width: 460px">Thousands of frames from the course. One number on your chest. We read it in every pixel and bring you only yours.</p>
<form action="#events" method="get" role="search" aria-label="Find my photos" style="display: flex; flex-wrap: wrap; gap: 10px; padding: 12px; border-radius: 4px; background: #fff; max-width: 560px; color: {TEXT}">
<label style="display: flex; flex-direction: column; gap: 4px; flex: 1 1 180px; min-width: 0">{mono("event", MUTED, 11)}<input type="text" name="event" placeholder="City Half Marathon" style="min-height: 44px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; font: 500 15px Inter, sans-serif; color: {TEXT}; background: {SURF}"></label>
<label style="display: flex; flex-direction: column; gap: 4px; flex: 0 1 140px; min-width: 0">{mono("bib_number", MUTED, 11)}<input type="text" name="bib" placeholder="29604" inputmode="numeric" style="min-height: 44px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; font: 700 18px {MONO}; color: {TEXT}; background: {SURF}"></label>
<button type="submit" style="align-self: flex-end; min-height: 44px; padding: 0 18px; border: 0; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; cursor: pointer">find_my_photos -&gt;</button>
<span style="flex-basis: 100%; font-size: 12px; color: {MUTED}">No bib handy? <a href="#found" style="color: {LIME7}">search with a selfie</a>. Selfies are deleted within 24 hours.</span>
</form>
<div style="display: flex; align-items: center; gap: 12px"><span class="pxrow" aria-hidden="true" style="width: 60px; height: 8px"></span>{mono("your effort deserves to be remembered", INK3, 12)}</div>
</div>
<div style="flex: 1 1 520px; min-width: 0; position: relative; min-height: 460px">
<div style="position: absolute; inset: 24px 0; border-radius: 4px; overflow: hidden; background: {INK9}">
<div class="hero-mosaic" aria-hidden="true" style="position: absolute; inset: 0"></div>
<div class="hero-photo" role="img" aria-label="A runner in mid-stride on a dark road between lane lines, in black and white, resolving from a pixel mosaic into the photograph" style="position: absolute; inset: 0"></div>
{bracket(190, "44%", "-3%")}
<div style="position: absolute; left: 16px; top: 16px; padding: 6px 10px; border-radius: 4px; background: {INK9}E6">{mono("scan ▓▓▓▓▓▓▓▓▓▓░░ 84% · 12,480 frames", LIME, 11)}</div>
<div style="position: absolute; right: 16px; bottom: 16px; display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 4px; background: {INK9}F2; color: #fff">{dm("29604", 4, 1, LIME, INK7, "bib 29604")}<div style="display: flex; flex-direction: column; gap: 2px">{mono("found · 14 photos", "#fff", 12)}{mono("km 18 · 10:42", INK3, 11)}</div></div>
</div>
</div>
</div>
<div class="pxrow" aria-hidden="true" style="height: 8px"></div>
</section>

<section aria-label="How it works" style="background: #fff; border-bottom: 1px solid {LINE}">
<div style="max-width: 1240px; margin: 0 auto; padding: 36px 24px; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 28px">
<div style="display: flex; gap: 16px"><span style="flex: none; display: inline-flex; align-items: center; justify-content: center; width: 48px; height: 48px; border-radius: 4px; background: {INK}">{dm("1", 3, 1, LIME, INK7, "step 1")}</span><div><div style="font: 600 16px/1.3 Outfit, sans-serif; color: {INK}">Pick your event</div><div style="font-size: 14px; color: {MUTED}">Big city marathons, local finish lines. If the organizer uses fotosho, it is here.</div></div></div>
<div style="display: flex; gap: 16px"><span style="flex: none; display: inline-flex; align-items: center; justify-content: center; width: 48px; height: 48px; border-radius: 4px; background: {INK}">{dm("2", 3, 1, LIME, INK7, "step 2")}</span><div><div style="font: 600 16px/1.3 Outfit, sans-serif; color: {INK}">Enter your bib, or take a selfie</div><div style="font-size: 14px; color: {MUTED}">We read the number on your chest in every frame. A selfie catches the shots where the bib is hidden.</div></div></div>
<div style="display: flex; gap: 16px"><span style="flex: none; display: inline-flex; align-items: center; justify-content: center; width: 48px; height: 48px; border-radius: 4px; background: {LIME}">{dm("3", 3, 1, INK, "#B3D941", "step 3")}</span><div><div style="font: 600 16px/1.3 Outfit, sans-serif; color: {INK}">See every photo you are in</div><div style="font-size: 14px; color: {MUTED}">Hide any you do not like, buy the ones you love, download at full size.</div></div></div>
</div>
</section>

<section id="events" aria-labelledby="events-title" class="dotgrid-light">
<div style="max-width: 1240px; margin: 0 auto; padding: 56px 24px 48px; display: flex; flex-direction: column; gap: 24px">
<div style="display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 24px; align-items: end">
<div style="grid-column: span 6"><p style="margin: 0 0 8px">{mono("// 01 · THE EVENT DIRECTORY", LIME7, 12)}</p><h2 id="events-title" style="margin: 0; font: 700 38px/1.1 Outfit, sans-serif; letter-spacing: -0.8px; color: {INK}">Find your <span style="font-family: Georgia, 'Times New Roman', serif; font-weight: 400; font-style: italic">event.</span></h2><p style="margin: 8px 0 0; font-size: 15px; color: {MUTED}">Big city marathons. Local finish lines. It all starts with your event.</p></div>
<pre style="grid-column: span 6; margin: 0; padding: 16px 18px; border-radius: 4px; background: {INK9}; color: {INK3}; font: 500 12px/1.6 {MONO}; overflow-x: auto" aria-label="Example search session">$ fotosho find --event city-half-2027 --bib 29604
<span style="color: #fff">  indexing  </span><span style="color: {LIME}">████████████████████</span> 12,480 frames
<span style="color: #fff">  bib read  </span><span style="color: {LIME}">██████████████░░░░░░</span>  9,112 runners
<span style="color: #fff">  matched   </span><span style="color: {LIME}">[ 14 photos ]</span>  finish 3 · bridge 6 · km10 5
<span style="color: #fff">  ready in  </span>0:42  →  <a href="#found" style="color: {LIME}">open gallery</a></pre>
</div>
<form method="get" action="#events" role="search" aria-label="Find an event" style="display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; padding: 16px; border-radius: 4px; background: #fff; border: 1px solid {LINE}">
<label style="display: flex; flex-direction: column; gap: 4px; flex: 2 1 240px; min-width: 0">{mono("search_events", MUTED, 11)}<input name="name" placeholder="An event name…" style="min-height: 44px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; font: 15px Inter, sans-serif; background: {SURF}"></label>
<label style="display: flex; flex-direction: column; gap: 4px; flex: 1 1 150px; min-width: 0">{mono("from", MUTED, 11)}<input type="date" name="from" style="min-height: 44px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; font: 15px Inter, sans-serif; background: {SURF}"></label>
<label style="display: flex; flex-direction: column; gap: 4px; flex: 1 1 150px; min-width: 0">{mono("before", MUTED, 11)}<input type="date" name="before" style="min-height: 44px; padding: 0 12px; border: 1px solid {LINE}; border-radius: 4px; font: 15px Inter, sans-serif; background: {SURF}"></label>
<button type="submit" style="min-height: 44px; padding: 0 18px; border: 0; border-radius: 4px; background: {INK}; color: #fff; font: 600 13px {MONO}; cursor: pointer">search -&gt;</button>
</form>
<div style="display: flex; align-items: center; justify-content: space-between; gap: 12px">{mono("published_events: 3", MUTED, 12)}{mono("[ from our event organizers ]", LIME7, 12)}</div>
<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px">
{event_card("ev-london", "CHM", INK, "#fff", "City Half Marathon 2027", "bib + selfie search", "2027-03-14 · 07:30", "Tower Bridge start, riverside finish", "City Runs")}
{event_card("ev-seine", "RSM", LIME7, "#fff", "Riverside Spring Marathon", "bib search", "2027-04-11 · 08:00", "Along the river, under the plane trees", "Riverside Athletics")}
{event_card("ev-chicago", "10K", INK9, LIME, "Downtown 10K", "free gallery", "2027-05-08 · 09:00", "Twelve thousand runners, one street", "Downtown Sports Trust")}
</div>
</div>
</section>

<section id="found" aria-labelledby="found-title" style="background: #fff; border-top: 1px solid {LINE}; border-bottom: 1px solid {LINE}">
<div style="max-width: 1240px; margin: 0 auto; padding: 56px 24px; display: flex; flex-wrap: wrap; gap: 36px; align-items: center">
<div style="flex: 1 1 460px; min-width: 0; position: relative; min-height: 400px; border-radius: 4px; overflow: hidden; background: {INK9}">
<div class="found-mosaic" aria-hidden="true" style="position: absolute; inset: 0"></div>
<div class="found-photo" role="img" aria-label="A runner with bib 6331 resolving out of a pixel mosaic, the fotosho bracket on the runner" style="position: absolute; inset: 0"></div>
{bracket(190, "47%", "10%")}
<div style="position: absolute; left: 16px; top: 16px; padding: 6px 10px; border-radius: 4px; background: {INK9}E6">{mono("match · confidence 0.98", LIME, 11)}</div>
<div style="position: absolute; left: 16px; bottom: 16px; right: 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 14px; border-radius: 4px; background: #fff; color: {TEXT}"><div style="display: flex; align-items: center; gap: 12px">{dm("6331", 4, 1, INK, INK1, "bib 6331")}<div style="display: flex; flex-direction: column">{mono("found · 12 photos", TEXT, 12)}{mono("3 at the finish", MUTED, 11)}</div></div><a href="#found" style="display: inline-flex; align-items: center; min-height: 36px; padding: 0 14px; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">buy_all 12</a></div>
</div>
<div style="flex: 1 1 380px; min-width: 0; display: flex; flex-direction: column; gap: 18px">
<p style="margin: 0">{mono("// 02 · YOUR PHOTOS, FOUND", LIME7, 12)}</p>
<h2 id="found-title" style="margin: 0; font: 700 38px/1.1 Outfit, sans-serif; letter-spacing: -0.8px; color: {INK}">Every frame with you in it. Nothing else.</h2>
<p style="margin: 0; font-size: 16px; color: {MUTED}">A race photo is a grid of pixels. Somewhere in that grid is a number, and that number is you. fotosho reads it in every frame from the course and brings you only yours, usually within hours of the finish.</p>
<ul style="margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 10px; font-size: 15px">
<li style="display: flex; gap: 12px; align-items: flex-start">{mono("[x]", LIME7, 14)}<span>Bib matches appear straight away. A selfie finds the shots where the number is hidden.</span></li>
<li style="display: flex; gap: 12px; align-items: flex-start">{mono("[x]", LIME7, 14)}<span>Hide any photo you do not want shown. No approval needed.</span></li>
<li style="display: flex; gap: 12px; align-items: flex-start">{mono("[x]", LIME7, 14)}<span>Selfies are deleted within 24 hours. Event face data is removed when the gallery closes.</span></li>
</ul>
<div style="display: flex; gap: 10px; flex-wrap: wrap"><a href="#top" style="display: inline-flex; align-items: center; min-height: 44px; padding: 0 18px; border-radius: 4px; background: {LIME}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">find_my_photos -&gt;</a><a href="#top" style="display: inline-flex; align-items: center; min-height: 44px; padding: 0 18px; border-radius: 4px; border: 1px solid {LINE}; color: {INK}; font: 600 13px {MONO}; text-decoration: none">how_privacy_works</a></div>
</div>
</div>
</section>

<section aria-label="Numbers from the last event" class="crowd" style="color: #fff">
<div style="max-width: 1240px; margin: 0 auto; padding: 56px 24px; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 28px">
<div style="display: flex; flex-direction: column; gap: 10px; padding: 20px; border-radius: 4px; background: {INK9}E0">{dm("12480", 6, 2, LIME, INK7, "12,480")}{mono("photos indexed · city half 2027", INK3, 12)}</div>
<div style="display: flex; flex-direction: column; gap: 10px; padding: 20px; border-radius: 4px; background: {INK9}E0">{dm("3912", 6, 2, LIME, INK7, "3,912")}{mono("runners matched · bib and selfie", INK3, 12)}</div>
<div style="display: flex; flex-direction: column; gap: 10px; padding: 20px; border-radius: 4px; background: {INK9}E0">{dm("0:42", 6, 2, LIME, INK7, "0 minutes 42 seconds")}{mono("median time from search to gallery", INK3, 12)}</div>
</div>
</section>

<section id="organizers" aria-labelledby="org-title">
<div style="max-width: 1240px; margin: 0 auto; padding: 48px 24px">
<div style="display: flex; flex-wrap: wrap; align-items: center; gap: 24px; padding: 32px; border-radius: 4px; background: {INK1}; border-left: 8px solid {INK}">
<span style="flex: none; display: inline-flex; align-items: center; justify-content: center; width: 56px; height: 56px; border-radius: 4px; background: {INK}">{pixmark(40)}</span>
<div style="flex: 1 1 360px; min-width: 0"><p style="margin: 0 0 4px">{mono("// 03 · BEHIND THE FINISH LINE?", LIME7, 12)}</p><h2 id="org-title" style="margin: 0 0 6px; font: 700 26px/1.15 Outfit, sans-serif; letter-spacing: -0.4px; color: {INK}">Your event. Every detail in one place.</h2><p style="margin: 0; font-size: 15px; color: {MUTED}">One workspace for organizers and their photography teams: rosters, uploads, matching, sales and payouts.</p></div>
<a href="#top" style="display: inline-flex; align-items: center; min-height: 44px; padding: 0 18px; border-radius: 4px; background: {INK}; color: #fff; font: 600 13px {MONO}; text-decoration: none">staff_workspace -&gt;</a>
</div>
</div>
</section>

<footer style="background: {INK9}; color: #C0BFDC">
<div class="pxrow" aria-hidden="true" style="height: 8px"></div>
<div style="max-width: 1240px; margin: 0 auto; padding: 36px 24px 28px; display: flex; flex-direction: column; gap: 22px">
<div style="display: flex; flex-wrap: wrap; align-items: center; gap: 24px">
<div style="display: flex; align-items: center; gap: 14px">{pixmark(32)}{lockup("#fff", LIME, 19, 26)}</div>
<pre style="margin: 0; font: 500 11px/1.3 {MONO}; color: {INK3}" aria-hidden="true">┌─┐      ┌─┐
│o│ ···· │o│   every finish has a story
└─┘      └─┘</pre>
<nav aria-label="Footer" style="margin-left: auto; display: flex; flex-wrap: wrap; gap: 18px; font: 500 13px {MONO}"><a href="#top" style="color: #C0BFDC; text-decoration: none">/about</a><a href="#organizers" style="color: #C0BFDC; text-decoration: none">/organizers</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/contact</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/privacy</a><a href="#top" style="color: #C0BFDC; text-decoration: none">/terms</a></nav>
</div>
<div style="display: flex; flex-wrap: wrap; justify-content: space-between; gap: 12px; padding-top: 18px; border-top: 1px dashed {INK7}; font-size: 12px; color: {INK3}">
<span>© 2026 fotosho.</span>
<span style="max-width: 760px">Mock photos, to be replaced with fotosho event photos: hero runner is a stock photo, to be licensed before launch; 2021 London Marathon by DanHuddleston (CC BY-SA 4.0); Runners along the Seine, 2007 Paris Marathon by gadl (CC BY-SA 2.0); Chicago 2005 marathon start by Richard Smith (CC BY 2.0); David Bizet, Marathon de Paris 2014 by Marie-Lan Nguyen (CC BY 3.0), all via Wikimedia Commons. Mosaics derived from the same photos.</span>
</div>
</div>
</footer>

</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{{"$preview":{{"width":1440,"height":2860}}}}'>
class Component extends DCLogic {{
  renderVals() {{ return {{}}; }}
}}
</script>
</body>
</html>
'''
open(OUT, "w", encoding="utf-8").write(page)
print(len(page))
