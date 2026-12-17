import html

OUT = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\fotosho-logo\project\Royal.dc.html"

def h2rgb(h):
    h = h.lstrip('#'); return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
def rgb2h(r, g, b): return '#%02X%02X%02X' % (round(r), round(g), round(b))
def mix(a, b, t):
    ra, rb = h2rgb(a), h2rgb(b); return rgb2h(*[ra[i] + (rb[i] - ra[i]) * t for i in range(3)])
def lum(h):
    r, g, b = (c / 255 for c in h2rgb(h))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
def cr(a, b):
    la, lb = lum(a), lum(b); hi, lo = max(la, lb), min(la, lb); return (hi + 0.05) / (lo + 0.05)
def tag(v, need):
    return '<span style="color: %s; font-weight: 600">%.1f:1</span>' % ("#2f6b3a" if v >= need else "#9b3d2f", v)

# name, note, ink, accent dark, accent light, surface, on-accent
V = [
    ("8.0 · Royal", "the one you picked", "#2D2A8C", "#D4FF4F", "#5C8A00", "#F4F4FA", "#2D2A8C"),
    ("8.1 · Ultramarine", "bluer, brighter ink", "#2322B0", "#CCFF33", "#5A8700", "#F3F4FB", "#2322B0"),
    ("8.2 · Midnight", "deeper ink, same lime", "#1E1A5E", "#DDFF5C", "#5E8C00", "#F4F4F9", "#1E1A5E"),
    ("8.3 · Grape", "more violet, warmer", "#4A2E9E", "#D9FF57", "#5C8A00", "#F6F4FA", "#4A2E9E"),
    ("8.4 · Iris", "lighter ink for a softer site", "#5A54C8", "#D4FF4F", "#5C8A00", "#F5F5FB", "#2D2A8C"),
    ("8.5 · Royal and mint", "cooler accent", "#2D2A8C", "#7CFFB2", "#0F8F57", "#F3F5F9", "#2D2A8C"),
    ("8.6 · Royal and sun", "yellow instead of lime", "#2D2A8C", "#FFD23F", "#A77B00", "#F5F5F8", "#2D2A8C"),
    ("8.7 · Royal and coral", "the first accent, on indigo", "#2D2A8C", "#FF6B5B", "#D23A28", "#F6F4F7", "#2D2A8C"),
]

def mark(ink, acc, size, stride=True):
    ring = ('<path d="M49.65 30A20 20 0 0 0 41.55 68.13M50.35 70A20 20 0 0 0 58.45 31.87" stroke="%s" stroke-width="12"/>' % ink
            if stride else '<circle cx="50" cy="50" r="20" stroke="%s" stroke-width="12"/>' % ink)
    return ('<svg viewBox="0 0 100 100" width="%d" height="%d" fill="none" aria-hidden="true">%s'
            '<path d="M8 36V22q0-14 14-14h14" stroke="%s" stroke-width="12" stroke-linecap="round"/>'
            '<path d="M92 64v14q0 14-14 14H64" stroke="%s" stroke-width="12" stroke-linecap="round"/></svg>'
            % (size, size, ring, ink, acc))
def word(color, acc, px, ls):
    return ('<span style="font: italic 800 %dpx/1 Urbanist, sans-serif; letter-spacing: %spx; color: %s">fotosho'
            '<span style="color: %s">.</span></span>' % (px, ls, color, acc))
def chip(hexv, label, w="auto"):
    return ('<div style="display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 0"><div style="height: 26px; border-radius: 6px; background: %s; border: 1px solid #00000014"></div>'
            '<div style="font-size: 10px; line-height: 1.3; color: #5A5A55; white-space: nowrap; overflow: hidden; text-overflow: ellipsis">%s<br><span style="color: #8a8a82">%s</span></div></div>' % (hexv, html.escape(label), hexv))

