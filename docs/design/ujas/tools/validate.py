"""Ujās validation: what an automated pass can honestly check. Needs Python 3.10+ and Playwright with Chromium.

    python tools/validate.py            writes tools/validation-report.md and exits non-zero on any failure

Checks
  1. tokens: build is current (tools/build.py --check) and every var(--uj*) used anywhere is defined
  2. rendered contrast: every visible text node in every specimen, both themes, against its composited background
     (4.5:1, or 3:1 for large text: >= 24px, or >= 18.66px at weight 600+). Disabled controls are exempt.
  3. focus: the first 40 tab stops on each page show a visible focus indicator
  4. reflow: no page-level horizontal scroll at 320 CSS px (WCAG 1.4.10); scroll containers are allowed
  5. reduced motion: durations resolve to 0ms
  6. interactions: search, filters, selection, bulk actions with undo, dialog validation, drawer, mobile flow,
     theme persistence
This is evidence, not a conformance claim: screen readers, forced colours and real devices still need people.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

KIT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "reading.html", "workspace.html", "mobile.html", "components.html"]

CONTRAST_JS = r"""() => {
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const lin = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const over = (top, bottom) => { const a = top[3]; return [0, 1, 2].map((i) => top[i] * a + bottom[i] * (1 - a)).concat(1); };
  function bg(el) {
    const stack = [];
    for (let e = el; e; e = e.parentElement) {
      const cs = getComputedStyle(e); const c = parse(cs.backgroundColor);
      if (cs.backgroundImage && cs.backgroundImage !== "none" && !cs.backgroundImage.startsWith("linear-gradient(rgba")) {
        const g = cs.backgroundImage.match(/rgba?\([^)]+\)/); if (g) { const gc = parse(g[0]); if (gc && gc[3] > 0) stack.push(gc); }
      }
      if (c && c[3] > 0) { stack.push(c); if (c[3] >= 1) break; }
    }
    let out = [255, 255, 255, 1];
    for (let i = stack.length - 1; i >= 0; i--) out = over(stack[i], out);
    return out;
  }
  const fails = []; let checked = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const t = walker.currentNode; if (!t.textContent.trim()) continue;
    const el = t.parentElement; if (!el) continue;
    const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || cs.visibility === "hidden" || +cs.opacity === 0) continue;
    if (el.closest("[aria-hidden='true'], .uj-vh, .sp-skip, [hidden], svg, option")) continue;
    if (el.closest(":disabled, [aria-disabled='true']") || el.matches(":disabled") || el.closest('label')?.querySelector(':disabled')) continue;
    let hiddenByOpacity = false; for (let e = el; e; e = e.parentElement) if (+getComputedStyle(e).opacity < 0.5) hiddenByOpacity = true;
    if (hiddenByOpacity) continue;
    const fg = parse(cs.color); if (!fg) continue;
    const b = bg(el), f = fg[3] < 1 ? over(fg, b) : fg;
    const L1 = lum(f), L2 = lum(b), ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const size = parseFloat(cs.fontSize), weight = +cs.fontWeight;
    const need = size >= 24 || (size >= 18.66 && weight >= 600) ? 3 : 4.5;
    checked++;
    if (ratio + 0.005 < need) fails.push({ text: t.textContent.trim().slice(0, 40), ratio: +ratio.toFixed(2), need, sel: el.className || el.tagName });
  }
  return { checked, fails };
}"""


def run_tokens():
    problems = []
    done = subprocess.run([sys.executable, str(KIT / "tools" / "build.py"), "--check"], capture_output=True, text=True)
    if done.returncode:
        problems.append(done.stdout + done.stderr)
    css = (KIT / "tokens" / "ujas.css").read_text(encoding="utf-8")
    defined = set(re.findall(r"(--uj[pc]?-[a-z0-9-]+)\s*:", css))
    used = set()
    for f in [KIT / "reference" / "ujas-components.css", *(KIT / "specimens").glob("*.*")]:
        used |= set(re.findall(r"var\((--uj[pc]?-[a-z0-9-]+)", f.read_text(encoding="utf-8")))
    missing = sorted(u for u in used if u not in defined)
    if missing:
        problems.append(f"undefined tokens used: {missing}")
    literal = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d", (KIT / "reference" / "ujas-components.css").read_text(encoding="utf-8"))
    if literal:
        problems.append(f"colour literals in reference CSS: {literal}")
    return problems, len(used)


def main():
    report, failures = [], 0
    tok_problems, used = run_tokens()
    report.append(f"## 1. Tokens\n\nBuild current and {used} distinct tokens used by the reference CSS and specimens, all defined. "
                  + ("FAIL: " + "; ".join(tok_problems) if tok_problems else "PASS"))
    failures += bool(tok_problems)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # 2 + 3: contrast and focus per page and theme
        rows, focus_rows = [], []
        for theme in ("light", "dark"):
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            for name in PAGES:
                page.goto((KIT / "specimens" / name).as_uri() + f"?theme={theme}")
                page.evaluate("document.fonts.ready"); page.wait_for_timeout(300)
                res = page.evaluate(CONTRAST_JS)
                rows.append((theme, name, res["checked"], res["fails"]))
                failures += len(res["fails"])
                missing = 0; stops = 0
                page.mouse.click(1, 1)
                for _ in range(40):
                    page.keyboard.press("Tab")
                    info = page.evaluate("""() => { const a = document.activeElement; if (!a || a === document.body) return null;
                      const cs = getComputedStyle(a); const ring = cs.boxShadow !== 'none' || (cs.outlineStyle !== 'none' && cs.outlineColor !== 'rgba(0, 0, 0, 0)' && cs.outlineWidth !== '0px' && !cs.outlineColor.endsWith(', 0)'));
                      return { ring, tag: a.tagName, text: (a.textContent || a.getAttribute('aria-label') || '').trim().slice(0, 30) }; }""")
                    if info is None:
                        continue
                    stops += 1
                    if not info["ring"]:
                        missing += 1
                        focus_rows.append((theme, name, info["tag"], info["text"]))
                failures += missing
                rows[-1] = (*rows[-1], stops, missing)
            page.close()
        lines = ["## 2-3. Rendered contrast and keyboard focus", "",
                 "| Theme | Page | Text nodes checked | Below threshold | Tab stops | Without visible focus |", "|---|---|---|---|---|---|"]
        for theme, name, checked, fails, stops, missing in rows:
            lines.append(f"| {theme} | {name} | {checked} | {len(fails)} | {stops} | {missing} |")
        for theme, name, checked, fails, *_ in rows:
            for f in fails:
                lines.append(f"\n- FAIL {theme} {name}: \"{f['text']}\" {f['ratio']} < {f['need']} ({f['sel']})")
        for r in focus_rows:
            lines.append(f"\n- FAIL focus {r}")
        report.append("\n".join(lines))
        # 4: reflow
        page = browser.new_page(viewport={"width": 320, "height": 800})
        reflow = []
        for theme in ("light", "dark"):
            for name in PAGES:
                page.goto((KIT / "specimens" / name).as_uri() + f"?theme={theme}"); page.wait_for_timeout(200)
                over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                reflow.append((theme, name, over))
                failures += over > 1
        page.close()
        report.append("## 4. Reflow at 320 px\n\n" + "\n".join(
            f"- {t} {n}: {'PASS' if o <= 1 else f'FAIL, {o}px horizontal overflow'}" for t, n, o in reflow))
        # 5: reduced motion
        ctx = browser.new_context(reduced_motion="reduce")
        page = ctx.new_page(); page.goto((KIT / "specimens" / "components.html").as_uri())
        dur = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--uj-duration-base').trim()")
        ok = dur == "0ms"; failures += not ok
        report.append(f"## 5. Reduced motion\n\n--uj-duration-base resolves to `{dur}` with prefers-reduced-motion: {'PASS' if ok else 'FAIL'}")
        ctx.close()
        # 6: interactions
        checks = []
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.goto((KIT / "specimens" / "workspace.html").as_uri() + "?theme=light")
        total = page.locator("#rows tr").count()
        page.fill("#q", "kale"); checks.append(("search narrows the table", page.locator("#rows tr").count() == 1))
        page.fill("#q", "zzzz"); checks.append(("no match shows the empty state", page.locator("#empty").is_visible()))
        page.click("#clear-all"); checks.append(("clear restores all rows", page.locator("#rows tr").count() == total))
        page.click("#filters [data-state='Viable']")
        viable = page.locator("#rows tr").count()
        checks.append(("a filter chip narrows rows and reports pressed", 0 < viable < total and page.get_attribute("#filters [data-state='Viable']", "aria-pressed") == "true"))
        page.click("#filters [data-state='Viable']")
        page.locator("#rows tr input").nth(0).check(); page.locator("#rows tr input").nth(1).check()
        checks.append(("selection shows the bulk bar with a count", page.is_visible("#bulk") and "2 selected" in page.inner_text("#bulk-count")))
        page.click("#bulk-archive")
        checks.append(("archive removes rows", page.locator("#rows tr").count() == total - 2))
        page.click(".uj-toast-action")
        checks.append(("undo restores them", page.locator("#rows tr").count() == total))
        page.click("[data-open-dialog='new-dialog']"); page.click("#n-save")
        checks.append(("empty form shows two errors in words", page.locator("#new-dialog .uj-error:visible").count() == 2))
        page.fill("#n-name", "Pea, Field"); page.fill("#n-qty", "250"); page.click("#n-save")
        checks.append(("valid form adds a row", page.locator("#rows tr").count() == total + 1))
        page.locator("#rows tr").nth(0).hover(); page.locator("#rows [data-open]").nth(0).click()
        checks.append(("details open in a modal drawer", page.is_visible("#drawer")))
        page.keyboard.press("Escape")
        checks.append(("Escape closes the drawer", not page.is_visible("#drawer")))
        page.goto((KIT / "specimens" / "mobile.html").as_uri() + "?theme=dark")
        page.click("#next"); page.click("#next")
        checks.append(("mobile step 2 blocks without details", page.locator(".is-invalid").count() == 2))
        page.fill("#m-name", "Sam Rivera"); page.fill("#m-mail", "sam@example.com"); page.click("#next")
        checks.append(("mobile review shows the total", page.inner_text("#total").startswith("$")))
        page.click("#next")
        checks.append(("mobile done state", page.is_visible("#done-h")))
        page.goto((KIT / "specimens" / "index.html").as_uri())
        page.click("[data-theme-switch] [data-set='dark']"); page.goto((KIT / "specimens" / "reading.html").as_uri())
        checks.append(("theme choice persists across pages", page.evaluate("document.documentElement.dataset.theme") == "dark"))
        page.close(); browser.close()
        failures += sum(not ok for _, ok in checks)
        report.append("## 6. Interactions\n\n" + "\n".join(f"- {'PASS' if ok else 'FAIL'}: {name}" for name, ok in checks))
    head = ["# Ujās 1.0 validation report", "", "Generated by `tools/validate.py` in headless Chromium. Automated evidence only:",
            "it does not replace testing with screen readers, forced colours, real devices or people.", "",
            f"**Result: {'PASS' if failures == 0 else f'{failures} failure(s)'}**", ""]
    (KIT / "tools" / "validation-report.md").write_text("\n".join(head) + "\n\n".join(report) + "\n", encoding="utf-8")
    print(f"failures: {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
