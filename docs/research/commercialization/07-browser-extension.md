# 07. Browser extension

Status: proposed. Nothing exists today. It ships after payments work (M9), because it does not earn money at first and needs the signed desktop app (M6).

## 1. First version

| In | Out |
|---|---|
| Save the job on this page to Pathfinder, when the person clicks | Reading pages in the background |
| Show whether this job or company is already tracked | Filling in or sending applications |
| Mark it Interested or Applied | Reading LinkedIn, Indeed or any signed-in job site beyond the address and title the person chooses to save |
| Open it in Pathfinder | Any paid feature |

Filling fields could come later, one field at a time, shown for approval before anything is typed. Sending an application is never automated.

## 2. How it reaches Pathfinder

The tracker is on the user's computer, so the extension should talk to the computer, not to the cloud.

| | Native messaging | Local web address | Cloud only | Mix |
|---|---|---|---|---|
| Works offline and without an account | yes | yes | no | partly |
| New way in for web pages | none: the browser starts the program | yes: a port any page can try | none locally | depends |
| Existing protection | unaffected | the Origin rule in `jobwatcher/server.py:60 (_allowed_origin)` would have to be loosened | unaffected | depends |
| Works with the app closed | the helper can write to a small inbox | no | yes | yes |
| Setup | installer registers a small file per browser | pairing step | sign-in | both |
| Privacy | nothing leaves the computer | same | saved jobs reach the server | mixed |

**Choice (ADR-13):** native messaging. The current local server stays closed to extensions and pages. A cloud inbox for saving from another computer is a later paid idea, only if people ask.

```mermaid
sequenceDiagram
  participant U as Person
  participant X as Extension
  participant H as Pathfinder helper, started by the browser
  participant I as Inbox table in postings.db
  participant A as Pathfinder app
  U->>X: click Save
  X->>X: read address, title and JobPosting data from this tab only
  X->>H: clip.save, version, fields, request id
  H->>H: check extension id, size, schema, web address
  H->>I: insert, ignore if the request id exists
  H->>X: saved
  A->>I: pick up, resolve the board, show it in Jobs
```

### If cloud features are added later

```mermaid
sequenceDiagram
  participant X as Extension
  participant I as Identity provider
  participant C as Pathfinder API
  X->>I: browser identity flow with PKCE, its own client id
  I->>X: code to the extension's fixed redirect
  X->>C: exchange for a device session labeled extension
  X->>C: request
  C->>C: same access() as every other client
  C->>X: result or 403
```

## 3. Permissions

```json
{
  "manifest_version": 3,
  "name": "Pathfinder: save this job",
  "permissions": ["activeTab", "scripting", "nativeMessaging", "storage"],
  "optional_host_permissions": [],
  "background": { "service_worker": "worker.js" },
  "action": { "default_popup": "popup.html" },
  "content_security_policy": { "extension_pages": "script-src 'self'; object-src 'none'" }
}
```

Example only. `activeTab` gives access to one tab after a click, which avoids the "read all your data on all websites" warning. No code is loaded from the network; Chrome's current rules forbid remotely hosted code in extensions (from general knowledge; the policy pages were not re-read, see [sources](sources.md)).

## 4. Safety rules

- The function injected into the page returns plain data and holds no secrets. The page is hostile input: lengths capped, text only, addresses checked with the same rule as `jobwatcher/weblinks.py`.
- The worker accepts messages only from its own popup (`sender.id` and `sender.url`), never from pages. `externally_connectable` is not declared.
- The helper accepts four verbs: `hello`, `clip.save`, `status.lookup`, `app.open`. It cannot read settings, keys, notes or files, and `status.lookup` answers only tracked or not, and the stage.
- The helper's registration names the exact extension ids. Messages are limited to 64 KB and 30 a minute.
- The helper never opens the network.
- The inbox is a new table in `postings.db`. Before it ships, the backup guard must cover new tables and the file must carry a schema version (F-20).
- Removing the extension leaves nothing running. Uninstalling Pathfinder removes the registration.

## 5. Browsers and publishing

| Browser | Plan |
|---|---|
| Chrome, Edge, Brave | One package. The registration is written for each browser found |
| Firefox | Later: its registration and background model differ |
| Safari | Not planned: needs an Apple app wrapper and review |

Publishing: separate developer account with a second factor, build from a tag in CI, upload by hand at first, keep the package hash with the release. Store listing: single purpose, a reason for each permission, a privacy statement saying that saved pages stay on the computer. Fees and review times were not checked.

The helper protocol carries a version. The app supports the current and previous one, because stores update extensions on their own schedule.

## 6. Shared code

Share the design tokens and a small types file for messages. Do not share the desktop API client: it carries the local token (`ui/src/api.ts:4 (TOKEN_KEY)`), which must never reach an extension.

## 7. Tests

- A page that posts messages, changes its own DOM or sends a 5 MB title cannot cause a save or an error loop.
- An extension with another id is refused by the helper.
- Saving twice makes one row. Saving with the app closed appears at next start.
- With the network off, saving works.
- The packed extension contains no token, key or server address.
- A scan of the manifest in CI fails if a host permission is added.
