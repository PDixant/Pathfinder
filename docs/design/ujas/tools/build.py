"""Ujās token build: the single source of every value in the language.

    python tools/build.py          build tokens/, fail on any contrast or coverage problem
    python tools/build.py --check  verify that tokens/ matches this source (for CI)

Three layers, each referring only to the one below:
  primitive  named by lightness: zone-NN (CIE L* of a neutral), leaf-NN, tide-NN ... (OKLCH lightness x100)
  semantic   one set per theme: savar (light, morning) and rat (dark, night); same keys in both
  component  theme-free; every value is a reference to a semantic token

Outputs (all generated, never hand-edited):
  tokens/ujas.primitive.tokens.json   DTCG
  tokens/ujas.savar.tokens.json       DTCG, semantic values as references to primitives
  tokens/ujas.rat.tokens.json         DTCG
  tokens/ujas.component.tokens.json   DTCG, references to semantic tokens
  tokens/ujas.resolved.json           every token resolved to a final value, per theme
  tokens/ujas.css                     custom properties: --ujp-* primitives, --uj-* semantic, --ujc-* component
  tokens/contrast.md                  every guaranteed pair, alpha-composited, per theme
  tokens/coverage.md                  completeness report
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
OUT = KIT / "tokens"
VERSION = "1.0.0"

# ------------------------------------------------------------------ colour maths (sRGB, WCAG 2.2, OKLab)
def _lin(v):
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _delin(v):
    v = min(1.0, max(0.0, v))
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def rgb(hex_):
    h = hex_.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def to_hex(channels):
    return "#" + "".join(f"{round(c * 255):02X}" for c in channels)


def luminance(hex_):
    r, g, b = (_lin(c) for c in rgb(hex_))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def composite(top, alpha, bottom):
    """top colour at alpha over an opaque bottom colour, in sRGB space as browsers blend."""
    t, b = rgb(top), rgb(bottom)
    return to_hex([t[i] * alpha + b[i] * (1 - alpha) for i in range(3)])


def lstar_grey(L):
    y = ((L + 16) / 116) ** 3 if L > 8 else L / 903.3
    return to_hex([_delin(y)] * 3)


def oklch_hex(L, C, h):
    """OKLCH to sRGB, reducing chroma until the colour is inside the gamut."""
    while True:
        a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
        l_, m_, s_ = (L + 0.3963377774 * a + 0.2158037573 * b, L - 0.1055613458 * a - 0.0638541728 * b,
                      L - 0.0894841775 * a - 1.2914855480 * b)
        l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
        out = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
               -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
               -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
        if all(-0.0005 <= c <= 1.0005 for c in out) or C <= 0:
            return to_hex([_delin(c) for c in out])
        C -= 0.002


def rgba(hex_, alpha):
    r, g, b = (round(c * 255) for c in rgb(hex_))
    return f"rgba({r}, {g}, {b}, {alpha})"


# ------------------------------------------------------------------ primitives
# Neutrals are true greys, named by CIE L* (a photographic zone scale: zone-50 is the 18% grey card).
ZONES = [0, 3, 5, 8, 12, 17, 22, 30, 35, 40, 45, 50, 55, 62, 65, 72, 82, 88, 93, 97, 99, 100]
# Hue families: (OKLCH hue, max chroma). Named by OKLCH lightness x100.
HUES = {
    "leaf": (132, 0.16, "The one light. A living green, the only chromatic colour in the chrome."),
    "tide": (195, 0.12, "Positive outcomes."),
    "sky": (255, 0.14, "Information."),
    "amber": (75, 0.15, "Caution."),
    "ember": (28, 0.17, "Errors and destructive actions."),
}
STEPS = [97, 93, 90, 86, 82, 80, 76, 70, 66, 62, 57, 50, 43, 36, 28]
# Dispersion: the data palette, a spectrum at equal lightness, ordered by wavelength.
SPECTRUM_HUES = [28, 62, 95, 140, 185, 230, 275, 325]
SPECTRUM = {"savar": (0.56, 0.13), "rat": (0.76, 0.12)}


def primitives():
    p = {"zone": {f"{z:02d}": lstar_grey(z) for z in ZONES}}
    for name, (h, c, _) in HUES.items():
        p[name] = {str(s): oklch_hex(s / 100, c, h) for s in STEPS}
    for theme, (L, C) in SPECTRUM.items():
        p[f"spectrum-{theme}"] = {str(i + 1): oklch_hex(L, C, h) for i, h in enumerate(SPECTRUM_HUES)}
    return p


# ------------------------------------------------------------------ semantic (per theme)
# Values: "family.step" refers to a primitive; ("mix", fg, alpha, bg) is fg at alpha over bg, resolved to hex;
# ("alpha", ref, a) stays translucent (for washes and scrims); raw strings are passed through.
def semantic():
    common = {}
    savar = {
        "bg.canvas": "zone.97", "bg.surface": "zone.99", "bg.raised": "zone.100", "bg.sunken": "zone.93",
        "bg.inverse": "zone.12", "bg.scrim": ("alpha", "zone.12", 0.44),
        "text.primary": "zone.12", "text.secondary": "zone.35", "text.tertiary": "zone.45",
        "text.disabled": "zone.72", "text.inverse": "zone.97", "text.placeholder": "zone.45",
        "border.subtle": "zone.88", "border.strong": "zone.55", "border.inverse": "zone.35",
        "accent.fill": "leaf.50", "accent.fill-hover": "leaf.43", "accent.fill-pressed": "leaf.36",
        "accent.on": "zone.100", "accent.text": "leaf.43", "accent.line": "leaf.50",
        "accent.soft": ("mix", "leaf.57", 0.12, "zone.99"),
        "focus.ring": "zone.12", "focus.halo": "zone.99",
        "state.hover": ("alpha", "zone.12", 0.05), "state.pressed": ("alpha", "zone.12", 0.09),
        "state.selected": ("mix", "leaf.57", 0.12, "zone.99"), "state.selected-line": "leaf.50",
        "state.disabled-fill": "zone.93", "state.skeleton": "zone.88", "state.skeleton-glint": "zone.93",
        "state.text-selection": "leaf.86",
        "positive.text": "tide.43", "positive.fill": "tide.43", "positive.on-fill": "zone.100",
        "positive.soft": ("mix", "tide.57", 0.12, "zone.99"), "positive.line": "tide.50",
        "negative.text": "ember.50", "negative.fill": "ember.50", "negative.on-fill": "zone.100",
        "negative.soft": ("mix", "ember.57", 0.12, "zone.99"), "negative.line": "ember.50",
        "caution.text": "amber.43", "caution.fill": "amber.76", "caution.on-fill": "zone.12",
        "caution.soft": ("mix", "amber.70", 0.20, "zone.99"), "caution.line": "amber.57",
        "info.text": "sky.50", "info.fill": "sky.50", "info.on-fill": "zone.100",
        "info.soft": ("mix", "sky.57", 0.12, "zone.99"), "info.line": "sky.50",
        "data.axis": "zone.55", "data.grid": "zone.88", "data.label": "zone.35",
        "scrollbar.thumb": "zone.72", "scrollbar.thumb-hover": "zone.55",
        "elevation.edge": "none",
        "elevation.e1": "0 0 0 1px #DDDDDD",
        "elevation.e2": "0 1px 2px rgba(31, 31, 31, 0.06), 0 8px 24px -12px rgba(31, 31, 31, 0.22)",
        "elevation.e3": "0 2px 4px rgba(31, 31, 31, 0.06), 0 24px 56px -24px rgba(31, 31, 31, 0.34)",
        "type.weight-body": "400", "type.weight-strong": "600", "type.tracking-small": "0.005em",
    }
    rat = {
        "bg.canvas": "zone.08", "bg.surface": "zone.12", "bg.raised": "zone.17", "bg.sunken": "zone.05",
        "bg.inverse": "zone.93", "bg.scrim": ("alpha", "zone.00", 0.62),
        "text.primary": "zone.93", "text.secondary": "zone.72", "text.tertiary": "zone.65",
        "text.disabled": "zone.35", "text.inverse": "zone.08", "text.placeholder": "zone.65",
        "border.subtle": "zone.22", "border.strong": "zone.50", "border.inverse": "zone.72",
        "accent.fill": "leaf.80", "accent.fill-hover": "leaf.86", "accent.fill-pressed": "leaf.76",
        "accent.on": "zone.08", "accent.text": "leaf.82", "accent.line": "leaf.80",
        "accent.soft": ("mix", "leaf.70", 0.14, "zone.12"),
        "focus.ring": "zone.93", "focus.halo": "zone.08",
        "state.hover": ("alpha", "zone.93", 0.06), "state.pressed": ("alpha", "zone.93", 0.10),
        "state.selected": ("mix", "leaf.70", 0.14, "zone.12"), "state.selected-line": "leaf.80",
        "state.disabled-fill": "zone.17", "state.skeleton": "zone.17", "state.skeleton-glint": "zone.22",
        "state.text-selection": "leaf.36",
        "positive.text": "tide.80", "positive.fill": "tide.76", "positive.on-fill": "zone.08",
        "positive.soft": ("mix", "tide.70", 0.12, "zone.08"), "positive.line": "tide.76",
        "negative.text": "ember.76", "negative.fill": "ember.70", "negative.on-fill": "zone.08",
        "negative.soft": ("mix", "ember.70", 0.12, "zone.08"), "negative.line": "ember.70",
        "caution.text": "amber.82", "caution.fill": "amber.80", "caution.on-fill": "zone.08",
        "caution.soft": ("mix", "amber.70", 0.12, "zone.08"), "caution.line": "amber.76",
        "info.text": "sky.80", "info.fill": "sky.76", "info.on-fill": "zone.08",
        "info.soft": ("mix", "sky.70", 0.12, "zone.08"), "info.line": "sky.76",
        "data.axis": "zone.50", "data.grid": "zone.22", "data.label": "zone.72",
        "scrollbar.thumb": "zone.35", "scrollbar.thumb-hover": "zone.50",
        "elevation.edge": "inset 0 1px 0 rgba(255, 255, 255, 0.07)",
        "elevation.e1": "inset 0 1px 0 rgba(255, 255, 255, 0.07), 0 0 0 1px #353535",
        "elevation.e2": "inset 0 1px 0 rgba(255, 255, 255, 0.08), 0 0 0 1px #353535, 0 16px 40px -16px rgba(0, 0, 0, 0.7)",
        "elevation.e3": "inset 0 1px 0 rgba(255, 255, 255, 0.09), 0 0 0 1px #474747, 0 32px 72px -24px rgba(0, 0, 0, 0.8)",
        # light text on dark ground reads heavier (irradiation): Rāt sets body text lighter and opens small text
        "type.weight-body": "380", "type.weight-strong": "580", "type.tracking-small": "0.012em",
    }
    for i in range(1, 9):
        savar[f"data.series-{i}"] = f"spectrum-savar.{i}"
        rat[f"data.series-{i}"] = f"spectrum-rat.{i}"
    return {"savar": savar, "rat": rat}


DESCRIPTIONS = {
    "bg.canvas": "The page behind everything.", "bg.surface": "Cards, panels, table bodies.",
    "bg.raised": "Menus, popovers, dialogs, dragged items.", "bg.sunken": "Wells: input rest, code, board columns, tracks.",
    "bg.inverse": "Tooltips and toasts.", "bg.scrim": "Behind dialogs and drawers.",
    "text.primary": "Body and headings.", "text.secondary": "Supporting text, labels, table headers.",
    "text.tertiary": "Hints, metadata, placeholders. 4.5:1 on every ground.", "text.disabled": "Disabled controls only.",
    "accent.fill": "The one light: primary action fill, ticked controls, current position.",
    "accent.text": "Accent as text and links.", "accent.soft": "Ground under an accent-coloured label.",
    "focus.ring": "The AF frame: keyboard focus, always neutral.", "focus.halo": "The gap between ring and control.",
    "state.selected": "Selected rows, set filters, chosen options.", "state.selected-line": "The line that marks a selection.",
    "border.strong": "Edges that must be seen: inputs, unchecked boxes, secondary buttons (3:1).",
    "border.subtle": "Dividers and card edges (decorative).",
}

# ------------------------------------------------------------------ fixed foundations (identical in both themes)
SPACE = [0, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128]  # whole and half stops
RADIUS = {"none": 0, "xs": 3, "s": 5, "m": 8, "l": 13, "round": 999}
SIZE = {"control-s": 32, "control-m": 40, "control-l": 48, "touch": 44, "icon-s": 16, "icon-m": 20, "icon-l": 24,
        "row-dense": 36, "row": 44, "row-relaxed": 56, "measure": 680}
BORDER = {"hair": 1, "control": 1, "focus": 2, "indicator": 3}
# Shutter speeds: 1/15 s, 1/8 s, 1/4 s, 1/2 s, 1 s
DURATION = {"instant": 67, "quick": 125, "base": 250, "slow": 500, "long": 1000}
EASING = {"settle": [0.32, 0.0, 0.15, 1.0], "exit": [0.4, 0.0, 1.0, 1.0], "move": [0.5, 0.0, 0.15, 1.0]}
FONT = {"sans": ["Anek Gujarati Variable", "Anek Gujarati", "Noto Sans Gujarati", "system-ui", "sans-serif"],
        "mono": ["Martian Mono Variable", "Martian Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"]}
# name: (family, size, line, weight, width, tracking em, case)
TYPE = {
    "display": ("sans", 48, 52, 620, 86, -0.012, None),
    "title": ("sans", 34, 40, 600, 90, -0.01, None),
    "heading": ("sans", 24, 30, 600, 94, -0.006, None),
    "subheading": ("sans", 18, 24, 600, 100, 0, None),
    "body": ("sans", 16, 24, "body", 100, 0, None),
    "body-long": ("sans", 18, 30, "body", 100, 0, None),
    "body-small": ("sans", 14, 20, "body", 100, "small", None),
    "label": ("sans", 14, 20, 540, 100, "small", None),
    "caption": ("sans", 12, 16, 520, 100, "small", None),
    "readout": ("sans", 11, 16, 600, 118, 0.08, "uppercase"),
    "numeral": ("sans", 40, 44, 520, 84, -0.01, None),
    "code": ("mono", 13, 20, 400, 87.5, 0, None),
    "exif": ("mono", 12, 16, 450, 75, 0.02, None),
}

# ------------------------------------------------------------------ component layer (theme-free references)
COMPONENTS = {
    "button.primary": {"bg": "accent.fill", "bg-hover": "accent.fill-hover", "bg-pressed": "accent.fill-pressed",
                       "fg": "accent.on", "radius": "radius.s"},
    "button.secondary": {"bg": "bg.surface", "bg-hover": "state.hover", "bg-pressed": "state.pressed",
                         "fg": "text.primary", "border": "border.strong", "radius": "radius.s"},
    "button.quiet": {"bg": "transparent", "bg-hover": "state.hover", "bg-pressed": "state.pressed", "fg": "text.primary"},
    "button.destructive": {"bg": "negative.fill", "fg": "negative.on-fill"},
    "button.disabled": {"bg": "state.disabled-fill", "fg": "text.disabled"},
    "link": {"fg": "accent.text", "fg-visited": "text.secondary", "underline": "accent.line"},
    "input": {"bg": "bg.surface", "bg-rest-filled": "bg.surface", "fg": "text.primary", "placeholder": "text.placeholder",
              "border": "border.strong", "border-hover": "text.secondary", "border-focus": "text.primary",
              "border-invalid": "negative.line", "message-invalid": "negative.text", "radius": "radius.s"},
    "check": {"box": "border.strong", "box-bg": "bg.surface", "on-bg": "accent.fill", "on-mark": "accent.on"},
    "switch": {"track": "bg.sunken", "track-border": "border.strong", "thumb": "text.secondary",
               "track-on": "accent.fill", "thumb-on": "accent.on"},
    "slider": {"track": "bg.sunken", "fill": "accent.fill", "tick": "border.strong", "thumb": "text.primary"},
    "tabs": {"fg": "text.secondary", "fg-current": "text.primary", "indicator": "accent.line", "rule": "border.subtle"},
    "nav": {"fg": "text.secondary", "fg-current": "text.primary", "pointer": "accent.fill", "bg-hover": "state.hover"},
    "chip": {"bg": "bg.surface", "border": "border.strong", "fg": "text.primary", "bg-on": "state.selected",
             "border-on": "state.selected-line"},
    "badge.neutral": {"bg": "bg.sunken", "fg": "text.secondary"},
    "badge.positive": {"bg": "positive.soft", "fg": "positive.text"},
    "badge.negative": {"bg": "negative.soft", "fg": "negative.text"},
    "badge.caution": {"bg": "caution.soft", "fg": "caution.text"},
    "badge.info": {"bg": "info.soft", "fg": "info.text"},
    "card": {"bg": "bg.surface", "shadow": "elevation.e1", "radius": "radius.m"},
    "table": {"header-fg": "text.secondary", "header-rule": "border.strong", "row-rule": "border.subtle",
              "row-hover": "state.hover", "row-selected": "state.selected", "row-selected-line": "state.selected-line"},
    "tooltip": {"bg": "bg.inverse", "fg": "text.inverse"},
    "menu": {"bg": "bg.raised", "shadow": "elevation.e2", "item-hover": "state.hover", "radius": "radius.m"},
    "dialog": {"bg": "bg.raised", "shadow": "elevation.e3", "scrim": "bg.scrim", "radius": "radius.l"},
    "drawer": {"bg": "bg.raised", "shadow": "elevation.e3", "scrim": "bg.scrim"},
    "toast": {"bg": "bg.inverse", "fg": "text.inverse"},
    "progress": {"track": "bg.sunken", "fill": "accent.fill", "tick": "border.strong"},
    "skeleton": {"bg": "state.skeleton", "glint": "state.skeleton-glint"},
    "focus": {"ring": "focus.ring", "halo": "focus.halo", "width": "border.focus"},
    "chart": {"axis": "data.axis", "grid": "data.grid", "label": "data.label",
              **{f"series-{i}": f"data.series-{i}" for i in range(1, 9)}},
}

# ------------------------------------------------------------------ the pairs every component relies on
TEXT_GROUNDS = ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "state.selected", "@hover:bg.surface"]
PAIRS = [
    ("text.primary", TEXT_GROUNDS, 4.5), ("text.secondary", TEXT_GROUNDS, 4.5), ("text.tertiary", TEXT_GROUNDS, 4.5),
    ("text.placeholder", ["bg.surface"], 4.5),
    ("accent.text", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "state.selected"], 4.5),
    ("accent.on", ["accent.fill", "accent.fill-hover", "accent.fill-pressed"], 4.5),
    ("text.inverse", ["bg.inverse"], 4.5),
    ("accent.fill", ["bg.canvas", "bg.surface", "bg.raised"], 3),
    ("state.selected-line", ["bg.surface", "state.selected"], 3),
    ("border.strong", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken"], 3),
    ("focus.ring", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "focus.halo"], 3),
    ("data.axis", ["bg.surface"], 3), ("data.label", ["bg.surface", "bg.raised"], 4.5),
]
for status in ("positive", "negative", "caution", "info"):
    PAIRS += [(f"{status}.text", ["bg.canvas", "bg.surface", "bg.raised", f"{status}.soft"], 4.5),
              (f"{status}.on-fill", [f"{status}.fill"], 4.5)]
PAIRS += [(f"data.series-{i}", ["bg.surface", "bg.raised"], 3) for i in range(1, 9)]
EXEMPT = {"text.disabled": "disabled controls (WCAG 1.4.3 exception)", "border.subtle": "decorative dividers",
          "state.skeleton": "decorative placeholder", "data.grid": "decorative gridlines"}


# ------------------------------------------------------------------ resolution
def resolve_theme(prims, sem):
    def prim(ref):
        fam, step = ref.split(".")
        return prims[fam][step]
    out = {}
    for key, v in sem.items():
        if isinstance(v, tuple) and v[0] == "mix":
            out[key] = composite(prim(v[1]), v[2], prim(v[3]))
        elif isinstance(v, tuple) and v[0] == "alpha":
            out[key] = rgba(prim(v[1]), v[2])
        elif isinstance(v, str) and re.fullmatch(r"[a-z-]+\.[0-9a-z]+", v) and v.split(".")[0] in prims:
            out[key] = prim(v)
        else:
            out[key] = v
    return out


def fixed_value(ref):
    group, name = ref.split(".", 1)
    table = {"radius": RADIUS, "border": BORDER, "size": SIZE}.get(group)
    if table is None or name not in table:
        return None
    return f"{table[name]}px"


def solid(resolved, key, sem_raw):
    """Opaque colour for a ground key. '@hover:x' composites the hover wash over x."""
    if key.startswith("@hover:"):
        base = resolved[key.split(":", 1)[1]]
        _, ref, a = sem_raw["state.hover"]
        fam, step = ref.split(".")
        return composite(PRIMS[fam][step], a, base)
    return resolved[key]


PRIMS = primitives()
SEM = semantic()
RESOLVED = {t: resolve_theme(PRIMS, s) for t, s in SEM.items()}


def check():
    rows, problems = [], []
    keys = [set(s) for s in SEM.values()]
    if keys[0] != keys[1]:
        problems.append(f"themes differ in keys: {sorted(keys[0] ^ keys[1])}")
    for comp, props in COMPONENTS.items():
        for prop, ref in props.items():
            if ref in ("transparent",) or fixed_value(ref) is not None:
                continue
            if ref not in SEM["savar"]:
                problems.append(f"{comp}.{prop} refers to unknown {ref}")
    for theme, res in RESOLVED.items():
        for fg, grounds, need in PAIRS:
            for g in grounds:
                try:
                    a, b = solid(res, fg, SEM[theme]), solid(res, g, SEM[theme])
                except KeyError as exc:
                    problems.append(f"{theme}: unknown token {exc}")
                    continue
                r = contrast(a, b)
                rows.append((theme, fg, g, a, b, r, need))
                if r < need:
                    problems.append(f"{theme}: {fg} on {g} is {r:.2f}, needs {need}")
    return rows, problems


# ------------------------------------------------------------------ writers
def dtcg_value(v):
    return {"$type": "color", "$value": v}


def nest(flat, leaf):
    out = {}
    for key, value in flat.items():
        node = out
        parts = key.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = leaf(key, value)
    return out


def primitive_json():
    color = {fam: {s: {"$value": v} for s, v in steps.items()} for fam, steps in PRIMS.items()}
    for fam, (_, _, desc) in HUES.items():
        color[fam]["$description"] = desc
    color["zone"]["$description"] = "True greys named by CIE L*. zone-50 is the 18% grey card."
    return {
        "$description": f"Ujās {VERSION} primitives. Named by lightness, never by role.",
        "color": {"$type": "color", **color},
        "space": {"$type": "dimension", **{str(v): {"$value": f"{v}px"} for v in SPACE}},
        "radius": {"$type": "dimension", **{k: {"$value": f"{v}px"} for k, v in RADIUS.items()}},
        "size": {"$type": "dimension", **{k: {"$value": f"{v}px"} for k, v in SIZE.items()}},
        "border": {"$type": "dimension", **{k: {"$value": f"{v}px"} for k, v in BORDER.items()}},
        "duration": {"$type": "duration", **{k: {"$value": f"{v}ms"} for k, v in DURATION.items()}},
        "easing": {"$type": "cubicBezier", **{k: {"$value": v} for k, v in EASING.items()}},
        "font": {"$type": "fontFamily", **{k: {"$value": v} for k, v in FONT.items()}},
        "type": {k: {"$type": "typography", "$value": {
            "fontFamily": f"{{font.{f}}}", "fontSize": f"{s}px", "lineHeight": f"{lh}px",
            "fontWeight": w if isinstance(w, int) else "{theme.type.weight-body}",
            "letterSpacing": f"{t}em" if not isinstance(t, str) else "{theme.type.tracking-small}"},
            "$extensions": {"org.ujas": {"fontStretch": f"{wd}%", "textTransform": case}}}
            for k, (f, s, lh, w, wd, t, case) in TYPE.items()},
    }


def semantic_json(theme):
    def leaf(key, v):
        if isinstance(v, tuple) and v[0] == "mix":
            node = {"$type": "color", "$value": RESOLVED[theme][key],
                    "$extensions": {"org.ujas": {"mix": {"color": f"{{color.{v[1]}}}", "alpha": v[2], "over": f"{{color.{v[3]}}}"}}}}
        elif isinstance(v, tuple) and v[0] == "alpha":
            node = {"$type": "color", "$value": RESOLVED[theme][key],
                    "$extensions": {"org.ujas": {"alpha": {"color": f"{{color.{v[1]}}}", "alpha": v[2]}}}}
        elif key.startswith(("elevation.",)):
            node = {"$type": "shadow", "$value": v, "$extensions": {"org.ujas": {"css": True}}}
        elif key.startswith("type."):
            node = {"$value": v}
        else:
            node = {"$type": "color", "$value": f"{{color.{v}}}"}
        if key in DESCRIPTIONS:
            node["$description"] = DESCRIPTIONS[key]
        return node
    name = {"savar": "Savār (સવાર, morning): the light theme", "rat": "Rāt (રાત, night): the dark theme"}[theme]
    return {"$description": f"Ujās {VERSION} semantic tokens, {name}.", "theme": nest(SEM[theme], leaf)}


def component_json():
    def ref(r):
        if r == "transparent":
            return {"$value": "transparent"}
        if fixed_value(r):
            return {"$value": f"{{{r}}}"}
        return {"$value": f"{{theme.{r}}}"}
    return {"$description": f"Ujās {VERSION} component tokens. Theme-free: every value refers to a semantic token.",
            "component": {c: {p: ref(r) for p, r in props.items()} for c, props in COMPONENTS.items()}}


def var(key, prefix="uj"):
    return f"--{prefix}-" + key.replace(".", "-")


def css():
    lines = [f"/* Ujās {VERSION}. Generated by tools/build.py from the token source; do not edit by hand.",
             "   Light (Savār) is the default and follows the system; set data-theme=\"light\" or \"dark\" on any",
             "   ancestor to choose. Read --uj-* (semantic) and --ujc-* (component); --ujp-* are primitives. */", ":root {"]
    for fam, steps in PRIMS.items():
        for s, v in steps.items():
            lines.append(f"  --ujp-{fam}-{s}: {v};")
    for v in SPACE:
        lines.append(f"  --uj-space-{v}: {v}px;")
    for k, v in RADIUS.items():
        lines.append(f"  --uj-radius-{k}: {v}px;")
    for k, v in SIZE.items():
        lines.append(f"  --uj-size-{k}: {v}px;")
    for k, v in BORDER.items():
        lines.append(f"  --uj-border-{k}: {v}px;")
    for k, v in DURATION.items():
        lines.append(f"  --uj-duration-{k}: {v}ms;")
    for k, v in EASING.items():
        lines.append(f"  --uj-easing-{k}: cubic-bezier({', '.join(str(x) for x in v)});")
    for k, v in FONT.items():
        lines.append(f"  --uj-font-{k}: " + ", ".join(f'"{x}"' if " " in x else x for x in v) + ";")
    for k, (f, s, lh, w, wd, t, case) in TYPE.items():
        weight = f"var(--uj-type-weight-body)" if w == "body" else str(w)
        track = "var(--uj-type-tracking-small)" if t == "small" else f"{t}em"
        lines.append(f"  --uj-type-{k}: {weight} {s}px/{lh}px var(--uj-font-{f});")
        lines.append(f"  --uj-type-{k}-stretch: {wd}%; --uj-type-{k}-tracking: {track};"
                     + (f" --uj-type-{k}-case: {case};" if case else ""))
    lines.append("}")

    def theme_block(theme):
        res = RESOLVED[theme]
        return [f"  {var(k)}: {v};" for k, v in res.items()]
    lines += [":root, [data-theme=\"light\"] {", "  color-scheme: light;", *theme_block("savar"), "}",
              "[data-theme=\"dark\"] {", "  color-scheme: dark;", *theme_block("rat"), "}",
              "@media (prefers-color-scheme: dark) {", "  :root:not([data-theme]) {", "    color-scheme: dark;",
              *["  " + l for l in theme_block("rat")], "  }", "}"]
    lines.append(":root, [data-theme] {")
    for comp, props in COMPONENTS.items():
        for prop, ref in props.items():
            name = f"--ujc-{comp.replace('.', '-')}-{prop}"
            if ref == "transparent":
                lines.append(f"  {name}: transparent;")
            elif fixed_value(ref):
                lines.append(f"  {name}: var(--uj-{ref.replace('.', '-')});")
            else:
                lines.append(f"  {name}: var({var(ref)});")
    lines.append("}")
    lines += ["@media (prefers-reduced-motion: reduce) {", "  :root { " + " ".join(
        f"--uj-duration-{k}: 0ms;" for k in DURATION) + " }", "}"]
    return "\n".join(lines) + "\n"


def contrast_md(rows):
    out = [f"# Ujās {VERSION} contrast matrix", "",
           "Generated by `tools/build.py`. Every pair a component may rely on, in both themes. Translucent tokens",
           "(washes, tints) are composited over the ground they sit on before measuring, the way a browser blends them.",
           "`@hover:x` is the hover wash over x. Text needs 4.5:1; edges, indicators and chart marks need 3:1.", "",
           "Exempt by design: " + "; ".join(f"`{k}` ({v})" for k, v in EXEMPT.items()) + ".", "",
           "| Theme | Foreground | Ground | Fg | Ground hex | Ratio | Needs |", "|---|---|---|---|---|---|---|"]
    for theme, fg, g, a, b, r, need in rows:
        out.append(f"| {theme} | `{fg}` | `{g}` | {a} | {b} | {r:.2f} | {need} |")
    return "\n".join(out) + "\n"


def coverage_md():
    sem_keys = sorted(SEM["savar"])
    used = {ref for props in COMPONENTS.values() for ref in props.values()}
    lines = [f"# Ujās {VERSION} token coverage", "",
             f"- Primitive colours: {sum(len(v) for v in PRIMS.values())}",
             f"- Semantic tokens per theme: {len(sem_keys)} (identical key sets in Savār and Rāt)",
             f"- Component tokens: {sum(len(v) for v in COMPONENTS.values())} across {len(COMPONENTS)} components, all references",
             f"- Guaranteed pairs: {len(check()[0])} measured, 0 failing", "",
             "## Semantic tokens not referenced by a component", "",
             "These are for direct use by layouts, text and states; listed so nothing is orphaned by accident.", ""]
    lines += [f"- `{k}`" for k in sem_keys if k not in used]
    return "\n".join(lines) + "\n"


def outputs():
    return {
        "ujas.primitive.tokens.json": json.dumps(primitive_json(), indent=2, ensure_ascii=False) + "\n",
        "ujas.savar.tokens.json": json.dumps(semantic_json("savar"), indent=2, ensure_ascii=False) + "\n",
        "ujas.rat.tokens.json": json.dumps(semantic_json("rat"), indent=2, ensure_ascii=False) + "\n",
        "ujas.component.tokens.json": json.dumps(component_json(), indent=2, ensure_ascii=False) + "\n",
        "ujas.resolved.json": json.dumps({"version": VERSION, "themes": {
            t: {**RESOLVED[t], **{f"component.{c}.{p}": (r if r == "transparent" else fixed_value(r) or RESOLVED[t][r])
                                  for c, props in COMPONENTS.items() for p, r in props.items()}}
            for t in RESOLVED}}, indent=2, ensure_ascii=False) + "\n",
        "ujas.css": css(),
        "contrast.md": contrast_md(check()[0]),
        "coverage.md": coverage_md(),
    }


def main():
    rows, problems = check()
    if problems:
        raise SystemExit("Ujās token problems:\n  " + "\n  ".join(problems))
    files = outputs()
    if "--check" in sys.argv:
        stale = [n for n, text in files.items() if not (OUT / n).exists() or (OUT / n).read_text(encoding="utf-8") != text]
        if stale:
            raise SystemExit(f"tokens/ is out of date: {stale}. Run python tools/build.py")
        print(f"ok: tokens current, {len(rows)} pairs pass")
        return
    OUT.mkdir(exist_ok=True)
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"ok: {len(rows)} pairs pass; wrote {len(files)} files")


if __name__ == "__main__":
    main()
