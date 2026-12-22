<#
.SYNOPSIS
  Back up your real postings.db and test the database upgrade of a newer Pathfinder on a separate copy.

.DESCRIPTION
  Read-only for your Pathfinder data. In order, it:
    1. Refuses to run while Pathfinder (window, tray or a scheduled run) is running.
    2. Copies postings.db and its -wal/-shm files, unchanged, to a private work folder, and checks with SHA-256
       that the originals did not change.
    3. Makes a backup from that copy with SQLite's backup API and checks it with PRAGMA integrity_check.
    4. Makes a second, isolated test copy of the backup and opens it with the PostingStore of the Pathfinder
       source you point it at (for example a checkout of PR #118). This is the upgrade. Pathfinder's data folder
       is set to an empty temporary folder, so your settings, .env and company list are never read.
    5. Checks the upgraded test copy: every table keeps its row count, the new tables, columns and index exist,
       integrity_check and foreign_key_check pass, and a second open changes nothing.
    6. Writes a redacted report to Downloads: counts, sizes, timings and pass/fail only. No company names,
       titles, links, notes, descriptions or file paths under your user folder.
  It never upgrades, writes to, moves or deletes your real postings.db. The backup stays in the work folder so
  you can restore from it later (see docs/research/job-pipeline-implementation-status.md, "Backup and restore").

.PARAMETER DataFolder
  The folder that holds postings.db. Default: %APPDATA%\JobWatcher (the installed app). If you run Pathfinder
  from a source folder, pass that folder.

.PARAMETER SourceFolder
  The Pathfinder source to test (a checkout of the new version). Default: the source folder this script is in.

.PARAMETER Python
  The Python that runs that source. Default: SourceFolder\.venv\Scripts\python.exe, then "py -3".

.PARAMETER WorkFolder
  Where the copies, the backup and the test copy go. Default: %LOCALAPPDATA%\Pathfinder-upgrade-check\<time>.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install\validation\Test-PathfinderUpgrade.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File install\validation\Test-PathfinderUpgrade.ps1 -DataFolder "C:\code\Pathfinder"
#>
[CmdletBinding()]
param(
    [string]$DataFolder = (Join-Path $env:APPDATA "JobWatcher"),
    [string]$SourceFolder = (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)),
    [string]$Python = "",
    [string]$WorkFolder = ""
)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$downloads = Join-Path $env:USERPROFILE "Downloads"
$report = Join-Path $downloads "PathFinder-Upgrade-Check-$stamp.txt"

function Redact([string]$text) {
    if ($env:USERPROFILE) { $text = $text.Replace($env:USERPROFILE, "%USERPROFILE%") }
    return $text
}
function Fail([string]$why) {
    $line = "RESULT: NOT RUN. " + (Redact $why)
    New-Item -ItemType Directory -Force -Path $downloads | Out-Null
    Set-Content -LiteralPath $report -Value "PathFinder upgrade check ($stamp)`r`n$line" -Encoding UTF8
    Write-Host $line -ForegroundColor Red
    Write-Host "Report: $report"
    exit 2
}

# 1. Nothing may be writing to the database.
$db = Join-Path $DataFolder "postings.db"
if (-not (Test-Path -LiteralPath $db -PathType Leaf)) { Fail "No postings.db in the data folder. Pass -DataFolder." }
$processes = @()
try { $processes = @(Get-CimInstance Win32_Process -ErrorAction Stop) } catch { $processes = @(Get-Process | Select-Object @{n="Name";e={$_.ProcessName}}, @{n="CommandLine";e={$_.CommandLine}}) }
$running = @($processes | Where-Object {
    ($_.Name -match '^(Pathfinder|JobWatcher)(\.exe)?$') -or
    (($_.Name -match '^pythonw?(\.exe)?$') -and ($_.CommandLine -match 'job_watcher|jobwatcher|pathfinder'))
})
if ($running.Count -gt 0) {
    Fail "Pathfinder is running ($($running.Count) process(es)). Quit the window, the tray or menu-bar icon and any scheduled run, then try again."
}

