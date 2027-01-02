import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { LIMITS, addJob, changeJob, cleanText, cleanUrl, findSame, makeJob, readJob, sameJobKey } from '../lib/jobs.js';
import { createStore, KEY, NewerData } from '../lib/store.js';
import { checkEnvelope, makeEnvelope } from '../lib/destinations.js';

const here = new URL('../', import.meta.url);
const read = (name) => readFileSync(new URL(name, here), 'utf8');
const job = (n = 1, extra = {}) => makeJob({ title: `Job ${n}`, url: `https://jobs.example.test/${n}`, ...extra });

function memory(start = {}) { // like chrome.storage: copies in, copies out, and not instant
  let data = structuredClone(start);
  const wait = () => new Promise((r) => setTimeout(r, 1));
  return { get: async (k) => { await wait(); return k in data ? { [k]: structuredClone(data[k]) } : {}; }, set: async (v) => { await wait(); data = { ...data, ...structuredClone(v) }; }, all: () => data };
}
function lockManager() { let last = Promise.resolve(); return { request: (_, fn) => (last = last.catch(() => {}).then(fn)) }; }

test('only ordinary web addresses are kept', () => {
  for (const bad of ['', 'javascript:alert(1)', ' JaVaScRiPt:alert(1)', 'data:text/html,<script>', 'file:///etc/passwd', 'chrome://settings', 'chrome-extension://abc/list.html', 'about:blank', 'blob:https://x/1', 'ftp://x/y', 'not a url', 'https://', `https://x.test/${'a'.repeat(9000)}`, `https://x.test/${'a'.repeat(3000)}`, null, 5, {}])
    assert.throws(() => cleanUrl(bad), undefined, String(bad).slice(0, 40));
  assert.equal(cleanUrl('https://user:secret@jobs.example.test/1?gh_jid=7&utm_source=x&token=abc&email=me@x.test#apply'), 'https://jobs.example.test/1?gh_jid=7');
  assert.equal(cleanUrl('https://jobs.example.test/#/job/9'), 'https://jobs.example.test/#/job/9');
});

test('the same job is found again, a different one is not', () => {
  const same = ['https://www.example.test/jobs/1/', 'http://example.test/jobs/1?utm_campaign=y', 'https://example.test/jobs/1#top', 'https://EXAMPLE.test/jobs/1'];
  assert.equal(new Set(same.map(sameJobKey)).size, 1);
  assert.notEqual(sameJobKey('https://a.test/j?id=1'), sameJobKey('https://a.test/j?id=2'));
  assert.equal(sameJobKey('https://a.test/j?b=2&a=1'), sameJobKey('https://a.test/j?a=1&b=2'));
  assert.equal(findSame([job(1)], 'javascript:x'), null);
});

test('text loses control and direction characters and has a limit', () => {
  assert.equal(cleanText('  Engineer\u202Egnp.exe\u0000 \n II ', 300), 'Engineer gnp.exe II');
  assert.equal([...cleanText('😀'.repeat(400), 300)].length, 300);
  assert.equal(cleanText({ toString: () => 'x' }, 10), '');
  assert.throws(() => makeJob({ title: ' \u200B ', url: 'https://a.test' }), /title/);
});

test('add, change and limits', () => {
  const list = addJob([], job(1));
  assert.throws(() => addJob(list, job(1)), /already/);
  assert.throws(() => addJob(Array.from({ length: LIMITS.jobs }, (_, i) => job(i + 10)), job(1)), /full/);
  const two = addJob(list, job(2));
  assert.throws(() => changeJob(two, two[0].id, { url: 'https://jobs.example.test/1' }), /Another/);
  assert.throws(() => changeJob(two, two[0].id, { url: 'javascript:1' }));
  assert.throws(() => changeJob(two, 'gone', {}), /no longer/);
  const changed = changeJob(two, two[0].id, { title: 'New', id: 'evil', savedAt: 'evil' });
  assert.deepEqual([changed[0].title, changed[0].id, changed[0].savedAt], ['New', two[0].id, two[0].savedAt]);
});

test('stored data is checked like any other input', () => {
  const good = job(1);
  assert.deepEqual(readJob(good), good);
  for (const bad of [null, [], 'x', {}, { ...good, id: '<img>' }, { ...good, url: 'javascript:1' }, { ...good, savedAt: 'never' }, { ...good, title: '' }]) assert.equal(readJob(bad), null);
  assert.equal('extra' in readJob({ ...good, extra: 1, __proto__: { x: 1 } }), false);
});

