"""Render the Ujās book: book/ujas-book.html -> ../Ujas-Design-Language.pdf and ../book/cover.png.

    python book/build_book.py           (Playwright with Chromium)

Values are read from tools/build.py, so the book cannot disagree with the tokens. Components on the component pages are
live HTML styled by reference/ujas-components.css in both themes.
"""
from __future__ import annotations

import html
import importlib.util
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ujas_build", KIT / "tools" / "build.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
R = B.RESOLVED
P = B.PRIMS
N = 22


def e(s):
    return html.escape(str(s))


def page(n, kicker, body, theme="light", cls=""):
    head = "" if n == 1 else f'<div class="run"><span>UJĀS · DESIGN LANGUAGE 1.0</span><span>{n:02d} · {e(kicker.upper())}</span></div>'
    foot = "" if n == 1 else (f'<div class="foot"><span>DIXANT PATEL · DECEMBER 2026</span>'
                              f'<span class="ticks">{"".join("<i class=on></i>" if i < n else "<i></i>" for i in range(N))}</span><span>{n:02d} / {N}</span></div>')
    return f'<section class="page uj {cls}" data-theme="{theme}">{head}<div class="inner">{body}</div>{foot}</section>'


def zone_strip(height=14):
    return '<div class="zstrip" style="height:%dpx">%s</div>' % (height, "".join(
        f'<i style="background:{v}"></i>' for k, v in P["zone"].items()))


def chip(hex_, label, sub=""):
    return f'<div class="sw"><span class="c" style="background:{hex_}"></span><b>{e(label)}</b><code>{hex_}</code><small>{e(sub)}</small></div>'


def theme_palette(t):
    groups = [("Grounds", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "bg.inverse"]),
              ("Ink and edges", ["text.primary", "text.secondary", "text.tertiary", "text.disabled", "border.strong", "border.subtle"]),
              ("The one light", ["accent.fill", "accent.fill-hover", "accent.text", "accent.soft", "accent.on"]),
              ("Focus and state", ["focus.ring", "focus.halo", "state.selected", "state.skeleton", "state.text-selection"]),
              ("Status", ["positive.text", "negative.text", "caution.text", "caution.fill", "info.text"])]
    out = []
    for name, keys in groups:
        out.append(f'<h4>{name}</h4><div class="sws">' + "".join(chip(R[t][k], k, B.DESCRIPTIONS.get(k, "")) for k in keys) + "</div>")
    return "".join(out)


def contrast_summary():
    rows, _ = B.check()
    lowest = {}
    for theme, fg, g, a, b, r, need in rows:
        k = (fg, need)
        if k not in lowest or r < lowest[k].get(theme, (99,))[0]:
            lowest.setdefault(k, {})[theme] = (r, g)
    body = "".join(f'<tr><td><code>{e(fg)}</code></td><td>{need}</td>' + "".join(
        f'<td><b>{lowest[(fg, need)][t][0]:.2f}</b> <span class="g">on {e(lowest[(fg, need)][t][1])}</span></td>' for t in ("savar", "rat")) + "</tr>"
        for (fg, need) in lowest if not fg.startswith("data.series"))
    series = min(r for theme, fg, g, a, b, r, need in rows if fg.startswith("data.series"))
    return (f'<table class="t"><thead><tr><th>Foreground</th><th>Needs</th><th>Savār, lowest</th><th>Rāt, lowest</th></tr></thead><tbody>{body}'
            f'<tr><td><code>data.series-1..8</code></td><td>3</td><td colspan="2">lowest of 32 pairs: <b>{series:.2f}</b></td></tr></tbody></table>')


def type_rows():
    out = []
    for k, (fam, s, lh, w, wd, t, case) in B.TYPE.items():
        sample = {"display": "Expose for what matters", "title": "Expose for what matters", "heading": "Nothing clipped",
                  "subheading": "Revealed on approach", "readout": "Section label", "numeral": "1,240 · 87%",
                  "code": "--uj-accent-fill: #447202;", "exif": "1/250 s · f/8 · ISO 100"}.get(k, "Twelve frames still need sorting.")
        out.append(f'<div class="ts"><div><b>{k}</b><code>{s}/{lh} · {w if isinstance(w, int) else "400/380"} · {wd}%</code></div>'
                   f'<div class="uj-{"body-long" if k == "body-long" else k}" style="{"font:var(--uj-type-body)" if k == "body" else ""}">{e(sample)}</div></div>')
    return "".join(out)


COMP_A = """<div class="demo">
<div class="r"><button class="uj-button is-primary">Primary</button><button class="uj-button is-primary is-hover">Hover</button><button class="uj-button is-primary is-focus">Focus</button><button class="uj-button" >Secondary</button><button class="uj-button" disabled>Disabled</button></div>
<div class="r"><button class="uj-button is-quiet">Quiet</button><button class="uj-button is-destructive">Delete 12</button><button class="uj-button is-primary" aria-busy="true"><span class="uj-button-label">Saving</span></button></div>
<div class="r"><div class="uj-field" style="flex:1"><label>Place</label><input class="uj-input" placeholder="Name or origin"></div><div class="uj-field is-invalid" style="flex:1"><label>Seeds</label><input class="uj-input" value="six" aria-invalid="true"><span class="uj-error">Use a whole number.</span></div></div>
<div class="r"><label class="uj-check"><input type="checkbox" checked>On</label><label class="uj-check"><input type="checkbox">Off</label><label class="uj-check"><input type="radio" checked>Chosen</label><label class="uj-switch"><input type="checkbox" role="switch" checked><span>Switch</span></label></div>
<div class="r"><button class="uj-chip" aria-pressed="true">Filter on</button><button class="uj-chip" aria-pressed="false">Off</button><span class="uj-badge is-positive">Viable</span><span class="uj-badge is-caution">Low</span><span class="uj-badge is-info">Testing</span><span class="uj-badge is-negative">Failed</span></div>
<div class="uj-meter" style="--value:62%"><span class="uj-label">Importing 62 of 100</span><div class="uj-meter-track"><div class="uj-meter-fill"></div></div><div class="uj-meter-pointer"></div></div>
</div>"""

