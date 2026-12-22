"""Shared Jobs triage and contrast contracts for the UI suites.

The post-#12 Jobs screen still uses the Applied toggle and a More:N summary.
Those exact sources are the only shapes that may skip the P1 acceptance rules.
Editing the status cell or the filter toolbar leaves that allowance, and the
gates then require a stage at rest, Apply/Skip on hover or focus, and every
active facet visible without opening a menu.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui" / "src"
STYLES = UI / "styles.css"
STYLE_PARTS = (
    "kanso.css", "dhruva.css", "ujas.css", "base.css", "controls.css", "surfaces.css", "shell.css", "tables.css",
    "dashboard.css", "filters.css", "jobs.css", "companies.css", "pipeline.css", "outreach.css",
    "activity.css", "settings.css", "welcome.css", "responsive.css", "analytics.css", "today.css",
)
JOBS = UI / "screens" / "Jobs.tsx"
JOBS_DIR = UI / "screens" / "jobs"

LEGACY_STATUS = (
    'className="status-pill status-applied-toggle"',
    '{appliedOn ? "Applied" : "Mark applied"}',
    'const appliedOn = current !== "New";',
)
P1_STATUS = ("StatusCell", "status-badge", "status-rest", "row-quick-actions")
LEGACY_FILTER = (
    "function MoreFilters",
    'aria-label="More filters"',
    "More{count ?",
)
P1_FILTER = ("ActiveFilterStrip", "active-filter-strip", "filter-chip")
PAINTS = ("structural", "tiger-eye", "infrared", "nori", "sandhya", "utthana", "dhruva", "ujas")


def styles_text():
    folder = UI / "styles"
    return "".join((folder / name).read_text(encoding="utf-8") for name in STYLE_PARTS)


def jobs_text():
    parts = [JOBS.read_text(encoding="utf-8")]
    parts.extend(path.read_text(encoding="utf-8") for path in sorted(JOBS_DIR.glob("*.tsx")))
    return "\n".join(parts)


def rule_body(css, selector):
    match = re.search(selector + r"\s*\{", css)
    if not match:
        raise AssertionError(f"missing CSS rule {selector}")
    depth = 1
    index = match.end()
    while index < len(css) and depth:
        if css[index] == "{":
            depth += 1
        elif css[index] == "}":
            depth -= 1
        index += 1
    return css[match.end():index - 1]


def hex_tokens(block):
    tokens = {}
    for name, value in re.findall(r"--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})\b", block):
        tokens.setdefault(name, value)
    return tokens


def theme_tokens(css):
    rules = [("kanso-light", r"(?m)^:root"), ("kanso-dark", r":root:where\(\[data-theme=\"dark\"\]\)")]
    for paint in PAINTS:
        rules.append((f"{paint}-light", rf':root\[data-paint-choice="{paint}"\]:not\(\[data-theme="dark"\]\)'))
        rules.append((f"{paint}-dark", rf':root\[data-paint-choice="{paint}"\]\[data-theme="dark"\]'))
    for name, selector in rules:
        yield name, hex_tokens(rule_body(css, selector))


def _channels(color):
    if isinstance(color, str):
        value = color.lstrip("#")
        rgb = (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    else:
        rgb = tuple(color[:3])
    linear = []
    for channel in rgb:
        unit = channel / 255
        linear.append(unit / 12.92 if unit <= 0.04045 else ((unit + 0.055) / 1.055) ** 2.4)
    return linear


def contrast_ratio(foreground, background):
    def luminance(color):
        red, green, blue = _channels(color)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def mix_hex(base, other, base_weight):
    def parts(value):
        value = value.lstrip("#")
        return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))

    mixed = tuple(round(base_weight * left + (1 - base_weight) * right)
                  for left, right in zip(parts(base), parts(other)))
    return "#{:02X}{:02X}{:02X}".format(*mixed)


def status_contract():
    units = []
    for path in sorted((UI / "components").glob("*.tsx")):
        text = path.read_text(encoding="utf-8")
        if path.name == "ApplicationStatus.tsx" or any(marker in text for marker in P1_STATUS):
            units.append(text)
    jobs = jobs_text()
    if any(marker in jobs for marker in P1_STATUS):
        units.append(jobs)
    source = "\n".join(units)
    legacy = all(bit in source for bit in LEGACY_STATUS)
    current = any(marker in source for marker in P1_STATUS)
    return {"generation": "legacy" if legacy and not current else "current", "source": source, "jobs": jobs}


def filter_contract():
    jobs = jobs_text()
    extras = []
    for path in sorted((UI / "components").glob("*.tsx")):
        text = path.read_text(encoding="utf-8")
        if any(marker in text for marker in P1_FILTER):
            extras.append(text)
    combined = "\n".join([jobs, *extras])
    if any(marker in combined for marker in P1_FILTER):
        generation = "current"
    elif all(bit in jobs for bit in LEGACY_FILTER):
        generation = "legacy"
    else:
        generation = "current"
    return {"generation": generation, "jobs": jobs, "combined": combined}
