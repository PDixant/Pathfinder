# Check for missing boards

Use this optional local report when a company appeared during a scan but never reached your list. Stop scans first. Copy the matching CSV and state file to a private folder. From a source checkout run

    python -m jobwatcher.recovery_audit "path/to/my_companies.csv" "path/to/job_watcher_state.json"

Keep the output private. Each line after the notice contains a provider and board identifier. The command compares resolved boards with the snapshot, including disabled rows, automatic board mappings and alternate sources. It refuses a comparison while discovery saves are pending. It performs no searches or enrollment.

An absent board could reflect a removal, a renamed company, settings-only enrollment or an earlier failed save. The snapshots do not record intent. Check your settings and any available backups. Only if you recognize a missing employer and want to watch it again, verify its current careers page and use the existing Add company action yourself. Leave uncertain entries alone. Never import the report wholesale. A board absent from the resolution history cannot be recovered by this check.
