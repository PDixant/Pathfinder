<div align="center">

<img src="jobwatcher/assets/logo.svg" alt="" width="88">

# Pathfinder

**Find software roles on company job boards. Keep track of every application and follow-up.**

Pathfinder stores your job history on your computer. Start scanning without an API key.

[![tests](https://github.com/PDixant/Pathfinder/actions/workflows/tests.yml/badge.svg)](https://github.com/PDixant/Pathfinder/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-315B74?logo=python&logoColor=white)
![Windows · macOS · Linux](https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux-34454C)
[![Design: Kanso and Sandhyā](https://img.shields.io/badge/design-Kanso%20%C2%B7%20Sandhy%C4%81-54485C)](docs/design/README.md)
[![MIT license](https://img.shields.io/badge/license-MIT-437742)](LICENSE)

**[Quick Start](#quick-start)** • [Features](#features) • [Privacy](#local-data-and-privacy) • [Architecture](#architecture) • [Development](#development) • [Full guide](docs/GUIDE.md)

By <a href="https://github.com/PDixant">Dixant Patel</a> · <a href="CHANGELOG.md">What’s new</a> · <a href="https://github.com/PDixant/Pathfinder/releases">Releases</a>

</div>

## Features

<table>
<tr>
<td width="50%" valign="top">

**🎯 Search setup**

Choose titles, experience and locations. Rank matches using skills from a [PDF resume](docs/GUIDE.md#your-resume). Preview changes against saved postings before you save.

</td>
<td width="50%" valign="top">

**🏢 Companies**

Watch boards such as Greenhouse, Lever, Ashby and Workday. Discover employers in **Find more** and check recent runs in **Activity**.

</td>
</tr>
<tr>
<td width="50%" valign="top">

**🔎 Jobs**

Start in **To review**. Check pay, location and requirements, then mark promising roles **Interested**. Explore **Close matches**, **Skipped** or **Everything**.

</td>
<td width="50%" valign="top">

**📋 Applications**

Revisit **Interested** roles, track applications in **List** or **Board**, and check **Follow-ups**. Review drafts in **Outreach** and results in **Stats**.

</td>
</tr>
</table>

Use **Settings** in the sidebar footer for connections, schedules, alerts and themes. Open **Help** to report a problem or check for updates. **Suggest a feature** and **Support Pathfinder** are below it.

<details>
<summary><strong>Where did Today, Pipeline and Analytics go?</strong></summary>

Older links redirect automatically. Jobs is now the starting view.

| Previous view | Where to look |
| --- | --- |
| Today | Jobs |
| Found on Google | Companies → Searches |
| Pipeline | Applications → Board |
| Analytics | Analytics, in the sidebar |

**Analytics** counts recorded applications even after they move to an interview, offer or rejection.

</details>

<!-- TODO: Add a current Jobs screenshot with the sidebar and a sample match. -->
<!-- TODO: Add sample screenshots for Applications → Board, Companies → Searches and Search setup. -->

## Quick Start

Use **Python 3.10 or newer**. The interface is already built, so Node.js is only needed for UI development. Keep the extracted folder in a writable location where you want Pathfinder to stay.

### 1. Get the source

Choose **Code → Download ZIP** on [main](https://github.com/PDixant/Pathfinder/tree/main) or download a [source release](https://github.com/PDixant/Pathfinder/releases). Extract the ZIP and open the folder containing `install.sh`.

<details>
<summary><strong>Download and extract main from a terminal</strong></summary>

These commands create a new `pathfinder-src` folder in your home directory and stop if it already exists. Keep the folder after installing.

**Windows PowerShell**

```powershell
$root = Join-Path $HOME "pathfinder-src"
New-Item -ItemType Directory -Path $root -ErrorAction Stop | Out-Null
$zip = Join-Path $root "Pathfinder.zip"
$url = "https://github.com/PDixant/Pathfinder/archive/refs/heads/main.zip"
Invoke-WebRequest -Uri $url -OutFile $zip -ErrorAction Stop
Expand-Archive -LiteralPath $zip -DestinationPath $root -ErrorAction Stop
Set-Location (Join-Path $root "Pathfinder-main")
```

**macOS and Linux**

```bash
python3 - <<'PY' && cd "$HOME/pathfinder-src/Pathfinder-main"
import os
import urllib.request
import zipfile

root = os.path.expanduser("~/pathfinder-src")
os.mkdir(root)
url = "https://github.com/PDixant/Pathfinder/archive/refs/heads/main.zip"
archive = os.path.join(root, "Pathfinder.zip")
urllib.request.urlretrieve(url, archive)
with zipfile.ZipFile(archive) as source:
    source.extractall(root)
print("Extracted to", os.path.join(root,'Pathfinder-main'))
PY
```

</details>

Or clone with Git.

```bash
git clone https://github.com/PDixant/Pathfinder.git
cd Pathfinder
```

### 2. Install and open

**Windows** — Double-click **Install Pathfinder.bat** or run this in PowerShell from the project folder.

```powershell
$root = (Get-Location).Path; & (Join-Path $root 'Install Pathfinder.bat')
```

The installer skips Microsoft Store Python and tries to install Python 3.12 with winget if needed. If that fails, install [Python from python.org](https://www.python.org/downloads/) and rerun the installer. Open **Pathfinder** from Start or the Desktop.

**macOS and Linux** — Install [Python](https://www.python.org/downloads/) first. Run the installer from the project folder.

```bash
sh install.sh
```

Open **Pathfinder** from `~/Applications` on macOS or the app menu on Linux. You can also open a new terminal and run `pathfinder` if the installer's command directory is on your PATH.

### 3. Find your first matches

1. **Open Search setup.** Review the default titles and regions, optionally add a PDF resume, and save.
2. **Check Companies → Watching.** Choose which companies to monitor, then press **Run now**.
3. **Open Jobs → To review.** Mark a role **Interested** to save it for later.

> [!TIP]
> Too many matches or too few? Adjust **Search setup**, then choose **Re-filter saved postings** in the run menu to try the new rules without another scan.

Scheduled scans run while Pathfinder is running. Closing the window quits by default. With **Keep running after closing** on, Pathfinder stays in the Windows tray or the macOS menu bar and scans continue until you choose **Quit** from that icon.

## Local data and privacy

> [!NOTE]
> **On your computer** — Pathfinder stores postings, application history, notes and outreach in `postings.db`. Edit records in the app. Each run refreshes `job_tracker.xlsx` as a copy.

- **Usage logging** — Local logging is on by default. Turn it off under **Settings → Privacy & Usage**. **Share weekly summary** defaults to off and stores only a preference. Pathfinder uploads no usage events or summaries. A legacy `AMPLITUDE_API_KEY` is ignored.
- **Network access** — Scans contact job sites and update checks contact GitHub. Optional search services receive queries, Hunter receives company details, and ntfy receives alert details. Gmail draft creation uploads drafts and attachments to Gmail. You review and send the messages yourself.
- **AI assistance** — Fit assessments and resume tailoring can send posting and resume content to the selected provider. For local processing, use [Ollama](https://ollama.com/download) on this computer with a [tool-capable model](https://ollama.com/search?c=tools). A remote Ollama host requires separate approval.

See [what leaves your computer](docs/GUIDE.md#what-leaves-your-computer), [key storage](docs/GUIDE.md#where-your-keys-are-kept) and the [security policy](SECURITY.md).

## Optional configuration

Add keys under **Settings → Connections**. Pathfinder checks environment variables first, then the OS password store, then `.env` in the data folder. For file-based configuration, copy [.env.example](.env.example) to `.env` and keep it private.

<details>
<summary><strong>🔑 Environment variables for integrations and data storage</strong></summary>

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `SERPER_API_KEY` | No | Unset | [Serper](https://serper.dev) web search, the default search provider. |
| `BRAVE_API_KEY` | No | Unset | [Brave Search](https://brave.com/search/api) when selected. |
| `SERPAPI_API_KEY` | No | Unset | [SerpApi](https://serpapi.com) when selected. |
| `ANTHROPIC_API_KEY` | No | Unset | [Anthropic](https://console.anthropic.com) Claude. |
| `GEMINI_API_KEY` | No | Unset | [Google Gemini](https://aistudio.google.com/apikey). |
| `OPENAI_API_KEY` | No | Unset | [OpenAI](https://platform.openai.com) or a compatible API. |
| `HUNTER_API_KEY` | No | Unset | [Hunter](https://hunter.io) recruiter lookup. |
| `GMAIL_ADDRESS` | No | Unset | Gmail account for saving drafts. |
| `GMAIL_APP_PASSWORD` | No | Unset | [App password](https://myaccount.google.com/apppasswords) for that account. |
| `NTFY_TOPIC` | No | Unset | [Phone alerts](docs/GUIDE.md#phone-alerts). Anyone who knows the topic can read them. |
| `JOBWATCHER_HOME` | No | Platform default | Set before launch to use a different data directory. |

</details>

<details>
<summary>Advanced environment overrides</summary>

Set these in the process environment before startup. Leave the network protections enabled for normal use.

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `JOBWATCHER_UPDATE_REPO` | No | `PDixant/Pathfinder` | Update source for testing a fork. |
| `JOBWATCHER_UPDATE_BRANCH` | No | Unset | Follow this branch instead of published releases, for testing. |
| `PATHFINDER_ALLOW_PRIVATE_SITES` | No | Unset | `1` disables the public-address restriction for site requests. |
| `PATHFINDER_ALLOW_HTTP_PROXY` | No | Unset | `1` permits a configured proxy for site requests. |

</details>

The [AI guide](docs/GUIDE.md#ai-help-claude-gemini-openai-or-free-ollama) covers provider setup. See also [Ollama documentation](https://github.com/ollama/ollama/blob/main/docs/README.md), [company discovery](docs/GUIDE.md#finding-new-companies), [LinkedIn connections](docs/GUIDE.md#people-you-know) and [recruiter emails](docs/GUIDE.md#recruiter-emails).

## Appearance

Choose **Kanso**, **Sandhyā** or **Utthāna** under **Settings → Appearance**. Use light or dark mode, or follow your system. Explore the original design guides below.

<p align="center">
  <a href="docs/design/Kanso-Design-Language.pdf"><img src="docs/design/cover.png" width="32%" alt="Kanso design guide (PDF)"></a>
  &nbsp;&nbsp;
  <a href="docs/design/Sandhya-Design-Language.pdf"><img src="docs/design/sandhya-cover.png" width="32%" alt="Sandhyā design guide (PDF)"></a>
</p>

## Architecture

| Layer | Implementation |
| --- | --- |
| Interface | React 19, TypeScript, Tailwind CSS 4 and TanStack Query in [ui/src](ui/src). Vite 8 builds the bundled interface in [jobwatcher/ui_dist](jobwatcher/ui_dist). |
| Desktop | [app.py](app.py) and the `pathfinder` and `jobwatcher` commands enter [desktop.py](jobwatcher/desktop.py). pywebview hosts the window, with an optional browser mode. |
| Local API | [FastAPI](jobwatcher/server.py) runs under Uvicorn on `127.0.0.1`. API calls use a per-launch token. Live events use a separate token. |
| Scanning | The UI, scheduler and CLI share [run_once](jobwatcher/runner.py) and a run lock. Board readers save postings before filters and ranking select matches. |
| Storage | [store.py](jobwatcher/store.py) manages SQLite postings and [tracked.py](jobwatcher/tracked.py) manages tracked jobs. openpyxl writes the Excel tracker. |

```mermaid
flowchart TB
    UI["Desktop or browser"] -->|Local API| R["Scan runner"]
    CLI["CLI"] --> R
    R --> DB[("SQLite")]
    DB --> X["Excel tracker"]
    DB --> J["Jobs and applications"]
```

**Data location** — Source installs use the project folder by default. The packaged Windows app uses `%APPDATA%\JobWatcher`. Pathfinder creates personal copies of [config.toml](config.toml) and [companies.csv](companies.csv) as `my_settings.toml` and `my_companies.csv`. See [your files](docs/GUIDE.md#your-files).

## Development

After every change, follow the [knowledge graph maintenance guide](docs/architecture/README.md). Verify freshness with
`python docs/architecture/graph.py --check` and include any regenerated graph in the same pull request.

Start in the repository root. Use **Python 3.10+** (CI runs compatibility tests on 3.10 and the full suite on 3.12) and **Node.js 22.24.0** for UI work, matching [CI](.github/workflows/tests.yml). The installer creates `.venv`. For a fresh clone, create it first.

**Windows PowerShell**

```powershell
if (!(Test-Path .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\Activate.ps1
```

**macOS or Linux**

```bash
test -d .venv || python3 -m venv .venv
source .venv/bin/activate
```

**Install dependencies** in the active environment on either platform.

```bash
python -m pip install -r requirements-app.txt -r requirements-dev.txt
python -m pip install -e .
```

### Run from source

Choose one command at a time. A scan uses your configured companies and updates your local data.

```bash
pathfinder                    # Desktop window
pathfinder --browser          # Browser with the local API
pathfinder run --show-config  # Inspect settings
pathfinder run                # Run one scan
```

For live UI development, start the API in the activated environment. Development mode disables scheduled scans.

```bash
python app.py --dev
```

In a second terminal from the repository root, start Vite.

```bash
cd ui
npm ci
npm run dev
```

Open the **full localhost URL printed by Python**. It includes the launch tokens. Keep it private. Vite serves port 5173 and proxies `/api` to port 8765.

### Build and test

**Interface** — From `ui/` after `npm ci`, run the type checker and production build. Commit the rebuilt `jobwatcher/ui_dist/` with UI changes. CI compares the entire directory against a fresh build.

```bash
npm run typecheck
npm run build
```

**Python** — From the repository root with the virtual environment active, run the same lint targets as CI and the pytest suite.

```bash
python -m pyflakes outreach.py app.py tests
python -m pytest -q tests
```

**Browser tests** — Run separately against the bundled UI. On Linux, add `--with-deps` before `chromium` if system libraries are missing.

```bash
python -m pip install playwright==1.66.0
python -m playwright install chromium
python -m pytest -q tests/browser_gate.py
```

<details>
<summary><strong>Build a Windows desktop installer</strong></summary>

Use x64-compatible Windows, Python 3.12 and Inno Setup 6.3 or newer at its default location. Run PowerShell from the repository root with the virtual environment active and the bundled UI up to date.

```powershell
python -m pip install -e ".[app]" pyinstaller
$version = (python packaging/release.py | Select-String '^version=').Line.Split('=')[1]
python packaging/version_info.py $version
python -m PyInstaller --noconfirm packaging/pathfinder.spec
$iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
& $iscc "/DAppVersion=$version" packaging/pathfinder.iss
```

PyInstaller writes `dist/Pathfinder/`. Inno Setup produces `packaging/Output/PathfinderSetup.exe`. The [Windows candidate workflow](.github/workflows/windows-candidates.yml) builds these separately from [source releases](.github/workflows/release.yml).

</details>

See the [command reference](docs/GUIDE.md#commands), [settings guide](docs/GUIDE.md#settings) and [developer notes](docs/GUIDE.md#for-developers) for more detail.

## Project structure

```text
Pathfinder/
├── app.py              Desktop launcher
├── job_watcher.py      Command-line scanner
├── outreach.py         Recruiter lookup and draft commands
├── jobwatcher/         API, board readers, filters, storage and scheduling
│   └── ui_dist/        Committed production interface
├── ui/
│   └── src/            React screens, components, routing and API client
├── install/            Source installer and shortcuts
├── packaging/          Windows builds and release tooling
├── tests/              Python tests and browser checks
├── docs/               User guide and design references
└── .github/workflows/  CI, releases and Windows candidates
```

## Contributing

- **Report problems** through Help or [GitHub Issues](https://github.com/PDixant/Pathfinder/issues). Review any attached diagnostics before submitting. Report vulnerabilities using [SECURITY.md](SECURITY.md).
- **Open a focused pull request** following [CONTRIBUTING.md](CONTRIBUTING.md). Include a regression test for fixes. Keep credentials, resumes and personal data out of commits.
- **For user-visible changes**, add [changelog notes](CHANGELOG.md) and match the version in `jobwatcher/__init__.py` and `pyproject.toml`.

## License

[MIT](LICENSE) © 2026 [Dixant Patel](https://github.com/PDixant) · [LinkedIn](https://www.linkedin.com/in/dixantpatel)

[Kanso](docs/design/README.md#kanso) and [Sandhyā](docs/design/README.md#sandhyā) share the MIT license. [Utthāna](docs/design/README.md#utthāna) belongs to [Mridul Sharma](https://www.linkedin.com/in/mridulsharma9/) and is used with permission outside that license.