# Python for the new version.
if (-not $Python) {
    $venvPython = Join-Path $SourceFolder ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $venvPython) { $Python = $venvPython } else { $Python = "py" }
}
$pyArgs = @()
if ($Python -eq "py") { $pyArgs = @("-3") }
if (-not (Test-Path -LiteralPath (Join-Path $SourceFolder "jobwatcher\store.py"))) { Fail "SourceFolder is not a Pathfinder source folder." }

# 2. Private work folder and an unchanged copy of the live files.
if (-not $WorkFolder) { $WorkFolder = Join-Path $env:LOCALAPPDATA "Pathfinder-upgrade-check\$stamp" }
$snapshot = Join-Path $WorkFolder "snapshot"
$isolatedHome = Join-Path $WorkFolder "empty-pathfinder-home"
New-Item -ItemType Directory -Force -Path $snapshot, $isolatedHome | Out-Null
$live = @("postings.db", "postings.db-wal", "postings.db-shm") | ForEach-Object { Join-Path $DataFolder $_ } |
    Where-Object { Test-Path -LiteralPath $_ -PathType Leaf }
$before = @{}
foreach ($f in $live) { $before[$f] = (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash }
foreach ($f in $live) { Copy-Item -LiteralPath $f -Destination $snapshot }
$unchanged = $true
foreach ($f in $live) { if ((Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash -ne $before[$f]) { $unchanged = $false } }
if (-not $unchanged) { Fail "postings.db changed while it was being copied. Something is still writing to it." }

# 3-5. Backup, integrity, isolated upgrade and checks, in the new version's Python.
$helper = Join-Path $WorkFolder "upgrade_check.py"
@'
import hashlib, json, os, shutil, sqlite3, sys, time
snapshot, backup, test_copy, source = sys.argv[1:5]
out = {"python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version}

def tables(con):
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in sorted(names)}

def schema(con):
    return sorted(r[0] or "" for r in con.execute("SELECT sql FROM sqlite_master"))

# Backup with SQLite's backup API from the snapshot copy (which includes the WAL).
src = sqlite3.connect(snapshot)
dst = sqlite3.connect(backup)
src.backup(dst)
dst.close(); src.close()
con = sqlite3.connect(backup)
out["backup_integrity"] = con.execute("PRAGMA integrity_check").fetchone()[0]
out["backup_bytes"] = os.path.getsize(backup)
before = tables(con)
con.close()
out["rows_before"] = before
if out["backup_integrity"] != "ok":
    print(json.dumps(out)); sys.exit(3)

# Upgrade an isolated copy with the new version's PostingStore.
shutil.copyfile(backup, test_copy)
sys.path.insert(0, source)
from jobwatcher.store import PostingStore
started = time.perf_counter()
store = PostingStore(test_copy)
out["first_open_seconds"] = round(time.perf_counter() - started, 3)
store.db.close()
con = sqlite3.connect(test_copy)
first = schema(con)
con.close()
started = time.perf_counter()
PostingStore(test_copy).db.close()
out["second_open_seconds"] = round(time.perf_counter() - started, 3)
con = sqlite3.connect(test_copy)
out["second_open_changed_schema"] = schema(con) != first
after = tables(con)
columns = {r[1] for r in con.execute("PRAGMA table_info(postings)")}
indexes = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
out["integrity"] = con.execute("PRAGMA integrity_check").fetchone()[0]
out["foreign_key_problems"] = len(con.execute("PRAGMA foreign_key_check").fetchall())
out["open_postings"] = con.execute("SELECT COUNT(*) FROM postings WHERE open=1").fetchone()[0] if "postings" in after else None
con.close()
out["rows_after"] = after
out["tables_added"] = sorted(set(after) - set(before))
out["rows_lost"] = {n: before[n] - after.get(n, 0) for n in before if after.get(n, 0) < before[n]}
need_columns = {"detail_checked", "facts", "evicted_at", "availability", "relevance", "decision", "decision_key"}
out["missing_columns"] = sorted(need_columns - columns)
out["missing_tables"] = sorted({"inventory_revision", "posting_alias"} - set(after))
out["missing_index"] = "postings_review" not in indexes
out["test_copy_bytes"] = os.path.getsize(test_copy)
out["pass"] = (out["integrity"] == "ok" and not out["foreign_key_problems"] and not out["rows_lost"]
               and not out["missing_columns"] and not out["missing_tables"] and not out["missing_index"]
               and not out["second_open_changed_schema"])
print(json.dumps(out))
'@ | Set-Content -LiteralPath $helper -Encoding UTF8

$backup = Join-Path $WorkFolder "postings-backup-$stamp.db"
$testCopy = Join-Path $WorkFolder "postings-upgrade-test.db"
$env:JOBWATCHER_HOME = $isolatedHome   # never your Pathfinder folder
# Windows PowerShell 5.1 turns a native program's stderr into errors: let them through as text here.
$ErrorActionPreference = "Continue"
$raw = & $Python @pyArgs -I $helper (Join-Path $snapshot "postings.db") $backup $testCopy $SourceFolder 2>&1 | ForEach-Object { "$_" }
$exit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
Remove-Item Env:JOBWATCHER_HOME

# The real files must still be exactly as they were.
$after = @{}
foreach ($f in $live) { $after[$f] = (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash }
$realUnchanged = -not ($live | Where-Object { $after[$_] -ne $before[$_] })

$json = ($raw | Where-Object { "$_".StartsWith("{") } | Select-Object -Last 1)
$lines = @(
    "PathFinder upgrade check ($stamp)",
    "Real postings.db and its WAL files unchanged (SHA-256 before and after): $realUnchanged",
    ("Pathfinder source tested: " + (Redact $SourceFolder)),
    ("Backup and test copy are in: " + (Redact $WorkFolder)),
    ""
)
if ($json) {
    $r = $json | ConvertFrom-Json
    $verdict = if ($r.pass -and $realUnchanged) { "PASS" } else { "FAIL" }
    $lines += "RESULT: $verdict"
    $lines += "Python $($r.python), SQLite $($r.sqlite)"
    $lines += "Backup integrity_check: $($r.backup_integrity); backup size $([math]::Round($r.backup_bytes / 1MB, 1)) MiB"
    if ($r.PSObject.Properties.Name -contains "integrity") {
        $lines += "Upgraded copy integrity_check: $($r.integrity); foreign_key_check problems: $($r.foreign_key_problems)"
        $lines += "First open (upgrade): $($r.first_open_seconds) s; second open: $($r.second_open_seconds) s; second open changed the schema: $($r.second_open_changed_schema)"
        $lines += "Tables added: $($r.tables_added -join ', '); missing tables: $($r.missing_tables -join ', '); missing columns: $($r.missing_columns -join ', '); review index missing: $($r.missing_index)"
        $lines += "Rows lost: " + $(if (@($r.rows_lost.PSObject.Properties).Count) { ($r.rows_lost | ConvertTo-Json -Compress) } else { "none" })
        $lines += "Open postings after the upgrade: $($r.open_postings); test copy size $([math]::Round($r.test_copy_bytes / 1MB, 1)) MiB"
        $lines += "Rows per table before: " + ($r.rows_before | ConvertTo-Json -Compress)
        $lines += "Rows per table after:  " + ($r.rows_after | ConvertTo-Json -Compress)
    }
} else {
    $lines += "RESULT: FAIL (the check did not finish, exit code $exit)"
    # Only the exception type and message line, with paths under the user folder redacted.
    $lines += ($raw | Where-Object { "$_" -match '^\w+(Error|Exception)\b' } | Select-Object -Last 1 | ForEach-Object { Redact "$_" })
}
New-Item -ItemType Directory -Force -Path $downloads | Out-Null
Set-Content -LiteralPath $report -Value ($lines -join "`r`n") -Encoding UTF8
$lines | ForEach-Object { Write-Host $_ }
Write-Host "Report: $report"
if ($json -and $r.pass -and $realUnchanged) { exit 0 } else { exit 1 }
