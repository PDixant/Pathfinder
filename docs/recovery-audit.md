# Check for missing boards

Use this optional local report when a company appeared during a scan but never reached your list. Finish any pending scan saves in the app and stop scans first. If a state file has neighboring matching .waiting-*.json records, let the app reconcile them before taking copies. Copy the matching CSV and state file to a private folder. From a source checkout run

    python -B jobwatcher/recovery_audit.py "path/to/my_companies.csv" "path/to/job_watcher_state.json"

Use ordinary local files from the same profile and point in time. The tool cannot detect a mismatched pair or deferred records omitted when copying. It checks for adjacent deferred records, missing resolution history and malformed rows. Older UTF-8 files with a byte order mark are supported. If the app has companies added only in settings, append one argument per board, for example `--configured lever:example`. Use only public board identifiers on the command line. The audit never loads your settings.

Keep the output private. Each line after the notice contains a provider and board identifier. The command compares resolved boards with the snapshot, including disabled rows, automatic board mappings and alternate sources. It refuses a comparison while discovery saves are pending. It performs no searches or enrollment.

An absent board could reflect a removal, a renamed company, settings-only enrollment or an earlier failed save. The snapshots do not record intent. Check your settings and any available backups. Only if you recognize a missing employer and want to watch it again, verify its current careers page and use the existing Add company action yourself. Leave uncertain entries alone. Never import the report wholesale. The report omits unknown providers, websites and identifiers outside the simple board slug or Workday tenant/wd5/site formats. A board absent from the resolution history cannot be recovered by this check.
