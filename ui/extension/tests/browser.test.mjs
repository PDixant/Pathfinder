// The unpacked extension in a real Chromium, opened with a real toolbar action.
//   npm install --no-save playwright && node --test tests/browser.test.mjs
// PF_CHROME points at Chromium or "Chrome for Testing". Ordinary Google Chrome no longer accepts --load-extension.
import test, { after, before, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { checkEnvelope } from '../lib/destinations.js';

const { chromium } = createRequire(process.env.PF_PLAYWRIGHT ?? import.meta.url)('playwright');
const EXT = fileURLToPath(new URL('../', import.meta.url));
const profile = mkdtempSync(join(tmpdir(), 'pf-ext-'));
let context, server, site, id, cdp, outside = [];

before(async () => {
  server = createServer((req, res) => {
    const name = new URL(req.url, 'http://x').pathname.startsWith('/hostile') ? 'hostile' : 'job';
    res.setHeader('content-type', 'text/html; charset=utf-8');
    res.end(readFileSync(new URL(`fixtures/${name}.html`, import.meta.url)));
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  site = `http://127.0.0.1:${server.address().port}`;
  context = await chromium.launchPersistentContext(profile, {
    executablePath: process.env.PF_CHROME, headless: false, acceptDownloads: true, viewport: { width: 1000, height: 800 },
    args: ['--headless=new', '--no-sandbox', `--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`], ignoreDefaultArgs: ['--disable-extensions'],
  });
  cdp = await context.browser().newBrowserCDPSession();
  id = (await cdp.send('Extensions.getExtensions')).extensions.find((e) => e.path.replace(/\/$/, '') === EXT.replace(/\/$/, '')).id;
  context.on('request', (r) => { const u = new URL(r.url()); if (/^(https?|wss?):$/.test(u.protocol) && u.origin !== site) outside.push(r.url()); });
});
after(async () => { await context?.close(); server?.close(); rmSync(profile, { recursive: true, force: true }); });
beforeEach(async () => { const p = await listPage(); await p.evaluate(() => chrome.storage.local.clear()); await p.close(); });

const listPage = async () => { const p = await context.newPage(); await p.goto(`chrome-extension://${id}/list.html`); return p; };
// Playwright does not list toolbar popups, so this speaks to the real popup over the debugging protocol.
class Popup {
  constructor(session) {
    this.session = session; this.waiting = new Map(); this.next = 1;
    this.hear = ({ sessionId, message }) => { if (sessionId !== session) return; const m = JSON.parse(message); this.waiting.get(m.id)?.(m); this.waiting.delete(m.id); };
    cdp.on('Target.receivedMessageFromTarget', this.hear);
  }
  async run(fn, ...args) {
    const id = this.next++;
    const answer = new Promise((r) => this.waiting.set(id, r));
    await cdp.send('Target.sendMessageToTarget', { sessionId: this.session, message: JSON.stringify({ id, method: 'Runtime.evaluate', params: { expression: `(${fn})(...${JSON.stringify(args)})`, awaitPromise: true, returnByValue: true } }) });
    const { result, error } = await answer;
    if (error || result.exceptionDetails) throw new Error(JSON.stringify(error ?? result.exceptionDetails.exception?.description));
    return result.result.value;
  }
  value(s) { return this.run((x) => document.querySelector(x).value, s); }
  text(s) { return this.run((x) => document.querySelector(x).textContent, s); }
  shown(s) { return this.run((x) => document.querySelector(x).offsetParent !== null, s); }
  fill(s, v) { return this.run((x, y) => { document.querySelector(x).value = y; }, s, v); }
  press(s) { return this.run((x) => document.querySelector(x).click(), s); }
  async until(fn) { for (let i = 0; i < 100; i++) { if (await this.run(fn)) return; await new Promise((r) => setTimeout(r, 50)); } throw new Error(`waited too long: ${fn}`); }
  saved() { return this.until(() => document.getElementById('heading').textContent === 'Saved'); }
}
async function click(page) { // the toolbar button, on this tab
  await page.bringToFront();
  const find = async (type, test) => (await cdp.send('Target.getTargets', { filter: [{ type }] })).targetInfos.filter(test);
  const popups = () => find('page', (t) => t.url.endsWith('/popup.html'));
  // closeTarget can return while the old popup is still visible to getTargets on Windows.
  // Attaching to it would read the previous heading or lose the session during Save.
  const prior = new Set((await popups()).map((t) => t.targetId));
  for (const targetId of prior) await cdp.send('Target.closeTarget', { targetId });
  if (prior.size) {
    for (let i = 0; i < 100 && (await popups()).length; i++) await new Promise((r) => setTimeout(r, 50));
    assert.equal((await popups()).length, 0, 'the previous popup did not close');
    await page.bringToFront();
  }
  const [tab] = await find('tab', (t) => t.url === page.url());
  await cdp.send('Extensions.triggerAction', { id, targetId: tab.targetId });
  for (let i = 0; i < 100; i++) {
    const [target] = await popups();
    if (target) {
      assert.ok(!prior.has(target.targetId), 'attached to the previous popup');
      const { sessionId } = await cdp.send('Target.attachToTarget', { targetId: target.targetId, flatten: false });
      const popup = new Popup(sessionId);
      await popup.until(() => document.readyState === 'complete' && (document.getElementById('status').textContent || !document.getElementById('form').hidden));
      return popup;
    }
    await new Promise((r) => setTimeout(r, 50));
  }
  throw new Error('the popup did not open');
}
const open = async (path) => { const p = await context.newPage(); await p.goto(site + path); return p; };
const saved = async () => { const p = await listPage(); const v = await p.evaluate(() => chrome.storage.local.get()); await p.close(); return v['pathfinder.saved']?.jobs ?? []; };

test('nothing is read or saved before the button is pressed', async () => {
  const page = await open('/job/1');
  const p = await listPage();
  const tabs = await p.evaluate(() => chrome.tabs.query({}));
  assert.ok(tabs.every((t) => !t.url?.startsWith('http') && t.title !== 'Frontend Engineer at Maple Example'), 'without a click the extension cannot see tabs');
  assert.equal(await p.evaluate(() => typeof chrome.scripting), 'undefined');
  assert.deepEqual(await saved(), []);
  await page.close(); await p.close();
});

test('save, see it, edit it, delete it, put it back', async () => {
  const page = await open('/job/1?utm_source=mail&gh_jid=7');
  let popup = await click(page);
  assert.equal(await popup.value('#title'), 'Frontend Engineer at Maple Example');
  assert.equal(await popup.value('#url'), `${site}/job/1?gh_jid=7`);
  assert.ok(await popup.shown('#url-note'));
  assert.deepEqual(await saved(), [], 'opening the popup saves nothing');
  popup = await click(page); // looking at another tab closed the first one, as it does for a person
  await popup.fill('#title', 'Frontend Engineer');
  await popup.fill('#company', 'Maple Example');
  await popup.press('#save');
  await popup.saved();
  const p = await listPage();
  assert.equal(await p.textContent('.title'), 'Frontend Engineer');
  await p.click('.edit'); await p.fill('[name=notes]', 'private note'); await p.click('.editor .primary');
  await p.waitForSelector('.notes:not([hidden])');
  await p.click('.delete'); await p.waitForSelector('#empty:not([hidden])');
  await p.click('#undo'); await p.waitForSelector('.title');
  assert.equal((await saved())[0].notes, 'private note');
  await page.close(); await p.close();
});

test('the same page again shows the saved job instead of adding a second one', async () => {
  const page = await open('/job/1'); const popup = await click(page); await popup.press('#save');
  await popup.saved(); await page.close();
  const again = await open('/job/1/?utm_medium=x'); const second = await click(again);
  assert.equal(await second.text('#heading'), 'Already saved');
  await second.fill('#title', 'Renamed'); await second.press('#save');
  await second.saved();
  assert.deepEqual((await saved()).map((j) => j.title), ['Renamed']);
  await again.close();
});

test('a hostile page stays text and cannot reach the extension', async () => {
  const page = await open('/hostile?x="><script>1</script>');
  const popup = await click(page);
  assert.match(await popup.value('#title'), /^<img src=x onerror=/);
  assert.doesNotMatch(await popup.value('#title'), /\u202E/);
  await popup.press('#save'); await popup.saved();
  const p = await listPage();
  assert.match(await p.textContent('.title'), /^<img src=x/);
  assert.equal(await p.locator('#jobs img, #jobs script').count(), 0);
  assert.equal(await p.evaluate(() => window.OWNED), undefined);
  assert.deepEqual(await page.evaluate(() => window.results), { chromeStorage: false, runtime: false });
  assert.equal(await page.evaluate((x) => window.tryFetch(x), id), 'blocked');
  assert.equal(await page.evaluate((x) => window.tryFrame(x), id), 'blocked');
  await page.close(); await p.close();
});

test('pages that are not job pages are refused', async () => {
  const page = await context.newPage(); await page.goto('chrome://version');
  const popup = await click(page);
  assert.equal(await popup.text('#heading'), 'Nothing to save here');
  assert.ok(!(await popup.shown('#form')));
  await page.close();
});

test('bad input is explained and changes nothing', async () => {
  const page = await open('/job/1'); const popup = await click(page);
  await popup.fill('#url', 'javascript:alert(1)'); await popup.press('#save');
  await popup.until(() => /web pages/.test(document.getElementById('status').textContent));
  await popup.fill('#url', `${site}/job/1`); await popup.fill('#title', '   '); await popup.press('#save');
  await popup.until(() => /title/.test(document.getElementById('status').textContent));
  assert.deepEqual(await saved(), []);
  await page.close();
});

test('the exported file has no notes unless asked', async () => {
  const p = await listPage();
  await p.evaluate((url) => chrome.storage.local.set({ 'pathfinder.saved': { version: 1, jobs: [{ id: crypto.randomUUID(), title: 'A', url, company: '', notes: 'private note', savedAt: new Date().toISOString() }, { broken: 1 }] } }), `${site}/job/1`);
  await p.waitForSelector('.title');
  const take = async () => { const [d] = await Promise.all([p.waitForEvent('download'), p.click('#export-button')]); assert.match(d.suggestedFilename(), /^pathfinder-saved-jobs-\d{4}-\d\d-\d\d\.json$/); return readFileSync(await d.path(), 'utf8'); };
  const plain = await take();
  assert.ok(!plain.includes('private note')); assert.equal(checkEnvelope(JSON.parse(plain)).length, 1);
  await p.check('#notes');
  assert.ok((await take()).includes('private note'));
  await p.close();
});

test('it works with no connection, and never contacted anyone', async () => {
  const page = await open('/job/2');
  await context.setOffline(true);
  const popup = await click(page);
  await popup.press('#save');
  await popup.saved();
  const p = await listPage(); await p.waitForSelector('.title');
  await context.setOffline(false);
  // Online again: the extension's own rules forbid every address except this computer's and the sign-in service's.
  for (const u of [site.replace('127.0.0.1', 'localhost'), 'https://example.com/', 'https://authkit.app/']) assert.equal(await p.evaluate((x) => fetch(x, { mode: 'no-cors' }).then(() => 'reached', () => 'blocked'), u), 'blocked', u);
  assert.equal(await p.textContent('#count'), '1 job, kept in this browser only');
  assert.deepEqual(outside, []);
  await page.close(); await p.close();
});
