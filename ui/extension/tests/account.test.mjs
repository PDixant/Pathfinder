// Connecting an account in a real Chromium, with real windows, storage and rules of the browser.
// Chrome's own permission question cannot be answered by a test, so this uses a copy that already has the two optional permissions.
//   PF_ACCOUNT_API, PF_ACCOUNT_ISSUER: use a running local service instead of the pretend one here.
import test, { after, before } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createServer } from 'node:http';
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const { chromium } = createRequire(process.env.PF_PLAYWRIGHT ?? import.meta.url)('playwright');
const root = mkdtempSync(join(tmpdir(), 'pf-ext-account-')), EXT = join(root, 'extension');
const real = process.env.PF_ACCOUNT_API ? { api: process.env.PF_ACCOUNT_API, issuer: process.env.PF_ACCOUNT_ISSUER } : null;
let context, server, id, service, seen = [], refuse = null;

before(async () => {
  cpSync(fileURLToPath(new URL('../', import.meta.url)), EXT, { recursive: true, filter: (f) => !/node_modules|tests$/.test(f) });
  const m = JSON.parse(readFileSync(join(EXT, 'manifest.json')));
  m.permissions.push(...m.optional_permissions); m.host_permissions = m.optional_host_permissions;
  delete m.optional_permissions; delete m.optional_host_permissions;
  writeFileSync(join(EXT, 'manifest.json'), JSON.stringify(m));
  const codes = new Map();
  server = createServer(async (req, res) => {
    const u = new URL(req.url, `http://${req.headers.host}`); let body = ''; for await (const part of req) body += part;
    const json = (status, value) => { res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(value)); };
    const f = new URLSearchParams(body);
    if (u.pathname.endsWith('openid-configuration')) return json(200, { issuer: u.origin, authorization_endpoint: `${u.origin}/auth`, token_endpoint: `${u.origin}/token`, revocation_endpoint: `${u.origin}/revoke` });
    if (u.pathname === '/auth') {
      codes.set('c1', [u.searchParams.get('code_challenge'), u.searchParams.get('redirect_uri')]);
      res.writeHead(303, { location: `${u.searchParams.get('redirect_uri')}?code=c1&state=${u.searchParams.get('state')}&iss=${encodeURIComponent(u.origin)}` }); return res.end();
    }
    if (u.pathname === '/token') {
      const [challenge, back] = codes.get(f.get('code')) ?? [];
      const good = challenge === createHash('sha256').update(f.get('code_verifier') ?? '').digest('base64url') && back === f.get('redirect_uri');
      return good ? json(200, { access_token: 'access', refresh_token: 'renew', expires_in: 900 }) : json(400, { error: 'invalid_grant' });
    }
    if (u.pathname === '/v1/inbox') { if (refuse) return json(403, { code: refuse }); seen.push([req.headers.authorization, JSON.parse(body)]); return json(201, { new: true }); }
    json(200, {});
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const here = `http://127.0.0.1:${server.address().port}`;
  service = real ?? { api: here, issuer: here };
  context = await chromium.launchPersistentContext(join(root, 'profile'), {
    executablePath: process.env.PF_CHROME, headless: false,
    args: ['--headless=new', '--no-sandbox', `--disable-extensions-except=${EXT}`, `--load-extension=${EXT}`], ignoreDefaultArgs: ['--disable-extensions'],
  });
  const cdp = await context.browser().newBrowserCDPSession();
  id = (await cdp.send('Extensions.getExtensions')).extensions.find((e) => e.path.replace(/\/$/, '') === EXT).id;
});
after(async () => { await context?.close(); server?.close(); rmSync(root, { recursive: true, force: true }); });

test('connect, send, be refused, disconnect', async () => {
  assert.ok(readFileSync(new URL('../README.md', import.meta.url), 'utf8').includes(`https://${id}.chromiumapp.org/`), 'the README names the return address that is really used');
  const p = await context.newPage();
  await p.goto(`chrome-extension://${id}/list.html`);
  const add = (n) => p.evaluate(async ([title, url]) => {
    const { createStore } = await import('./lib/store.js'), { addJob, makeJob } = await import('./lib/jobs.js');
    await createStore().change((list) => addJob(list, makeJob({ title, url, company: 'Secret Co', notes: 'private thought' })));
  }, [`Job ${n}`, `https://jobs.example.com/${Date.now()}-${n}`]);
  await add(1);
  await p.waitForSelector('.title');
  await p.click('#service summary');
  await p.fill('#service-api', service.api); await p.fill('#service-issuer', service.issuer);
  const window = real ? context.waitForEvent('page', { timeout: 20_000 }) : null;
  await p.click('#connect');
  if (real) { // the sign-in page of the local service
    const w = await window; w.on('dialog', (d) => d.accept());
    await w.fill('[name=login]', process.env.PF_ACCOUNT_WHO); await w.fill('[name=password]', 'x'); await w.click('button[type=submit]');
    await w.waitForTimeout(700); await w.click('button[type=submit]').catch(() => {});
  }
  await p.waitForFunction(() => document.getElementById('status').textContent !== '', null, { timeout: 20_000 });
  assert.match(await p.textContent('#status'), /^Connected/);
  await p.waitForSelector('#send-all:not([hidden])');
  await p.click('#send-all');
  await p.waitForFunction(() => !/^Connected/.test(document.getElementById('status').textContent));
  assert.equal(await p.textContent('#status'), 'Sent 1 job.');
  if (!real) {
    assert.equal(seen.length, 1); assert.equal(seen[0][0], 'Bearer access'); assert.deepEqual(Object.keys(seen[0][1]).sort(), ['title', 'url']);
    refuse = 'not_in_plan';
    await add(2);
    await p.waitForSelector('#send-all:not([hidden])');
    await p.click('#send-all');
    await p.waitForFunction(() => /does not include/.test(document.getElementById('status').textContent));
    assert.equal(await p.locator('.title').count(), 2, 'both jobs are still here');
  }
  await p.click('#disconnect');
  await p.waitForFunction(() => /^Disconnected/.test(document.getElementById('status').textContent));
  assert.deepEqual(Object.keys(await p.evaluate(() => chrome.storage.local.get())), ['pathfinder.saved'], 'no key stays behind');
  await p.close();
});
