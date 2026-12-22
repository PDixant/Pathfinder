# Progress tracker

So the work can be picked up again without the original conversation.

| Step | State |
|---|---|
| Baseline `45cabe3`, branch `research/commercialization-architecture` | done |
| Repository audit | done |
| External research | done within limits; gaps listed in [sources](sources.md) |
| Synthetic entitlement model, cost model | done |
| Documents 01 to 15 | done |
| Second review by a separate reviewer, 30 points | done; all applied or answered below |

## Second review log

| Found | Correction |
|---|---|
| Merging a server feed through `save_board` closes or unsettles saved jobs | Feed dropped from the plan. Alerts only |
| "Jobs that opened and closed while away" is not a benefit anyone can use | Claim removed; the value is hearing early |
| New top-level folders would strand v1.10.0 users | Finding F-21; all paths moved |
| Passes had one quota for life, and a crash could lock a request | Model fixed; checks A13 to A15 added |
| Signed release tags could not be checked by ZIP users | M0 follows published releases; signature moves to M6 |
| v1.10.0 copies keep following `main` | `main` stays release-only during the change-over |
| Beta hosting left out; no pass, email or bank cost | Cost model extended; break-even 9 became 11 |
| A C$33 pass broke the plan's own price floor | Now C$36 |
| AI daily cap was below the promised quota | Cap scales with customers |
| M4 needed hosting that came in M5 | Hosted test setup moved to M3 |
| Reader extraction understated | Steps and hours raised; measurement added |
| Prices marked verified from search excerpts | Relabeled in `cost-inputs.csv` |
| Admin gate and origin could be bypassed by the default host address | Checks added in 04 and 06 |
| Refresh rotation could sign out honest users | One refresher, short overlap |
| Audit hash chain, four roles, row security, weekly drift checks | Deferred |
| More public promises than two files | List extended |
| Merging this folder would ship it to users | Added to D-14 |

Not changed: Managed Payments stays the recommendation, with its reason corrected for a Canada and US launch.

To refresh: re-run the two scripts in [evidence](evidence/), check vendor prices, and compare `git log 45cabe3..main` with the files cited in 01.
