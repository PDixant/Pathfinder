"""The interface's colour contract, checked without a browser.

Every colour lives in the theme files. Components read named roles (docs/design-system/token-contract.md), never a
raw value, a paint-tinted alias or a variable that nothing defines. tests/browser_gate.py checks the same roles
rendered, in every theme."""
import re
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "ui" / "src"
THEME_FILES = {"styles/kanso.css", "styles/dhruva.css", "styles/ujas.css"}  # where colour values are allowed
# Raw colours outside the theme files, each for a reason that a role can't serve.
ALLOWED_LITERALS = {
    "styles/responsive.css": {"#FDFBF2", "#111314", "#FCFAF0"},  # the light / dark / system preview swatches
    "components/bits.tsx": {"#FDFBF2", "#E1DFD7", "#111314", "#1C4286"},  # logo.svg attributes; CSS recolours them
    "styles/today.css": {"#5E5C62"},  # Utthāna's own contrast fix (Mridul Sharma's palette, not ours to change)
    "components/ui/number-field.tsx": {"#0008"},  # the drag cursor's shadow, not a theme colour
}
RETIRED = re.compile(r"--(fill-(canvas|sunken|highlight|chip|raised)|stroke-(soft|control)|semantic-(positive|negative))\b")
# Set at runtime by Base UI, Tailwind or our own components (style={{"--x": ...}}), so no stylesheet declares them.
RUNTIME = re.compile(r"--(accordion|active-tab|anchor|available|avatar|collapsible|composer|drawer|nested|popup|positioner"
                     r"|scroll-area|toast|transform-origin|color-|radius-|spacing|text-xs|loop|i$|panel-w|region-color"
                     r"|save-bar-h|run-share)")


def sources(*patterns):
    for pattern in patterns:
        for path in sorted(UI.glob(pattern)):
            yield path.relative_to(UI).as_posix(), path.read_text(encoding="utf-8")


def test_colours_live_only_in_the_theme_files():
    found = []
    for name, text in sources("**/*.css", "**/*.tsx", "**/*.ts"):
        if name in THEME_FILES or name == "tokens.css":
            continue
        for literal in re.findall(r"#[0-9A-Fa-f]{3,8}\b|rgba?\([\d\s.,%]+\)", text):
            if literal not in ALLOWED_LITERALS.get(name, set()):
                found.append(f"{name}: {literal}")
    assert not found, "use a role token instead:\n" + "\n".join(found)


def test_no_component_reads_a_retired_tint():
    found = [f"{name}: {m.group(0)}" for name, text in sources("**/*.css", "**/*.tsx")
             for m in RETIRED.finditer(text)]
    assert not found, found


def test_every_variable_a_stylesheet_reads_is_defined():
    defined, used = set(), {}
    for name, text in sources("**/*.css", "**/*.tsx", "**/*.ts"):
        defined |= set(re.findall(r"(--[\w-]+)\s*:", text))
        defined |= set(re.findall(r"[\"'](--[\w-]+)[\"']", text))
        for var in re.findall(r"var\((--[\w-]+)", text):
            used.setdefault(var, name)
    missing = {var: where for var, where in used.items() if var not in defined and not RUNTIME.match(var)}
    assert not missing, f"undefined, so the fallback or nothing is drawn in some themes: {missing}"


ROLES = ["action", "on-action", "focus", "hover-bg", "pressed-bg", "selected-bg", "selected-line", "control-on",
         "on-control-on", "negative-fill", "on-negative-fill", "positive-soft", "negative-soft", "caution-soft",
         "info-soft"]
BODY = ["canvas", "surface", "surface-raised", "surface-sunken", "surface-highlight", "text", "text-secondary",
        "text-tertiary", "text-disabled", "line-hair", "line-strong", "line-character", "steel", "paint", "on-paint",
        "paint-text", "paint-soft", "light", "positive", "negative", "caution", "caution-text", "info"]


