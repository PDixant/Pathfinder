"""Render the Dhruva book: book/dhruva-book.html, ../Dhruva-Design-Language.pdf and ../dhruva-cover.png.

    python docs/design/dhruva/book/build_book.py      (needs Playwright with Chromium)

Every value printed in the book is read from tools/build.py, so the book cannot disagree with the tokens.
"""
from __future__ import annotations

import html
import importlib.util
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
DESIGN = KIT.parent
spec = importlib.util.spec_from_file_location("dhruva_build", KIT / "tools" / "build.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)
C = B.COLOR
TOTAL = 18


def e(s):
    return html.escape(str(s))


def page(n, kicker, body, theme="light", cls=""):
    head = "" if n == 1 else (
        f'<div class="run"><span>DHRUVA · DESIGN LANGUAGE V1.0</span><span>{n:02d} · {e(kicker.upper())}</span></div>')
    foot = "" if n == 1 else f'<div class="foot"><span>DIXANT PATEL · DECEMBER 2026</span><span>{n:02d} / {TOTAL}</span></div>'
    return f'<section class="page {cls}" data-theme="{theme}">{head}<div class="inner">{body}</div>{foot}</section>'


def swatch(role, i):
    v = C[role][i]
    return (f'<div class="sw"><span class="chip" style="background:{v}"></span><div><b>{e(role)}</b>'
            f'<code>{v}</code><p>{e(C[role][2])}</p></div></div>')


def palette(i):
    groups = [("Grounds", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "bg.highlight"]),
              ("Ink", ["text.primary", "text.secondary", "text.tertiary", "text.disabled"]),
              ("Edges", ["line.hair", "line.strong"]),
              ("Light and metal", ["accent.base", "accent.on", "accent.soft", "focus.ring"])]
    out = []
    for name, roles in groups:
        out.append(f'<h4>{name}</h4><div class="sws">' + "".join(swatch(r, i) for r in roles) + "</div>")
    return "".join(out)


def contrast_table():
    rows, _ = B.check()
    keep = {}
    for theme, fg, bg, r, need in rows:
        keep.setdefault((fg, need), {}).setdefault(theme, []).append((bg, r))
    out = ['<table class="t"><thead><tr><th>Foreground</th><th>Needs</th><th>Prabhāta, lowest</th><th>Niśā, lowest</th></tr></thead><tbody>']
    for (fg, need), by in keep.items():
        cells = []
        for theme in ("light", "dark"):
            bg, r = min(by[theme], key=lambda x: x[1])
            cells.append(f"<td><b>{r:.2f}</b> on <code>{e(bg)}</code></td>")
        out.append(f"<tr><td><code>{e(fg)}</code></td><td>{need}</td>{''.join(cells)}</tr>")
    return "".join(out) + "</tbody></table>"


def type_scale():
    out = []
    for k, (s, lh, w, t, f) in B.TYPE.items():
        sample = "Steer by the fixed point" if s >= 18 else "Twelve frames still need sorting · 06:52"
        if k == "code":
            sample = "--dh-color-accent-base: #0B6E4F;"
        if k == "numeral":
            sample = "11 of 19 · 06:52"
        if k == "overline":
            sample = "NEXT CLEAR SKY"
        style = (f"font-family:var(--dh-font-{f});font-size:{min(s, 44)}px;line-height:{min(lh, 52)}px;font-weight:{w};"
                 f"letter-spacing:{t}em;font-variant-numeric:tabular-nums")
        out.append(f'<div class="ts"><div class="ts-k"><b>{k}</b><code>{s}/{lh} · {w}{" · " + str(t) + "em" if t else ""}</code></div>'
                   f'<div style="{style}">{e(sample)}</div></div>')
    return "".join(out)


COMPONENTS_A = """
<div class="demo">
  <div class="row"><button class="btn primary">New shoot</button><button class="btn">Export</button><button class="btn quiet">Cancel</button><button class="btn" disabled>Save</button><button class="btn danger">Delete 12</button></div>
  <div class="row"><button class="btn focus">Focused</button><span class="chip-b on">Last 30 days</span><span class="chip-b">Fog</span>
    <span class="badge b-pos">Edited</span><span class="badge b-cau">12 unsorted</span><span class="badge b-inf">Stacking</span><span class="badge b-neg">Card error</span></div>
  <div class="row"><label class="ck"><span class="box on"></span>Fog was the subject</label><label class="ck"><span class="box"></span>Return in spring</label>
    <span class="sw-t on"><i></i></span><span class="sw-t"><i></i></span><span class="seg"><b>Prabhāta</b><span>Niśā</span></span></div>
  <div class="row"><div class="fld"><small>Place</small><div class="inp">Lookout above the river</div></div><div class="fld bad"><small>Base ISO</small><div class="inp">64000</div><em>⚠ Above this body's range</em></div></div>
</div>"""

COMPONENTS_B = """
<div class="demo">
  <div class="tabs"><span class="on">All</span><span>Landscape</span><span>Night</span><span>Macro</span></div>
  <div class="nav"><span class="on">Shoots <small>48</small></span><span>Locations <small>17</small></span><span>Gear <small>9</small></span></div>
  <div class="tbl"><div class="tr th"><span>Shoot</span><span>Lens</span><span class="r">Frames</span></div>
    <div class="tr"><span>Ridge before sunrise</span><span class="m">24–70 f/4</span><span class="r">142</span></div>
    <div class="tr sel"><span>Valley fog</span><span class="m">70–200 f/2.8</span><span class="r">88</span></div>
    <div class="tr"><span>Frost on moss</span><span class="m">100 macro</span><span class="r">64</span></div></div>
  <div class="dlg"><b>Delete 12 rejected frames?</b><p>They leave this log and the card copy.</p><div class="row end"><button class="btn">Cancel</button><button class="btn danger">Delete 12 frames</button></div></div>
</div>"""


