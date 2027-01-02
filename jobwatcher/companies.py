"""The company list (companies.csv) and company signals (the score column).

Signals use funding stage, last raise and layoffs. Pathfinder does not fetch or score stock prices."""
from __future__ import annotations

import secrets

from .base import *  # noqa: F401,F403
from .boards import *  # noqa: F401,F403


# ----------------------------------------------------------------- company list
CSV_FIELDS = ["priority", "region", "company", "score", "tier", "type", "ticker", "stage",
              "last_raise", "layoffs_12m", "board", "slug", "careers_url", "domain", "ats", "hubs", "enabled",
              "status", "verified", "market_cap_b", "stock_12m_pct", "revenue_growth_pct",
              "profit_margin_pct", "metrics_updated", "notes"]


def companies_path(cfg):
    return BASE / cfg.get("companies_file", MY_COMPANIES)


class CompanySaveError(OSError):
    """A requested company-list change did not reach the CSV."""


def load_company_rows(cfg):
    """Rows from companies.csv, plus any extra_companies listed in config.toml."""
    rows, path = [], companies_path(cfg)
    if path.exists():
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
                if r.get("company"):
                    rows.append(r)
    else:
        log.warning("%s not found; using only the extra_companies listed in config.toml", path.name)
    for extra in cfg.get("companies", []):
        board, slug = extra.split(":", 1) if ":" in extra else ("auto", extra)
        rows.append({"priority": "9", "region": "From config file", "company": display_name(extra),
                     "board": board, "slug": slug, "enabled": "yes"})
    return rows


def save_company_rows(cfg, rows, *, prepared=None):
    """Write the company list; return True only once the new CSV is in place.
    prepared(file): called when the new list is written beside the old one, in a file of its own, before it takes the
    old one's place. That step uses up the file. So for somebody who noted its name, the file is still there exactly
    when the list was never replaced. Deleting it then is up to the caller, after it has saved that."""
    path = companies_path(cfg)
    file_rows = sorted((r for r in rows if r.get("region") != "From config file"),
                       key=lambda r: (priority_of(r), r["company"].lower()))
    fields = list(CSV_FIELDS) + sorted({k for r in file_rows for k in r if not k.startswith("_pipeline_")} - set(CSV_FIELDS))
    tmp = path.with_name(f"{path.stem}.{secrets.token_hex(4)}.saving.csv" if prepared else path.stem + ".saving.csv")
    try:
        with open(tmp, "x" if prepared else "w", newline="", encoding="utf-8-sig") as f:  # x: never over another file
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(file_rows)
        if prepared:
            prepared(tmp)
        replace_file(tmp, path)
        return True
    except PermissionError:
        log.warning("Couldn't replace %s; it may be open in another program.", path.name)
        return False
    finally:
        if not prepared:
            drop_prepared(tmp)


def drop_prepared(tmp):
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        log.warning("Couldn't remove the temporary company list %s.", tmp.name)


def require_company_rows_saved(cfg, rows):
    """Use for direct actions that must either commit or report a failure."""
    try:
        if save_company_rows(cfg, rows):
            return
    except OSError as exc:
        log.warning("Couldn't replace the company list: %s", exc)
    raise CompanySaveError(f"Couldn't save {companies_path(cfg).name}. Close it if open and try again.")


def reads_website(row):
    """True when this company is read from its own careers website."""
    board = (row.get("board") or "").lower()
    url = row.get("careers_url") or (row.get("slug") if board == "website" else "")
    return bool(SETTINGS["career_sites"] and url and (board == "website" or board in MANUAL_BOARDS))


def entry_for(row):
    board, slug = (row.get("board") or "auto").lower(), row.get("slug") or ""
    if reads_website(row):
        return f"website:{row.get('careers_url') or slug}"
    return f"{board}:{slug}" if board in FETCHERS and board != "website" and slug else (slug or row["company"])


def is_enabled(row):
    return (row.get("enabled") or "yes").lower() not in ("no", "n", "false", "0")


def is_manual(row):
    board = (row.get("board") or "").lower()
    return (board in MANUAL_BOARDS or board == "website") and not reads_website(row)


def priority_of(row):
    try:
        return int(row.get("priority") or 9)
    except ValueError:
        return 9


# ----------------------------------------------------------------- scoring
def clamp(x, lo, hi):
    return max(lo, min(hi, x))


STAGE_BASE = {"seed": 45, "early-stage": 47, "series a": 50, "series b": 55, "series c": 60,
              "series d+": 64, "late": 64, "unicorn": 68, "bootstrapped": 55, "nonprofit": 55,
              "subsidiary": 58}


def score_row(r, today=None):
    """0-100 company signal from funding and layoffs. Returns ('', '') when there is not enough data yet.
    Public-company stock prices and other market figures are not used."""
    today = today or dt.date.today()
    layoffs = (r.get("layoffs_12m") or "").strip()
    penalty = 0 if not layoffs else (4 if "minor" in layoffs.lower() else 12)
    if (r.get("type") or "").lower() == "public":
        return "", ""
    base = STAGE_BASE.get((r.get("stage") or "").strip().lower())
    if base is None:
        return "", ""
    score = float(base)
    m = re.match(r"(\d{4})(?:-(\d{1,2}))?", r.get("last_raise") or "")
    if m:
        months = (today.year - int(m.group(1))) * 12 + today.month - int(m.group(2) or 6)
        score += 8 if months <= 18 else -8 if months > 30 else 0  # fresh funding = runway
    score = round(clamp(score - penalty, 0, 100))
    return score, ("A" if score >= 65 else "B" if score >= 50 else "C")


def rescore(rows):
    changed = False
    for r in rows:
        score, tier = score_row(r)
        if (str(r.get("score", "")), r.get("tier", "")) != (str(score), tier):
            r["score"], r["tier"] = str(score), tier
            changed = True
    return changed


__all__ = [n for n in list(globals()) if not n.startswith("__")]