cards = []
for i, (name, note, ink, accD, accL, surf, onacc) in enumerate(V):
    border = "2px solid #2D2A8C" if i == 0 else "1px solid #E2E1DB"
    cards.append(f'''
<div style="display: flex; flex-direction: column; gap: 12px; padding: 18px; background: #fff; border: {border}; border-radius: 14px">
<div style="display: flex; align-items: baseline; justify-content: space-between; gap: 10px"><span style="font: 700 15px/1.2 Outfit, sans-serif">{name}</span><span style="font-size: 11px; color: #8a8a82">{note}</span></div>
<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px">
<div style="display: flex; align-items: center; justify-content: center; gap: 10px; height: 92px; border-radius: 10px; background: {surf}; border: 1px solid #00000010">{mark(ink, accL, 44)}{word(ink, accL, 32, -1)}</div>
<div style="display: flex; align-items: center; justify-content: center; gap: 10px; height: 92px; border-radius: 10px; background: {ink}">{mark("#ffffff", accD, 44)}{word("#ffffff", accD, 32, -1)}</div>
</div>
<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap"><a href="#top" style="display: inline-flex; align-items: center; height: 30px; padding: 0 12px; border-radius: 7px; background: {ink}; color: #fff; font-size: 12px; font-weight: 600; text-decoration: none">Find my photos</a><a href="#top" style="display: inline-flex; align-items: center; height: 30px; padding: 0 12px; border-radius: 7px; background: {accD}; color: {onacc}; font-size: 12px; font-weight: 600; text-decoration: none">Buy all · 12</a><span style="display: inline-flex; align-items: center; padding: 3px 9px; border-radius: 999px; border: 1px solid {accL}; color: {accL}; font-size: 11px; font-weight: 600">3,912 matched</span><span style="margin-left: auto; display: inline-flex; align-items: flex-end; gap: 6px">{mark(ink, accL, 24)}{mark(ink, accL, 16, False)}</span></div>
<div style="display: flex; gap: 8px">{chip(ink, "Ink")}{chip(accD, "Accent, dark")}{chip(accL, "Accent, light")}{chip(surf, "Surface")}</div>
<div style="font-size: 11px; line-height: 1.5; color: #5A5A55">Accent on ink {tag(cr(accD, ink), 3)} · accent on white {tag(cr(accL, '#ffffff'), 3)} · white on ink {tag(cr('#ffffff', ink), 4.5)} · text on accent {tag(cr(onacc, accD), 4.5)}</div>
</div>''')

# Guide for Royal
INK, LIME = "#2D2A8C", "#D4FF4F"
steps = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900]
def scale(base, light="#FFFFFF", dark="#0B0A2A"):
    out = {}
    tints = {50: .94, 100: .86, 200: .70, 300: .50, 400: .25}
    shades = {600: .18, 700: .36, 800: .54, 900: .70}
    for s in steps:
        if s == 500: out[s] = base
        elif s in tints: out[s] = mix(base, light, tints[s])
        else: out[s] = mix(base, dark, shades[s])
    return out
ind = scale(INK)
lim = scale(LIME, dark="#1E2A00")
lim[700], lim[800], lim[900] = "#5C8A00", "#416600", "#2C4600"
neutral = {"Surface": "#F4F4FA", "Card": "#FFFFFF", "Line": "#DDDDEA", "Muted text": "#5F5F7A", "Text": "#1B1A3F", "Ink": INK}
sem = [("Match", LIME, INK, "found photo, primary action"), ("Success", "#1E8E5A", "#FFFFFF", "payment complete, upload done"),
       ("Warning", "#D08700", "#1B1A3F", "waiting for review, gallery closing"), ("Error", "#C8322B", "#FFFFFF", "failed upload, declined card")]

def scale_row(title, sc, textcol):
    cells = ''.join(f'<div style="display: flex; flex-direction: column; align-items: center; gap: 4px; flex: 1"><div style="width: 100%; height: 44px; border-radius: 8px; background: {sc[s]}; border: 1px solid #00000010; display: flex; align-items: flex-end; justify-content: center; padding-bottom: 4px; font-size: 10px; font-weight: 600; color: {textcol(s)}">{s}</div><div style="font-size: 10px; color: #8a8a82">{sc[s]}</div></div>' for s in steps)
    return f'<div style="display: flex; flex-direction: column; gap: 8px"><div style="font: 600 13px/1.3 Inter, sans-serif">{title}</div><div style="display: flex; gap: 6px">{cells}</div></div>'

ind_text = lambda s: "#FFFFFF" if s >= 400 else INK
lim_text = lambda s: "#1E2A00"

