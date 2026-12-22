"""Build Dhruva's machine-readable kit from one source.

    python docs/design/dhruva/tools/build.py

Writes tokens/dhruva.tokens.json (Design Tokens Community Group format), tokens/dhruva.css (plain CSS custom
properties for any web app) and tokens/contrast.md (every guaranteed pair, measured). Change a value here, run
this, and commit all three. Nothing else in the kit holds a colour of its own.
"""
from __future__ import annotations

import json
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------- source
COLOR = {
    # role: (Prabhāta light, Niśā dark, description)
    "bg.canvas": ("#F3F5F2", "#0B110F", "The page. Light: camphor-clear stone. Dark: deep mineral green."),
    "bg.surface": ("#FCFDFB", "#111A17", "Cards and panels on the canvas."),
    "bg.raised": ("#FFFFFF", "#17221E", "Menus, popovers, dialogs, dragged cards."),
    "bg.sunken": ("#E8ECE8", "#070C0A", "Wells: inputs at rest, board columns, code."),
    "bg.highlight": ("#DCEBE3", "#1C2D26", "Selection: chosen rows, set filters, marked text."),
    "text.primary": ("#13201A", "#E3ECE7", "Body and headings. Green-black ink; moonstone at night."),
    "text.secondary": ("#3A4842", "#A7B6AF", "Supporting text, labels."),
    "text.tertiary": ("#53615A", "#8C9B94", "Hints, metadata, placeholders. Still 4.5:1 on every surface."),
    "text.disabled": ("#A2ACA7", "#4C5852", "Disabled text only. Exempt from contrast, never used for meaning."),
    "line.hair": ("#D3DBD6", "#22302A", "Dividers and quiet card edges. Decorative."),
    "line.strong": ("#77857E", "#6B7E75", "Input borders and any edge that must be seen: 3:1 on canvas, surface and raised."),
    "accent.base": ("#0B6E4F", "#5CCB9F", "The one light, emerald. Primary action, selection line, active place, ticked controls."),
    "accent.on": ("#FFFFFF", "#06120D", "Text and icons on an accent fill."),
    "accent.soft": ("#E3EFE8", "#12271F", "A whisper of the accent behind an accent-coloured label."),
    "focus.ring": ("#8F4F2E", "#C18E62", "Bronze. The keyboard focus ring and nothing else."),
    "status.positive": ("#3F6B12", "#A3D67A", "Success, gains. Leaf olive, kept apart from the emerald accent."),
    "status.negative": ("#B3261E", "#F08A80", "Errors and losses, as text and icons."),
    "status.negative-fill": ("#B3261E", "#E5675C", "Destructive buttons, inside confirmations only."),
    "status.on-negative-fill": ("#FFFFFF", "#06120D", "Text on the destructive fill."),
    "status.caution": ("#C99A16", "#E8C84E", "Caution as a fill, bar or dot."),
    "status.caution-text": ("#6E5A00", "#E8C84E", "Caution as text."),
    "status.info": ("#2C5C85", "#8FB8DF", "Information, neutral notices, links inside status text."),
}
ALPHA = {
    "scrim": ("rgba(19, 32, 26, 0.44)", "rgba(0, 0, 0, 0.62)", "Behind dialogs."),
}
SHADOW = {
    "edge": ("none", "inset 0 1px 0 rgba(227, 236, 231, 0.06)", "A lit top edge on dark surfaces."),
    "e1": ("0 0 0 1px #D3DBD6", "0 0 0 1px #22302A", "A card that needs an edge."),
    "e2": ("0 1px 0 rgba(19, 32, 26, 0.04), 0 10px 28px -18px rgba(19, 32, 26, 0.28)",
           "inset 0 1px 0 rgba(227, 236, 231, 0.06), 0 0 0 1px #22302A, 0 12px 32px -16px rgba(0, 0, 0, 0.6)",
           "Menus and popovers."),
    "e3": ("0 28px 64px -28px rgba(19, 32, 26, 0.36)",
           "inset 0 1px 0 rgba(227, 236, 231, 0.08), 0 0 0 1px #2B3B34, 0 32px 72px -24px rgba(0, 0, 0, 0.7)",
           "Dialogs."),
}
# fixed across themes: the part of Dhruva that does not move
SPACE = {"0": 0, "1": 4, "2": 8, "3": 12, "4": 16, "5": 24, "6": 32, "7": 48, "8": 64, "9": 96, "10": 128}
RADIUS = {"xs": 2, "s": 6, "m": 10, "l": 16, "pill": 999}
DURATION = {"instant": 90, "quick": 160, "base": 260, "considered": 380, "grand": 520}
EASING = {"settle": [0.3, 0.7, 0.2, 1], "exit": [0.5, 0, 0.9, 0.6]}
FONT = {
    "sans": ["IBM Plex Sans", "system-ui", "sans-serif"],
    "mono": ["IBM Plex Mono", "ui-monospace", "monospace"],
}
TYPE = {  # size px, line px, weight, tracking em, family
    "display": (44, 52, 600, -0.015, "sans"),
    "title": (32, 40, 600, -0.012, "sans"),
    "heading": (24, 32, 600, -0.008, "sans"),
    "subheading": (18, 26, 600, 0, "sans"),
    "body": (16, 24, 400, 0, "sans"),
    "body-small": (14, 20, 400, 0, "sans"),
    "label": (14, 20, 500, 0.005, "sans"),
    "caption": (12, 16, 500, 0.02, "sans"),
    "overline": (11, 16, 600, 0.1, "sans"),
    "code": (13, 20, 400, 0, "mono"),
    "numeral": (32, 36, 500, -0.01, "sans"),
}

