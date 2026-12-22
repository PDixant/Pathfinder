import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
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
  for (const key of ['host_permissions', 'optional_host_permissions', 'optional_permissions', 'content_scripts', 'background', 'externally_connectable', 'web_accessible_resources', 'chrome_url_overrides', 'update_url', 'key'])
    assert.equal(key in m, false, key);
  assert.match(m.content_security_policy.extension_pages, /default-src 'none'; script-src 'self'/);
});

test('no code from elsewhere, no HTML from pages, no connections', () => {
  const files = ['popup.js', 'list.js', 'popup.html', 'list.html', 'style.css', ...readdirSync(new URL('lib/', here)).map((f) => `lib/${f}`)];
  for (const f of files) {
    const text = read(f);
    assert.doesNotMatch(text, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|executeScript/, f);
    assert.doesNotMatch(text, /(src|href|import|url\()\s*=?\s*["'(]?\s*(https?:)?\/\//, f);
    assert.doesNotMatch(text, /<script(?![^>]*src=")|\son\w+=["']/, f);
  }
});
