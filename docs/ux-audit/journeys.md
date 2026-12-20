# Pathfinder user journeys

Phase 2 only. Journeys below are ones the app **actually supports** at commit `18b7086`. They are named from code, not from a wished-for product.

Evidence: **code-verified** from `ui/src` and `docs/GUIDE.md`. **Observed:** none. The running app could not be started (see `inventory.md`). Completion conditions are what the code does, not what a live session showed.

Unsupported expectations are listed at the end as **product gaps**. They are not journeys.

---

## How to read this

Each journey has:

- **Goal** — what the job seeker is trying to finish
- **Supported** — fully, or partially (the app helps, but the last step happens outside Pathfinder)
- **Entry** — real labels and routes
- **Surfaces** — pages, tabs, overlays
- **Done when** — the in-app completion condition

Click counts belong in the later task-map deliverable, not here.

---

## Supported journeys

### 1. First-run setup

- **Goal:** Make Pathfinder look for the right jobs, then start the first check.
- **Supported:** Fully, if `setup.needed` is true. Returning users skip this.
- **Entry:** Opening the app when setup is still needed. Overlay **Set up Pathfinder** (`Welcome.tsx`).
- **Surfaces:** Welcome steps Welcome → Jobs → Places → Skills → Keys → Schedule. **Skip setup** marks setup done without saving the draft or starting a run.
- **Done when:** **Save and run the first check** saves titles, skip titles, skills, regions, and run times, optionally turns on sign-in startup, marks setup done, and starts a full run. Or **Skip setup**.
- **Notes:** Places copy states that Remote, Anywhere, and Work from home also count. Keys on this step are optional. Resume upload is **not** on Welcome; it lives under Settings → Which jobs.

### 2. Configure which jobs match

- **Goal:** Set titles, skip words, skills, recency, years, places, and ranking.
- **Supported:** Fully.
- **Entry:** Sidenav **Settings** → **Which jobs** (`#/settings?tab=jobs`). Also **Change what matches** on a job’s **Why it's here**.
- **Surfaces:** Settings Which jobs; **In plain words**; save bar; optional **Re-filter saved postings** after save.
- **Done when:** **Save changes** writes `my_settings.toml`. Matches change on the next run, or immediately after Re-filter.
- **Related settings at this commit:** title aliases (SWE, Web Engineer, UI Developer, Front-End); skip clearance / no-sponsorship / on-site; remote-only listings count for watched regions (`docs/GUIDE.md`, changelog 1.9.23).

### 3. Upload or replace a resume

- **Goal:** Give Pathfinder a PDF for skills/Match/fit, and a `.tex` for Convert.
- **Supported:** Fully, once the user has the files.
- **Entry:** Settings → **Which jobs** → **Your resume** (`ResumeUpload.tsx`).
- **Surfaces:** PDF slot and `.tex` slot; skill list on the same tab.
- **Done when:** The file is saved under `resume/`. PDF upload can offer **Re-filter now**. Convert stays unavailable until a `.tex` exists.

### 4. Add optional keys and pick an AI

- **Goal:** Turn on web search, recruiter lookup, fit/Convert, Gmail drafts, or phone alerts.
- **Supported:** Fully for saving keys. Using each extra still depends on the provider.
- **Entry:** Settings → **Keys** (`#/settings?tab=keys`). Welcome Keys step. Inline **Add a key** links.
- **Surfaces:** Keys and accounts; AI providers (Claude, Gemini, OpenAI, Ollama **Set active** / Test).
- **Done when:** The key is stored (password store or `.env` after confirmation). Active AI is set when the user chooses **Set active**.

### 5. Run a job check

- **Goal:** Read company boards now and refresh matches.
- **Supported:** Fully.
- **Entry:** Top bar **Run now**. Empty Today / Your matches **Run now**. Other ways: **Search the web, then run**, **Run and list what's new**, **Re-filter saved postings**.
- **Surfaces:** Top-bar run control on every screen; Today company status and step list; Activity after the run.
- **Done when:** The run finishes (or the user cancels before finishing-up). New matches appear on Today and Jobs.
- **Partial:** If GitHub has a newer version, **Run now** first asks **Update, then run** or **Run this version**.

