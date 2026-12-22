# Save a job (prototype browser extension)

Press the Pathfinder button on a job page to keep its title and address in a list. The list stays in this browser.

**Prototype.** Not published in any store, not connected to the desktop app, and not part of a release.

## Try it in Chrome or Edge

1. Open `chrome://extensions` or `edge://extensions`.
2. Turn on **Developer mode**.
3. Choose **Load unpacked** and pick this folder (`ui/extension`).
4. Pin **Save a job** from the puzzle-piece menu. Open a job page and press it.

After changing files, press the reload arrow on the extension's card. **Removing the extension deletes the list**, so export it first.

## What it can and cannot do

| | |
|---|---|
| Reads | The title and address of the tab in front, only after you press the button |
| Keeps | Title, address, date, and the company and notes you type. In this browser profile, not synced |
| Leaves out | Tracking codes, sign-in codes and email addresses found in the page address. A few job sites may need a code we remove; you can edit the address |
| Exports | A versioned JSON file. Notes only if you tick the box |
| Never | Reads the page itself, runs in the background, fills in or sends an application, connects to any server, loads code from elsewhere, or runs in private windows |

Permissions: `activeTab` (this one tab, after your click) and `storage` (the list). No website access.

## Tests

```
node --test tests/unit.test.mjs                                   # no browser needed
npm install --no-save playwright && node --test tests/browser.test.mjs
```

The browser test needs Chromium or Chrome for Testing in `PF_CHROME`; ordinary Google Chrome no longer accepts extensions from the command line. It uses only made-up pages on this computer.

## Adding a destination later

`lib/destinations.js` describes the shape. A desktop or signed-in destination must be chosen by the person, request its own optional permission at that moment, and check every envelope with `checkEnvelope`. Neither exists yet.