COMP_B = """<div class="demo">
<div class="uj-tabs" role="tablist"><button role="tab" aria-selected="true">All <span class="uj-count">48</span></button><button role="tab" aria-selected="false">Landscape</button><button role="tab" aria-selected="false">Night</button></div>
<div class="r" style="align-items:flex-start"><nav class="uj-nav" style="width:46%"><a aria-current="page">Accessions <span class="uj-count">248</span></a><a>Tests <span class="uj-count">31</span></a><a>Archive</a></nav>
<div class="uj-menu" style="width:50%"><button role="menuitem">Open</button><button role="menuitem" class="is-hover">Duplicate <kbd>⌘D</kbd></button><button role="menuitem" class="is-destructive">Delete</button></div></div>
<table class="uj-table is-dense"><thead><tr><th>Accession</th><th class="is-num">Seeds</th><th>State</th></tr></thead><tbody>
<tr><td>Kale, Lacinato <span class="uj-exif">AC-01040</span></td><td class="is-num">1,368</td><td><span class="uj-badge is-positive">Viable</span></td></tr>
<tr aria-selected="true"><td>Barley, Hulless <span class="uj-exif">AC-01047</span></td><td class="is-num">530</td><td><span class="uj-badge is-info">Testing</span></td></tr>
<tr><td>Bean, Runner <span class="uj-exif">AC-01054</span></td><td class="is-num">93</td><td><span class="uj-badge is-caution">Low</span></td></tr></tbody></table>
<div class="mini"><b class="uj-subheading">Delete 12 frames?</b><span class="uj-small uj-secondary">They leave the library. Edited frames are kept.</span><div class="r" style="justify-content:flex-end"><button class="uj-button is-small">Cancel</button><button class="uj-button is-small is-destructive">Delete 12 frames</button></div></div>
<div class="uj-banner is-caution"><span>Check-in closes in 15 minutes.</span></div>
</div>"""


def both(inner):
    return (f'<div class="pair"><div class="half uj" data-theme="light"><span class="uj-readout">Savār</span>{inner}</div>'
            f'<div class="half uj" data-theme="dark"><span class="uj-readout">Rāt</span>{inner}</div></div>')


