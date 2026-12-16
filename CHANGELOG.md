# Changelog

What changed in Pathfinder, newest first, in plain words. The full detail is in the
[commit history](https://github.com/PDixant/findJobApplications/commits/main).

## Unreleased

### 2026-12-16

[Every line changed](https://github.com/PDixant/findJobApplications/compare/5b8ce64...d9750fe)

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

## 1.0.0

First public release, 2026-11-25. Changes between it and 2026-12-16 are in the commit history.