### 6. See what is new since last time

- **Goal:** Separate this run’s matches from earlier ones today.
- **Supported:** Fully.
- **Entry:** **Today**; Jobs **Found** filter; run chip **N new matches** → `#/jobs?found=run`.
- **Surfaces:** Today groups **From your last run** / **Earlier in the last day**; Your matches Found = Latest run / Last 24 hours / Last 5 days / Any time.
- **Done when:** The user can see the new set. Acting on a job is a later journey.

### 7. Review and filter matches

- **Goal:** Narrow Your matches to jobs worth opening.
- **Supported:** Fully.
- **Entry:** Sidenav **Jobs** → **Your matches** (`#/jobs`).
- **Surfaces:** Search; Found; Region; Fit; Status; Outreach; More (Level, Where you work, Only, closed, repeats); order Newest / Best match / Fit; filter chips.
- **Done when:** The table shows the filtered set. Default Found is Last 5 days.
- **Keyboard (code-verified):** `/` search, `J`/`K` rows, Enter/Space inspector, `A` Applied, `S` Skipped, `O` open posting.

### 8. Inspect one job and decide

- **Goal:** Judge fit, pay, location, and match reasons without leaving Jobs.
- **Supported:** Fully for reading. Applying is journey 11.
- **Entry:** Row click or `?job=`; Today / Companies / Found on Google links.
- **Surfaces:** Job inspector (`QuickView` + `JobDetails`): Fit, Why it's here, How it ranks, optional gap list, facts, notes, tailored resume, recruiter, people you know, description.
- **Done when:** The inspector is open and the user has the facts. Closing returns to the list.

### 9. Recover a near miss (Close matches)

- **Goal:** See strong jobs that failed exactly one match check.
- **Supported:** Fully at this commit.
- **Entry:** Jobs → **Close matches** (`#/close`).
- **Surfaces:** List of at most 30 jobs from the last 7 days that missed by one check and would score Good or Strong. Actions: **Add to Your matches**, **Not for me**. Title opens the posting in the browser.
- **Done when:** The job is added (toast **Added to Your matches.**) or skipped. Added jobs stay through Re-filter (`docs/GUIDE.md`).
- **Not included:** Close matches has no inspector, filters, Convert, or recruiter column.

### 10. Dismiss or categorize a match

- **Goal:** Mark a job Skipped, Old, or another status so it leaves the “still new” pile.
- **Supported:** Fully for status. There is no separate Save/star.
- **Entry:** Status control on Your matches / Applied; inspector footer; keyboard `S`; Pipeline Move to / drag.
- **Surfaces:** `ApplicationStatus`; Pipeline board.
- **Done when:** Status is saved. Skipped jobs can teach ranking if **Learn from Applied and Skipped** is on.

### 11. Apply on the employer’s site

- **Goal:** Submit an application.
- **Supported:** Partially. Pathfinder never submits the application (`docs/GUIDE.md`: “it never submits the application”).
- **Entry:** Title link, **Open the posting**, or keyboard `O`.
- **Surfaces:** External browser. Opening is logged. Status can then be set to Applied.
- **Done when:** The user has opened the posting. Whether they applied is recorded only if they set status.

### 12. Track applications and change status

- **Goal:** See where each application stands.
- **Supported:** Fully.
- **Entry:** Jobs → **Applied**; sidenav **Pipeline**.
- **Surfaces:** Applied table (same inspector as matches); Pipeline Board lanes Applied, Interviewing, Offer, Rejected, Skipped; Pipeline stats.
- **Done when:** Status matches reality. New matches stay off the Pipeline board.

### 13. Follow up when nobody replied

- **Goal:** Notice stale applications or emails and send a follow-up.
- **Supported:** Partially. Drafting is in-app; sending is in the user’s mail app.
- **Entry:** Today **Next up**; Pipeline **Follow-ups**; Outreach **Follow-ups due**.
- **Surfaces:** Follow-up list; **Draft follow-up** → Outreach; **Check done** on application follow-ups.
- **Done when:** Follow-up is marked done, or a follow-up draft is written and later marked sent.

### 14. Find a recruiter and write outreach

