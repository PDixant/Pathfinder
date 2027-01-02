# Changelog

What changed in Pathfinder, newest first, in plain words. The full detail is in the
[commit history](https://github.com/PDixant/Pathfinder/commits/main).

Versions 1.1.0 to 1.7.0 were numbered afterwards: until 1.8.0, every version called itself 1.0.0.

## 2.0.0 (2027-01-02): Find more relevant jobs, sooner

**Added**

- **Companies found for you,** in Analytics: how many companies Pathfinder found, saved, watches and has read, how many had a job for you, and why some aren't being read at the moment.
- **Another chance for web searches.** A search that was taken out for not paying off is tried again by itself: at most one each run, two weeks after it was taken out, and then less often while it finds nothing. It comes back when it finds a new company, and never goes past your monthly limit. Before, finding companies could stop once every search was taken out.
- **Why a company isn't saved yet.** When your company list is open in another program, Companies names the new ones that wait and what to do.

**Changed**

- **New companies follow Posted within too.** The first time Pathfinder read a company, it also listed that company's older jobs, whatever their age. Now it lists only jobs inside your limit, so newly posted ones come first. Older jobs, and those without a date, are still under Jobs, Everything.
- **Your years of experience and stretch allowance** are also applied to "20+ years" and to "6 years required, 8 preferred". If you skip jobs that ask for more, a job whose description couldn't be read yet waits until it has been.
- **Places** use the location that the employer's job board gives for a job, also when the title or label says something else.
- **Finding companies** reads boards it has never read first, asks less often for boards that are gone, lets your searches take turns when the monthly limit is small, and looks at boards again after you change titles or places.
- **Web searches and Hunter credits** are counted before each request goes out, so the app, a scan and the command line stay within one monthly limit. The count is careful: a request that got no answer counts, because it may have been charged, and testing a Serper or Brave key counts as one search. If the count is damaged or missing, paid requests stop until next month.
- **Analytics** starts with your new matches. Point at, click, tap or use the keyboard on a chart to see its numbers, and pick a run to compare it in all four run charts.
- **Speed.** Jobs, Analytics, matching and the Excel file do less work when you have many jobs and companies.

**Fixed**

- **Companies that a run found stay found,** also when your company list was open in Excel, or the run was stopped or crashed. They are saved with the next run and read from then on. A company that you removed stays removed.
- **Your changes during a run stay,** also when you edit the company list in another program.
- **Changing your settings** keeps every job that you opened, applied to, wrote a note on or gave a status, also when you do that while the list is being cleaned up.
- **Undo** after a clean-up still works when you close and reopen Pathfinder.
- **The app and a scan** that runs by itself or in a terminal no longer overwrite each other's results.
- **A damaged run file** is copied before Pathfinder starts a new one.
- **Duplicates.** The same link with different campaign tags counts as one job. Remote jobs for different countries are no longer joined into one.

**Good to know**

- **Updating from 1.11.0** keeps your settings, applications, notes, company list and keys. This month's web searches and Hunter credits are carried over when you open the new version.
- **Jobs that are already in your list stay** until you clean it up. Choose Re-filter saved postings in the menu next to the Run button to apply your settings to them. You can undo that.
- **Moving to another computer?** Copy the whole data folder, with `.app_window/paid.db`. It has this month's counts.
- **Going back to an older version?** First copy your data folder, then follow [Going back to an older version](https://github.com/PDixant/Pathfinder/blob/main/docs/GUIDE.md#going-back-to-an-older-version). The steps check your counts, so the older version can't go past your monthly limit.
- **What it can't do.** Some careers pages still can't be read, and the same job can show up twice when two boards word its place differently. How many companies and jobs you find depends on your settings and on what employers post. The installed and portable Windows apps still show release notes only, and don't update themselves.

**For developers**

Finding companies, paid requests and settings clean-up have tests with real separate processes, stopped runs, locked files and damaged files. The [knowledge graph](https://github.com/PDixant/Pathfinder/blob/main/docs/architecture/README.md) shows which parts depend on each other. Two measurements, each against the code right before that change, on one Windows computer with 10,000 made-up jobs: the first load of Jobs took 5.5 instead of 7.3 seconds, and one pass of the filters 227 instead of 329 milliseconds. Your times will differ.

## 1.11.0 (2026-12-31): Match scores, and fewer jobs you can't apply to

**Added**

- **Citizenship and work permits.** In Search setup, More matching options, say where you're a citizen, a permanent resident or allowed to work, if you want to. Then skip only the citizens-only jobs you clearly can't apply to. An unclear posting always stays, and your answers stay on this computer.
- **Match scores out of 100.** Each job shows its score, and More filters in Jobs has a lowest and a highest.
- **Posted** in Jobs filters by when the employer posted a job, from the last 24 hours to the last 30 days.
- **Analytics** is its own place in the sidebar, with new charts that say when a day had no search. Every chart also has its numbers as a table.
- **Update history** in Settings, Updates shows what changed in this version and links to the earlier ones.
- **On a Mac,** Pathfinder can stay in the menu bar and keep scanning after you close the window, if you turn on Keep running after closing.
- **Two new themes:** Dhruva and Ujās.

**Changed**

- **Updates wait for a release.** From this version on, a copy that runs from source gets published versions only, not work in progress.
- **Updating finishes by itself,** without reinstalling, also when you update from 1.10.0. If it can't be finished, the copy you had comes back.
- **Skip clearance jobs** no longer hides citizens-only jobs. If you used it for that, choose skip under Citizens-only jobs too.
- **No visa sponsorship** lowers a job's score only where your answers say that you can't work there yet. If you skip those jobs, the ones in a country where you may work stay.
- **Search setup** asks for what it needs first, and Settings is one list. Starting for the first time takes three steps.
- **The sidebar** has Suggest a feature and Support Pathfinder at the foot. Help can check for updates.
- **Applications** keeps the same filters in List and Board, and says how many it shows.
- **Companies:** a job that left a company's careers site says "Not confirmed" until the site shows that it closed. A company that didn't answer is tried again sooner, and some more careers sites that build their page with scripts can be read.
- **Company list:** wrong and moved careers links are corrected. A link you fixed yourself stays, as long as it works, and so do your notes and your choice of which companies to watch. A corrected link doesn't promise that Pathfinder can read the jobs there: Companies shows that after a scan. New copies start with 13 companies turned off that closed, were sold, aren't hiring or repeat another one.
- **Themes:** Structural, Tiger Eye, Infrared, Nori and Sumi are now part of Kanso. If you used one, Pathfinder opens with Kanso. Utthāna is under Community themes.

**Fixed**

- **Errors in the Message window** show inside it, next to the button that failed, and nothing opens behind a window any more.
- **Close matches** respects your clearance, visa and on-site choices, and companies you turned off no longer take up places.
- **"No visa sponsorship"** is no longer read as if sponsorship were offered.
- **A careers site without a sitemap** is no longer shown as not found because of that.
- **Extra requests** that you allowed for a company's careers site stay on that site.
- **Jobs** keeps titles readable in narrow windows, and the buttons no longer run past the edge of the table.
- **Keyboard:** focus stays in the window that is open and goes back to where you were.
- **Security:** the tray icon no longer needs Pillow, which had a known flaw. Pathfinder didn't use the part with the flaw.

**Good to know**

Some careers pages load their jobs with scripts, and Pathfinder still can't read all of those. Companies shows which ones. Citizenship rules are read from English postings only, so check the posting before you decide. The installed and portable Windows apps still show release notes only, and don't update themselves.

## 1.10.0 (2026-12-21): A simpler way to review jobs

**Changed**

- **Four places.** The sidebar now has Jobs, Applications, Companies and Search setup, with Settings and Help at the foot. Old links and bookmarks still open the right page. "Icons only" shrinks the sidebar to a narrow rail.
- **Jobs.** To review shows only jobs you have not decided on, newest first, split into "New since" your last visit and "Earlier". Each job has three decisions: Interested, Applied and Skip. Keys I, A and S decide, and U moves a job back. When the new jobs are done, Jobs says so and lists what is still waiting. Skipped and Everything are their own views.
- **The job panel** opens beside the list at a width that fits your window, so the list no longer leaves an empty band beside it. Wide panels show two columns. On small windows it opens over the list.
- **Interested** is a new decision for jobs you want to prepare before applying. They wait in Applications › Interested and never count as applied. Press P right after marking one to open it there.
- **Applied date.** If you applied somewhere else, set the date you applied. Follow-ups count from it.
- **Applications** opens on List, then remembers whether you last used List or Board.
- **Companies** opens with how many companies were read well and how many could not be read. For one that failed, fix its link in the panel, press Test now to read just that board, and save.
- **Search setup** is its own place. While you edit, a preview shows how many jobs would leave and how many would appear, counted from postings already read.
- **Settings.** AI and email, and Keys, are now one tab: Connections.

## 1.9.27 (2026-12-20): Security follow-up

**Fixed**

- **Tailored resumes** are kept aside for you to read when they use any command your resume doesn't, including one that was switched off in a comment. A LaTeX program that runs too long is ended along with everything it started.
- **Ollama on another computer** needs its own OK, and the question names that computer.
- **Requests with a key or your resume** no longer follow a redirect to another address. Phone alerts carry only http and https links.
- **Logs** hide keys in request headers and the app's own address as well.
- **Installing** works from folders with a curly apostrophe or a percent sign in their name on Windows.

## 1.9.26 (2026-12-20): Safer links, files, and local services

**Fixed**

- **Links** open only ordinary http and https addresses. Unsafe stored links stay on the record and are not opened.
- **The local app** answers only this computer, sends a stricter browser policy, and includes the live-events token when a second window or the browser opens Pathfinder.
- **Resume uploads** stop at 4.5 MB, including when the size header is missing or wrong. Tailored LaTeX is escaped, compiled in a temporary folder, and kept aside when it adds risky commands.
- **Secret files** are written privately in one step. Logs and problem reports also redact exception text. Spreadsheet exports keep formula-looking text as text; your saved company list stays exact.
- **Ollama and phone alerts** accept a local address or https, and reject credentials or extra path pieces in the alert topic. An address that is not allowed is explained in Settings. Installer and startup launchers quote unusual folder names.
- **Drafts** use the active AI provider. Careers-page hops stop on a loop. Contact ranking ignores email capitalisation. The Windows install command in the README is valid PowerShell again.

**Removed**

- The unused Amplitude package. Pathfinder still does not send product analytics.

## 1.9.25 (2026-12-20): Usage stays on this computer

**Changed**

- Pathfinder no longer sends product analytics. Local usage charts and job-open counts are unchanged.
- Privacy wording in Settings and the guide now matches that behavior.

## 1.9.24 (2026-12-19): Career pages Pathfinder can read

**Added**

- Pathfinder reads Phenom, JazzHR, Jobvite, Teamtailor, UKG, Paylocity, SuccessFactors, Recruitee, Pinpoint, Comeet and Dayforce career sites, and follows a careers page to those boards.
- Lever boards are read in pages, so a large board such as Jobgether no longer fails for being too big.
- Workday tenants with a hyphen, such as `vhr-epri`, are read correctly.

**Changed**

- The shared company list has the verified career pages and job boards from the 2026-12-19 research. An existing `my_companies.csv` gets those career-page fields for companies already on the list. Companies you added, and whether you watch each one, stay as they are.

## 1.9.23 (2026-12-20): Matching that keeps strong jobs and drops weak ones

**Changed**

- **Your matches** treats SWE, Web Engineer, UI Developer and Front-End as the matching titles. A job listed only as Remote, Anywhere, or Work from home counts for your regions, because you can work from those places. `Remote, CA` is not read as California. A missing description stays pending instead of failing the skill check.
- New installs look back **48 hours**. A value already saved in `my_settings.toml` stays as you set it.
- **Re-filter** removes unacted New and Old matches that no longer pass, and offers Undo. Applications, notes, and jobs you added from Close matches stay.
- **Match** shows the tier and the top reason. Local points stay in the job panel. Ranking follows skills more than title wording or region order.
- **Close matches** lists up to 30 jobs from the last 7 days that missed by one check and would score Good or Strong if that check passed.
- Sidebar Jobs, Your matches, Today, and Analytics use the same open-match count.

## 1.9.22 (2026-12-19): No stock prices

**Changed**

- Pathfinder no longer looks up stock prices or other market figures. **Refresh signals**, `--refresh-metrics` and the Yahoo Finance extra are gone. A private company's signal still uses funding stage, last raise and layoffs. Match ranking, Convert and the Convert queue are unchanged.

## 1.9.21 (2026-12-19): Convert queue

**Added**

- **Convert stays clickable while a resume is converting.** Click Convert on another job, or tick jobs and choose Queue, and Pathfinder lines them up. One resume converts at a time, about a minute each. A waiting job shows **Queued**.

## 1.9.20 (2026-12-19): Convert accepts Qwen3.8 tool calls

**Fixed**

- **Ollama Convert** keeps the model you set, including `qwen3.8` names such as `qwen3.8:27b` and `qwen3.8-16gb`. It asks the local model for the Convert tool call with thinking off, and it accepts that tool call when the model returns it. A reply that put the tool call in the message text is accepted too. Convert still keeps the uploaded page count and bullet wording, and still retargets skills and the posting location.

## 1.9.18 (2026-12-19): Convert retargets skills and locations

**Changed**

- **Convert** keeps the uploaded page count and bullet wording. It retargets the headline and skills already on the resume. The header location is set to the posting city that matches the Places you watch, including a city that was not already on the resume. If a posting lists several cities, Convert keeps the ones in your watched regions. A remote posting keeps the uploaded locations. Convert does not add a skill the resume does not list, and it does not rewrite bullets.
- Pathfinder still compiles the PDF from the converted `.tex` when LaTeX is installed. The model returns edits, not a PDF.
- If both are pulled, Ollama auto-pick prefers `qwen3.8` over `qwen2.5`. A model you already set under **AI help → Model** stays selected.

## 1.9.17 (2026-12-19): Convert keeps page count

**Changed**

- **Convert** no longer asks the model to squeeze a resume onto one page or rewrite bullets. It keeps the uploaded page count, sections and bullet wording, and only retargets headline and skill keywords already on the resume.
- Saved converted `.tex` files start with `% Pathfinder convert: provider=… model=…` so you can see which model wrote them. The job panel shows the same.
- Ollama Convert uses the native `/api/chat` API with a 32k context so a 2-page `.tex` is not truncated. The OpenAI-compatible `/v1` path ignored that setting and stayed at 4k.
- If Convert drops or rewrites bullets, Pathfinder asks the model once more to copy the upload and only retarget headline and skills.
- Convert asks the model for exact find/replace keyword edits instead of a full-file rewrite, so a 2-page upload stays 2 pages. If the model still rewrites the resume, Pathfinder keeps the upload.

## 1.9.16 (2026-12-18): Best match, Settings Copy, Ollama LaTeX

**Fixed**

- **Best match** on Jobs sorts by Match again. Tables were keeping newest-first order after the TanStack Table v9 upgrade.
- **Settings** has **Copy** on each field again (lists copy as CSV). **Copy TOML** stays in the header.
- **Ollama Convert** accepts a `.tex` even when the model left LaTeX backslashes unescaped in the tool JSON, or put the file in the reply text.

## 1.9.15 (2026-12-18): Auto Model + Convert survives leaving Jobs

**Added**

- **Set active** under Keys also sets **Model** for that provider (cloud default, or a tag already pulled in Ollama). Test on Ollama lists pulled models and can save the pick; a dropdown appears when tags are found.
- **Convert keeps running** if you leave Jobs (top bar progress stays); coming back shows the same in-progress convert.

**Fixed**

- Help text points at **Claude and email → Model** instead of a missing “AI help” tab.

## 1.9.14 (2026-12-18): Overleaf XeLaTeX tip for Convert

**Fixed**

- **Overleaf** ignores `% !TEX program` comments. Convert now leaves a comment that says **Menu → Compiler → XeLaTeX**, returns an `overleaf` tip on Convert, and the toast shows it when the `.tex` needs Xe/Lua.
- Resumes that use `\ifPDFTeX` / fontspec dual-engine blocks still count as pdfLaTeX-capable; Convert asks the model to keep that block so Overleaf's default pdfLaTeX keeps working.
- **Ollama default model is `qwen2.5`** (more reliable tool calls than `llama3.1` for Convert). If a model answers without tools, the toast says to pull/set `qwen2.5`, `llama3.2`, or `mistral-nemo`.

## 1.9.13 (2026-12-18): Convert progress in the top bar

**Added**

- **Convert shows the same top-bar progress line as a job pull** (sweeping fill + chip with company / N of M and a soft percent). The notice on Jobs still has a progress bar while a resume is converting.

## 1.9.12 (2026-12-18): Current Claude and Gemini defaults + Ollama install links

**Fixed**

- **Gemini Convert/fit** no longer calls shut-down `gemini-2.0-flash` (404). Default is `gemini-3.6-flash`; other retired 1.5/2.0 ids in Settings → Model are upgraded too.
- **Claude** keeps default `claude-sonnet-5-5` (current Sonnet). Retired ids still in Settings → Model (Sonnet 4.5 / Claude 3.x, etc.) are upgraded to that default. Messages API version header updated for Sonnet 5.5.

**Added**

- **Ollama install docs in-app** (and README / GUIDE): links to [ollama.com/download](https://ollama.com/download), getting started, tool-capable models, and API docs so free local Convert is obvious. Any tool-capable model tag works under **AI help → Model**.

## 1.9.11 (2026-12-18): Convert uses the active AI (incl. Ollama)

**Added**

- **Convert and fit scores use the active AI** (Anthropic, Gemini, OpenAI, or local **Ollama**). Save a cloud key under Keys and Set active, or Set active Ollama with no key. Gemini returns the `.tex` as raw text in a tool call (not a Google Doc link).
- **Ollama** talks to the local OpenAI-compatible API (`ai.ollama_base`, default `http://127.0.0.1:11434/v1`). Default model `llama3.1` (tool-capable). Test connection from the AI tray.

## 1.9.10 (2026-12-18): AI tray, Set active, Remove button

**Added**

- **AI providers tray** under Settings → Keys: Anthropic, Gemini, and OpenAI together, with **Set active** for which one Pathfinder should use.
- **Remove** is a normal button on every saved key (including ones that came from the environment).

**Changed**

- Active AI provider is saved in settings (`ai.active_ai`).

## 1.9.9 (2026-12-18): More AI keys under Keys

**Added**

- **Gemini and OpenAI API keys** under Settings → Keys, alongside Anthropic. Save and Test them so you are not limited to one AI vendor. Convert still uses Claude until another provider is wired.

## 1.9.8 (2026-12-18): Convert uses XeLaTeX for fontspec

**Fixed**

- **Converted resumes that use fontspec / Mona Sans build with XeLaTeX or LuaLaTeX**, not pdflatex. Pathfinder also writes a `% !TEX program = xelatex` hint for Overleaf, and says clearly when only the wrong engine is installed.

## 1.9.7 (2026-12-18): Resume Open opens the folder

**Changed**

- **Resume column Open** opens the folder that holds the converted resume, not the `.tex` file.
- **Open and Convert again** are separated in the Resume column so they read as two actions.

## 1.9.6 (2026-12-18): Convert resume progress

**Added**

- **Progress while converting a resume**, with a sweep on the Jobs list and in the job details. Batch convert shows which one is running.
- **Open the converted resume** from the Resume column, from the success toast (Open PDF or Open resume), and from job details (path, Open PDF, Open .tex, Show in folder).

## 1.9.5 (2026-12-18): Search in Settings

**Added**

- **Search in Settings.** Find a setting by name, section, or help text. Matching tabs show a count, and Pathfinder opens the first tab that has a hit.

## 1.9.4 (2026-12-18): Start menu after Smart App Control fix

**Fixed**

- **A git pull alone does not fix a Start menu or Desktop shortcut blocked by Smart App Control.** Double-click **Install Pathfinder** again after updating. Install now replaces those shortcuts and checks they open `pythonw` with `app.py`, not `jobwatcher-app.exe`. If Pathfinder opens another way (for example from a terminal), it repairs the same shortcuts on start.

## 1.9.3 (2026-12-18): Resume gap list (beta)

**Added**

- **Resume gap list (beta).** Off by default. Under Settings → Which jobs, turn on **Resume gap list (beta)**. Opening a job then lists skills the posting asks for as have, partial, missing, or optional wish, from your local skill list and resume text only — no Claude call. Match scores are unchanged.

## 1.9.2 (2026-12-18): Check on Google

**Added**

- **Check on Google.** Jobs, Found on Google lists the searches saved in your settings. Open one, or several, in your browser. A `manual_checks` list in my_settings.toml replaces the searches Pathfinder builds. Those checks are not sent to the search service.

## 1.9.1 (2026-12-18): Help is in the side menu again

**Fixed**

- **Report a problem, Suggest a feature, and Support Pathfinder are in the side menu again**, under Help. **?** in the top bar still opens the same three.
- **A New match older than two days becomes Old.** Your last run's New matches stay New for 24 hours after you open them, even when that run's dates are already older. The Jobs note about opened jobs still marked New is gone.

## 1.9.0 (2026-12-18): Screens that use the window

**Changed**

- **Today, Settings, and Activity fill the window**, the same way Jobs does. Margins shrink with the window, and the columns stack when it gets narrow.
- **Run now and Help sit in the top bar.** **Run now** is a compact control, with other ways to run beside it, and it still starts, shows progress, and stops a run. **?** opens Report a problem, Suggest a feature, and Support Pathfinder. The forms are the same.
- **Pipeline opens on the board.** Empty lanes stay narrow, so the stages that have applications keep the room.
- **Analytics shows Good or Strong yield**, how many of a company's matches are actually strong, not only how many it has.
- **Settings keeps the core skills in front**, with one **Copy TOML**. The save bar holds the page until you save or choose to leave. Leaving with unsaved changes asks in Pathfinder's own dialog. Removing a skill waits until that save, then one note lists what was dropped, with Undo.
- **Outreach hides skipped roles**, and picking a contact stays quiet.
- **The Applied and Skipped pills are the toggles.** Each stays on the row. Click it, or press A or S, to put the job back to New. The other hover control stays off that row. On a New job, Applied and Skip still appear when you hover or focus. Interviewing, Offer, and Rejected still change through **Move**.
- **On is green.** Checked boxes, switches that are on, selected skills, and filters you have set use the theme's green.

## 1.8.2 (2026-12-18): Safer saves and reliability

**Added**

- **Applied has its own Jobs tab.** Select **Apply** to record an application, or use the arrow for other statuses. Your applications stay visible when listings close.

**Changed**

- **Jobs defaults to the last five days.** Choose **Any time** to look further back. The default disk cleanup trims untracked posting data after five days without removing your application history.
- **Automatic Claude scoring needs its own permission** in Settings, Claude and email. Manual Claude actions ask again to explain what follow-up drafts share. The monthly request limit now includes drafts.

**Fixed**

- **Views open before the first scan.** All Saved Postings, Found on Google, and Analytics start out empty instead of failing.
- **Company edits stay queued** if Pathfinder can't replace the company list, such as when it is open in Excel.
- **Gmail checks verify the mail server** before sending your app password.
- **Drafts only attach approved resume PDFs.** Pathfinder checks imported drafts before opening or uploading them.
- **Incomplete ADP results don't close unseen jobs.**
- **Spreadsheet exports keep job and company text as text.**
- **Failed package updates can retry.** Pathfinder also leaves staged Git changes and deleted files alone and won't update during a scan.
- **An update installs the revision you reviewed.** A downloaded copy checks GitHub's file list before replacing files and can restore an interrupted replacement. Windows installer and portable updates stay manual until those downloads can be verified.

## 1.8.1 (2026-12-17): Runs that don't wait for slow sites

**Changed**

- **Slow careers sites no longer hold up a run.** A site gets 10 seconds to answer instead of 25, and one that stays
  silent twice isn't asked again that run.
- **A careers site that asks for a long pause is left for the next run.** Pathfinder used to wait up to 5 minutes for it.
  Job pages it had already read are kept.
- **Companies that give nothing are tried once a day**, not every run: ones with no job board found, or with nothing
  Pathfinder can read. Checking one yourself, or changing it in your company list, tries it right away.

## 1.8.0 (2026-12-17): Updates you can read

**Added**

- **Updates say what's new in plain words**, version by version, instead of listing messages written for developers.
- **You can follow an update as it happens**: what Pathfinder is doing, and whether opening again will take longer than usual.
- **A What's new note** after an update, so you know it worked and what to try.
- **A run says who it's waiting for** when the last few companies are slow to answer, so it never looks stuck.
- **Every version is a release on GitHub**, with the same notes.

**Fixed**

- **The version number goes up.** It had said 1.0.0 since November, whatever was new.

## 1.7.0 (2026-12-17): Fewer, fuller web searches

**Added**

- **All results** (Settings, Finding companies) keeps reading Google's result pages while they still find companies you
  don't have, up to 10 pages a search and 40 queries a run.
- A search of your own that's too long to be read in full now says so, in Settings and in the log.

**Changed**

- **More titles fit in each search**, so the same titles and job sites take about half as many searches. Google reads 32
  words and silently ignores the rest, but `OR` doesn't count, and Pathfinder used to count it.
- A result page that comes back one or two short no longer ends a search early.
- Built searches fit Brave's own limits when you search with Brave.

## 1.6.0 (2026-12-17): See new matches while a run is still going

**Added**

- **New matches show up during a run**, about every 10 seconds. Open them, mark them Applied or copy a recruiter's email
  while the rest is being read. Today lists them under "Found so far in this run".

**Changed**

- **Every job site has its own queue.** Workday needs a pause between requests, and used to hold up all the other sites.
- **Workday is asked only for jobs in your countries** when a company's site has a filter for it. If the filter doesn't
  clearly cover every job, or one of your places isn't one Pathfinder knows the country of, everything is read as before.
- What a run reads is saved in batches instead of once per company.

## 1.5.1 (2026-12-17): Stopping a run stops it

**Fixed**

- **Cancel run** now takes effect at once, in every step. Web searches used to carry on to the last one, using your
  search credits, and job boards finished all their pages and waits first. Only saving what was found is left.
- A board that was part way through is read again next run, so none of its jobs are marked as taken down by mistake.
- Turning Google's hidden links back can no longer hold up a run: a slow answer is dropped after 10 seconds, and a run
  spends about a minute on it at most. The log says how long web searches took.

## 1.5.0 (2026-12-17): A faster start, and updates without git trouble

**Changed**

- **Updating no longer stops because files changed.** Documents and pictures that another program touched, and files from
  another version of Pathfinder, are simply replaced. If program files were edited, Pathfinder asks once, saves copies of
  yours in a folder ending in `.your-edits`, and updates. No git commands needed.
- **Jobs load much faster when you open Pathfinder.** What's read from each job description is kept between launches, and
  matching your resume's skills takes a fraction of the time.
- **Today shows your latest matches straight away**, without waiting for every job description to be read.
- Anything still loading now says so.

**Fixed**

- **Report a problem** opened an empty GitHub issue. What you wrote, your version and the log are now in it.
- **Suggest a feature** led to a page that didn't exist. It now opens a GitHub issue with your idea filled in.
- A log message that repeats is included once with a count, so the useful lines fit.

## 1.4.1 (2026-12-16): Updating keeps your places

**Fixed**

- On Windows, an update could replace your places (Settings, Which jobs) with the shared ones after `config.toml` had
  changed in any way, because "Montréal" was misread as an edit. If yours look different, check Settings. An older or newer
  `config.toml` from Pathfinder itself is no longer taken for something you typed.

## 1.4.0 (2026-12-16): Recruiters on the Jobs page

**Added**

- **A Recruiter column** on Jobs: copy a recruiter's email, or press the envelope to write to them about that job. If
  nobody has been looked up yet, **Find** does it with one Hunter credit.
- **Emails from the job posting, free:** when a posting gives an address to write to, even one written like
  `jane [at] acme [dot] com`, it shows in the Recruiter column straight away. Accommodation inboxes, privacy inboxes and
  addresses in scam warnings are left out.
- **Someone you found yourself:** type a name, and Pathfinder works out their likely address from how the company writes
  its other addresses. It says when it's only a guess, and you can check it with Hunter for half a credit.
- **Better Hunter matches:** Pathfinder works out a company's website from what it has already saved, and you can add or
  correct it. It also skips a paid second search when Hunter has nobody left to find.
- **Pick who to look up:** tick jobs, see how many Hunter credits it takes, and look them all up together. Pathfinder can
  tick your best recent matches for you. Then draft an email to everyone found, and review and send each one yourself.
- **The Message window:** pick who to write to, start from a short email Pathfinder fills in or have Claude write it, edit
  it, then open it in your own mail app. Nothing is sent for you.
- **Find recruiters after each run** (Settings, Claude and email), off until you turn it on. After a run, Pathfinder looks
  up your best new matches in the background, one lookup per company, and spreads your Hunter credits over the month.
  Jobs shows which ones it's still looking up, and you can keep browsing while it works.

## 1.3.0 (2026-12-16): Two more design languages

**Added**

- **Sandhyā**, by Dixant Patel, as a theme under Settings, Appearance: cool mist and ember in the light, warm night and
  amber in the dark, with its own typeface, corners and motion. The [PDF](docs/design/Sandhya-Design-Language.pdf) and
  [how it's used](docs/design/README.md#sandhyā) are in the repo.
- **Utthāna**, by [Mridul Sharma](https://www.linkedin.com/in/mridulsharma9/), as a theme with his permission: warm
  paper and purple in the light, midnight blue and lilac in the dark. The design is his and isn't covered by the MIT license.
- Pathfinder still opens in Kanso until you change it.

**Changed**

- The READMEs now cover resume matching, Found on Google, the search builder, analytics and the themes, and what to do
  when matches are few.

## 1.2.0 (2026-12-16): Your resume

**Added**

- **Upload your resume** (Settings, Which jobs): Pathfinder saves it where fit scores, emails and tailored resumes look,
  and keeps the one it replaces.
- It reads your skills from the resume, on your computer and without AI. A posting has to mention at least two of them
  to be a match, and matches that mention more come first. Change the number, or set 0 to turn the filter off. Nothing
  changes until you upload a resume or add skills.
- Reading PDFs needs a new part, `pypdf`. Pathfinder's Update button installs it; from a terminal, run `pip install -e ".[app]"`.

**Changed**

- The match score shows out of 100 instead of as raw points: 75 and up is Strong, 60 Good and 40 Fair. The order of your
  matches and what counts as Strong or Good stay the same.

**Fixed**

- Google links Serper couldn't look up the first time are asked for once more.

## 1.1.0 (2026-12-16): Jobs found on Google, and a search builder

[Every line changed](https://github.com/PDixant/Pathfinder/compare/5b8ce64...d9750fe)

**Added**

- **Jobs, Found on Google**: every job from your latest web searches, and why each one is or isn't in your matches.
- **Search builder** (Settings, Finding companies): pick job boards, titles and places, and it writes searches that fit
  Google's 32-word limit and points out anything that would waste them. **Try in Google** opens one in your browser.
- A place starting with `=` has to be everything a job says about where it is: `=Remote` matches a job that only says Remote.

**Fixed**

- Web search was skipping most results. Since 30 October 2026 Google hides the address of results past the top three
  behind its own links, and Pathfinder didn't know them as job boards. It now asks Serper for the real address.
- The line under a tab stays in place when the counts load.

**Changed**

- Searches no longer leave out pages that mention India by default. That also hid jobs in places you want, at companies
  with an office in India. Jobs in India are still skipped by location. Settings you've already saved don't change: to
  match, clear **Leave out words** under Settings, Finding companies.
- Punctuation in a place doesn't matter: `Remote US` matches "Remote - US" and "Remote (US)".
- Your matches show newest first unless you pick **Best match**, which is remembered.

**What's sent where**

- With a Serper key, the hidden Google links from your searches are sent back to Serper to get the real addresses. They
  go to the service that returned them, with the same key, and nothing about you is added.

## 1.0.0 (2026-11-25)

First public release, 2026-11-25. Changes between it and 2026-12-16 are in the commit history.