guide = f'''
<div style="display: flex; flex-direction: column; gap: 22px; padding: 28px; background: #fff; border: 1px solid #E2E1DB; border-radius: 16px">
<div style="display: flex; flex-direction: column; gap: 6px"><div style="font: 700 24px/1.15 Outfit, sans-serif; letter-spacing: -0.4px">Design guide · Royal</div><div style="font-size: 13px; line-height: 1.5; color: #5A5A55; max-width: 900px">Indigo is the ink: text, the mark, the header, primary buttons. Lime is the match colour and nothing else: the bracket, the found badge, the one primary action on a page. Everything else is neutral so the photos carry the colour.</div></div>
<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 28px">
{scale_row("Indigo scale · 500 is the ink; 50 to 200 are tinted surfaces; 700 to 900 are the dark mode grounds", ind, ind_text)}
{scale_row("Lime scale · 500 on dark, 700 on white (text and bracket), 50 to 100 as a highlight wash", lim, lim_text)}
</div>
<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 28px">
<div style="display: flex; flex-direction: column; gap: 8px"><div style="font: 600 13px/1.3 Inter, sans-serif">Neutrals · cool, tinted toward indigo</div><div style="display: flex; gap: 6px">{''.join(f'<div style="display: flex; flex-direction: column; gap: 4px; flex: 1"><div style="height: 44px; border-radius: 8px; background: {v}; border: 1px solid #00000010"></div><div style="font-size: 10px; line-height: 1.3; color: #5A5A55">{k}<br><span style="color: #8a8a82">{v}</span></div></div>' for k, v in neutral.items())}</div><div style="font-size: 11px; color: #5A5A55">Text on surface {tag(cr(neutral["Text"], neutral["Surface"]), 4.5)} · muted on surface {tag(cr(neutral["Muted text"], neutral["Surface"]), 4.5)} · ink on surface {tag(cr(INK, neutral["Surface"]), 4.5)}</div></div>
<div style="display: flex; flex-direction: column; gap: 8px"><div style="font: 600 13px/1.3 Inter, sans-serif">Semantic · lime means match, so errors and warnings get their own hues</div><div style="display: flex; gap: 6px">{''.join(f'<div style="display: flex; flex-direction: column; gap: 4px; flex: 1"><div style="height: 44px; border-radius: 8px; background: {bg}; color: {fg}; display: flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 600">{n}</div><div style="font-size: 10px; line-height: 1.3; color: #5A5A55">{use}<br><span style="color: #8a8a82">{bg}</span></div></div>' for n, bg, fg, use in sem)}</div><div style="font-size: 11px; color: #5A5A55">Label contrast {' · '.join(f"{n.lower()} {tag(cr(fg, bg), 4.5)}" for n, bg, fg, use in sem)}</div></div>
</div>
<div style="display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 20px">
<div style="grid-column: span 7; display: flex; flex-direction: column; gap: 12px">
<div style="font: 600 13px/1.3 Inter, sans-serif">Light and dark mode, same components</div>
<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px">
<div style="display: flex; flex-direction: column; gap: 10px; padding: 16px; border-radius: 12px; background: {neutral["Surface"]}; border: 1px solid {neutral["Line"]}; color: {neutral["Text"]}"><div style="display: flex; align-items: center; gap: 8px">{mark(INK, lim[700], 26)}{word(INK, lim[700], 20, -0.6)}</div><div style="font: 700 16px/1.2 Outfit, sans-serif">City Half Marathon 2027</div><div style="display: flex; gap: 8px; flex-wrap: wrap"><a href="#top" style="display: inline-flex; align-items: center; height: 32px; padding: 0 12px; border-radius: 8px; background: {INK}; color: #fff; font-size: 12px; font-weight: 600; text-decoration: none">Find my photos</a><a href="#top" style="display: inline-flex; align-items: center; height: 32px; padding: 0 12px; border-radius: 8px; background: {LIME}; color: {INK}; font-size: 12px; font-weight: 600; text-decoration: none">Buy all</a></div><div style="display: flex; gap: 6px"><span style="padding: 3px 9px; border-radius: 999px; background: {lim[100]}; color: {lim[800]}; font-size: 11px; font-weight: 600">12 found</span><span style="padding: 3px 9px; border-radius: 999px; background: {ind[100]}; color: {INK}; font-size: 11px; font-weight: 600">Gallery open</span></div></div>
<div style="display: flex; flex-direction: column; gap: 10px; padding: 16px; border-radius: 12px; background: {ind[900]}; border: 1px solid {ind[700]}; color: {ind[50]}"><div style="display: flex; align-items: center; gap: 8px">{mark(ind[50], LIME, 26)}{word(ind[50], LIME, 20, -0.6)}</div><div style="font: 700 16px/1.2 Outfit, sans-serif">City Half Marathon 2027</div><div style="display: flex; gap: 8px; flex-wrap: wrap"><a href="#top" style="display: inline-flex; align-items: center; height: 32px; padding: 0 12px; border-radius: 8px; background: {ind[300]}; color: {ind[900]}; font-size: 12px; font-weight: 600; text-decoration: none">Find my photos</a><a href="#top" style="display: inline-flex; align-items: center; height: 32px; padding: 0 12px; border-radius: 8px; background: {LIME}; color: {INK}; font-size: 12px; font-weight: 600; text-decoration: none">Buy all</a></div><div style="display: flex; gap: 6px"><span style="padding: 3px 9px; border-radius: 999px; background: {lim[800]}; color: {LIME}; font-size: 11px; font-weight: 600">12 found</span><span style="padding: 3px 9px; border-radius: 999px; background: {ind[700]}; color: {ind[50]}; font-size: 11px; font-weight: 600">Gallery open</span></div></div>
</div>
</div>
<div style="grid-column: span 5; display: flex; flex-direction: column; gap: 12px">
<div style="font: 600 13px/1.3 Inter, sans-serif">Rules</div>
<div style="display: flex; flex-direction: column; gap: 8px; font-size: 12px; line-height: 1.5; color: #444">
<div><strong>Lime is earned.</strong> One lime element per screen: the found badge in a gallery, the buy button at checkout, the bracket in the mark. Never lime body text, never lime on lime.</div>
<div><strong>On white, use lime 700.</strong> Lime 500 fails contrast on light surfaces, so the light lockup, links and the matched tag use the deeper step.</div>
<div><strong>Indigo carries hierarchy.</strong> 500 for primary buttons and the header, 100 for selected rows and tags, 900 for dark mode grounds.</div>
<div><strong>Staff screens stay neutral.</strong> Organizer and photographer views use indigo and neutrals only; lime appears on match counts alone.</div>
<div><strong>Photos are never tinted.</strong> No indigo overlays on race photos; the bracket and badge sit on the image untouched.</div>
</div>
</div>
</div>
<div style="display: flex; align-items: center; gap: 28px; padding: 18px 22px; border-radius: 12px; background: {INK}; color: #fff">
<div style="display: flex; align-items: center; gap: 12px">{mark("#ffffff", LIME, 44)}{word("#ffffff", LIME, 34, -1)}</div>
<div style="display: flex; align-items: center; gap: 10px"><div style="display: flex; align-items: center; justify-content: center; width: 56px; height: 56px; border-radius: 14px; background: {ind[900]}">{mark("#ffffff", LIME, 40)}</div><div style="display: flex; align-items: center; justify-content: center; width: 56px; height: 56px; border-radius: 50%; background: {LIME}">{mark(INK, "#ffffff", 40, False)}</div><div style="display: flex; align-items: center; justify-content: center; width: 56px; height: 56px; border-radius: 14px; background: #fff">{mark(INK, lim[700], 40, False)}</div></div>
<div style="margin-left: auto; font-size: 12px; line-height: 1.5; color: {ind[100]}; max-width: 420px">App icon on indigo 900, lime avatar with a white bracket, white tile with lime 700. Favicon uses the closed ring.</div>
</div>
</div>'''