# every pair a component may rely on: foreground, backgrounds, minimum ratio (WCAG 2.2: text 4.5, UI 3)
PAIRS = [
    ("text.primary", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "bg.highlight"], 4.5),
    ("text.secondary", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "bg.highlight"], 4.5),
    ("text.tertiary", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "bg.highlight"], 4.5),
    ("accent.base", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "bg.highlight"], 4.5),
    ("accent.on", ["accent.base"], 4.5),
    ("status.positive", ["bg.canvas", "bg.surface", "bg.raised"], 4.5),
    ("status.negative", ["bg.canvas", "bg.surface", "bg.raised"], 4.5),
    ("status.caution-text", ["bg.canvas", "bg.surface", "bg.raised"], 4.5),
    ("status.info", ["bg.canvas", "bg.surface", "bg.raised"], 4.5),
    ("status.on-negative-fill", ["status.negative-fill"], 4.5),
    ("line.strong", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken"], 3),
    ("focus.ring", ["bg.canvas", "bg.surface", "bg.raised", "bg.sunken", "bg.highlight"], 3),
]


def _lin(v):
    v /= 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def luminance(hex_):
    h = hex_.lstrip("#")
    r, g, b = (_lin(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def check():
    rows, failures = [], []
    for fg, bgs, need in PAIRS:
        for bg in bgs:
            for i, theme in enumerate(("light", "dark")):
                r = contrast(COLOR[fg][i], COLOR[bg][i])
                rows.append((theme, fg, bg, r, need))
                if r < need:
                    failures.append(f"{theme} {fg} on {bg}: {r:.2f} < {need}")
    return rows, failures


def nest(flat, leaf):
    out = {}
    for key, value in flat.items():
        node = out
        parts = key.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = leaf(value)
    return out


def tokens_json():
    themes = {}
    for i, name in enumerate(("light", "dark")):
        color = nest(COLOR, lambda v: {"$value": v[i], "$description": v[2]})
        color["scrim"] = {"$value": ALPHA["scrim"][i], "$description": ALPHA["scrim"][2]}
        themes[name] = {
            "$description": "Prabhāta (daybreak)" if name == "light" else "Niśā (night)",
            "color": {"$type": "color", **color},
            "shadow": {k: {"$type": "shadow", "$value": v[i], "$description": v[2],
                           "$extensions": {"dev.dhruva.css": True}} for k, v in SHADOW.items()},
        }
    return {
        "$description": "Dhruva design language, v1.0, by Dixant Patel. Fixed geometry, type and motion; two lights.",
        "$extensions": {"dev.dhruva": {"version": "1.0.0", "license": "MIT", "themes": ["light", "dark"]}},
        "space": {"$type": "dimension", **{k: {"$value": f"{v}px"} for k, v in SPACE.items()}},
        "radius": {"$type": "dimension", **{k: {"$value": f"{v}px"} for k, v in RADIUS.items()}},
        "duration": {"$type": "duration", **{k: {"$value": f"{v}ms"} for k, v in DURATION.items()}},
        "easing": {"$type": "cubicBezier", **{k: {"$value": v} for k, v in EASING.items()}},
        "font": {"$type": "fontFamily", **{k: {"$value": v} for k, v in FONT.items()}},
        "type": {"$type": "typography", **{k: {"$value": {
            "fontFamily": f"{{font.{f}}}", "fontSize": f"{s}px", "lineHeight": f"{lh}px",
            "fontWeight": w, "letterSpacing": f"{t}em"}} for k, (s, lh, w, t, f) in TYPE.items()}},
        "theme": themes,
    }


def css():
    var = lambda k: "--dh-" + k.replace(".", "-")
    fixed = [f"  {var('space.' + k)}: {v}px;" for k, v in SPACE.items()]
    fixed += [f"  {var('radius.' + k)}: {v}px;" for k, v in RADIUS.items()]
    fixed += [f"  {var('duration.' + k)}: {v}ms;" for k, v in DURATION.items()]
    fixed += [f"  {var('easing.' + k)}: cubic-bezier({', '.join(str(x) for x in v)});" for k, v in EASING.items()]
    fixed += [f"  {var('font.' + k)}: {', '.join(repr(x).replace(chr(39), chr(34)) if ' ' in x else x for x in v)};"
              for k, v in FONT.items()]
    for k, (s, lh, w, t, f) in TYPE.items():
        fixed.append(f"  {var('type.' + k)}: {w} {s}px/{lh}px var({var('font.' + f)}); {var('type.' + k + '.tracking')}: {t}em;")

    def theme(i):
        lines = [f"  {var('color.' + k)}: {v[i]};" for k, v in COLOR.items()]
        lines += [f"  {var('color.scrim')}: {ALPHA['scrim'][i]};"]
        lines += [f"  {var('shadow.' + k)}: {v[i]};" for k, v in SHADOW.items()]
        return "\n".join(lines)

    return (
        "/* Dhruva v1.0 tokens as CSS custom properties. Generated by tools/build.py: do not edit by hand.\n"
        "   Light is the default; set data-theme=\"dark\" on any ancestor (usually <html>) for Niśā, or leave\n"
        "   data-theme off to follow the system. */\n"
        ":root {\n" + "\n".join(fixed) + "\n}\n"
        ":root, [data-theme=\"light\"] {\n  color-scheme: light;\n" + theme(0) + "\n}\n"
        "[data-theme=\"dark\"] {\n  color-scheme: dark;\n" + theme(1) + "\n}\n"
        "@media (prefers-color-scheme: dark) {\n  :root:not([data-theme]) {\n    color-scheme: dark;\n"
        + "\n".join("  " + l for l in theme(1).splitlines()) + "\n  }\n}\n"
        "@media (prefers-reduced-motion: reduce) {\n  :root { "
        + " ".join(f"{var('duration.' + k)}: 0ms;" for k in DURATION) + " }\n}\n"
    )


def contrast_md(rows):
    out = ["# Dhruva contrast matrix", "",
           "Generated by `tools/build.py`. Every pair a Dhruva component may rely on, measured with the WCAG 2.2 "
           "relative-luminance formula. Text needs 4.5:1, edges and indicators 3:1. A build fails if any row fails.", "",
           "| Theme | Foreground | Background | Ratio | Needs |", "|---|---|---|---|---|"]
    for theme, fg, bg, r, need in rows:
        out.append(f"| {theme} | `{fg}` | `{bg}` | {r:.2f} | {need} |")
    return "\n".join(out) + "\n"


def main():
    rows, failures = check()
    if failures:
        raise SystemExit("Contrast failures:\n" + "\n".join(failures))
    (KIT / "tokens").mkdir(exist_ok=True)
    (KIT / "tokens" / "dhruva.tokens.json").write_text(json.dumps(tokens_json(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (KIT / "tokens" / "dhruva.css").write_text(css(), encoding="utf-8")
    (KIT / "tokens" / "contrast.md").write_text(contrast_md(rows), encoding="utf-8")
    print(f"ok: {len(rows)} pairs pass")


if __name__ == "__main__":
    main()