test('unreadable rows are set aside, not lost, and newer data is not touched', async () => {
  const area = memory({ [KEY]: { version: 1, jobs: [job(1), { broken: true }] } });
  const store = createStore(area, lockManager());
  assert.equal((await store.list()).length, 1);
  await store.change((l) => addJob(l, job(2)));
  assert.equal(area.all()[KEY].jobs.length, 2);
  assert.deepEqual(area.all()['pathfinder.unreadable'], [{ broken: true }]);
  const newer = memory({ [KEY]: { version: 2, items: ['x'] } });
  await assert.rejects(createStore(newer, lockManager()).change((l) => l), NewerData);
  assert.deepEqual(newer.all(), { [KEY]: { version: 2, items: ['x'] } });
});

test('thirty saves at the same moment all survive', async () => {
  const area = memory(), locks = lockManager();
  await Promise.all(Array.from({ length: 30 }, (_, i) => createStore(area, locks).change((l) => addJob(l, job(i)))));
  assert.equal(area.all()[KEY].jobs.length, 30);
});

test('a failed change leaves the list as it was', async () => {
  const area = memory({ [KEY]: { version: 1, jobs: [job(1)] } });
  await assert.rejects(createStore(area, lockManager()).change((l) => addJob(l, job(1))));
  assert.equal(area.all()[KEY].jobs.length, 1);
});

test('the export leaves notes out unless asked, and checks itself', () => {
  const list = [job(1, { notes: 'private thought' })];
  const plain = makeEnvelope(list);
  assert.equal(plain.includes_notes, false);
  assert.ok(!JSON.stringify(plain).includes('private thought') && !('notes' in plain.jobs[0]));
  assert.equal(checkEnvelope(makeEnvelope(list, { includeNotes: true }))[0].notes, 'private thought');
  const bad = [(e) => { e.extra = 1; }, (e) => { e.version = 2; }, (e) => { e.format = 'x'; }, (e) => { e.jobs = {}; }, (e) => { e.jobs[0].url = 'javascript:1'; }, (e) => { e.jobs[0].notes = 'hidden'; }, (e) => { e.jobs[0].token = 'x'; }, (e) => { e.jobs = Array(2001).fill(e.jobs[0]); }];
  for (const spoil of bad) { const e = structuredClone(plain); spoil(e); assert.throws(() => checkEnvelope(e), undefined, String(spoil)); }
  for (const e of [null, [], 'x', 5]) assert.throws(() => checkEnvelope(e));
});

test('the manifest asks for as little as possible', () => {
  const m = JSON.parse(read('manifest.json'));
  assert.deepEqual(m.permissions, ['activeTab', 'storage']);
  assert.deepEqual(m.optional_permissions, ['identity'], 'asked for only when an account is connected');
  assert.deepEqual(m.optional_host_permissions, ['http://127.0.0.1/*', 'https://*.authkit.app/*']);
  for (const key of ['host_permissions', 'content_scripts', 'background', 'externally_connectable', 'web_accessible_resources', 'chrome_url_overrides', 'update_url'])
    assert.equal(key in m, false, key);
  assert.match(m.content_security_policy.extension_pages, /default-src 'none'; script-src 'self'/);
  assert.match(m.content_security_policy.extension_pages, /connect-src http:\/\/127\.0\.0\.1:\* https:\/\/\*\.authkit\.app;/);
});

