# Save a job (prototype browser extension)

Press the Pathfinder button on a job page to keep its title and address in a list. The list stays in this browser.

**Prototype.** Not published in any store, and not part of a release. It works fully by itself. Connecting it to a Pathfinder account is optional and only for testing.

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
| Sends | Nothing, unless you press **Connect my account**. Then the title and address of jobs you save. Never the company or notes you typed |
| Never | Reads the page itself, runs in the background, fills in or sends an application, loads code from elsewhere, or runs in private windows |

Permissions: `activeTab` (this one tab, after your click) and `storage` (the list). No website access. Connecting an account asks for two more at that moment: `identity` (to open the sign-in page) and the address of the account and sign-in services. Disconnecting gives them back.

## Connecting an account (testing)

This folder connects to services on this computer only. For hosted staging, make a copy that knows that one address:
`node staging.mjs ../../../pathfinder-extension-staging --api https://... --issuer https://....authkit.app --client client_...`. It keeps this extension's ID, so the callback address at the sign-in service stays the same, and Chrome loads one of the two at a time.

The list page has **Send jobs to Pathfinder on your computer**. Sign-in uses the service's own page with PKCE. The extension has no secret, and its sign-in can only add jobs to your inbox: it can't read your account, and it never talks to the app on your computer directly. The renewing key is kept in the extension's storage, which web pages can't read, but which is not encrypted on disk: disconnect on a shared computer.

The `key` in `manifest.json` is a public key. It gives the unpacked extension the same ID everywhere (`bmhlkldilpfjapdnebjkpnmbmhjafodk`), so the return address `https://bmhlkldilpfjapdnebjkpnmbmhjafodk.chromiumapp.org/` can be registered at the sign-in service. A store release would get its own.

## Tests

```
node --test tests/unit.test.mjs                                   # no browser needed
npm install --no-save playwright && node --test tests/browser.test.mjs tests/account.test.mjs
```

The browser tests need Chromium or Chrome for Testing in `PF_CHROME`; ordinary Google Chrome no longer accepts extensions from the command line. They use only made-up pages and a pretend account service on this computer. Chrome's own permission question can't be answered by a test: check that one by hand.
