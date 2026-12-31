# Career links check, 30 December 2026 (issue #44)

What was checked, what changed in `companies.csv`, and what is still open.

## Before and after

| | Before | After |
|---|---|---|
| Companies | 974 | 974 |
| With a careers page link | 967 | 967 |
| Text in the link column that is not a link | 5 | 0 |
| No careers page link | 2 | 7: 5 have a job board that is read directly, 2 have nothing |
| Marked `not_found` | 26 | 20 |
| Watched in a new copy | 974 | 971 |
| Links used by two companies | 4 | 4 (two of the pairs now have one side turned off) |

Issue #44 counted 972 links. Five of those were notes such as "Markham office", so the real number was 967.

**Coverage.** 11 pages for 9 companies were opened through a web reader: the flagged companies whose sites answered it,
Shoebox, and the job board behind Aurora. Every other link was **not** rechecked and keeps its `verified` date. "Opened"
means the page's own words were read, not only that it answered.

## Changed

| Company | Before | After | Evidence, 30 December 2026 |
|---|---|---|---|
| Aurora | Workable `aurora-3` | aurora.tech/careers | **Wrong company.** apply.workable.com/aurora-3 is an "AI lifestyle manager", joinaurora.co |
| EPAM Canada | epam.com/careers, not found | careers.epam.com/en/jobs | Lists 3,747 jobs with search |
| Globant | globant.com/careers, not found | career.globant.com | The old page's "View Open Positions" leads there; it has a job search |
| Oscar Health | hioscar.com/careers, not found | oscarhealth.com/careers | The old address redirects there; it shows 163 open positions |
| Eli Lilly | not found | same link, found | Lilly's own careers site, with a job search |
| Angi | not found | same link, found | Angi's own careers page, "View all open roles" |
| iCIMS | not found | same link, found | iCIMS's own careers page, "Search openings". The copy read has no date |
| Shoebox | page did not answer | same link, confirmed | "No open roles right now" |
| Dropbox, GitLab, Qualcomm, Robinhood, Ubisoft | a note in the link column | note moved to Notes, link empty | Each has a job board that is read directly |

## Turned off in new copies only

Nothing is deleted, and existing copies keep watching these until their owner turns them off.

| Company | Why | Evidence |
|---|---|---|
| Untether AI | Shut down | [BetaKit, October 2025](https://betakit.com/untether-ai-files-for-bankruptcy-following-amd-acquihire/): bankruptcy after its team joined AMD |
| Clearwater Clinical | Now called Shoebox, which is watched | [Shoebox, December 2018](https://www.shoebox.md/a-new-milestone-for-shoebox/) |
| Aurora Innovation | The same company as Aurora, which is watched | Both rows use aurora.tech |

## Still open

- **Could not be opened from the workspace, left as they were:** AMD, Chard / Nanotech Security, Cloudhead Games, Damon Motors,
  Delta Air Lines, eBay, Ecoation, Ellucian, Indeed, Medallia, Paychex, PepsiCo, REI, Schneider Electric NA, SiriusXM, Tesla,
  Timbre Games. This says nothing about whether the pages work.
- **Iugo Mobile Entertainment:** bought by [Embracer in November 2020](https://techcouver.com/2020/11/18/embracer-group-acquires-iugo-mobile-entertainment/).
  No source found that it closed, so it stays as it was.
- **Lighthouse Labs:** the careers page asks for mentors and lists no jobs. Left as not found.
- **Shared on purpose:** Twilio and Twilio SendGrid use one careers page; Prodigy and Prodigy Education use one job board, which
  is read once. These look like one employer each. Turning one side off is a choice for the owner.

## How corrections reach people

An existing `my_companies.csv` takes the board, link and date of a row when the shared row is dated later. It keeps notes,
whether the company is watched, and companies you added. A link you changed yourself is now never replaced: before, changing
one cleared its date, so the shared row looked newer and took the change away.