def blocks(css, selector):
    """The declarations of every rule whose selector is exactly `selector` (comments ignored)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    want = selector.rstrip(" {").strip()
    return "".join(body for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css) if sel.strip() == want)


def test_kanso_body_matches_the_book():
    """Kanso v1.0 pages 11 and 23: the Washi and Sumi bodies, value for value."""
    css = (UI / "styles" / "kanso.css").read_text(encoding="utf-8")
    light = blocks(css, ":root {")
    dark = blocks(css, ':root:where([data-theme="dark"])')
    book = {
        "light": {"canvas": "#FDFBF2", "surface": "#FFFFFF", "surface-sunken": "#FAF6E4", "surface-highlight": "#F5ECC2",
                  "text": "#111314", "text-secondary": "#34454C", "text-tertiary": "#606D71", "text-disabled": "#A1A39A",
                  "line-hair": "#E1DFD7", "line-strong": "#848E8E", "steel": "#B6BFC1"},
        "dark": {"canvas": "#111314", "surface": "#171C1E", "surface-raised": "#1D2428", "surface-highlight": "#242E33",
                 "text": "#FCFAF0", "text-secondary": "#B6BFC1", "text-tertiary": "#A1A39A", "text-disabled": "#5D6264",
                 "line-hair": "#2A2D2E", "line-strong": "#64696A", "positive": "#96D1AA", "negative": "#F48067",
                 "caution": "#E2B540", "info": "#A7D4E4", "paint-text": "#97ACC8"},
    }
    for mode, text in (("light", light), ("dark", dark)):
        for token, value in book[mode].items():
            assert re.search(rf"--{token}:\s*{value}\b", text, re.I), f"Kanso {mode} --{token} should be {value}"


def test_sandhya_bodies_match_the_book():
    """Sandhyā v1.0 pages 16-17: Ekānta and Sūkṣma, value for value (error text and fill kept apart)."""
    css = (UI / "styles" / "kanso.css").read_text(encoding="utf-8")
    ekanta = blocks(css, ':root[data-paint-choice="sandhya"]:not([data-theme="dark"])')
    suksma = blocks(css, ':root[data-paint-choice="sandhya"][data-theme="dark"]')
    for text, values in ((ekanta, {"canvas": "#EDEFF1", "surface": "#F7F8F9", "text": "#272C35", "text-tertiary": "#5F6B7C",
                                   "line-strong": "#7B8594", "paint": "#A84400", "on-paint": "#FFFFFF",
                                   "negative-fill": "#B91315"}),
                         (suksma, {"canvas": "#0E0C0A", "surface": "#191613", "surface-sunken": "#0A0908",
                                   "surface-raised": "#201C18", "text": "#DCDBDA", "text-secondary": "#A09688",
                                   "line-hair": "#2E2925", "paint": "#F0952A", "on-paint": "#0E0C0A",
                                   "negative": "#F27A7E", "negative-fill": "#E5484D", "info": "#0CB8DD"})):
        for token, value in values.items():
            assert re.search(rf"--{token}:\s*{value}\b", text, re.I), f"--{token} should be {value}"


def test_no_rule_rewrites_every_dark_theme_at_once():
    """A single dark override used to replace each theme's own text and line values with computed mixes."""
    css = re.sub(r"/\*.*?\*/", "", (UI / "styles" / "kanso.css").read_text(encoding="utf-8"), flags=re.S)
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for part in selector.split(","):
            # a dark rule that names no particular theme (or names "any theme") applies to all of them
            if 'data-theme="dark"' in part and not re.search(r'data-paint-choice="', part) and ":where" not in part:
                assert not re.search(r"--(text|text-secondary|line-hair|line-strong|canvas):", body), part.strip()


@pytest.mark.parametrize("role", ROLES)
def test_every_role_has_a_default(role):
    css = (UI / "styles" / "kanso.css").read_text(encoding="utf-8")
    roots = blocks(css, ":root {")
    assert re.search(rf"--{role}:", roots), f"--{role} needs a default so no theme leaks the previous one"


DHRUVA_MAP = {  # Pathfinder name -> Dhruva token (docs/design/dhruva/tokens/dhruva.tokens.json)
    "canvas": "bg.canvas", "surface": "bg.surface", "surface-raised": "bg.raised", "surface-sunken": "bg.sunken",
    "surface-highlight": "bg.highlight", "text": "text.primary", "text-secondary": "text.secondary",
    "text-tertiary": "text.tertiary", "text-disabled": "text.disabled", "line-hair": "line.hair",
    "line-strong": "line.strong", "paint": "accent.base", "light": "accent.base", "on-paint": "accent.on",
    "paint-soft": "accent.soft", "bronze": "focus.ring", "positive": "status.positive", "negative": "status.negative",
    "caution": "status.caution", "caution-text": "status.caution-text", "info": "status.info",
}