def pages():
    out = []
    out.append(page(1, "", f"""
      <div class="cover">
        <div class="top"><span class="uj-readout">Design language</span><span class="uj-readout">1.0 · December 2026</span></div>
        <div class="mid">
          <div class="gu" lang="gu">ઉજાસ</div>
          <h1>Ujās</h1>
          <p class="sub">A design language of measured light.</p>
          <p class="by">by Dixant Patel</p>
        </div>
        {zone_strip(22)}
        <div class="scale-l"><span>0</span><span>zone</span><span>50</span><span>zone</span><span>100</span></div>
        <div class="cards">
          <div class="cc uj" data-theme="light"><span class="uj-readout">Savār · સવાર · morning</span><b>The day exposure</b><div class="dots">{''.join(f'<i style="background:{R["savar"][k]}"></i>' for k in ['bg.canvas','text.primary','accent.fill','positive.text','info.text','caution.fill','negative.text'])}</div></div>
          <div class="cc uj" data-theme="dark"><span class="uj-readout">Rāt · રાત · night</span><b>The night exposure</b><div class="dots">{''.join(f'<i style="background:{R["rat"][k]}"></i>' for k in ['bg.canvas','text.primary','accent.fill','positive.text','info.text','caution.fill','negative.text'])}</div></div>
        </div>
        <div class="cfoot"><div><span class="uj-readout">Type</span><p>Anek Gujarati and Martian Mono, SIL Open Font License</p></div>
          <div><span class="uj-readout">Tokens</span><p>DTCG JSON, CSS, 162 measured contrast pairs</p></div>
          <div><span class="uj-readout">Use</span><p>Any product, light and dark. MIT licence.</p></div></div>
      </div>""", theme="dark", cls="is-cover"))

    out.append(page(2, "Read me first", f"""
      <span class="n">01</span><h2>Read me first</h2>
      <p class="lead"><i>Ujās</i> (ઉજાસ, <i>oo-JAAS</i>) means light, brightness, radiance. It is a complete design language: a feeling, six principles, a fixed set of values, and components built from them, for any product.</p>
      <div class="c2"><div><h5>The one idea</h5><p>An interface is a scene to be metered. Decide what matters, measure the light, and place each element on the right step of a tonal scale. Nothing clipped, nothing muddy; detail that isn't needed yet waits until you come closer.</p>
        <h5>Two exposures</h5><p>Savār (morning) and Rāt (night) are two readings of the same scene, each metered for its surround, not a picture and its negative.</p></div>
        <div><h5>How to read this book</h5><p>Pages 3 to 5: the feeling and principles. 6 to 11: colour. 12 to 13: type. 14 to 15: form and motion. 16 to 18: components and patterns. 19 to 20: specimens. 21: adoption and tokens.</p>
        <h5>Where the values live</h5><p><code>tools/build.py</code> is the only source. <code>tokens/</code> holds DTCG JSON and CSS generated from it, and every number in this book is printed from it too.</p></div></div>
      <table class="t sp"><thead><tr><th>Word</th><th>Script</th><th>Say</th><th>Meaning</th><th>Used for</th></tr></thead><tbody>
        <tr><td>Ujās</td><td lang="gu">ઉજાસ</td><td>oo-JAAS</td><td>light, brightness, radiance</td><td>the language</td></tr>
        <tr><td>Savār</td><td lang="gu">સવાર</td><td>suh-VAAR</td><td>morning</td><td>the light theme</td></tr>
        <tr><td>Rāt</td><td lang="gu">રાત</td><td>raat</td><td>night</td><td>the dark theme</td></tr></tbody></table>"""))

    out.append(page(3, "The feeling", """
      <span class="n">02</span><h2>The feeling</h2>
      <p class="quote">Calm certainty under any light. A well-exposed photograph shows everything that matters, clips nothing, and rewards a closer look.</p>
      <div class="c3"><div class="k"><h5>Quiet</h5><p>Tone carries the structure. Colour waits for meaning.</p></div><div class="k"><h5>Exact</h5><p>Every edge and number measured, tabular, aligned.</p></div><div class="k"><h5>Clear</h5><p>True greys that show colour as it is.</p></div>
        <div class="k"><h5>Oriented</h5><p>One light says where you are or what to do.</p></div><div class="k"><h5>Patient</h5><p>Motion with mass, settling, never bouncing.</p></div><div class="k"><h5>Rewarding</h5><p>Detail arrives as you come closer.</p></div></div>
      <table class="t sp"><thead><tr><th>Intended</th><th>Not intended</th></tr></thead><tbody>
        <tr><td>quiet, exact, trustworthy</td><td>sterile, cold, clinical</td></tr><tr><td>tonal, photographic, measured</td><td>decorative, glossy, neon</td></tr>
        <tr><td>one clear light</td><td>many accents competing</td></tr><tr><td>plain words, precise numbers</td><td>jargon, hype, exclamation marks</td></tr>
        <tr><td>rooted in its name and script</td><td>symbolic decoration, astrology, religious motifs</td></tr></tbody></table>"""))

    pr = [("Expose for what matters.", "Each view has one subject. Give it the light; let tone do the rest. If two elements compete for the accent, one of them is wrong."),
          ("Nothing clipped.", "Every text, edge and indicator is measured against the ground it sits on, tints included. No claim the eye can't verify."),
          ("Re-expose, don't invert.", "Night is a second exposure: wider surface steps, lighter type, rim light, because perception changes with the surround."),
          ("Revealed on approach.", "Calm at a distance, detailed up close. Hover, focus or selection bring secondary detail. Touch always shows it."),
          ("Mark the zero.", "Always show where the person is and where they began: the current place, the start, the zero on a scale."),
          ("Weight without force.", "Motion starts promptly and settles. No bounce, no overshoot. The interface remembers what you set.")]
    out.append(page(4, "Principles", '<span class="n">03</span><h2>Six principles</h2><p class="lead">In priority order. When two disagree, the earlier one wins.</p>'
                    + "".join(f'<div class="pr"><span class="uj-numeral">{i + 1}</span><div><h3>{t}</h3><p>{d}</p></div></div>' for i, (t, d) in enumerate(pr))))

    out.append(page(5, "Two exposures", f"""
      <span class="n">04</span><h2>Two exposures, one scene</h2>
      <p class="lead">Savār and Rāt share every size, radius, spacing and duration. What changes is how the scene is metered.</p>
      <div class="two"><div class="tc uj" data-theme="light"><span class="uj-readout">Savār · morning</span><h3>Close steps</h3><p>Canvas, surface and raised differ by 2 to 3 L*. A soft, low shadow gives depth. Body text 400.</p>
        <div class="steps">{''.join(f'<i style="background:{R["savar"][k]}"><span>{k.split(".")[1]}</span></i>' for k in ['bg.sunken','bg.canvas','bg.surface','bg.raised'])}</div></div>
        <div class="tc uj" data-theme="dark"><span class="uj-readout">Rāt · night</span><h3>Wide steps</h3><p>Surfaces 4 to 5 L* apart, so they survive a bright room. Rim light instead of shadow. Body text 380, small text tracked open.</p>
        <div class="steps">{''.join(f'<i style="background:{R["rat"][k]}"><span>{k.split(".")[1]}</span></i>' for k in ['bg.sunken','bg.canvas','bg.surface','bg.raised'])}</div></div></div>
      <table class="t"><thead><tr><th></th><th>Savār</th><th>Rāt</th><th>Why</th></tr></thead><tbody>
        <tr><td>Surface step</td><td>2 to 3 L*</td><td>4 to 5 L*</td><td>dark-grey differences shrink in a bright surround</td></tr>
        <tr><td>Accent</td><td>leaf L 0.50, white text</td><td>leaf L 0.80, dark text</td><td>9:1 on the night canvas without glow</td></tr>
        <tr><td>Body weight</td><td>400</td><td>380</td><td>light text on dark spreads optically</td></tr>
        <tr><td>Small text tracking</td><td>0.005em</td><td>0.012em</td><td>same reason</td></tr>
        <tr><td>Depth</td><td>shadow</td><td>rim light + 1 px ring</td><td>shadows vanish on dark ground</td></tr>
        <tr><td>Status tints</td><td>over surface</td><td>over canvas</td><td>keeps status text at 4.5:1 on its own tint</td></tr></tbody></table>"""))

    zones = "".join(f'<div class="z"><i style="background:{v}"></i><b>zone-{k}</b><code>{v}</code></div>' for k, v in P["zone"].items())
    out.append(page(6, "Zones", f"""<span class="n">05</span><h2>The zone scale</h2>
      <p class="lead">Neutrals are true greys, named by their lightness (CIE L*). zone-50 is the 18% grey card a light meter aims for. Surfaces, text and edges are chosen by stepping along this scale, never by eye.</p>
      <div class="zones">{zones}</div>
      <p class="note">True grey because a tinted neutral quietly colours every photograph and chart placed on it. Text never sits on zone-00 or zone-100: nothing clipped.</p>"""))

    fams = "".join(f'<div class="fam"><b>{f}</b><span class="g">{e(B.HUES[f][2])}</span><div class="ramp">' + "".join(
        f'<i style="background:{P[f][str(s)]}" title="{s}"><span>{s}</span></i>' for s in B.STEPS) + "</div></div>" for f in B.HUES)
    spec_ = "".join(f'<div class="fam"><b>{t}</b><div class="ramp" style="grid-template-columns:repeat(8,1fr)">' + "".join(
        f'<i style="background:{v}"><span>{k}</span></i>' for k, v in P[f"spectrum-{t}"].items()) + "</div></div>" for t in ("savar", "rat"))
    out.append(page(7, "Hues", f"""<span class="n">06</span><h2>The one light, and four meanings</h2>
      <p class="lead">Each hue family is built in OKLCH at a fixed hue and named by lightness ×100. Leaf is the only colour in the chrome; the others mean something.</p>
      {fams}<h4>Dispersion: the data palette</h4><p class="small">A spectrum at one lightness, in wavelength order, like white light through a prism. Every mark is 3:1 on surface and raised; pair with markers or labels.</p>{spec_}"""))

    out.append(page(8, "Colour · Savār", '<span class="n">07</span><h2>Colour: Savār</h2>' + theme_palette("savar")))
    out.append(page(9, "Colour · Rāt", '<span class="n">08</span><h2>Colour: Rāt</h2>' + theme_palette("rat"), theme="dark"))

    out.append(page(10, "States and rules", """<span class="n">09</span><h2>States, and when each colour may appear</h2>
      <table class="t"><thead><tr><th>State</th><th>Token</th><th>How</th></tr></thead><tbody>
      <tr><td>Hover</td><td><code>state.hover</code></td><td>5 to 6% wash of ink over what is underneath</td></tr>
      <tr><td>Pressed</td><td><code>state.pressed</code></td><td>9 to 10% wash; nothing moves</td></tr>
      <tr><td>Selected</td><td><code>state.selected</code> + <code>-line</code></td><td>leaf tint and a 3 px leaf line on the leading edge</td></tr>
      <tr><td>Focus</td><td><code>focus.ring</code> + <code>halo</code></td><td>the AF frame: 2 px halo, then 2 px neutral ring</td></tr>
      <tr><td>Disabled</td><td><code>text.disabled</code></td><td>flat, no border; never the only cue</td></tr>
      <tr><td>Loading</td><td><code>state.skeleton</code></td><td>2 s breathing between two zones; static with reduced motion</td></tr></tbody></table>
      <table class="t sp"><thead><tr><th>Colour</th><th>May</th><th>May not</th></tr></thead><tbody>
      <tr><td>Leaf (accent)</td><td>one primary action per view, the current place, selection, ticked controls, the meter, links</td><td>decorate; mean success; fill large areas; appear as two competing calls to action</td></tr>
      <tr><td>Positive</td><td>done, healthy, gained</td><td>mean selected or primary</td></tr>
      <tr><td>Negative</td><td>errors, failures, destructive confirmation</td><td>ordinary workflow states (a declined request is a state with a label)</td></tr>
      <tr><td>Caution</td><td>needs attention soon</td><td>yellow text on Savār (use caution.text)</td></tr>
      <tr><td>Info</td><td>neutral notices</td><td>act as a second accent</td></tr>
      <tr><td>Data series</td><td>chart marks and keys</td><td>chrome or status</td></tr></tbody></table>"""))

    out.append(page(11, "Contrast", '<span class="n">10</span><h2>Contrast, measured</h2><p class="lead">Every pair a component may rely on, in both themes, after compositing tints and washes over their real ground. Text 4.5:1; edges, indicators and chart marks 3:1. The build refuses to write tokens if any pair fails. The full matrix is <code>tokens/contrast.md</code>.</p>'
                    + contrast_summary() + '<p class="note">Exempt by design: text.disabled (disabled controls), border.subtle (decorative dividers), state.skeleton and data.grid (decorative).</p>'))

    out.append(page(12, "Type", f"""<span class="n">11</span><h2>Type</h2>
      <p class="lead"><b>Anek Gujarati</b> carries Latin and Gujarati in one variable family, width 75 to 125: one voice in two scripts, and condensed display and readouts without a second family. <b>Martian Mono</b>, narrow and instrument-like, sets code and technical values. Both are SIL OFL and bundled.</p>
      {type_rows()}"""))

    out.append(page(13, "Type rules", """<span class="n">12</span><h2>Type in use</h2>
      <div class="c2"><div><h5>Rules</h5><ul><li>Tabular numerals in tables, counters, prices and times; numbers right-aligned in columns.</li><li>Hierarchy by size and weight before colour; never emphasise text with the accent.</li><li>Capitals only in <code>readout</code>.</li><li>Nothing a person must read below 12 px.</li><li>Reading: 18/30 at 60 to 72 characters.</li><li>No italic in Anek: emphasise with weight; set <code>font-synthesis: none</code>.</li><li>Rāt sets body weight 380 and opens small tracking by itself.</li></ul></div>
      <div><h5>Gujarati and other scripts</h5><p class="gu" lang="gu">સવારનો પ્રકાશ નરમ હોય છે.</p><p class="small">"Morning light is soft." Gujarati gets line height 1.6 in interfaces and 1.7 in reading, no tracking, never capitals or readout style.</p>
      <ul><li>Anek's sibling families (Devanagari, Bangla and others) share metrics: swap the family, keep the tokens.</li><li>Format numbers and dates with the locale; keep tabular figures.</li><li>Allow 30% text growth; wrap before truncating.</li><li>Use logical properties; the zero pointer and selection line flip for right-to-left.</li></ul></div></div>"""))

    sp = "".join(f'<div class="spc"><i style="width:{v}px"></i><code>{v}</code></div>' for v in B.SPACE if v)
    rd = "".join(f'<div class="rad"><i style="border-radius:{min(v, 40)}px"></i><code>{k} {v if v < 999 else ""}</code></div>' for k, v in B.RADIUS.items() if k != "none")
    out.append(page(14, "Form", f"""<span class="n">13</span><h2>Space, shape and depth</h2>
      <div class="c2"><div><h5>Space in whole and half stops</h5>{sp}<p class="note">Whole stops double (2, 4, 8 … 128); half stops sit between (3, 6, 12 … 96). Controls 32 / 40 / 48; rows 36 / 44 / 56.</p></div>
      <div><h5>Corners</h5><div class="rads">{rd}</div><p class="note">Modest, so tone does the work: 3 badges and images, 5 controls, 8 cards and menus, 13 dialogs.</p>
      <h5 class="sp">Depth</h5>{both('<div class="elev"><div style="box-shadow:var(--uj-elevation-e1)">e1</div><div style="box-shadow:var(--uj-elevation-e2)">e2</div><div style="box-shadow:var(--uj-elevation-e3)">e3</div></div>')}
      <p class="note">Savār: soft low shadow. Rāt: rim light, a lit top edge and a 1 px ring.</p></div></div>"""))

    mv = "".join(f'<tr><td><code>{k}</code></td><td>{v} ms</td><td>{s}</td><td>{u}</td></tr>' for (k, v), s, u in zip(
        B.DURATION.items(), ["1/15 s", "1/8 s", "1/4 s", "1/2 s", "1 s"], ["hover, colour", "toggles, menus, reveal", "dialogs, drawers, theme change", "large layout changes", "ambient loops"]))
    out.append(page(15, "Motion", f"""<span class="n">14</span><h2>Motion: shutter timing</h2>
      <p class="lead">Durations are shutter speeds. Easing has mass: a prompt start and a long, gentle stop. Nothing bounces.</p>
      <div class="c2"><div><table class="t"><thead><tr><th>Token</th><th>Duration</th><th>Shutter</th><th>Use</th></tr></thead><tbody>{mv}</tbody></table></div>
      <div><table class="t"><tbody><tr><td><code>settle</code></td><td>cubic-bezier(0.32, 0, 0.15, 1)</td><td>entering</td></tr><tr><td><code>exit</code></td><td>cubic-bezier(0.4, 0, 1, 1)</td><td>leaving, one step shorter</td></tr><tr><td><code>move</code></td><td>cubic-bezier(0.5, 0, 0.15, 1)</td><td>position, sweeps</td></tr></tbody></table>
      <svg viewBox="0 0 200 110" class="curve"><path d="M10 100 L190 100 M10 100 L10 8" stroke="var(--uj-border-strong)"/><path d="M10 100 C 67 100, 37 8, 190 8" fill="none" stroke="var(--uj-accent-fill)" stroke-width="2.5"/></svg></div></div>
      <ul class="sp"><li>Things move 4 to 8 px and fade; no flying, no scale on press, no parallax.</li><li>Switching theme cross-fades colour over <code>base</code>: the one time the whole screen changes.</li><li>Under prefers-reduced-motion every duration is 0 ms and loops stop. Meaning never depends on motion.</li></ul>"""))

    out.append(page(16, "Components I", '<span class="n">15</span><h2>Components: controls and status</h2><p class="lead">Live components from reference/ujas-components.css, the same markup in both themes.</p>' + both(COMP_A)))
    out.append(page(17, "Components II", '<span class="n">16</span><h2>Components: places, lists, overlays</h2><p class="lead">The zero pointer marks the current place. Selection is a tint plus a leading line. Destructive dialogs name the loss.</p>' + both(COMP_B)))

    out.append(page(18, "Patterns", """<span class="n">17</span><h2>Patterns</h2>
      <div class="c2"><div><h5>State without colour</h5><table class="t"><tbody>
        <tr><td>current place</td><td>zero pointer, weight 600</td></tr><tr><td>current tab</td><td>underline</td></tr><tr><td>selected row</td><td>leading line, aria-selected</td></tr>
        <tr><td>filter on</td><td>dot before label, aria-pressed</td></tr><tr><td>switch on</td><td>thumb position, On/Off text</td></tr><tr><td>status</td><td>word and icon</td></tr>
        <tr><td>invalid</td><td>message and icon</td></tr><tr><td>chart series</td><td>markers, dashes, labels</td></tr><tr><td>focus</td><td>ring shape</td></tr></tbody></table></div>
      <div><h5>Keyboard</h5><table class="t"><tbody><tr><td>Tab</td><td>next control; focus always visible</td></tr><tr><td>Arrows</td><td>within tabs, menus, radios, segmented, sliders</td></tr>
        <tr><td>Enter / Space</td><td>activate; Space toggles</td></tr><tr><td>Escape</td><td>close; focus returns to the opener</td></tr></tbody></table>
        <h5 class="sp">Flows</h5><ul><li>Search leads; filters are chips; the count is always in words.</li><li>Reversible actions act and offer Undo; irreversible ones confirm with the count.</li><li>Validate on submit, then live while fixing; focus the first problem.</li><li>One primary action per step; end on a done state with a reference.</li></ul></div></div>"""))

    out.append(page(19, "Specimen · workspace", '<span class="n">18</span><h2>Specimen: a dense workspace</h2><p class="lead">Synthetic seed-library data. Search, filter chips, two rows selected with the bulk bar, a row revealing its action on approach, charts with markers.</p>'
                    '<img class="shot ws" src="img/workspace-light.png"><img class="shot ws" src="img/workspace-dark.png">'))
    out.append(page(20, "Specimen · reading and mobile", '<span class="n">19</span><h2>Specimens: reading and mobile</h2>'
                    '<div class="c2"><img class="shot" src="img/reading-light.png"><img class="shot" src="img/reading-dark.png"></div>'
                    '<div class="phones"><img src="img/mobile1-light.png"><img src="img/mobile2-light.png"><img src="img/mobile1-dark.png"><img src="img/mobile2-dark.png"></div>'
                    '<p class="note">Mobile: step 1, and step 2 after pressing Continue with empty fields: errors in words, with icons, linked to their fields.</p>'))

    out.append(page(21, "Adopting", """<span class="n">20</span><h2>Adopting Ujās, in any product</h2>
      <ol class="olist"><li><b>Bring in the tokens.</b> <code>fonts/fonts.css</code> and <code>tokens/ujas.css</code> on the web; the DTCG JSON for Style Dictionary, Tokens Studio, Figma variables or native platforms.</li>
      <li><b>Bundle the type.</b> Anek Gujarati and Martian Mono from the product, never a runtime CDN.</li>
      <li><b>Wire light and dark.</b> Follow the system; set data-theme on &lt;html&gt; before first paint when the person chooses; store the choice.</li>
      <li><b>Write one adapter.</b> Map the product's existing roles to Ujās semantic tokens; alias gaps, never add colours.</li>
      <li><b>Apply the signatures.</b> One light, zero pointer, meter, AF frame, readouts, reveal on approach.</li>
      <li><b>Check.</b> <code>build.py --check</code>, <code>validate.py</code>, then both themes by hand: keyboard, zoom, forced colours, a screen reader, reduced motion.</li></ol>
      <h5 class="sp">Token layers</h5><table class="t"><tbody><tr><td><code>--ujp-*</code></td><td>primitives, named by lightness</td><td>never in components</td></tr>
      <tr><td><code>--uj-*</code></td><td>semantic, per theme</td><td>layouts, text, states</td></tr><tr><td><code>--ujc-*</code></td><td>component, theme-free</td><td>components</td></tr></tbody></table>
      <p class="note">Full guide: ADOPT.md. For coding agents: AGENT_PROMPT.md. Keep the values, the one light, true greys, the AF frame and shutter timing; change layout, density, content and copy freely.</p>"""))

    out.append(page(22, "Colophon", """<span class="n">21</span><h2>Colophon</h2>
      <div class="c2"><div><h5>Provenance</h5><p>Ujās was created for Dixant Patel from two sources only: personal symbolism he shared privately, and what he has said and shown about himself and his work, including his photography and his research on how surrounding light changes perceived brightness. No earlier design system, mood board or product was used. The private material is not reproduced anywhere, and none of it is needed to use the language.</p>
      <h5>Validation</h5><p>Automated checks in headless Chromium: rendered contrast of every text node in five specimens and both themes, visible focus, 320 px reflow, reduced motion and the main interactions all pass. That is evidence, not conformance; screen readers, forced colours and real devices still need people.</p></div>
      <div><h5>Licences</h5><p>Tokens, specification, reference CSS and specimens: MIT. Anek Gujarati (Ek Type) and Martian Mono (Evil Martians): SIL Open Font License 1.1.</p>
      <h5>Version</h5><p>1.0.0, frozen 22 December 2026. Checksums in MANIFEST.json. Changes only through a versioned release.</p>
      <div class="endmark"><span class="mk"></span><span class="uj-readout">Expose for what matters</span></div></div></div>""", theme="dark"))
    return "".join(out)


