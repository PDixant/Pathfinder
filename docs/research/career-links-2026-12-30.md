# Career links check, 30 and 31 December 2026 (issue #44)

What was checked, what changed in `companies.csv`, and what is still open.

## Before and after

| | Before | After |
|---|---|---|
| Companies | 974 | 974 |
| With a link in the careers page column | 967 | 967 |
| Text in that column that is not a link | 5 | 0 |
| No link there | 2 | 7: 5 have a job board that is read directly, 2 have nothing |
| Marked `not_found` | 26 | 20 |
| Watched in a new copy | 974 | 965 |

Issue #44 counted 972 links. Five of those were notes such as "Markham office", so the real number was 967.

These are four different things, and only the last one was checked by reading:

| | Companies |
|---|---|
| Has something shaped like a web address | 967 |
| Has a job board that Pathfinder reads by name (Greenhouse, Workday and so on) | 663 |
| Marked `ok` by an earlier check, date in `verified` | 954 |
| **Careers page or job board opened and read for this check** | **10** |

The other links were not opened again. An address that answers is not proof of a working careers page, so none was marked from that alone.

## Corrected

| Company | Before | After | Evidence |
|---|---|---|---|
| Aurora | Workable `aurora-3` | aurora.tech/careers | **Wrong company.** apply.workable.com/aurora-3 is an "AI lifestyle manager", joinaurora.co |
| Prodigy Education | Workable `prodigy` | Ashby `prodigy-education` | **Wrong board.** [Its careers page](https://prodigygame.com/careers) sends people to Ashby. The Workable board is empty and names no owner |
| EPAM Canada | epam.com/careers, not found | careers.epam.com/en/jobs | Lists 3,747 jobs with search |
| Globant | globant.com/careers, not found | career.globant.com | The old page's "View Open Positions" leads there |
| Oscar Health | hioscar.com/careers, not found | oscarhealth.com/careers | The old address redirects there; 163 open positions |
| Eli Lilly, Angi, iCIMS | not found | same link, found | Each company's own careers page, with a job search |
| Shoebox | page did not answer | same link, confirmed | "No open roles right now" |
| Medallia | medallia.com/careers, not found | jobs.medallia.com, still not found | The company's own careers site appears in search results. It wasn't opened, so it isn't marked as found |
| Dropbox, GitLab, Qualcomm, Robinhood, Ubisoft | a note in the link column | note moved to Notes, link empty | Each has a job board that is read directly. The company's details now show that board where the careers page would be, and say so |

## Turned off in new copies only

Nothing is deleted. A copy that already watches one of these keeps watching it, with your notes and applications, until you turn it off.

| Company | Why | Evidence |
|---|---|---|
| Untether AI | Shut down | [Bankruptcy, October 2025](https://betakit.com/untether-ai-files-for-bankruptcy-following-amd-acquihire/) |
| Lighthouse Labs | Shut down | [Bankruptcy documents, August 2025](https://betakit.com/bankruptcy-docs-claim-faltering-sales-pipeline-sunk-uvaro-and-lighthouse-labs-post-acquisition/), with its owner Uvaro |
| Timbre Games | Shut down | [The studio's own statement, June 2024](https://www.pcgamesinsider.biz/news/74518/timbre-games-shut-down-as-part-of-sumo-costcutting/) |
| Ecoation | Sold and renamed | [Notice to creditors, July 2025](https://assets.kpmg.com/content/dam/kpmgsites/ca/pdf/creditorlinks/ecoation-innovative-solutions-inc/notice-to-creditors.pdf.coredownload.inline.pdf); now [part of Biobest](https://www.countrylifeinbc.com/biobest-acquires-north-vancouvers-ecoation/) |
| Chard / Nanotech Security | Sold | [Authentix, July 2024](https://authentix.com/resources/authentix-acquisition-of-nanotech/), which kept the Burnaby site |
| Clearwater Clinical | Now called Shoebox, which is watched | [Shoebox, December 2018](https://www.shoebox.md/a-new-milestone-for-shoebox/) |
| Aurora Innovation | The same company as Aurora, which is watched | Both rows use aurora.tech |
| Twilio SendGrid | Part of Twilio, which is watched | [Twilio, February 2019](https://www.twilio.com/en-us/press/releases/twilio-completes-acquisition-sendgrid): wholly owned. Its row has Twilio's own jobs page |
| Prodigy | The same employer as Prodigy Education, which is watched | Same board in both rows, and the careers page above uses both names |

## Needs a person

| Company | What is known | Choices |
|---|---|---|
| Iugo Mobile Entertainment | [Wikipedia](https://en.wikipedia.org/wiki/Deca_Games) and [Crunchbase](https://www.crunchbase.com/organization/iugo-mobile-entertainment) say it closed, in March 2025. Nothing from its owner Embracer was found | Turn it off for new copies, or leave it |
| Damon Motors | [Its board resigned in February 2026](https://betakit.com/damon-motors-ceo-cfo-and-board-resign-following-prolonged-struggle-on-public-markets/) and its site went dark in April. No bankruptcy or closure was announced | Turn it off for new copies, or leave it |
| D-Wave and D-Wave Quantum; Hotjar and Heap / Contentsquare | Each pair has one careers page. A shared page alone doesn't make them one employer | Look at each |

## Not found, by reason

| Reason | Companies |
|---|---|
| Closed or sold (off in new copies) | Chard / Nanotech Security, Ecoation, Lighthouse Labs, Timbre Games, Untether AI |
| Probably closed, not proven | Damon Motors, Iugo Mobile Entertainment |
| Operating, no careers page | Cloudhead Games, after [laying off 70% in January 2026](https://www.gamedeveloper.com/business/vr-studio-cloudhead-games-cuts-70-percent-of-workforce) |
| The site refused an earlier check (403) | eBay, Indeed, Tesla |
| The site didn't answer an earlier check in time | AMD, Ellucian, Medallia, Paychex, PepsiCo, REI, SiriusXM |
| No reason recorded | Delta Air Lines, Schneider Electric NA |

Refused, timed out and unrecorded say nothing about whether the page works for you: AMD's job pages, for one, are in search results.
Pathfinder tries each again by itself every 14 days. `install/validation/careers_report.py` (#158) opens all of them from your computer.

## How corrections reach people

An existing `my_companies.csv` takes the board, link and date of a row when the shared row is dated later. It keeps notes,
whether the company is watched, and companies you added. A link you changed yourself is now never replaced: before, changing
one cleared its date, so the shared row looked newer and took the change away.