test('no code from elsewhere, no HTML from pages, and one file that connects', () => {
  const files = ['popup.js', 'list.js', 'popup.html', 'list.html', 'style.css', ...readdirSync(new URL('lib/', here)).map((f) => `lib/${f}`)];
  for (const f of files) {
    const text = read(f);
    assert.equal(/\bfetch\(/.test(text), f === 'lib/account.js', `${f}: only the account file may connect`);
    assert.doesNotMatch(text, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|executeScript/, f);
    assert.doesNotMatch(text, /(src|href|import|url\()\s*=?\s*["'(]?\s*(https?:)?\/\//, f);
    assert.doesNotMatch(text, /<script(?![^>]*src=")|\son\w+=["']/, f);
  }
});

// ---- the optional account, with a pretend service
const { createAccount, serviceUrl, AccountProblem } = await import('../lib/account.js');
function world({ allow = true, change = {} } = {}) {
  const w = { data: {}, asked: [], jobs: [], n: 0, good: null, renew: null, revoked: [], granted: null, answers: {}, down: false };
  w.area = { get: async (k) => (k in w.data ? { [k]: structuredClone(w.data[k]) } : {}), set: async (v) => { Object.assign(w.data, structuredClone(v)); }, remove: async (k) => { delete w.data[k]; } };
  let line = Promise.resolve();
  w.locks = { request: (_, fn) => { const next = line.then(fn, fn); line = next.catch(() => {}); return next; } };
  const issuer = 'http://127.0.0.1:9100', reply = (status, body) => ({ status, json: async () => body });
  const tokens = () => { w.n += 1; w.good = `access-${w.n}`; w.renew = `renew-${w.n}`; return reply(200, { access_token: w.good, refresh_token: w.renew, expires_in: 900 }); };
  w.web = async (url, o = {}) => {
    if (w.down) throw new TypeError('network');
    assert.equal(o.redirect, 'error'); assert.equal(o.credentials, 'omit');
    w.asked.push(url);
    const f = Object.fromEntries(new URLSearchParams(typeof o.body === 'string' && !o.body.startsWith('{') ? o.body : ''));
    if (url.endsWith('openid-configuration')) return reply(200, { issuer, authorization_endpoint: `${issuer}/auth`, token_endpoint: `${issuer}/token`, revocation_endpoint: `${issuer}/revoke`, ...change });
    if (url.endsWith('/revoke')) { w.revoked.push(f.token); return reply(200, {}); }
    if (url.endsWith('/token')) {
      if (f.grant_type === 'refresh_token') return f.refresh_token === w.renew ? tokens() : reply(400, { error: 'invalid_grant' });
      return f.code === 'good' && f.code_verifier.length >= 43 && !('client_secret' in f) ? tokens() : reply(400, { error: 'invalid_grant' });
    }
    if (o.headers.Authorization !== `Bearer ${w.good}`) return reply(401, {});
    if (w.answers.inbox) return w.answers.inbox;
    w.jobs.push(JSON.parse(o.body));
    return reply(201, { new: true });
  };
  w.browser = {
    permissions: { request: async (p) => { w.granted = p; return allow; }, remove: async () => { w.granted = null; } },
    identity: { getRedirectURL: () => 'https://abc.chromiumapp.org/', launchWebAuthFlow: async ({ url }) => { w.page = new URL(url); return w.back?.(w.page) ?? `https://abc.chromiumapp.org/?code=good&state=${w.page.searchParams.get('state')}&iss=${encodeURIComponent(issuer)}`; } },
  };
  w.account = createAccount(w);
  return w;
}

test('nothing connects until the person asks', async () => {
  const w = world();
  assert.equal(await w.account.connected(), false);
  await assert.rejects(w.account.send(job(1)), /Not connected/);
  assert.deepEqual([w.asked, w.granted], [[], null]);
});

test('connecting asks for exactly the services in use, and sends only an address and a title', async () => {
  const w = world();
  await w.account.connect();
  assert.deepEqual(w.granted, { permissions: ['identity'], origins: ['http://127.0.0.1/*'] });
  const q = w.page.searchParams;
  assert.equal(q.get('code_challenge_method'), 'S256'); assert.equal(q.get('resource'), 'https://api.pathfinder.test'); assert.ok(q.get('state').length >= 32);
  const one = job(1, { company: 'Secret Co', notes: 'private thought' });
  await w.account.send(one);
  assert.deepEqual(w.jobs, [{ url: one.url, title: one.title }]);
  assert.ok((await w.account.sent()).has(one.id));
});

test('answers that do not belong to this sign-in are refused', async () => {
  for (const back of [(u) => 'https://abc.chromiumapp.org/?code=good&state=other', (u) => `https://evil.example/?code=good&state=${u.searchParams.get('state')}`, (u) => `https://abc.chromiumapp.org/?state=${u.searchParams.get('state')}`,
    (u) => `https://abc.chromiumapp.org/?code=good&state=${u.searchParams.get('state')}&iss=https%3A%2F%2Fevil.example`]) {
    const w = world(); w.back = back;
    await assert.rejects(w.account.connect(), AccountProblem, String(back));
    assert.equal(await w.account.connected(), false);
  }
  await assert.rejects(world({ allow: false }).account.connect(), /not allowed/);
  for (const change of [{ issuer: 'https://evil.example' }, { token_endpoint: 'https://evil.example/token' }, { authorization_endpoint: 'http://127.0.0.1:1/auth' }]) await assert.rejects(world({ change }).account.connect(), /not set up/);
});

test('ten jobs at once share one renewal', async () => {
  const w = world();
  await w.account.connect();
  w.data['pathfinder.account'].until = 0;
  await Promise.all([...Array(10)].map((_, i) => w.account.send(job(i + 1))));
  assert.equal(w.n, 2); assert.equal(w.jobs.length, 10); assert.equal((await w.account.sent()).size, 10);
});

test('a refusal or an outage keeps the job here and says so', async () => {
  const w = world();
  await w.account.connect();
  for (const [code, says] of [['not_in_plan', /does not include/], ['no_account', /Sign in to Pathfinder/], ['<img>', /still in your list/]]) {
    w.answers.inbox = { status: 403, json: async () => ({ code }) };
    await assert.rejects(w.account.send(job(1)), says);
  }
  w.down = true;
  await assert.rejects(w.account.send(job(1)), /Couldn’t reach/);
  assert.equal((await w.account.sent()).size, 0); assert.ok(await w.account.connected(), 'being offline does not disconnect');
});

test('a sign-in that ended elsewhere, and disconnecting', async () => {
  const w = world();
  await w.account.connect();
  w.good = w.renew = 'changed';
  await assert.rejects(w.account.send(job(1)), /Connect your account again/);
  assert.equal(await w.account.connected(), false);
  await w.account.connect(); w.down = true;
  await w.account.disconnect();
  assert.deepEqual([w.data, w.granted], [{}, null], 'also when offline');
});

test('only known kinds of addresses', () => {
  assert.equal(serviceUrl(' https://calm-otter-12.authkit.app/ '), 'https://calm-otter-12.authkit.app');
  for (const bad of ['https://evil.example', 'https://authkit.app.evil.example', 'http://x.authkit.app', 'https://u:p@x.authkit.app', 'http://127.0.0.1:8080/?a=1', 'http://10.0.0.1', 'javascript:1', '']) assert.throws(() => serviceUrl(bad), AccountProblem, bad);
});

test('a staging copy reaches one account service and one sign-in service', async () => {
  const { mkdtemp, readFile: read, rm: remove, readdir } = await import('node:fs/promises');
  const { tmpdir } = await import('node:os');
  const path = await import('node:path');
  const { make } = await import('../staging.mjs');
  const out = await mkdtemp(path.join(tmpdir(), 'pf-ext-'));
  const good = { api: 'https://account.example.com', issuer: 'https://made-up.authkit.app', client: 'client_madeup1' };
  try {
    const m = await make(out, good);
    assert.deepEqual(m.optional_host_permissions, ['https://account.example.com/*', 'https://made-up.authkit.app/*']);
    assert.match(m.content_security_policy.extension_pages, /connect-src https:\/\/account\.example\.com https:\/\/made-up\.authkit\.app;/);
    assert.ok(!JSON.stringify(m).includes('127.0.0.1') && !(await readdir(out)).includes('tests'));
    assert.equal(m.key, JSON.parse(await read(new URL('../manifest.json', import.meta.url), 'utf8')).key);
    const made = await import(pathToFileURL(path.join(out, 'lib', 'account.js')).href);
    assert.equal(made.serviceUrl(made.DEFAULTS.api), good.api);
    for (const bad of ['https://other.example.com', 'https://account.example.com.evil.test', 'https://x.account.example.com']) assert.throws(() => made.serviceUrl(bad));
    const here = await import('../lib/account.js');
    assert.throws(() => here.serviceUrl(good.api), 'the ordinary copy knows no hosted service');
    for (const bad of [{ api: 'http://account.example.com' }, { api: 'https://u:p@account.example.com' }, { api: 'https://account.example.com/x' }, { issuer: 'https://evil.test' }, { client: 'sk' + '_test_madeup' }]) await assert.rejects(make(out, { ...good, ...bad }));
  } finally { await remove(out, { recursive: true, force: true }); }
});
