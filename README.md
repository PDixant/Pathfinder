<div align="center">

<img src="jobwatcher/assets/logo.svg" alt="" width="88">

# Pathfinder

by [Dixant Patel](https://github.com/PDixant)

Pathfinder checks company job boards for software roles that match your search, then helps you track applications and recruiter follow-ups. It stores your history locally and scans boards without an API key.

[![tests](https://github.com/PDixant/Pathfinder/actions/workflows/tests.yml/badge.svg)](https://github.com/PDixant/Pathfinder/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-1C4286)
![Windows · macOS · Linux](https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux-34454C)
[![Design: Kanso and Sandhyā](https://img.shields.io/badge/design-Kanso%20%C2%B7%20Sandhy%C4%81-111314)](docs/design/README.md)
[![MIT license](https://img.shields.io/badge/license-MIT-437742)](LICENSE)

[Features](#features) • [Quick Start](#quick-start) • [Architecture](#architecture) • [Development](#development) • [Full guide](docs/GUIDE.md) • [Changelog](CHANGELOG.md)

</div>

## Features

- **Search setup** — Choose titles, seniority, experience and locations. Upload a [PDF resume](docs/GUIDE.md#your-resume) to extract skills locally and rank matches. Change your filters and recheck saved postings without visiting the boards again.
- **Companies** — Manage watched boards under **Watching**, discover employers in **Find more**, review web results in **Searches** and check runs in **Activity**. Readers include Greenhouse, Lever, Ashby, Workday and individual careers sites.
- **Jobs** — Start in **To review**, then check **Close matches** or **All saved postings**. Inspect pay, work arrangements and experience requirements where available. Mark a role **Interested** before applying or skip it.
- **Applications** — Revisit **Interested** roles from either Jobs or Applications. Track applications in **List** or **Board**, check **Follow-ups** and review recruiter drafts in **Outreach**. **Stats** counts recorded applications even after they move to an interview, offer or rejection.
- **Settings and Help** — Use the sidebar footer to manage connections, schedules, alerts and appearance or report a problem. The sidebar collapses, and older links redirect to the new views.

**Coming from an earlier version?** Jobs replaces Today as the starting view. Look for Found on Google under **Companies → Searches**, Pipeline under **Applications → Board**, and Analytics under **Applications → Stats**.

### Local data and privacy

- **On your computer** — Pathfinder stores postings, application history, notes and outreach in `postings.db`. Edit records in the app. Each run refreshes `job_tracker.xlsx` as a copy.
- **Usage logging** — Local logging is on by default. Turn it off under **Settings → Privacy & Usage**. **Share weekly summary** defaults to off and stores only a preference. Pathfinder uploads no usage events or summaries. A legacy `AMPLITUDE_API_KEY` is ignored.
- **Network access** — Scans contact job sites and update checks contact GitHub. Optional search services receive queries, Hunter receives company details, and ntfy receives alert details. Gmail draft creation uploads drafts and attachments to Gmail. You review and send the messages yourself.
- **AI assistance** — Fit assessments and resume tailoring can send posting and resume content to the selected provider. For local processing, use [Ollama](https://ollama.com/download) on this computer with a [tool-capable model](https://ollama.com/search?c=tools). A remote Ollama host requires separate approval.

See [what leaves your computer](docs/GUIDE.md#what-leaves-your-computer), [key storage](docs/GUIDE.md#where-your-keys-are-kept) and the [security policy](SECURITY.md).

<!-- TODO: Add a Jobs screenshot showing the current sidebar and an open match with sample data. -->
<!-- TODO: Add screenshots of Applications → Board, Companies → Searches and Search setup with sample data. -->

## Architecture

| Layer | Implementation |
| --- | --- |
| Interface | React 19, TypeScript, Tailwind CSS 4 and TanStack Query in [ui/src](ui/src). Vite 8 builds the bundled interface in [jobwatcher/ui_dist](jobwatcher/ui_dist). |
| Desktop | [app.py](app.py) and the `pathfinder` and `jobwatcher` commands enter [desktop.py](jobwatcher/desktop.py). pywebview hosts the window, with an optional browser mode. |
| Local API | [FastAPI](jobwatcher/server.py) runs under Uvicorn on `127.0.0.1`. API calls use a per-launch token. Live events use a separate token. |
| Scanning | The UI, scheduler and CLI share [run_once](jobwatcher/runner.py) and a run lock. Board readers save postings before filters and ranking select matches. |
| Storage | [store.py](jobwatcher/store.py) manages SQLite postings and [tracked.py](jobwatcher/tracked.py) manages tracked jobs. openpyxl writes the Excel tracker. |

```text
React in pywebview or browser → local API → scan runner ← CLI
                                             ↓
                                  board readers → SQLite → filters → tracker
```

**Data location** — Source installs use the project folder by default. The packaged Windows app uses `%APPDATA%\JobWatcher`. Pathfinder creates personal copies of [config.toml](config.toml) and [companies.csv](companies.csv) as `my_settings.toml` and `my_companies.csv`. See [your files](docs/GUIDE.md#your-files).

## Quick Start

Use **Python 3.10 or newer**. The interface is already built, so Node.js is only needed for UI development. Keep the extracted folder in a writable location where you want Pathfinder to stay.

### 1. Get the source

[Download main as a ZIP](https://github.com/PDixant/Pathfinder/archive/refs/heads/main.zip) or choose a [source release](https://github.com/PDixant/Pathfinder/releases). Extract it and open the folder containing `install.sh`. To clone with Git, run the following commands.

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
3. **Open Jobs.** If the results are too broad or narrow, adjust Search setup. Use **Re-filter saved postings** in the run menu to try the new rules without another scan.

Scheduled scans run while Pathfinder is running. Closing the window quits by default. With the Windows tray option enabled and available, scans continue until you choose **Quit** from the tray.

### Optional configuration

Add keys under **Settings → Connections**. Pathfinder checks environment variables first, then the OS password store, then `.env` in the data folder. For file-based configuration, copy [.env.example](.env.example) to `.env` and keep it private.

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

<details>
<summary>Advanced environment overrides</summary>

Set these in the process environment before startup. Leave the network protections enabled for normal use.

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `JOBWATCHER_UPDATE_REPO` | No | `PDixant/Pathfinder` | Update source for testing a fork. |
| `JOBWATCHER_UPDATE_BRANCH` | No | `main` | Branch for source updates. |
| `PATHFINDER_ALLOW_PRIVATE_SITES` | No | Unset | `1` disables the public-address restriction for site requests. |
| `PATHFINDER_ALLOW_HTTP_PROXY` | No | Unset | `1` permits a configured proxy for site requests. |

</details>

The [AI guide](docs/GUIDE.md#ai-help-claude-gemini-openai-or-free-ollama) covers provider setup. See also [Ollama documentation](https://github.com/ollama/ollama/blob/main/docs/README.md), [company discovery](docs/GUIDE.md#finding-new-companies), [LinkedIn connections](docs/GUIDE.md#people-you-know) and [recruiter emails](docs/GUIDE.md#recruiter-emails).

## Development

Start in the repository root. Use **Python 3.10+** (CI tests 3.10 and 3.12) and **Node.js 22.24.0** for UI work, matching [CI](.github/workflows/tests.yml). The installer creates `.venv`. For a fresh clone, create it first.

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

The [design guide](docs/design/README.md), [Kanso PDF](docs/design/Kanso-Design-Language.pdf) and [Sandhyā PDF](docs/design/Sandhya-Design-Language.pdf) document the themes. Kanso and [Sandhyā](docs/design/README.md#sandhyā) share the MIT license. [Utthāna](docs/design/README.md#utthāna) belongs to [Mridul Sharma](https://www.linkedin.com/in/mridulsharma9/) and is used with permission outside that license.