- **Goal:** Get a contact and a draft email.
- **Supported:** Partially. Lookup needs a Hunter key (or a posting address / a name the user types). Sending is outside the app.
- **Entry:** Jobs Recruiter **Find** / envelope; inspector **Who to write to**; Outreach **Find people**.
- **Surfaces:** Message modal; Outreach workspace; pick-bar **Find recruiters** / **Draft emails**.
- **Done when:** A draft exists. **I sent it** records the send. Nothing is sent by Pathfinder.

### 15. Use people you already know

- **Goal:** See LinkedIn connections at a company before a cold email.
- **Supported:** Fully after import.
- **Entry:** Settings → **Claude and email** → **People you know** → **Import Connections.csv**.
- **Surfaces:** Match flags (“N people you know”); inspector **People you know at …**; Outreach note.
- **Done when:** Connections are imported. Asking for a referral is outside the app.

### 16. Tailor a resume for a posting

- **Goal:** Produce a posting-specific `.tex` (and PDF if LaTeX is installed).
- **Supported:** Fully when a `.tex` and an active AI (or Ollama) exist. Otherwise the UI blocks with a Settings toast.
- **Entry:** Jobs **Convert** / **Convert again**; inspector **Convert resume**; pick-bar Convert/Queue.
- **Surfaces:** Convert queue and top-bar progress; inspector Tailored resume; Claude consent on first use.
- **Done when:** Files are saved. Opening them uses the OS. Outreach can attach the PDF.

### 17. Score fit with AI

- **Goal:** Get Apply / Stretch / Skip against the resume.
- **Supported:** Fully when an AI is active and consented. Automatic scoring needs a separate allow in Settings.
- **Entry:** Inspector **Score my fit**; Your matches **Score N**; Settings Claude help **Score … open matches**.
- **Surfaces:** Fit panel; Fit column and filter once any job is scored.
- **Done when:** A verdict and requirement list appear.

### 18. Discover why a Google hit is missing

- **Goal:** Understand web-search results that never became matches.
- **Supported:** Fully after a search run.
- **Entry:** Jobs → **Found on Google**.
- **Surfaces:** Result table with **In your matches** / **Left out** / **Not read**; **Check on Google** opens searches in the browser.
- **Done when:** The user can read the reason. Changing filters is Settings.

### 19. Maintain the company list

- **Goal:** Add, pause, or fix companies Pathfinder watches.
- **Supported:** Fully.
- **Entry:** Sidenav **Companies**.
- **Surfaces:** Search and result filters; **Add companies** (link or spreadsheet preview); company drawer edit form; **Check this company now**; **Find job boards**; missing-board list.
- **Done when:** The company is saved, watched or turned off, or removed from the missing-board list.

### 20. Tune company discovery

- **Goal:** Control web search, open lists, and careers-page lookups.
- **Supported:** Fully. Web search needs a search key.
- **Entry:** Settings → **Finding companies**; Companies **Change searches**.
- **Surfaces:** Search settings, Search builder, built/own search list, Companies **Finding new companies** scores.
- **Done when:** Settings are saved. New companies appear after a search run.

### 21. Review progress

- **Goal:** See match quality, funnel, and run health.
- **Supported:** Fully as a snapshot. Analytics copy says it is not a stored cohort history.
- **Entry:** Sidenav **Analytics**; **Activity** for run history.
- **Surfaces:** Analytics tiles and charts (14/30/90 days); this week’s usage; Activity run list and log.
- **Done when:** The user has read the snapshot. Charts are not filters into Jobs.

### 22. Change schedule, alerts, look, privacy, updates

- **Goal:** Control when Pathfinder runs and how it looks and reports.
- **Supported:** Fully for in-app controls. Tray and sign-in startup depend on OS.
- **Entry:** Settings tabs **Runs and alerts**, **Appearance**, **Privacy & Usage**, **Updates**.
- **Surfaces:** Those tabs; phone-alert topic buttons; appearance radios (save immediately); privacy toggles (save immediately).
- **Done when:** The setting is saved. Appearance and privacy do not use the Settings save bar.

### 23. Update Pathfinder

