"""Which layer owns each durable object.

This is the map for the incremental split. It does not move files or tables.
`owner` is the module that writes the object. `shared` means more than one
module still writes it, so it does not have a single service yet.

The ntfy provider (jobwatcher.alerts.NtfyAlerts) and the alerts route group
(jobwatcher.alerts_api) are the first migrated pair. The provider owns the
HTTP request only. The topic secret stays with keys.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DurableObject:
    id: str
    kind: str
    path: str
    owner: str
    note: str


DURABLE_OBJECTS = (
    DurableObject(
        "personal-settings", "toml", "my_settings.toml", "settings",
        "settings.save writes personal settings. config loads them. config.toml is only the shipped template.",
    ),
    DurableObject(
        "legacy-settings", "json", "config.json", "config",
        "Old installs are read once. Nothing writes this file anymore.",
    ),
    DurableObject(
        "company-list", "csv", "my_companies.csv", "companies",
        "companies.save_company_rows replaces the list. Queued edits live in their own table. What a run couldn't "
        "save waits in run-state (company_changes) and goes in with the next run.",
    ),
    DurableObject(
        "company-edit-queue", "sqlite", "postings.db#company_edits", "tracked",
        "Queued company edits. tracked acknowledges a row only after the CSV replacement succeeds.",
    ),
    DurableObject(
        "postings", "sqlite", "postings.db#postings", "store",
        "PostingStore owns saved board postings.",
    ),
    DurableObject(
        "tracked-jobs", "sqlite", "postings.db#jobs", "tracked",
        "Tracked application JSON. Older copies in job_watcher_state.json are migrated and then left out of later saves.",
    ),
    DurableObject(
        "run-history", "sqlite", "postings.db#runs", "tracked",
        "Scan history rows.",
    ),
    DurableObject(
        "posting-opens", "sqlite", "postings.db#opens", "tracked",
        "Which posting was opened, from which screen, and when.",
    ),
    DurableObject(
        "app-meta", "sqlite", "postings.db#meta", "shared",
        "Flags such as edits_in, jobs_migrated, and consent. tracked, server, ai, and scheduler all call set_meta.",
    ),
    DurableObject(
        "board-readings", "sqlite", "postings.db#readings", "shared",
        "Cached description readings. server writes them for the Jobs view; signals computes the values.",
    ),
    DurableObject(
        "outreach-drafts", "sqlite", "postings.db#drafts", "outreach_app",
        "Editable outreach drafts. Creating a draft does not send mail.",
    ),
    DurableObject(
        "my-contacts", "sqlite", "postings.db#my_contacts", "outreach_app",
        "Contacts saved for a company.",
    ),
    DurableObject(
        "my-websites", "sqlite", "postings.db#my_websites", "outreach_app",
        "A company website you confirmed.",
    ),
    DurableObject(
        "connections", "sqlite", "postings.db#connections", "referrals",
        "Imported LinkedIn connections.",
    ),
    DurableObject(
        "run-state", "json", "job_watcher_state.json", "shared",
        "Search, company, and Hunter counts. discovery, tracked, server, and outreach_app all save it, each holding "
        "tracked.STATE_EDIT_LOCK, which also holds other processes apart. Nobody saves without it: a run that can't wait, and "
        "paid requests as they are made, are kept in job_watcher_state.waiting-*.json until the next owner puts them in. "
        "A damaged file is copied to job_watcher_state.damaged-*.json before it is replaced.",
    ),
    DurableObject(
        "paid-counts", "json", ".app_window/paid-counts.json", "tracked",
        "A copy of the search and Hunter counts of run-state. Read only when run-state is damaged, so that a month's "
        "limit never starts over.",
    ),
    DurableObject(
        "excel-tracker", "xlsx", "job_tracker.xlsx", "tracker",
        "Export, and the legacy place to edit Status, Notes, and Outreach until the app takes over.",
    ),
    DurableObject(
        "all-postings", "csv", "all_postings.csv", "store",
        "Rewritten listing of recent open postings. postings.db remains the store.",
    ),
    DurableObject(
        "secrets", "secret", ".env and the system keyring", "keys",
        "API keys and NTFY_TOPIC. The ntfy provider reads the topic and does not store it.",
    ),
    DurableObject(
        "outreach-packet", "json", "packet.json", "outreach",
        "A packet written by the legacy outreach command.",
    ),
    DurableObject(
        "update-check", "json", ".app_window/update.json", "updates",
        "The updater's last update check. Not a posting or an application.",
    ),
)


REMAINING = (
    "Replace the remaining star imports, including jobwatcher/__init__.py.",
    "Introduce RunContext so SETTINGS and CANCEL are no longer process globals.",
    "Split the rest of server.py into route groups with response models.",
    "Give run-state, app-meta, and board-readings one persistence service each.",
    "Type the search, Hunter, Claude, and ATS providers the way ntfy is typed.",
    "Check the hand-maintained TypeScript response types against these models.",
)


__all__ = ["DURABLE_OBJECTS", "DurableObject", "REMAINING"]