page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Royal palette family and guide</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Urbanist:ital,wght@1,800&family=Outfit:wght@500;700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
body{{margin:0}}
a{{color:#555}}a:hover{{color:#333}}
</style>
</helmet>
<div style="width: 1440px; height: 2600px; box-sizing: border-box; padding: 64px 72px; background: #F6F5F0; color: #121212; font-family: Inter, system-ui, sans-serif; display: flex; flex-direction: column; gap: 28px">
<div style="display: flex; flex-direction: column; gap: 8px">
<div style="font-size: 12px; font-weight: 600; letter-spacing: 1.2px; text-transform: uppercase; color: #8a8a82">Round 6 · The Royal family</div>
<h1 style="margin: 0; font: 700 40px/1.1 Outfit, sans-serif; letter-spacing: -0.7px">Indigo and lime, eight ways, then the guide</h1>
<p style="margin: 0; font-size: 14px; line-height: 1.55; color: #5A5A55; max-width: 980px">Four variations move the ink (bluer, deeper, more violet, lighter) and keep the lime. Three keep the Royal indigo and change the accent (mint, sun, coral). Each shows the lockup both ways, the product buttons and tags, the 24 and 16 px marks and measured contrast. Below them, the guide for the chosen pair: tonal scales, neutrals, semantic colours, dark mode and rules.</p>
</div>
<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px">
{''.join(cards)}
</div>
{guide}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{{"$preview":{{"width":1440,"height":2600}}}}'>
class Component extends DCLogic {{
  renderVals() {{ return {{}}; }}
}}
</script>
</body>
</html>
'''
open(OUT, "w", encoding="utf-8").write(page)
for name, note, ink, accD, accL, surf, onacc in V:
    print(f"{name:22} accD/ink {cr(accD, ink):4.1f} accL/white {cr(accL, '#ffffff'):4.1f} white/ink {cr('#ffffff', ink):4.1f} onacc {cr(onacc, accD):4.1f}")
print("ind", ind); print("lim", lim)
print("text/surface", round(cr(neutral['Text'], neutral['Surface']), 1), "muted", round(cr(neutral['Muted text'], neutral['Surface']), 1))
print("lime700/white", round(cr(lim[700], '#ffffff'), 1), "lime800 on lime100", round(cr(lim[800], lim[100]), 1), "LIME on lime800", round(cr(LIME, lim[800]), 1), "ind300 text ind900", round(cr(ind[900], ind[300]), 1))
print(len(page))