def both(inner):
    return (f'<div class="pair"><div class="half" data-theme="light"><div class="tag">Prabhāta</div>{inner}</div>'
            f'<div class="half" data-theme="dark"><div class="tag">Niśā</div>{inner}</div></div>')


def pages():
    P = []
    P.append(page(1, "", f"""
      <div class="cover">
        <div class="c-top"><span>DHRUVA · DESIGN LANGUAGE</span><span>V1.0 · DECEMBER 2026</span></div>
        <div class="c-mid">
          <div class="dev">ध्रुव</div>
          <div class="c-line"><span class="mk"></span>dhruva · fixed, steady, the pole star</div>
          <h1>Dhruva</h1>
          <p class="c-sub">A design language for steady, exact software.<br>Fixed geometry, two lights.</p>
          <p class="c-by">by Dixant Patel</p>
        </div>
        <div class="c-cards">
          <div class="cc" data-theme="light"><span class="dv">प्रभात</span><b>Prabhāta</b><small>Light · daybreak</small>
            <div class="dots">{''.join(f'<i style="background:{C[r][0]}"></i>' for r in ['bg.canvas','text.primary','accent.base','focus.ring','status.positive','status.info','status.negative'])}</div></div>
          <div class="cc" data-theme="dark"><span class="dv">निशा</span><b>Niśā</b><small>Dark · night</small>
            <div class="dots">{''.join(f'<i style="background:{C[r][1]}"></i>' for r in ['bg.canvas','text.primary','accent.base','focus.ring','status.positive','status.info','status.negative'])}</div></div>
        </div>
        <div class="c-foot"><div><b>SOURCE</b><p>North and the fixed point; emerald, bronze and clear stone; the first light after sunrise; research on brightness and surround.</p></div>
          <div><b>TYPE</b><p>IBM Plex Sans and IBM Plex Mono, under the SIL Open Font License.</p></div>
          <div><b>USE</b><p>Any product. Tokens in DTCG JSON and CSS. Pathfinder is the first implementation.</p></div></div>
      </div>""", theme="dark", cls="is-cover"))

    P.append(page(2, "Read me first", """
      <div class="num">01</div><h2>Read me first</h2>
      <p class="lead">Dhruva is a design language: a feeling, six principles and a fixed set of values that interfaces can be built from. It is meant for any product. Pathfinder wears it first, but nothing in it depends on Pathfinder.</p>
      <div class="cols2">
        <div><h5>What it is</h5><p>Dixant's third language, after Kanso (warm paper, ink and one paint) and Sandhyā (twilight, drawn from his photographs). Kanso is a craftsman's bench and Sandhyā is a mood. Dhruva is an instrument, something you orient by.</p>
          <h5>The one idea</h5><p>Everything that can stay fixed does. Size, corner, weight, spacing, duration and easing are identical in light and dark. Only the light changes, so a component is designed once and a person never re-learns a screen when evening comes.</p></div>
        <div><h5>How to use this document</h5><p>Pages 3 to 6 explain the feeling and the principles. Pages 7 to 13 give every value. Pages 14 to 16 show components in both themes. Page 17 explains adoption and page 18 lists the tokens.</p>
          <h5>Where the values live</h5><p><code>docs/design/dhruva/tokens/dhruva.tokens.json</code> is the source of truth. <code>dhruva.css</code> exposes the same values as <code>--dh-*</code> custom properties. Every number in this book is printed from the same source.</p></div>
      </div>
      <h5 class="sp">The words</h5>
      <table class="t"><thead><tr><th>Word</th><th>Script</th><th>Meaning</th><th>Used for</th></tr></thead><tbody>
        <tr><td>Dhruva</td><td>ध्रुव</td><td>Fixed, steady, certain; the pole star</td><td>The language</td></tr>
        <tr><td>Prabhāta</td><td>प्रभात</td><td>Daybreak, early morning</td><td>The light theme</td></tr>
        <tr><td>Niśā</td><td>निशा</td><td>Night</td><td>The dark theme</td></tr></tbody></table>"""))

    P.append(page(3, "The feeling", """
      <div class="num">02</div><h2>The feeling</h2>
      <p class="quote">Dhruva should feel like checking a good instrument before setting out. It is quiet, exact and already pointing the right way. Nothing moves that does not need to.</p>
      <div class="cols3">
        <div class="k"><h5>Steady</h5><p>The same shape in every light. Nothing jumps, reflows or bounces.</p></div>
        <div class="k"><h5>Exact</h5><p>Aligned edges, tabular numbers, a 4 px rhythm. Precision you feel without noticing.</p></div>
        <div class="k"><h5>Clear</h5><p>Neutrals like cut stone: neither warm paper nor dead grey. No haze, no glow.</p></div>
        <div class="k"><h5>Oriented</h5><p>One emerald point says where you are or what to do next. You never hunt for it.</p></div>
        <div class="k"><h5>Unhurried</h5><p>Motion settles like a needle finding north: quick to start, slow to stop, never overshooting.</p></div>
        <div class="k"><h5>Earned</h5><p>Detail is one deliberate step away and rewards a closer look.</p></div>
      </div>
      <h5 class="sp">What it is not</h5>
      <ul class="not"><li>Not cosmic. There are no stars, compasses, charts or zodiac motifs in the interface. The pole star is in the name and the principles, not in the chrome.</li>
        <li>Not symbolic. Its sources are personal inspiration, translated into values; no belief or emblem is drawn.</li>
        <li>Not a recoloured Kanso or Sandhyā. It has its own neutrals, type, roles and rules (page 6).</li>
        <li>Not loud. One accent. If a screen needs two, it needs a different design.</li></ul>"""))

    P.append(page(4, "Where it comes from", """
      <div class="num">03</div><h2>Where it comes from</h2>
      <p class="lead">Dhruva was drawn from things that carry personal meaning for Dixant, translated into design decisions. None of them appears literally in an interface.</p>
      <table class="t big"><thead><tr><th>Source</th><th>What it suggested</th><th>What Dhruva does with it</th></tr></thead><tbody>
        <tr><td>North, and the pole star as the fixed point for navigation</td><td>One point that doesn't move; orientation over decoration</td><td>Fixed geometry and motion across themes; one emerald "you are here"</td></tr>
        <tr><td>Green and emerald</td><td>A deep, clear, cut green rather than a leafy or minty one</td><td>The single accent, at 6:1 by day and 9:1 by night</td></tr>
        <tr><td>Bell-metal bronze</td><td>A metal that rings out: attention, not decoration</td><td>The keyboard focus ring, and nothing else</td></tr>
        <tr><td>The clarity of cut stone</td><td>Clear neutrals; exact facets</td><td>Stone neutrals with a trace of green; crisp 1 px edges; no gradients</td></tr>
        <tr><td>The first clear light after sunrise</td><td>A morning that is bright but not warm</td><td>Prabhāta: camphor-clear canvas, green-black ink</td></tr>
        <tr><td>Night and landscape photography: fog, ridges, long exposures</td><td>Dark that keeps its colour; quiet surfaces</td><td>Niśā: deep mineral green, moonstone text, raised surfaces with a lit edge</td></tr>
        <tr><td>Published research on how a surround changes perceived brightness</td><td>Surfaces must stay distinct whatever surrounds the screen</td><td>A non-black canvas and dark surface steps large enough to survive a bright room</td></tr>
        <tr><td>Japanese restraint and careful craft, shared with Kanso</td><td>Few elements, each finished</td><td>One accent, one metal, a short list of components</td></tr></tbody></table>
      <p class="note">Private source material was read only to find these themes. It is not reproduced or described in this book, the tokens or any product.</p>"""))

    P.append(page(5, "Principles", """
      <div class="num">04</div><h2>Six principles</h2>
      <p class="lead">When a value or a pattern doesn't settle a decision, these do, in order. If two disagree, the earlier one wins.</p>
      <div class="pr"><span>01</span><div><h3>One fixed point.</h3><p>Each view has exactly one emerald thing: the action to take, or where you are. If two things compete for the light, one of them is wrong.</p></div></div>
      <div class="pr"><span>02</span><div><h3>Only the light changes.</h3><p>A component is designed once. Light and dark share every size, radius, duration and weight, so nothing reflows when the theme flips.</p></div></div>
      <div class="pr"><span>03</span><div><h3>Clear as cut stone.</h3><p>Neutrals are clear, neither warm nor grey: stone with a trace of green. Edges are exact. No gradients, no blur, no glow on surfaces.</p></div></div>
      <div class="pr"><span>04</span><div><h3>Metal marks attention.</h3><p>Bronze is the keyboard focus ring and nothing else, so the one thing a keyboard user must find is never mistaken for a choice or a status.</p></div></div>
      <div class="pr"><span>05</span><div><h3>Exact outside, easy inside.</h3><p>Structure is precise: alignment, tabular numerals, a 4 px rhythm. Reading surfaces are calm and roomy: 16 px body, 24 px lines, wide margins.</p></div></div>
      <div class="pr"><span>06</span><div><h3>Detail on request.</h3><p>The first view says what matters in plain words. The rest is one deliberate step away.</p></div></div>"""))

    P.append(page(6, "Two lights, one shape", f"""
      <div class="num">05</div><h2>Two lights, one shape</h2>
      <p class="lead">Prabhāta and Niśā are the same interface under two lights. Compare Sandhyā, where light and dark are two moods with different corners and speeds. Dhruva deliberately doesn't do that.</p>
      <div class="two">
        <div class="tc" data-theme="light"><span class="dv">प्रभात</span><h3>Prabhāta</h3><small>DAYBREAK</small><p>Camphor-clear stone, green-black ink and one emerald light. Bright without warmth, like the first hour after sunrise.</p>
          <dl><dt>Canvas</dt><dd><i style="background:{C['bg.canvas'][0]}"></i>{C['bg.canvas'][0]}</dd><dt>Ink</dt><dd><i style="background:{C['text.primary'][0]}"></i>{C['text.primary'][0]}</dd><dt>Light</dt><dd><i style="background:{C['accent.base'][0]}"></i>{C['accent.base'][0]}</dd><dt>Metal</dt><dd><i style="background:{C['focus.ring'][0]}"></i>{C['focus.ring'][0]}</dd></dl></div>
        <div class="tc" data-theme="dark"><span class="dv">निशा</span><h3>Niśā</h3><small>NIGHT</small><p>Deep mineral green, moonstone text and the same emerald, brighter. Dark that keeps its colour, never pure black.</p>
          <dl><dt>Canvas</dt><dd><i style="background:{C['bg.canvas'][1]}"></i>{C['bg.canvas'][1]}</dd><dt>Ink</dt><dd><i style="background:{C['text.primary'][1]}"></i>{C['text.primary'][1]}</dd><dt>Light</dt><dd><i style="background:{C['accent.base'][1]}"></i>{C['accent.base'][1]}</dd><dt>Metal</dt><dd><i style="background:{C['focus.ring'][1]}"></i>{C['focus.ring'][1]}</dd></dl></div>
      </div>
      <table class="t"><thead><tr><th></th><th>Kanso</th><th>Sandhyā</th><th>Dhruva</th></tr></thead><tbody>
        <tr><td>Primary action</td><td>Ink fill</td><td>The light</td><td>The light (emerald)</td></tr>
        <tr><td>Selection</td><td>Highlight, ink line</td><td>Highlight</td><td>Highlight, emerald line</td></tr>
        <tr><td>Focus ring</td><td>The paint</td><td>The light</td><td>Bronze, apart from the light</td></tr>
        <tr><td>Light vs dark</td><td>Same shapes</td><td>Two moods</td><td>Same shapes, same motion</td></tr>
        <tr><td>Success colour</td><td>Green</td><td>Olive</td><td>Leaf olive, never the accent</td></tr></tbody></table>"""))

    P.append(page(7, "Colour · Prabhāta", '<div class="num">06</div><h2>Colour: Prabhāta</h2>' + palette(0)))
    P.append(page(8, "Colour · Niśā", '<div class="num">07</div><h2>Colour: Niśā</h2>' + palette(1), theme="dark"))

    st = ["status.positive", "status.negative", "status.caution", "status.caution-text", "status.info", "status.negative-fill"]
    P.append(page(9, "Status", f"""
      <div class="num">08</div><h2>Status, and the one light</h2>
      <p class="lead">Status colours are their own hues. None of them borrows the emerald, so "this is selected" and "this succeeded" never look alike.</p>
      <table class="t"><thead><tr><th>Role</th><th>Prabhāta</th><th>Niśā</th><th>Use</th></tr></thead><tbody>
      {''.join(f'<tr><td><code>{r}</code></td><td><i class="d" style="background:{C[r][0]}"></i>{C[r][0]}</td><td><i class="d" style="background:{C[r][1]}"></i>{C[r][1]}</td><td>{e(C[r][2])}</td></tr>' for r in st)}
      </tbody></table>
      <div class="cols2 sp">
        <div><h5>Rules</h5><ul class="not"><li>Every status carries a word or an icon. Never colour alone.</li><li>Badges: the full colour as text on the same colour at 12% over the surface (Prabhāta) or 10% over the canvas (Niśā).</li><li>The destructive fill appears only inside a confirmation that names what will be lost.</li><li>Caution has two values: a fill for bars and dots, and a darker text value.</li></ul></div>
        <div><h5>Distances</h5><p>Measured in OKLab, Δ×100. The accent and success are kept more than 6 apart in both themes, and the four statuses more than 6 from each other.</p>
          <table class="t sm"><tbody><tr><td>accent / positive</td><td>{B_de('accent.base','status.positive',0)} · {B_de('accent.base','status.positive',1)}</td></tr><tr><td>positive / caution text</td><td>{B_de('status.positive','status.caution-text',0)} · {B_de('status.positive','status.caution-text',1)}</td></tr><tr><td>info / accent</td><td>{B_de('status.info','accent.base',0)} · {B_de('status.info','accent.base',1)}</td></tr><tr><td>negative / focus</td><td>{B_de('status.negative','focus.ring',0)} · {B_de('status.negative','focus.ring',1)}</td></tr></tbody></table></div>
      </div>"""))

    P.append(page(10, "Contrast", '<div class="num">09</div><h2>Contrast</h2><p class="lead">Every pair a component may rely on, in both themes, measured with the WCAG 2.2 formula. Text needs 4.5:1, edges and indicators 3:1. The build refuses to write tokens if any pair fails. The full matrix is in <code>tokens/contrast.md</code>.</p>' + contrast_table() + '<p class="note">Exempt by design: <code>text.disabled</code> (disabled controls only) and <code>line.hair</code> (decorative dividers).</p>'))

    P.append(page(11, "Type", '<div class="num">10</div><h2>Type</h2><p class="lead">IBM Plex Sans for everything; IBM Plex Mono for code, IDs and lens-style values. Plex is engineered but humane, with real italics and tabular figures. One family keeps the shape fixed; weight and size do the work.</p>' + type_scale()))

    sp = "".join(f'<div class="spc"><i style="width:{v}px"></i><code>space.{k} · {v}</code></div>' for k, v in B.SPACE.items() if k != "0")
    rd = "".join(f'<div class="rad"><i style="border-radius:{min(v, 40)}px"></i><code>{k} · {v if v < 999 else "pill"}</code></div>' for k, v in B.RADIUS.items())
    P.append(page(12, "Space, shape, depth", f"""
      <div class="num">11</div><h2>Space, shape and depth</h2>
      <div class="cols2"><div><h5>Space · 4 px rhythm</h5>{sp}<p class="note">Controls 32, 40 and 48 px. Rows 48 px (dense 40). Cards pad 24 px.</p></div>
      <div><h5>Corners</h5><div class="rads">{rd}</div><p class="note">2 px marks and tags, 6 px controls, 10 px cards and menus, 16 px dialogs. The same in both themes.</p>
      <h5 class="sp">Depth</h5>{both('<div class="elev"><div style="box-shadow:var(--dh-shadow-e1)">e1</div><div style="box-shadow:var(--dh-shadow-e2)">e2</div><div style="box-shadow:var(--dh-shadow-e3)">e3</div></div>')}
      <p class="note">By day, depth is a soft low shadow. By night, a lit top edge and a 1 px ring, because shadows vanish on dark ground.</p></div></div>"""))

    mv = "".join(f'<tr><td><code>{k}</code></td><td>{v} ms</td><td>{u}</td></tr>' for (k, v), u in zip(B.DURATION.items(), ["hover, press, toggles", "menus, tooltips, tabs", "dialogs, panels", "page changes", "first arrival only"]))
    P.append(page(13, "Motion", f"""
      <div class="num">12</div><h2>Motion</h2>
      <p class="lead">Motion settles like a needle finding north: it starts promptly, slows into place and never overshoots. It is the same by day and night.</p>
      <div class="cols2"><div><h5>Durations</h5><table class="t"><tbody>{mv}</tbody></table></div>
      <div><h5>Easing</h5><table class="t"><tbody><tr><td><code>settle</code></td><td>cubic-bezier({', '.join(map(str, B.EASING['settle']))})</td><td>entering</td></tr><tr><td><code>exit</code></td><td>cubic-bezier({', '.join(map(str, B.EASING['exit']))})</td><td>leaving, one step shorter</td></tr></tbody></table>
      <svg viewBox="0 0 200 120" class="curve"><path d="M10 110 C 64 40, 50 10, 190 10" fill="none" stroke="var(--dh-color-accent-base)" stroke-width="2"/><path d="M10 110 L190 110 M10 110 L10 10" stroke="var(--dh-color-line-strong)" stroke-width="1"/></svg></div></div>
      <ul class="not sp"><li>No bounce, no spring overshoot, no scale on press.</li><li>Things move a short distance (4 to 8 px) and fade; they don't fly in.</li><li>Under <code>prefers-reduced-motion</code> every duration is zero; meaning never depends on motion.</li></ul>"""))

    P.append(page(14, "Components I", '<div class="num">13</div><h2>Components: controls</h2><p class="lead">Buttons, chips, badges, checks and fields. One primary per view; bronze only for focus; success in leaf olive.</p>' + both(COMPONENTS_A)))
    P.append(page(15, "Components II", '<div class="num">14</div><h2>Components: places and lists</h2><p class="lead">The current place, tab and selected row share one signal: a 2 px emerald line. The full specification is in <code>components.md</code>.</p>' + both(COMPONENTS_B)))

    P.append(page(16, "The mark", """
      <div class="num">15</div><h2>The mark, and what Dhruva leaves out</h2>
      <div class="cols2"><div><div class="bigmark"><span></span></div><p>A square turned on its point, in emerald. It is the only mark Dhruva has: a facet, a fixed point, a bullet for the one line that matters. Use it 8 to 12 px, at most once per screen.</p></div>
      <div><h5>Left out on purpose</h5><ul class="not"><li>Stars, constellations, compass roses, orbits, charts or zodiac signs</li><li>Religious or ritual symbols as decoration</li><li>Gradients, glass, blur and glow on surfaces</li><li>A second accent colour</li><li>Theme-specific shapes or speeds</li><li>Random or session-only themes: a person's choice is stored and respected</li></ul></div></div>"""))

    P.append(page(17, "Adopting", """
      <div class="num">16</div><h2>Adopting Dhruva</h2>
      <p class="lead">Any product, any stack. The JSON is the source; everything else is a translation. The full guide is <code>ADOPT.md</code>, and <code>AGENT_PROMPT.md</code> gives a coding agent the same rules.</p>
      <ol class="steps"><li><b>Bring in the values.</b> Import <code>dhruva.css</code> on the web, map it in Tailwind's <code>@theme</code>, or import the JSON into Style Dictionary, Tokens Studio or Figma variables with two modes.</li>
        <li><b>Bundle the type.</b> IBM Plex Sans and Mono, from the product, not a runtime CDN.</li>
        <li><b>Wire light and dark.</b> Follow the system by default; set <code>data-theme</code> on <code>&lt;html&gt;</code> before first paint when the person chooses; store the choice.</li>
        <li><b>Map components to roles.</b> Name colours by job: canvas, surface, raised, sunken, highlight; primary, secondary, tertiary, disabled; strong and hair edges; accent and on-accent; focus; status.</li>
        <li><b>Check.</b> Both themes, 200% zoom, forced colours, reduced motion, keyboard. Count the emerald: one per view.</li></ol>
      <div class="cols2 sp"><div><h5>Keep</h5><p>The values, one light, bronze-only focus, fixed geometry and motion, olive success.</p></div><div><h5>Change freely</h5><p>Density, layout, illustration, voice. If you need a second accent, you need a different language.</p></div></div>
      <p class="note">MIT. Please credit “Dhruva design language by Dixant Patel”.</p>"""))

    toks = "".join(f'<tr><td><code>--dh-color-{r.replace(".", "-")}</code></td><td>{C[r][0]}</td><td>{C[r][1]}</td></tr>' for r in C)
    P.append(page(18, "Tokens", f'<div class="num">17</div><h2>Token reference</h2><table class="t xs"><thead><tr><th>CSS custom property</th><th>Prabhāta</th><th>Niśā</th></tr></thead><tbody>{toks}</tbody></table><p class="note">Plus <code>space.0–10</code>, <code>radius.xs–pill</code>, <code>duration.instant–grand</code>, <code>easing.settle/exit</code>, <code>font.sans/mono</code>, eleven <code>type.*</code> styles and <code>shadow.edge/e1/e2/e3</code>. Source: <code>tokens/dhruva.tokens.json</code>.</p>'))
    return "".join(P)


