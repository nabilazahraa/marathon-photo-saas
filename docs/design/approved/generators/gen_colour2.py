import html

OUT = r"C:\Users\hp\AppData\Local\Temp\claude\s\480613585483\scratchpad\fotosho-logo\project\Colour2.dc.html"

def lum(h):
    h = h.lstrip('#'); r, g, b = (int(h[i:i+2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

def cr(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)

# name, mood, ink, accent on dark, accent on light, surface light, on-accent text, verdict
P = [
    ("1 · Trail", "forest, hi-vis, the live site", "#173d33", "#def29a", "#7b963c", "#f7f8f2", "#173d33",
     "What fotosho.co runs on today. Lime is running kit and finish arches; nobody in the category is green. Zero retheme."),
    ("2 · Volt", "night race, electric", "#0B1F3A", "#C6FF3D", "#6E9B00", "#F4F6F8", "#0B1F3A",
     "Sharper and more athletic than Trail. Navy photographs well behind warm skin tones. Costs a site retheme from forest to navy."),
    ("3 · Tangerine", "energy, finisher's grin", "#1C1C1A", "#FF7A1A", "#D95A00", "#F7F5F1", "#1C1C1A",
     "The warmth of coral without the warning. Orange is also a race safety colour (cones, marshals). Close to Flashframe's orange."),
    ("4 · Sunrise", "early start line, trust", "#14213D", "#FFB703", "#B8810A", "#F6F6F2", "#14213D",
     "Navy and amber is the classic sports-institution pair. Calm, premium, a bit corporate. FotoOwl's yellow sits nearby."),
    ("5 · Ribbon", "finish ribbon, celebration", "#2A1A3E", "#FF3D8A", "#C4176A", "#F8F4F7", "#2A1A3E",
     "Nobody in race photography is pink. Very ownable, very consumer, and it photographs beautifully on dark. Less neutral for organizers."),
    ("6 · Aqua", "cool, technical, water stations", "#121212", "#2EE6C5", "#0E8F7B", "#F3F6F5", "#121212",
     "Clean tech feel, strong on ink. Teal is already Marathon-Photos.live's colour, so less ownable than it looks."),
    ("7 · Terracotta", "trail, dust, earth", "#2B1D16", "#E8603A", "#C2461F", "#F7F2EC", "#2B1D16",
     "Warm, grounded, grown-up. Right for trail and ultra events, softer for city marathons. Still in the red family."),
    ("8 · Royal", "bold, young, loud", "#2D2A8C", "#D4FF4F", "#5C8A00", "#F4F4FA", "#2D2A8C",
     "Indigo and lime is the loudest pair here. Great app icon, strong on social, tiring across a whole dashboard."),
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

def sw(hexv, label):
    return ('<div style="display: flex; flex-direction: column; gap: 5px; flex: 1"><div style="height: 30px; border-radius: 7px; background: %s; border: 1px solid #00000014"></div>'
            '<div style="font-size: 11px; line-height: 1.3; color: #5A5A55">%s<br><span style="color: #8a8a82">%s</span></div></div>' % (hexv, html.escape(label), hexv))

cards = []
for name, mood, ink, accD, accL, surf, onacc, verdict in P:
    c_accD_ink = cr(accD, ink)
    c_accL_white = cr(accL, "#ffffff")
    c_ink_white = cr(ink, "#ffffff")
    c_onacc = cr(onacc, accD)
    def tag(v, need):
        ok = v >= need
        col = "#2f6b3a" if ok else "#9b3d2f"
        return '<span style="color: %s; font-weight: 600">%.1f:1</span>' % (col, v)
    card = f'''
<div style="display: flex; flex-direction: column; gap: 14px; padding: 22px; background: #fff; border: 1px solid #E2E1DB; border-radius: 16px">
<div style="display: flex; align-items: baseline; justify-content: space-between; gap: 12px"><span style="font: 700 17px/1.2 Outfit, sans-serif">{name}</span><span style="font-size: 12px; color: #8a8a82">{mood}</span></div>
<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px">
<div style="display: flex; align-items: center; justify-content: center; gap: 12px; height: 112px; border-radius: 12px; background: {surf}; border: 1px solid #00000010">{mark(ink, accL, 56)}{word(ink, accL, 42, -1.3)}</div>
<div style="display: flex; align-items: center; justify-content: center; gap: 12px; height: 112px; border-radius: 12px; background: {ink}">{mark("#ffffff", accD, 56)}{word("#ffffff", accD, 42, -1.3)}</div>
</div>
<div style="display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: 12px">
<div style="position: relative; height: 128px; border-radius: 12px; overflow: hidden; background: #3a3a36"><div data-picture-slot style="position: absolute; inset: 0; display: flex; align-items: flex-start; justify-content: flex-end; padding: 8px; background: #3a3a36; color: #9a9a94; font-size: 11px">Race photo</div><svg viewBox="0 0 100 100" width="76" height="76" fill="none" aria-hidden="true" style="position: absolute; left: 62px; top: 14px"><path d="M8 36V22q0-14 14-14h14" stroke="#fff" stroke-width="8" stroke-linecap="round"/><path d="M92 64v14q0 14-14 14H64" stroke="{accD}" stroke-width="8" stroke-linecap="round"/></svg><div style="position: absolute; left: 8px; bottom: 8px; display: inline-flex; align-items: center; gap: 6px; padding: 4px 8px; border-radius: 6px; background: {accD}; color: {onacc}; font-size: 11px; font-weight: 600"><span style="font: 700 12px/1 Outfit, sans-serif">2041</span><span>Found</span></div></div>
<div style="display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 12px; background: {surf}; border: 1px solid #00000010; color: {ink}">
<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap"><a href="#top" style="display: inline-flex; align-items: center; height: 34px; padding: 0 14px; border-radius: 8px; background: {ink}; color: #fff; font-size: 13px; font-weight: 600; text-decoration: none">Find my photos</a><a href="#top" style="display: inline-flex; align-items: center; height: 34px; padding: 0 14px; border-radius: 8px; background: {accD}; color: {onacc}; font-size: 13px; font-weight: 600; text-decoration: none">Buy all · 12</a><a href="#top" style="font-size: 13px; color: {accL}; text-decoration: underline; text-underline-offset: 3px">View gallery</a></div>
<div style="display: flex; align-items: center; gap: 10px"><span style="display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px; border-radius: 999px; background: {ink}; color: #fff; font-size: 11px; font-weight: 600">Gallery open</span><span style="display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px; border-radius: 999px; border: 1px solid {accL}; color: {accL}; font-size: 11px; font-weight: 600">3,912 matched</span><span style="margin-left: auto; display: inline-flex; align-items: flex-end; gap: 6px">{mark(ink, accL, 24)}{mark(ink, accL, 16, False)}</span></div>
<div style="font-size: 11px; line-height: 1.5; color: #5A5A55">Contrast · accent on dark {tag(c_accD_ink, 3)} · accent on white {tag(c_accL_white, 3)} · ink on white {tag(c_ink_white, 4.5)} · text on accent {tag(c_onacc, 4.5)}</div>
</div>
</div>
<div style="display: flex; gap: 10px">{sw(ink, "Ink · text, mark, header")}{sw(accD, "Accent on dark · bracket, dot, buttons")}{sw(accL, "Accent on light · bracket, links")}{sw(surf, "Surface · pages")}</div>
<div style="font-size: 13px; line-height: 1.5; color: #444">{html.escape(verdict)}</div>
</div>'''
    cards.append(card)

page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>More colour options for the Stride mark</title>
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
<div style="width: 1440px; height: 2640px; box-sizing: border-box; padding: 64px 72px; background: #F6F5F0; color: #121212; font-family: Inter, system-ui, sans-serif; display: flex; flex-direction: column; gap: 28px">
<div style="display: flex; flex-direction: column; gap: 8px">
<div style="font-size: 12px; font-weight: 600; letter-spacing: 1.2px; text-transform: uppercase; color: #8a8a82">Round 5b · Eight palettes in detail</div>
<h1 style="margin: 0; font: 700 40px/1.1 Outfit, sans-serif; letter-spacing: -0.7px">Same mark, eight colour worlds</h1>
<p style="margin: 0; font-size: 14px; line-height: 1.55; color: #5A5A55; max-width: 980px">Every palette is one ink, one accent in two strengths (a bright one for dark surfaces, a deeper one for white, so the bracket never fades) and one page surface. Each card shows the lockup both ways, the bracket on a photo with the found badge, the buttons and tags the product would use, the 24 and 16 px marks, and measured contrast. Green numbers pass; red numbers mean that colour must not carry text at that size.</p>
</div>
<div style="display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px">
{''.join(cards)}
</div>
<div style="display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 20px">
<div style="display: flex; flex-direction: column; gap: 6px; padding: 18px 20px; border-radius: 14px; background: #121212; color: #fff"><div style="font: 600 14px/1.3 Inter, sans-serif">Shortlist</div><div style="font-size: 13px; line-height: 1.5; color: #c9c9c2">Trail if you want zero retheme and the most ownable colour. Volt if you want it sportier and accept a navy site. Ribbon if you want to be unmistakable to runners and are fine being bold for organizers.</div></div>
<div style="display: flex; flex-direction: column; gap: 6px; padding: 18px 20px; border-radius: 14px; background: #fff; border: 1px solid #E2E1DB"><div style="font: 600 14px/1.3 Inter, sans-serif">Why two accent strengths</div><div style="font-size: 13px; line-height: 1.5; color: #5A5A55">Bright accents (lime, volt, aqua, amber) glow on dark and vanish on white. The deeper twin keeps the bracket visible in the light lockup and keeps links readable. Same hue, so it still reads as one brand.</div></div>
<div style="display: flex; flex-direction: column; gap: 6px; padding: 18px 20px; border-radius: 14px; background: #fff; border: 1px solid #E2E1DB"><div style="font: 600 14px/1.3 Inter, sans-serif">Try any of them live</div><div style="font-size: 13px; line-height: 1.5; color: #5A5A55">Open the round 2 System board, press Tweaks, and paste the ink and accent hex from a card. Every lockup on that board recolours at once.</div></div>
</div>
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{{"$preview":{{"width":1440,"height":2640}}}}'>
class Component extends DCLogic {{
  renderVals() {{ return {{}}; }}
}}
</script>
</body>
</html>
'''
open(OUT, "w", encoding="utf-8").write(page)
for name, mood, ink, accD, accL, surf, onacc, verdict in P:
    print(f"{name:16} accD/ink {cr(accD, ink):4.1f}  accL/white {cr(accL, '#ffffff'):4.1f}  ink/white {cr(ink, '#ffffff'):4.1f}  onacc/accD {cr(onacc, accD):4.1f}")
print(len(page))
