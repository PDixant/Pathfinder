<div align="center">

<img src="jobwatcher/assets/logo.svg" alt="" width="88">

# Pathfinder

by [Dixant Patel](https://github.com/PDixant)

**Find new software roles sooner, straight from companies' own job boards, and know which ones are worth your time.**

[![tests](https://github.com/PDixant/Pathfinder/actions/workflows/tests.yml/badge.svg)](https://github.com/PDixant/Pathfinder/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-1C4286)
![Windows · macOS · Linux](https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux-34454C)
[![Design: Kanso and Sandhyā](https://img.shields.io/badge/design-Kanso%20%C2%B7%20Sandhy%C4%81-111314)](docs/design/README.md)
[![MIT license](https://img.shields.io/badge/license-MIT-437742)](LICENSE)

[Get started](#get-started) · [What it does](#what-it-does) · [A look inside](#a-look-inside) · [Design](#designed-to-be-calm) · [Why I built this](#why-i-built-this) · [Full guide](docs/GUIDE.md) · [What's changed](CHANGELOG.md)

<img src="docs/screenshots/dashboard.png" alt="Today in Pathfinder: the number of open matches, how the last run went across every company, new matches from your last run and earlier in the day, and what to do next" width="900">

</div>

Most job sites show you a posting a day or more after it goes up, next to everyone else. Pathfinder goes straight to the source: while it's open, it checks about a thousand companies' own job boards several times a day, keeps only the roles that fit you, and helps you act while they're fresh. How soon a new role appears depends on when Pathfinder runs and how each board lists its jobs.

## What it does

- 🛰️ **Reads job boards directly.** Greenhouse, Lever, Ashby, Workday, Gem, Rippling, BambooHR, Breezy HR, Amazon, Oracle and more, plus companies' own careers pages.
- 🎯 **Keeps only your jobs.** Filters by title, seniority, years of experience, location, tech stack and how recently it was posted.
- 🧭 **Finds new companies.** A web search, plus an open list of about 15,000 companies' job boards, adds companies with jobs for you.
- 🧾 **Matches your resume.** Upload it once: Pathfinder reads your skills from it, on your computer, leaves out jobs that mention too few of them, and puts the closest first, each scored out of 100.
- 🔎 **Shows its reasoning.** **Found on Google** lists every job the web search returned and why each one is or isn't in your matches.
- 🤖 **Says if it's worth applying.** Claude compares each match with your resume and answers **Apply**, **Stretch** or **Skip**.
- 📄 **Tailors your resume.** One click rewrites your LaTeX resume for a posting, using only facts already in it.
- 💸 **Reads the fine print.** Pay range, remote or hybrid, visa sponsorship, relocation help and years of experience.
- 🤝 **Shows who you know.** Your LinkedIn connections at each company.
- 🗂️ **Tracks every application.** A pipeline board, follow-up reminders and phone alerts for new matches.
- 📈 **Shows how it's going.** Analytics for your matches, your applications and which searches pay off.
- 🔒 **Keeps your data on your machine.** The app talks only to `127.0.0.1`, with a random token each launch. Keys go in your password store when your computer has one. Problem reports are prepared for you to read first, with keys and your user name removed. See [SECURITY](SECURITY.md).

**Recent in [1.9.2](CHANGELOG.md#192-2026-12-18-check-on-google):** **Check on Google** on Jobs, Found on Google opens the searches saved in your settings in your browser, one at a time or several together.

## Get started

> [!NOTE]
> Windows is the smoothest. On a Mac or Linux, run `sh install.sh` in step 2 instead. **Git is not required.**

### One command (download + install)

**Windows** — open **PowerShell**, paste, press Enter (downloads `main`, then runs the installer):

```powershell
$root = Join-Path $env:USERPROFILE "pathfinder-src"; New-Item -ItemType Directory -Force -Path $root | Out-Null; $zip = Join-Path $env:TEMP "pathfinder.zip"; Invoke-WebRequest -Uri "https://github.com/PDixant/Pathfinder/archive/refs/heads/main.zip" -OutFile $zip; Expand-Archive -Path $zip -DestinationPath $root -Force; Set-Location (Join-Path $root "Pathfinder-main"); cmd /c "`"Install Pathfinder.bat`""
```

**Mac or Linux** — open **Terminal**, paste, press Enter (needs **Python 3.10+** on PATH; downloads `main`, then runs `install.sh`):

```bash
python3 -c "import io,os,subprocess,urllib.request,zipfile; root=os.path.expanduser('~/pathfinder-src'); os.makedirs(root,exist_ok=True); data=urllib.request.urlopen('https://github.com/PDixant/Pathfinder/archive/refs/heads/main.zip').read(); zipfile.ZipFile(io.BytesIO(data)).extractall(root); os.chdir(os.path.join(root,'Pathfinder-main')); subprocess.check_call(['sh','install.sh'])"
```

To install a [released version](https://github.com/PDixant/Pathfinder/releases) instead, replace `refs/heads/main` in the URL with `refs/tags/v1.9.0` (or the tag you want).

### Or step by step

**1. Get the code.** Press the green **Code** button above, then **Download ZIP** and unzip it. Or, if you use git:

```bash
git clone https://github.com/PDixant/Pathfinder.git
cd Pathfinder
```

**2. Run the installer.** Double-click **`Install Pathfinder`** (Windows) or run **`sh install.sh`** (Mac/Linux). It sets everything up in a few minutes, installing Python first if your computer needs it. No other tools are needed.

**3. Open Pathfinder** from your Desktop, Start menu or Applications, or type `pathfinder` in a terminal.

**4. Make it yours.** In **Settings → Which jobs**, upload your resume (PDF), then check your job titles, places and years of experience. Press **Run now**.

> [!TIP]
> Add your keys under **Settings → Keys** to switch on the extras. All of them are optional. For **free** fit scores and Convert with no cloud bill, install **[Ollama](https://ollama.com/download)** ([docs](https://github.com/ollama/ollama/blob/main/docs/README.md), [tool models](https://ollama.com/search?c=tools)), pull any tool-capable model, set that tag under **AI help → Model**, and **Set active (Ollama)**.
>
> | Key / setup | Turns on | Cost |
> |---|---|---|
> | [Ollama](https://ollama.com) (local) | Fit scores and tailored resumes on your machine | Free — no API key |
> | [Serper](https://serper.dev) | Finding new companies with web search | 2,500 free searches |
> | [Anthropic](https://console.anthropic.com) | Fit scores, tailored resumes, email drafts | Pay per use; Pathfinder can limit monthly requests, not dollars |
> | [Gemini](https://aistudio.google.com/apikey) / [OpenAI](https://platform.openai.com) | Same Convert/fit when Set active | Free tier / pay per use |
> | [Hunter](https://hunter.io) | Finding recruiters' emails | 50 free a month |

## Everyday use

| To | Do this |
|---|---|
| **Open it** | Click **Pathfinder** on your Desktop or Start menu, or type `pathfinder` in any terminal. |
| **Check for jobs now** | Press **Run now** in the top bar. The arrow beside it is **Other ways to run**. If a newer Pathfinder is out, it first shows what changed and offers to update, then runs. Progress stays in that same control on every screen, and **Today** still lists each step: reading the job boards, then saving the postings, finding your matches and saving your tracker. While the window is open, it also checks by itself a few times a day. |
| **See what's new since last time** | **Today** splits new matches into **From your last run** and **Earlier in the last day**, so a morning run shows exactly what was posted overnight. In **Jobs**, the **Found** filter does the same, and a dot marks each job your last run found. |
| **Change what it looks for** | Open **Settings**. The **In plain words** card sums up what your settings do and marks what your unsaved changes affect. |
| **Use a new resume** | **Settings → Which jobs**: **Replace PDF** and/or **Replace .tex**. Skills re-read from the PDF; Convert needs the `.tex`. The file you replace is kept in `resume/previous`. |
| **See why a job is missing** | **Jobs → Found on Google** says what happened to each job the web search returned, like "Not in your regions" or "Posted Dec 1, past your 24 hour limit". |
| **Write your own search** | **Settings → Finding companies → Search builder**: pick job boards, titles and places, and it writes searches Google reads in full. |
| **Change how it looks** | **Settings → Appearance**: light, dark, or match your computer, and a theme: Kanso and its colours, Sandhyā or Utthāna. |
| **Close it** | Close the window. Nothing keeps running in the background. |

## Staying up to date

When there's a new version on GitHub, **New version ready** appears at the top right of the app. Open it to see what changed, then press **Update now**: Pathfinder downloads it, checks it, and reopens on the new version a few seconds later.

> [!IMPORTANT]
> Updates never touch your settings, jobs or keys. Those live in your own files (`my_settings.toml`, `my_companies.csv` and your data), which stay on your computer and are never shared. A newer shared company list can refresh career pages for companies already on your list. Companies you added, and whether you watch each one, stay as they are.

## A look inside

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/run.png" alt="Today during a run: 619 of 992 job boards checked, with a progress line, the time left and one board that failed"></td>
    <td width="50%"><img src="docs/screenshots/job-details.png" alt="A match opened in Jobs, with an Apply fit score, the requirements you meet, pay and workplace"></td>
  </tr>
  <tr>
    <td align="center"><b>A run</b>: one number, one line of progress, and only real problems flagged</td>
    <td align="center"><b>Jobs</b>: your fit, pay and the fine print for every match</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/pipeline.png" alt="The Pipeline board with weekly stats, follow-ups due and application columns"></td>
    <td width="50%"><img src="docs/screenshots/settings-dark.png" alt="Settings in dark mode, with the In plain words summary beside the form"></td>
  </tr>
  <tr>
    <td align="center"><b>Pipeline</b>: where every application stands</td>
    <td align="center"><b>Settings</b>, in dark mode: summed up in plain words as you edit</td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/found-on-google.png" alt="Found on Google: jobs from the last web search, with what happened to each, such as In your matches"></td>
    <td width="50%"><img src="docs/screenshots/sandhya-dark.png" alt="Today in the Sandhyā theme, dark: warm near-black with one amber light"></td>
  </tr>
  <tr>
    <td align="center"><b>Found on Google</b>: every job the search returned, and what happened to it</td>
    <td align="center"><b>Today</b> in the Sandhyā theme, dark</td>
  </tr>
</table>

<sub>Screenshots use made-up companies.</sub>

## Designed to be calm

Pathfinder follows **[Kanso](docs/design/README.md)**, a design language for calm, crafted software created by Dixant Patel for it: warm paper, black ink and one colour of light.

- **What matters first.** Each screen opens on the one thing to know, like your open matches on **Today**.
- **Detail on request.** Your companies show as one bar. **Show every company** opens a square for each one.
- **Plain words.** Settings explains itself in short checks, and marks what your unsaved changes affect.
- **Light and dark.** It follows your computer's setting, or pick one under **Settings → Appearance**.

**[Sandhyā](docs/design/README.md#sandhyā)** is Dixant's second design language, drawn from 288 of his photographs, and a theme you can switch to. Light is **Ekānta**, cool mist and ember. Dark is **Sūkṣma**, warm night and amber.

**[Utthāna](docs/design/README.md#utthāna)**, by [Mridul Sharma](https://www.linkedin.com/in/mridulsharma9/), is the design language of EmotionallyElevated, and a theme here with his permission. Light is **Prasāda**, warm paper and one purple light. Dark is **Āvega**, midnight blue and lilac.

**Read them:** [Kanso (PDF)](docs/design/Kanso-Design-Language.pdf) · [Sandhyā (PDF)](docs/design/Sandhya-Design-Language.pdf) · [how Pathfinder uses them](docs/design/README.md). Kanso and Sandhyā are shared under the same MIT license as the code; please credit Dixant Patel if you build with them. Utthāna belongs to Mridul Sharma and isn't part of that license.

## Your data stays under your control

- 🔒 **Stored on your computer.** Your settings, jobs, tracker, resumes and contacts are files on your computer. Pathfinder has no server or account of its own.
- 🔌 **Extras talk only to the services you choose,** and each is off until you add its key. When you use an AI feature, Claude (Anthropic) receives that posting plus your resume and about-me notes. Web search receives search phrases built from your job titles and places, and Serper also gets back the hidden Google links it returned, to look up their real addresses. Hunter receives a company's name or web address. Phone alerts send each new match's company, title and link to ntfy. **[Exactly what goes where](docs/GUIDE.md#what-leaves-your-computer)**, and check each provider's privacy terms before you turn it on.
- 🧾 **Your resume is read on your computer.** Filtering and ordering jobs by your skills uses no AI and sends nothing anywhere.
- 🔑 **Keys are kept in your computer's password store:** Windows Credential Manager, the Mac Keychain or your Linux keyring, never in a file that goes to GitHub. With no password store, Pathfinder asks before saving a key in a plain file.
- 🛡️ **Careful with what it reads.** It visits only public websites, checks every update before installing it, and treats job postings as text to read, never as instructions to follow.
- 🤝 **It's polite to job sites.** It spaces out requests and follows each site's rules.
- ✉️ **Nothing is ever sent for you.** Recruiter emails, on **Jobs** and **Outreach**, are drafts you review and send yourself.

## Something not working?

<details>
<summary><b>The <code>pathfinder</code> command isn't found</b></summary>
<br>

Close the terminal and open a new one. Still not found? Double-click **Install Pathfinder** again. (`jobwatcher`, the app's first name, still works too.)

</details>

<details>
<summary><b>Clicking Pathfinder does nothing</b></summary>
<br>

What went wrong is written to `job_watcher_errors.log` in the Pathfinder folder. Typing `pathfinder` in a terminal shows the same messages as they happen.

</details>

<details>
<summary><b>Updates say "Couldn't reach GitHub"</b></summary>
<br>

The repository was renamed to Pathfinder on December 21, 2026, and copies installed before then from a ZIP or the one-line command still look for the old name. Quit Pathfinder, open it once with the command below, then press **Settings → Updates → Check for updates** and **Update now**. Later updates work as usual, and your settings, companies and jobs stay where they are.

Windows (PowerShell):

```powershell
$env:JOBWATCHER_UPDATE_REPO = "PDixant/Pathfinder"; pathfinder
```

Mac or Linux:

```bash
JOBWATCHER_UPDATE_REPO=PDixant/Pathfinder pathfinder
```

Copies made with `git clone` don't need this.

</details>

<details>
<summary><b>Setup stopped with "Permission denied"</b></summary>
<br>

Another program (often antivirus) was holding a file. Restart your computer, then double-click **Install Pathfinder** again, with a normal double-click rather than "Run as administrator".

</details>

<details>
<summary><b>I installed Python from the Microsoft Store</b></summary>
<br>

Pathfinder can't use that version. **Install Pathfinder** skips it and sets up Python from python.org instead, so just double-click it again.

</details>

<details>
<summary><b>My resume won't upload: "needs one more part to read PDFs"</b></summary>
<br>

You updated with git, which doesn't install new parts. Close Pathfinder, run the command the message shows, and open it again. The app's own **Update now** button does this for you.

</details>

<details>
<summary><b>I'm getting few matches</b></summary>
<br>

Open **Jobs → Found on Google** to see what's leaving jobs out. The usual causes are the 24 hour limit (**Posted within (hours)**), places missing from your regions, and **Skills a job must mention**. All three are under **Settings → Which jobs**. **Re-filter saved postings** then applies your changes without a new run.

</details>

**Found a bug, or have an idea?** Under **Help** in the side menu, press **Report a problem** or **Suggest a feature**. The same two are under **?** in the top bar. A problem becomes a [GitHub issue](https://github.com/PDixant/Pathfinder/issues), with what you wrote, your app's version and recent log already in it (you see exactly what's included, with keys and your user name taken out), and you add screenshots on GitHub before submitting. An idea becomes one too, where anyone can give it a thumbs up. Both need a free GitHub account; **Copy instead** works without one.

## Learn more

The **[full guide](docs/GUIDE.md)** covers everything in detail:

- [Your resume](docs/GUIDE.md#your-resume): what's read from it and how it filters jobs
- [Settings](docs/GUIDE.md#settings) and [finding new companies](docs/GUIDE.md#finding-new-companies)
- [AI help (Claude, Gemini, OpenAI, or free Ollama)](docs/GUIDE.md#ai-help-claude-gemini-openai-or-free-ollama)
- [Recruiter emails](docs/GUIDE.md#recruiter-emails), [people you know](docs/GUIDE.md#people-you-know) and [phone alerts](docs/GUIDE.md#phone-alerts)
- [All commands](docs/GUIDE.md#commands) and [which files are yours](docs/GUIDE.md#your-files)
- [The design languages](docs/design/README.md) behind the interface
- [What's changed](CHANGELOG.md), in plain words

<details>
<summary><b>For developers</b></summary>
<br>

The app is Python (FastAPI, served only on your own computer) with a React and TypeScript interface in `ui/`, styled with the [Kanso and Sandhyā](docs/design/README.md) tokens in `ui/src/styles.css`.

```bash
git clone https://github.com/PDixant/Pathfinder.git
cd Pathfinder
pip install -r requirements-dev.txt
python -m pytest -q tests        # fake job boards, no outside requests (tzdata for Windows)

cd ui && npm install
npm run dev                      # and in another terminal: python app.py --dev
npm run build                    # writes jobwatcher/ui_dist; commit it with your change
```

Changes come in as pull requests, with a line in the changelog: see [CONTRIBUTING](CONTRIBUTING.md). More in the [developer notes](docs/GUIDE.md#for-developers), and [SECURITY](SECURITY.md) says how to report a security problem.

</details>

## Why I built this

I was job hunting, and the same thing kept happening: I'd find a role I was a good fit for, and it had already been up for days, with plenty of people ahead of me. The postings existed sooner. They were sitting on each company's own job board, and the big job sites just picked them up later.

So I wrote a small Python script that checked those boards directly and dropped new software roles into a spreadsheet. I ran it at night before bed and again in the morning, and it worked well enough that friends started using it too. That changed what it needed to be. A script that only I could run became an app anyone could install, with their own settings, companies and search, kept separate from mine, and an update button so they get fixes without touching Git.

It kept growing from the parts of job hunting I found tiring: deciding whether a role was worth the time, tailoring a resume for each one, remembering who I'd followed up with. Pathfinder is the tool I wanted while I was looking. It runs on your own computer, keeps your data there, and only does things when you ask.

## About me

I'm Dixant Patel, a full-stack software developer with about five years of experience, leaning towards frontend and UX. Most of my work is in React and TypeScript, with C#, ASP.NET and Node.js on the back end. I care about software that feels calm to use, which is why I also designed [Kanso](docs/design/README.md), the design language Pathfinder is built on, and [Sandhyā](docs/design/README.md#sandhyā), drawn from my own photographs.

If Pathfinder helps you, or you'd like to talk about a role, I'd love to hear from you on [LinkedIn](https://www.linkedin.com/in/dixantpatel) or [GitHub](https://github.com/PDixant).

## License

[MIT](LICENSE): free to use, change and share, except the Utthāna theme's design, which is Mridul Sharma's. Pathfinder reads public job boards for your own job search, so please use it politely.

Made by [Dixant Patel](https://github.com/PDixant). Pathfinder was called Job Watcher at first; if you installed it under that name, it renames its shortcuts by itself the next time it opens, and your settings, jobs and keys stay where they are.