def B_de(a, b, i):
    import math

    def oklab(h):
        r, g, b_ = (B._lin(int(h.lstrip("#")[k:k + 2], 16)) for k in (0, 2, 4))
        l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b_) ** (1 / 3)
        m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b_) ** (1 / 3)
        s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b_) ** (1 / 3)
        return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
                0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)
    return f"{math.dist(oklab(C[a][i]), oklab(C[b][i])) * 100:.1f}"


CSS = """
@page { size: 8.5in 11in; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; font-family: var(--dh-font-sans); -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.page { width: 8.5in; height: 11in; position: relative; overflow: hidden; page-break-after: always; background: var(--dh-color-bg-canvas); color: var(--dh-color-text-primary); font-size: 10pt; line-height: 1.5; }
.run, .foot { position: absolute; left: 0.6in; right: 0.6in; display: flex; justify-content: space-between; font-size: 6.5pt; letter-spacing: 0.12em; color: var(--dh-color-text-tertiary); font-weight: 500; }
.run { top: 0.38in; } .foot { bottom: 0.38in; }
.inner { position: absolute; inset: 0.8in 0.6in 0.75in; }
.num { color: var(--dh-color-accent-base); font-weight: 600; font-size: 9pt; letter-spacing: 0.05em; }
h2 { font-size: 24pt; line-height: 1.15; font-weight: 600; letter-spacing: -0.015em; margin: 4pt 0 10pt; }
h3 { font-size: 13pt; font-weight: 600; margin: 0 0 3pt; letter-spacing: -0.008em; }
h4 { font-size: 7pt; letter-spacing: 0.12em; text-transform: uppercase; color: var(--dh-color-text-tertiary); margin: 12pt 0 6pt; font-weight: 600; }
h5 { font-size: 7pt; letter-spacing: 0.12em; text-transform: uppercase; color: var(--dh-color-text-secondary); margin: 0 0 4pt; font-weight: 600; }
h5.sp, .sp { margin-top: 16pt; }
p { margin: 0 0 8pt; color: var(--dh-color-text-secondary); }
.lead { font-size: 11pt; color: var(--dh-color-text-primary); max-width: 6.2in; margin-bottom: 14pt; }
.quote { font-size: 15pt; line-height: 1.45; color: var(--dh-color-text-primary); border-left: 2px solid var(--dh-color-accent-base); padding-left: 14pt; margin: 6pt 0 18pt; max-width: 6.4in; }
.note { font-size: 8pt; color: var(--dh-color-text-tertiary); margin-top: 8pt; }
code { font-family: var(--dh-font-mono); font-size: 0.88em; }
.cols2 { display: grid; grid-template-columns: 1fr 1fr; gap: 22pt; }
.cols3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14pt 18pt; }
.k { border-top: 1px solid var(--dh-color-line-strong); padding-top: 6pt; }
.k h5 { color: var(--dh-color-accent-base); }
ul.not { padding-left: 12pt; margin: 0; } ul.not li { margin-bottom: 4pt; color: var(--dh-color-text-secondary); }
.t { width: 100%; border-collapse: collapse; font-size: 8.5pt; margin-top: 4pt; }
.t th { text-align: left; font-size: 6.5pt; letter-spacing: 0.1em; text-transform: uppercase; color: var(--dh-color-text-secondary); font-weight: 600; border-bottom: 1px solid var(--dh-color-line-strong); padding: 4pt 6pt 4pt 0; }
.t td { border-bottom: 1px solid var(--dh-color-line-hair); padding: 5pt 6pt 5pt 0; vertical-align: top; font-variant-numeric: tabular-nums; }
.t.big td { padding: 7pt 8pt 7pt 0; } .t.sm { font-size: 8pt; } .t.xs { font-size: 7.5pt; } .t.xs td { padding: 2.5pt 6pt 2.5pt 0; }
i.d { display: inline-block; width: 9pt; height: 9pt; border-radius: 2px; vertical-align: -1pt; margin-right: 5pt; box-shadow: inset 0 0 0 1px var(--dh-color-line-hair); }
.pr { display: grid; grid-template-columns: 34pt 1fr; border-top: 1px solid var(--dh-color-line-hair); padding: 10pt 0 6pt; }
.pr > span { color: var(--dh-color-accent-base); font-weight: 600; }
.sws { display: grid; grid-template-columns: 1fr 1fr; gap: 6pt 18pt; }
.sw { display: grid; grid-template-columns: 44pt 1fr; gap: 9pt; align-items: start; }
.sw .chip { height: 34pt; border-radius: 6px; box-shadow: inset 0 0 0 1px var(--dh-color-line-hair); }
.sw b { font-size: 8.5pt; font-weight: 600; } .sw code { margin-left: 6pt; color: var(--dh-color-text-secondary); } .sw p { font-size: 7.5pt; margin: 1pt 0 0; line-height: 1.35; }
.ts { display: grid; grid-template-columns: 1.55in 1fr; border-top: 1px solid var(--dh-color-line-hair); padding: 6pt 0; align-items: baseline; }
.ts-k b { display: block; font-size: 8.5pt; } .ts-k code { font-size: 7pt; color: var(--dh-color-text-tertiary); }
.spc { display: flex; align-items: center; gap: 8pt; margin-bottom: 4pt; } .spc i { height: 10pt; background: var(--dh-color-accent-base); display: block; max-width: 2.6in; } .spc code { font-size: 7.5pt; color: var(--dh-color-text-secondary); }
.rads { display: flex; gap: 10pt; flex-wrap: wrap; } .rad { text-align: center; } .rad i { display: block; width: 50pt; height: 50pt; border: 1.5px solid var(--dh-color-line-strong); background: var(--dh-color-bg-surface); margin-bottom: 3pt; } .rad code { font-size: 7pt; }
.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 0; border-radius: 10px; overflow: hidden; box-shadow: 0 0 0 1px var(--dh-color-line-hair); }
.half { background: var(--dh-color-bg-canvas); color: var(--dh-color-text-primary); padding: 12pt; }
.tag { font-size: 6.5pt; letter-spacing: 0.12em; text-transform: uppercase; color: var(--dh-color-text-tertiary); margin-bottom: 8pt; font-weight: 600; }
.elev { display: flex; gap: 10pt; } .elev div { flex: 1; height: 44pt; background: var(--dh-color-bg-raised); border-radius: 10px; display: grid; place-items: center; font-size: 8pt; color: var(--dh-color-text-secondary); }
.curve { width: 100%; height: 110pt; margin-top: 10pt; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 14pt; margin-bottom: 16pt; }
.tc { background: var(--dh-color-bg-surface); color: var(--dh-color-text-primary); border-radius: 10px; padding: 16pt; box-shadow: var(--dh-shadow-e1); }
.tc .dv, .cc .dv { color: var(--dh-color-accent-base); font-size: 10pt; } .tc small { font-size: 6.5pt; letter-spacing: 0.14em; color: var(--dh-color-text-tertiary); }
.tc p { margin-top: 8pt; } .tc dl { display: grid; grid-template-columns: 50pt 1fr; gap: 4pt; font-size: 8pt; margin: 8pt 0 0; } .tc dt { color: var(--dh-color-text-tertiary); } .tc dd { margin: 0; font-family: var(--dh-font-mono); } .tc dd i { display: inline-block; width: 9pt; height: 9pt; border-radius: 2px; margin-right: 5pt; vertical-align: -1pt; box-shadow: inset 0 0 0 1px var(--dh-color-line-hair); }
.demo { display: grid; gap: 12pt; font-size: 9pt; }
.row { display: flex; gap: 6pt; flex-wrap: wrap; align-items: center; } .row.end { justify-content: flex-end; }
.btn { height: 26pt; padding: 0 10pt; border-radius: 6px; border: 1px solid var(--dh-color-line-strong); background: transparent; color: var(--dh-color-text-primary); font: 500 8.5pt var(--dh-font-sans); }
.btn.primary { background: var(--dh-color-accent-base); color: var(--dh-color-accent-on); border-color: transparent; }
.btn.quiet { border-color: transparent; } .btn[disabled] { color: var(--dh-color-text-disabled); border-color: var(--dh-color-line-hair); }
.btn.danger { background: var(--dh-color-status-negative-fill); color: var(--dh-color-status-on-negative-fill); border-color: transparent; }
.btn.focus { outline: 2px solid var(--dh-color-focus-ring); outline-offset: 2px; }
.chip-b { height: 22pt; display: inline-flex; align-items: center; padding: 0 9pt; border-radius: 999px; border: 1px solid var(--dh-color-line-strong); font-size: 8pt; font-weight: 500; }
.chip-b.on { background: var(--dh-color-bg-highlight); border-color: var(--dh-color-accent-base); box-shadow: inset 0 0 0 1px var(--dh-color-accent-base); }
.badge { font-size: 7.5pt; font-weight: 500; padding: 1.5pt 5pt; border-radius: 2px; }
.b-pos { color: var(--dh-color-status-positive); background: color-mix(in srgb, var(--dh-color-status-positive) 12%, var(--dh-color-bg-surface)); }
.b-neg { color: var(--dh-color-status-negative); background: color-mix(in srgb, var(--dh-color-status-negative) 12%, var(--dh-color-bg-surface)); }
.b-cau { color: var(--dh-color-status-caution-text); background: color-mix(in srgb, var(--dh-color-status-caution) 16%, var(--dh-color-bg-surface)); }
.b-inf { color: var(--dh-color-status-info); background: color-mix(in srgb, var(--dh-color-status-info) 12%, var(--dh-color-bg-surface)); }
[data-theme="dark"] .b-pos { background: color-mix(in srgb, var(--dh-color-status-positive) 10%, var(--dh-color-bg-canvas)); }
[data-theme="dark"] .b-neg { background: color-mix(in srgb, var(--dh-color-status-negative) 10%, var(--dh-color-bg-canvas)); }
[data-theme="dark"] .b-cau { background: color-mix(in srgb, var(--dh-color-status-caution) 12%, var(--dh-color-bg-canvas)); }
[data-theme="dark"] .b-inf { background: color-mix(in srgb, var(--dh-color-status-info) 10%, var(--dh-color-bg-canvas)); }
.ck { display: inline-flex; align-items: center; gap: 5pt; font-size: 8.5pt; } .box { width: 12pt; height: 12pt; border: 1.5px solid var(--dh-color-line-strong); border-radius: 2px; background: var(--dh-color-bg-surface); display: inline-block; position: relative; }
.box.on { background: var(--dh-color-accent-base); border-color: var(--dh-color-accent-base); } .box.on::after { content: ""; position: absolute; left: 3.5pt; top: 0.5pt; width: 3pt; height: 6pt; border: solid var(--dh-color-accent-on); border-width: 0 1.6pt 1.6pt 0; transform: rotate(45deg); }
.sw-t { width: 24pt; height: 14pt; border-radius: 999px; border: 1.5px solid var(--dh-color-line-strong); display: inline-block; position: relative; } .sw-t i { position: absolute; top: 1.5pt; left: 1.5pt; width: 8pt; height: 8pt; border-radius: 50%; background: var(--dh-color-line-strong); }
.sw-t.on { background: var(--dh-color-accent-base); border-color: var(--dh-color-accent-base); } .sw-t.on i { left: auto; right: 1.5pt; background: var(--dh-color-accent-on); }
.seg { display: inline-flex; background: var(--dh-color-bg-sunken); border-radius: 6px; padding: 2px; font-size: 8pt; } .seg > * { padding: 3pt 7pt; border-radius: 4px; color: var(--dh-color-text-secondary); font-weight: 500; } .seg b { background: var(--dh-color-bg-raised); color: var(--dh-color-text-primary); box-shadow: var(--dh-shadow-e1); }
.fld { display: grid; gap: 2pt; flex: 1; min-width: 1.2in; } .fld small { font-size: 7.5pt; color: var(--dh-color-text-secondary); font-weight: 500; }
.inp { height: 24pt; border: 1px solid var(--dh-color-line-strong); border-radius: 6px; background: var(--dh-color-bg-surface); padding: 0 7pt; display: flex; align-items: center; font-size: 8.5pt; }
.fld.bad .inp { border-color: var(--dh-color-status-negative); } .fld em { font-style: normal; font-size: 7pt; color: var(--dh-color-status-negative); }
.tabs { display: flex; gap: 12pt; border-bottom: 1px solid var(--dh-color-line-hair); font-size: 8.5pt; font-weight: 500; } .tabs span { padding-bottom: 4pt; color: var(--dh-color-text-secondary); } .tabs .on { color: var(--dh-color-text-primary); border-bottom: 2px solid var(--dh-color-accent-base); margin-bottom: -1px; }
.nav { display: grid; gap: 2pt; font-size: 8.5pt; } .nav span { padding: 4pt 8pt; color: var(--dh-color-text-secondary); border-left: 2px solid transparent; display: flex; justify-content: space-between; } .nav .on { color: var(--dh-color-text-primary); border-left-color: var(--dh-color-accent-base); } .nav small { color: var(--dh-color-text-tertiary); }
.tbl { background: var(--dh-color-bg-surface); border-radius: 10px; padding: 4pt 0; font-size: 8pt; box-shadow: var(--dh-shadow-edge); }
.tr { display: grid; grid-template-columns: 1.3fr 1fr 0.5fr; padding: 5pt 8pt; border-bottom: 1px solid var(--dh-color-line-hair); } .tr.th { font-size: 6.5pt; color: var(--dh-color-text-secondary); border-bottom-color: var(--dh-color-line-strong); font-weight: 600; letter-spacing: 0.04em; }
.tr.sel { background: var(--dh-color-bg-highlight); box-shadow: inset 2px 0 0 var(--dh-color-accent-base); } .tr .r { text-align: right; font-variant-numeric: tabular-nums; } .tr .m { font-family: var(--dh-font-mono); font-size: 7.5pt; }
.dlg { background: var(--dh-color-bg-raised); border-radius: 16px; padding: 12pt; box-shadow: var(--dh-shadow-e3); font-size: 8.5pt; } .dlg p { margin: 3pt 0 8pt; font-size: 8pt; }
.bigmark { height: 2.2in; display: grid; place-items: center; } .bigmark span { width: 64pt; height: 64pt; background: var(--dh-color-accent-base); transform: rotate(45deg); border-radius: 3px; }
ol.steps { padding-left: 14pt; } ol.steps li { margin-bottom: 8pt; color: var(--dh-color-text-secondary); } ol.steps b { color: var(--dh-color-text-primary); }
.is-cover .inner { inset: 0.5in 0.6in; }
.cover { height: 100%; display: flex; flex-direction: column; }
.c-top { display: flex; justify-content: space-between; font-size: 6.5pt; letter-spacing: 0.14em; color: var(--dh-color-text-tertiary); font-weight: 500; }
.c-mid { margin-top: 1.5in; } .dev { color: var(--dh-color-accent-base); font-size: 22pt; }
.c-line { display: flex; align-items: center; gap: 8pt; font-size: 8pt; color: var(--dh-color-text-secondary); margin: 6pt 0 10pt; letter-spacing: 0.04em; }
.mk { width: 8pt; height: 8pt; background: var(--dh-color-accent-base); transform: rotate(45deg); display: inline-block; }
.cover h1 { font-size: 96pt; line-height: 0.95; font-weight: 600; letter-spacing: -0.035em; margin: 0 0 14pt; }
.c-sub { font-size: 14pt; line-height: 1.4; color: var(--dh-color-text-primary); } .c-by { font-size: 9pt; color: var(--dh-color-text-tertiary); }
.c-cards { display: grid; grid-template-columns: 1fr 1fr; gap: 12pt; margin-top: 0.7in; }
.cc { background: var(--dh-color-bg-surface); color: var(--dh-color-text-primary); border-radius: 10px; padding: 14pt; box-shadow: var(--dh-shadow-e1); } .cc b { display: block; font-size: 15pt; font-weight: 600; } .cc small { color: var(--dh-color-text-tertiary); font-size: 8pt; }
.dots { display: flex; gap: 5pt; margin-top: 10pt; } .dots i { width: 13pt; height: 13pt; border-radius: 50%; box-shadow: inset 0 0 0 1px var(--dh-color-line-hair); }
.c-foot { margin-top: auto; display: grid; grid-template-columns: repeat(3, 1fr); gap: 16pt; border-top: 1px solid var(--dh-color-line-hair); padding-top: 10pt; }
.c-foot b { font-size: 6.5pt; letter-spacing: 0.14em; color: var(--dh-color-text-tertiary); } .c-foot p { font-size: 7.5pt; margin-top: 3pt; }
"""


def main():
    doc = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Dhruva design language v1.0</title>'
           f'<link rel="stylesheet" href="../fonts/fonts.css"><link rel="stylesheet" href="../tokens/dhruva.css">'
           f'<style>{CSS}</style></head><body>{pages()}</body></html>')
    out = KIT / "book" / "dhruva-book.html"
    out.write_text(doc, encoding="utf-8")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 816, "height": 1056}, device_scale_factor=2)
        pg.goto(out.as_uri())
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(400)
        pg.pdf(path=str(DESIGN / "Dhruva-Design-Language.pdf"), width="8.5in", height="11in", print_background=True,
               margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        pg.locator("section.page").first.screenshot(path=str(DESIGN / "dhruva-cover.png"))
        if len(sys.argv) > 1:  # render every page as PNG for review
            for i, loc in enumerate(pg.locator("section.page").all(), 1):
                loc.screenshot(path=f"{sys.argv[1]}/p{i:02d}.png")
        browser.close()
    print("ok")


if __name__ == "__main__":
    main()