- **Goal:** Move to a newer version without losing personal files.
- **Supported:** Fully for source installs that can update in-app. Windows installer/portable builds only show notes (`docs/GUIDE.md`).
- **Entry:** **New version ready**; Settings → **Updates**; Run-now update ask; What’s new after update.
- **Done when:** The app restarts on the new version, or the user dismisses the notice.

### 24. Report a problem or suggest a feature

- **Goal:** Send feedback.
- **Supported:** Partially. Pathfinder opens a prefilled GitHub issue; the user submits it.
- **Entry:** Sidenav Help or top-bar `?`.
- **Done when:** GitHub is opened with the text, or the text is copied.

### 25. Re-filter after tighter settings

- **Goal:** Apply new filters to postings already saved, without a new board read.
- **Supported:** Fully.
- **Entry:** After Settings save, **Re-filter saved postings**; Other ways to run; resume-upload toast **Re-filter now**.
- **Done when:** Re-filter finishes. Unacted New/Old matches that no longer pass can be removed, with **Undo** on Your matches (`Jobs.tsx` prune notice). Applications, notes, and Close-match adds stay.

---

## Product gaps

These are capabilities a job seeker might expect from the audit brief’s example journeys, or from Pathfinder’s own “act” goal. They are **not** implemented as in-app journeys.

| Expected capability | What exists instead | Gap |
|---|---|---|
| Submit an application inside Pathfinder | Opens the employer posting in the browser; user sets Applied by hand | No in-app apply, no ATS form fill |
| Save / star a job for later without applying or skipping | Status, notes, Close-match **Add to Your matches** | No saved/starred list separate from status |
| Cover letter | Tailored resume Convert | No cover-letter writer |
| Send email from Pathfinder | Draft, **Open in mail app**, optional **Gmail draft**, **I sent it** | App never sends mail |
| Interview calendar or reminders beyond follow-up days | Pipeline Interviewing lane; follow-up list | No calendar, no interview scheduling |
| Offer comparison | Offer lane and notes | No offer worksheet |
| In-app apply on LinkedIn / Indeed | Company boards and optional web search | No mainstream-board apply flow |
| Account, sync, or multi-device | Local files on one computer | No cloud account |
| Mobile app | Desktop window / local browser | No phone UI (ntfy alerts only) |
| Edit `about_me.md` in the UI | File on disk; used by drafts | No in-app about-me editor |
| Resume upload during Welcome | Welcome covers titles, places, skills, keys, schedule | Resume is Settings-only |
| Deep-link Pipeline Follow-ups or Analytics filters | Hash routes for screens and a few query params | Those views are not addressable |
| Click an Analytics bar to filter Jobs | Comment in `Analytics.tsx`: Jobs does not read level/place/score/company from the address | Charts are not navigation |

CLI commands (`pathfinder run`, `outreach`, `folder`) can do some of the same work outside the window. They are not in-app journeys.

---

## Journey index (for later task maps)

| # | Journey | Supported |
|---|---|---|
| 1 | First-run setup | Fully |
| 2 | Configure which jobs match | Fully |
| 3 | Upload or replace a resume | Fully |
| 4 | Add optional keys and pick an AI | Fully |
| 5 | Run a job check | Fully |
| 6 | See what is new since last time | Fully |
| 7 | Review and filter matches | Fully |
| 8 | Inspect one job and decide | Fully |
| 9 | Recover a near miss (Close matches) | Fully |
| 10 | Dismiss or categorize a match | Fully |
| 11 | Apply on the employer’s site | Partially |
| 12 | Track applications and change status | Fully |
| 13 | Follow up when nobody replied | Partially |
| 14 | Find a recruiter and write outreach | Partially |
| 15 | Use people you already know | Fully |
| 16 | Tailor a resume for a posting | Fully |
| 17 | Score fit with AI | Fully |
| 18 | Discover why a Google hit is missing | Fully |
| 19 | Maintain the company list | Fully |
| 20 | Tune company discovery | Fully |
| 21 | Review progress | Fully |
| 22 | Change schedule, alerts, look, privacy, updates | Fully |
| 23 | Update Pathfinder | Fully |
| 24 | Report a problem or suggest a feature | Partially |
| 25 | Re-filter after tighter settings | Fully |