def test_dhruva_in_pathfinder_matches_its_tokens():
    """Pathfinder is Dhruva's first implementation, not its definition: every value comes from the language's
    own token file, and the language's build has been run (its CSS and contrast matrix are current)."""
    import importlib.util
    import json
    kit = UI.parent.parent / "docs" / "design" / "dhruva"
    tokens = json.loads((kit / "tokens" / "dhruva.tokens.json").read_text(encoding="utf-8"))
    css = (UI / "styles" / "dhruva.css").read_text(encoding="utf-8")
    for mode, selector, fills in (
        ("light", ':root[data-paint-choice="dhruva"]:not([data-theme="dark"])', "negative-fill: #B3261E"),
        ("dark", ':root[data-paint-choice="dhruva"][data-theme="dark"]', "negative-fill: #E5675C"),
    ):
        text = blocks(css, selector)
        for ours, theirs in DHRUVA_MAP.items():
            node = tokens["theme"][mode]["color"]
            for part in theirs.split("."):
                node = node[part]
            assert re.search(rf"--{ours}:\s*{node['$value']}\b", text, re.I), f"Dhruva {mode} --{ours} should be {node['$value']}"
        fill = tokens["theme"][mode]["color"]["status"]["negative-fill"]["$value"]
        assert fill in fills and fill.lower() in css.lower()
    spec = importlib.util.spec_from_file_location("dhruva_build", kit / "tools" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert build.check()[1] == [], "a Dhruva pair is below its contrast floor"
    assert (kit / "tokens" / "dhruva.css").read_text(encoding="utf-8") == build.css(), "run docs/design/dhruva/tools/build.py"
    assert json.loads((kit / "tokens" / "dhruva.tokens.json").read_text(encoding="utf-8")) == build.tokens_json()


UJAS_MAP = {  # Pathfinder name -> Ujās semantic token (docs/design/ujas/tokens/ujas.resolved.json)
    "canvas": "bg.canvas", "surface": "bg.surface", "surface-raised": "bg.raised", "surface-sunken": "bg.sunken",
    "surface-highlight": "state.selected", "text": "text.primary", "text-secondary": "text.secondary",
    "text-tertiary": "text.tertiary", "text-disabled": "text.disabled", "line-hair": "border.subtle",
    "line-strong": "border.strong", "line-character": "text.primary", "paint": "accent.fill", "on-paint": "accent.on",
    "paint-text": "accent.text", "paint-soft": "accent.soft", "light": "accent.fill", "positive": "positive.text",
    "negative": "negative.text", "caution": "caution.fill", "caution-text": "caution.text", "info": "info.text",
    "action": "accent.fill", "on-action": "accent.on", "selected-bg": "state.selected", "selected-line": "state.selected-line",
    "control-on": "accent.fill", "on-control-on": "accent.on", "focus": "focus.ring", "negative-fill": "negative.fill",
    "on-negative-fill": "negative.on-fill", "positive-soft": "positive.soft", "negative-soft": "negative.soft",
    "caution-soft": "caution.soft", "info-soft": "info.soft", "hover-bg": "state.hover", "pressed-bg": "state.pressed",
}


def test_ujas_adapter_matches_the_frozen_language():
    """Ujās is canonical in docs/design/ujas (frozen v1.0, checksummed). Pathfinder's adapter only maps it, value for value."""
    import hashlib
    import json
    kit = UI.parent.parent / "docs" / "design" / "ujas"
    manifest = json.loads((kit / "MANIFEST.json").read_text(encoding="utf-8"))
    for entry in manifest["canonical"]:
        data = (kit / entry["path"]).read_bytes()
        if not entry["path"].endswith(".pdf"):  # text is checksummed with LF endings, so Windows (CRLF) checkouts match
            data = data.replace(b"\r\n", b"\n")
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], f"frozen Ujās file changed: {entry['path']}"
    resolved = json.loads((kit / "tokens" / "ujas.resolved.json").read_text(encoding="utf-8"))["themes"]
    css = (UI / "styles" / "ujas.css").read_text(encoding="utf-8")
    for theme, selector in (("savar", ':root[data-paint-choice="ujas"]:not([data-theme="dark"])'),
                            ("rat", ':root[data-paint-choice="ujas"][data-theme="dark"]')):
        text = blocks(css, selector)
        for ours, theirs in UJAS_MAP.items():
            value = resolved[theme][theirs]
            assert re.search(rf"--{ours}:\s*{re.escape(value)}(;|\s)", text, re.I), f"Ujās {theme} --{ours} should be {value}"