CSS = """
@page { size: 8.5in 11in; margin: 0; }
body { margin: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; font-synthesis: none; }
.page { width: 8.5in; height: 11in; position: relative; overflow: hidden; page-break-after: always; background: var(--uj-bg-canvas); color: var(--uj-text-primary); font: 400 10pt/1.5 var(--uj-font-sans); }
.run, .foot { position: absolute; left: .6in; right: .6in; display: flex; justify-content: space-between; align-items: center; font: 600 6.5pt var(--uj-font-sans); font-stretch: 118%; letter-spacing: .1em; color: var(--uj-text-tertiary); }
.run { top: .36in; } .foot { bottom: .34in; }
.ticks { display: flex; gap: 2px; } .ticks i { width: 9px; height: 3px; background: var(--uj-border-subtle); border-radius: 1px; } .ticks i.on { background: var(--uj-text-tertiary); } .ticks i.on:last-of-type { background: var(--uj-accent-fill); }
.inner { position: absolute; inset: .78in .6in .72in; }
.n { font: 520 26pt/1 var(--uj-font-sans); font-stretch: 84%; color: var(--uj-accent-text); }
h2 { font: 600 26pt/1.1 var(--uj-font-sans); font-stretch: 90%; letter-spacing: -.01em; margin: 6pt 0 10pt; }
h3 { font: 600 13pt/1.25 var(--uj-font-sans); margin: 0 0 3pt; }
h4 { font: 600 7pt var(--uj-font-sans); font-stretch: 118%; letter-spacing: .1em; text-transform: uppercase; color: var(--uj-text-secondary); margin: 12pt 0 6pt; }
h5 { font: 600 7pt var(--uj-font-sans); font-stretch: 118%; letter-spacing: .1em; text-transform: uppercase; color: var(--uj-text-secondary); margin: 0 0 5pt; }
.sp { margin-top: 14pt; }
p { margin: 0 0 8pt; color: var(--uj-text-secondary); } li { color: var(--uj-text-secondary); margin-bottom: 3pt; } ul, ol { padding-left: 13pt; margin: 0; }
.lead { font-size: 11.5pt; line-height: 1.5; color: var(--uj-text-primary); max-width: 6.4in; margin-bottom: 14pt; }
.quote { font: 500 16pt/1.4 var(--uj-font-sans); font-stretch: 96%; color: var(--uj-text-primary); border-left: 3px solid var(--uj-accent-line); padding-left: 14pt; margin: 4pt 0 18pt; max-width: 6.2in; }
.note, .small { font-size: 8pt; color: var(--uj-text-tertiary); } .g { color: var(--uj-text-tertiary); font-size: 7.5pt; }
code { font: 400 .86em var(--uj-font-mono); font-stretch: 87.5%; }
.c2 { display: grid; grid-template-columns: 1fr 1fr; gap: 22pt; } .c3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14pt 18pt; }
.k { border-top: 1px solid var(--uj-border-strong); padding-top: 6pt; }
.t { width: 100%; border-collapse: collapse; font-size: 8.5pt; } .t th { text-align: left; font: 600 6.5pt var(--uj-font-sans); font-stretch: 118%; letter-spacing: .1em; text-transform: uppercase; color: var(--uj-text-secondary); border-bottom: 1px solid var(--uj-border-strong); padding: 4pt 6pt 4pt 0; }
.t td { border-bottom: 1px solid var(--uj-border-subtle); padding: 4.5pt 6pt 4.5pt 0; vertical-align: top; font-variant-numeric: tabular-nums; }
.pr { display: grid; grid-template-columns: 40pt 1fr; gap: 6pt; border-top: 1px solid var(--uj-border-subtle); padding: 10pt 0 4pt; }
.pr .uj-numeral { font-size: 26pt; line-height: 1; color: var(--uj-accent-text); }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 14pt; margin-bottom: 14pt; }
.tc { background: var(--uj-bg-canvas); color: var(--uj-text-primary); border-radius: 13px; padding: 16pt; box-shadow: var(--uj-elevation-e1); display: grid; gap: 6pt; }
.steps { display: grid; grid-template-columns: repeat(4, 1fr); height: 64px; border-radius: 6px; overflow: hidden; margin-top: 6pt; }
.steps i { display: flex; align-items: flex-end; padding: 4px; font: 500 6.5pt var(--uj-font-mono); font-stretch: 75%; color: var(--uj-text-tertiary); }
.zones { display: grid; grid-template-columns: repeat(6, 1fr); gap: 10pt 8pt; } .z i { display: block; height: 46px; border-radius: 4px; box-shadow: inset 0 0 0 1px var(--uj-border-subtle); margin-bottom: 4px; }
.z b { display: block; font-size: 8pt; } .z code { font-size: 7pt; color: var(--uj-text-tertiary); }
.fam { margin-bottom: 9pt; } .fam b { font-size: 9pt; margin-right: 8pt; } .ramp { display: grid; grid-template-columns: repeat(15, 1fr); height: 34px; border-radius: 4px; overflow: hidden; margin-top: 4px; }
.ramp i { display: flex; align-items: flex-end; justify-content: center; padding-bottom: 2px; } .ramp i span { font: 500 6pt var(--uj-font-mono); font-stretch: 75%; color: rgba(0,0,0,.55); background: rgba(255,255,255,.6); padding: 0 2px; border-radius: 2px; }
.sws { display: grid; grid-template-columns: 1fr 1fr; gap: 6pt 16pt; } .sw { display: grid; grid-template-columns: 40pt 1fr; grid-template-rows: auto auto; column-gap: 8pt; align-items: start; }
.sw .c { grid-row: span 3; height: 30pt; border-radius: 5px; box-shadow: inset 0 0 0 1px var(--uj-border-subtle); } .sw b { font-size: 8.5pt; } .sw code { font-size: 7.5pt; color: var(--uj-text-secondary); } .sw small { font-size: 7pt; color: var(--uj-text-tertiary); line-height: 1.3; }
.ts { display: grid; grid-template-columns: 1.5in 1fr; align-items: baseline; border-top: 1px solid var(--uj-border-subtle); padding: 4pt 0; } .ts b { display: block; font-size: 8.5pt; } .ts code { font-size: 7pt; color: var(--uj-text-tertiary); }
.gu { font: 400 15pt/1.7 var(--uj-font-sans); color: var(--uj-text-primary); }
.spc { display: flex; align-items: center; gap: 8pt; margin-bottom: 3pt; } .spc i { display: block; height: 9px; background: var(--uj-accent-fill); max-width: 2.6in; } .spc code { font-size: 7.5pt; color: var(--uj-text-tertiary); }
.rads { display: flex; gap: 10pt; } .rad { text-align: center; } .rad i { display: block; width: 48px; height: 48px; border: 1.5px solid var(--uj-border-strong); background: var(--uj-bg-surface); margin-bottom: 3px; } .rad code { font-size: 7pt; }
.pair { display: grid; grid-template-columns: 1fr 1fr; border-radius: 10px; overflow: hidden; box-shadow: 0 0 0 1px var(--uj-border-subtle); }
.half { background: var(--uj-bg-canvas); color: var(--uj-text-primary); padding: 12pt; display: grid; gap: 8pt; align-content: start; font-size: 9pt; }
.demo { display: grid; gap: 10pt; zoom: .82; } .demo .r { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.mini { background: var(--uj-bg-raised); border-radius: 13px; box-shadow: var(--uj-elevation-e3); padding: 14px; display: grid; gap: 8px; }
.elev { display: flex; gap: 10pt; } .elev div { flex: 1; height: 42px; background: var(--uj-bg-raised); border-radius: 8px; display: grid; place-items: center; font-size: 8pt; color: var(--uj-text-secondary); }
.curve { width: 100%; height: 120pt; margin-top: 10pt; }
.shot.ws { height: 3.95in; object-fit: cover; object-position: top left; }
.shot { width: 100%; border-radius: 6px; box-shadow: 0 0 0 1px var(--uj-border-subtle); margin-bottom: 10pt; display: block; }
.phones { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8pt; margin-top: 4pt; } .phones img { width: 100%; border-radius: 10px; box-shadow: 0 0 0 1px var(--uj-border-subtle); }
ol.olist li { margin-bottom: 7pt; } ol.olist b { color: var(--uj-text-primary); }
.zstrip { display: grid; grid-template-columns: repeat(22, 1fr); border-radius: 3px; overflow: hidden; box-shadow: 0 0 0 1px var(--uj-border-strong); }
.is-cover .inner { inset: .5in .6in; } .cover { height: 100%; display: flex; flex-direction: column; }
.cover .top { display: flex; justify-content: space-between; } .cover .mid { margin-top: 1.3in; margin-bottom: .55in; }
.cover h1 { font: 620 120pt/.9 var(--uj-font-sans); font-stretch: 80%; letter-spacing: -.02em; margin: 0 0 16pt; }
.cover .gu { font-size: 30pt; line-height: 1.3; color: var(--uj-text-tertiary); } .cover .sub { font-size: 16pt; color: var(--uj-text-primary); } .cover .by { font-size: 9pt; color: var(--uj-text-tertiary); }
.scale-l { display: flex; justify-content: space-between; font: 500 6.5pt var(--uj-font-mono); font-stretch: 75%; color: var(--uj-text-tertiary); margin-top: 4px; }
.cards { display: grid; grid-template-columns: 1fr 1fr; gap: 12pt; margin-top: .45in; } .cc { background: var(--uj-bg-canvas); color: var(--uj-text-primary); border-radius: 13px; padding: 14pt; display: grid; gap: 6pt; box-shadow: var(--uj-elevation-e1); }
.cc b { font: 600 15pt var(--uj-font-sans); font-stretch: 94%; } .dots { display: flex; gap: 5px; } .dots i { width: 14px; height: 14px; border-radius: 50%; box-shadow: inset 0 0 0 1px var(--uj-border-subtle); }
.cfoot { margin-top: auto; display: grid; grid-template-columns: repeat(3, 1fr); gap: 16pt; border-top: 1px solid var(--uj-border-subtle); padding-top: 10pt; } .cfoot p { font-size: 7.5pt; margin-top: 3pt; }
.endmark { display: flex; gap: 8pt; align-items: center; margin-top: 30pt; } .mk { width: 0; height: 0; border-top: 7px solid transparent; border-bottom: 7px solid transparent; border-left: 10px solid var(--uj-accent-fill); }
"""


def main():
    doc = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Ujās design language 1.0</title>'
           f'<link rel="stylesheet" href="../fonts/fonts.css"><link rel="stylesheet" href="../tokens/ujas.css"><link rel="stylesheet" href="../reference/ujas-components.css">'
           f'<style>{CSS}</style></head><body>{pages()}</body></html>')
    out = KIT / "book" / "ujas-book.html"
    out.write_text(doc, encoding="utf-8")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 816, "height": 1056}, device_scale_factor=2)
        pg.goto(out.as_uri()); pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(500)
        pg.pdf(path=str(KIT / "Ujas-Design-Language.pdf"), width="8.5in", height="11in", print_background=True,
               margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        pg.locator("section.page").first.screenshot(path=str(KIT / "book" / "cover.png"))
        if len(sys.argv) > 1:
            for i, loc in enumerate(pg.locator("section.page").all(), 1):
                loc.screenshot(path=f"{sys.argv[1]}/p{i:02d}.png")
        b.close()
    print("ok")


if __name__ == "__main__":
    main()
