// The saved list. Every value from a page is set as text, never as HTML.
import { BadInput, changeJob, findSame, LIMITS } from './lib/jobs.js';
import { createStore, KEY, NewerData } from './lib/store.js';
import { file, makeEnvelope } from './lib/destinations.js';
import { AccountProblem, createAccount, DEFAULTS } from './lib/account.js';

const $ = (id) => document.getElementById(id);
const store = createStore();
const account = createAccount();
let removed = null;
let editing = null;

const say = (text, kind = '') => { $('status').textContent = text; $('status').dataset.kind = kind; };
const explain = (error) => say([BadInput, NewerData, AccountProblem].some((kind) => error instanceof kind) ? error.message : 'That did not work. Nothing was changed.', 'problem');

function row(job) {
  const li = $('row').content.firstElementChild.cloneNode(true);
  const at = (selector) => li.querySelector(selector);
  li.dataset.id = job.id;
  at('.title').textContent = job.title;
  at('.title').href = job.url; // checked: only http and https get this far
  at('.where').textContent = [job.company, new URL(job.url).hostname, new Date(job.savedAt).toLocaleDateString(undefined, { dateStyle: 'medium' })].filter(Boolean).join(' · ');
  at('.notes').textContent = job.notes;
  at('.notes').hidden = !job.notes;
  at('.edit').setAttribute('aria-label', `Edit ${job.title}`);
  at('.delete').setAttribute('aria-label', `Delete ${job.title}`);
  const form = at('.editor');
  const open = (yes) => { editing = yes ? job.id : null; form.hidden = !yes; at('.actions').hidden = yes; if (yes) form.elements.title.focus(); else at('.edit').focus(); };
  for (const name of ['title', 'company', 'url', 'notes']) form.elements[name].value = job[name];
  at('.edit').onclick = () => open(true);
  at('.cancel').onclick = () => { form.reset(); for (const name of ['title', 'company', 'url', 'notes']) form.elements[name].value = job[name]; open(false); };
  form.onsubmit = async (event) => {
    event.preventDefault();
    try {
      const values = Object.fromEntries(['title', 'company', 'url', 'notes'].map((name) => [name, form.elements[name].value]));
      const jobs = await store.change((list) => changeJob(list, job.id, values));
      editing = null;
      show(jobs);
      say('Changes saved.', 'done');
      document.querySelector(`[data-id="${job.id}"] .edit`)?.focus();
    } catch (error) { explain(error); }
  };
  at('.delete').onclick = async () => {
    try {
      const jobs = await store.change((list) => list.filter((other) => other.id !== job.id));
      removed = job;
      show(jobs);
      say(`Deleted “${job.title}”.`);
      $('undo').hidden = false;
      $('undo').focus();
    } catch (error) { explain(error); }
  };
  return li;
}

function show(jobs) {
  $('jobs').replaceChildren(...jobs.map(row));
  $('count').textContent = jobs.length === 1 ? '1 job' : `${jobs.length} jobs`;
  $('count').hidden = $('export').hidden = !jobs.length;
  $('empty').hidden = jobs.length > 0;
  showAccount(jobs).catch(explain);
}

// ---- the optional account
async function showAccount(jobs) {
  const on = await account.connected(), sent = await account.sent();
  const waiting = jobs.filter((job) => !sent.has(job.id));
  if (jobs.length) $('count').textContent += on ? '' : ', kept in this browser only';
  $('connect').hidden = $('service').hidden = on;
  $('disconnect').hidden = !on;
  $('send-all').hidden = !on || !waiting.length;
  $('send-all').textContent = waiting.length === 1 ? 'Send 1 job' : `Send ${waiting.length} jobs`;
  $('account-about').hidden = on;
}
for (const name of ['api', 'issuer', 'client']) $(`service-${name}`).value = DEFAULTS[name];
$('connect').onclick = async () => {
  try {
    await account.connect(Object.fromEntries(['api', 'issuer', 'client'].map((name) => [name, $(`service-${name}`).value])));
    say('Connected. Jobs you save from now on go to your account too.', 'done');
  } catch (error) { explain(error); }
  show(await store.list());
};
$('disconnect').onclick = async () => {
  await account.disconnect();
  show(await store.list());
  say('Disconnected. Your list is still here.', 'done');
};
$('send-all').onclick = async () => {
  const jobs = await store.list(), sent = await account.sent();
  let done = 0;
  $('send-all').disabled = true;
  try {
    for (const job of jobs.filter((other) => !sent.has(other.id))) { await account.send(job); done += 1; }
    say(done === 1 ? 'Sent 1 job.' : `Sent ${done} jobs.`, 'done');
  } catch (error) { explain(error); if (done) $('status').textContent = `Sent ${done}. ${$('status').textContent}`; }
  $('send-all').disabled = false;
  show(jobs);
};

$('undo').onclick = async () => {
  const job = removed;
  try {
    const jobs = await store.change((list) => {
      if (findSame(list, job.url)) throw new BadInput('You already saved this job again.');
      if (list.length >= LIMITS.jobs) throw new BadInput('The list is full.');
      return [...list, job].sort((a, b) => b.savedAt.localeCompare(a.savedAt));
    });
    show(jobs);
    say('Put back.', 'done');
  } catch (error) { explain(error); }
  removed = null;
  $('undo').hidden = true;
};

$('export-button').onclick = async () => {
  try {
    const jobs = await store.list();
    await file.send(makeEnvelope(jobs, { includeNotes: $('notes').checked }));
    say(`Exported ${jobs.length === 1 ? '1 job' : `${jobs.length} jobs`}${$('notes').checked ? ' with your notes' : ', without notes'}.`, 'done');
  } catch (error) { explain(error); }
};

// A save in the popup shows up here, unless someone is in the middle of editing.
chrome.storage.onChanged.addListener((changes, area) => { if (area === 'local' && changes[KEY] && !editing) store.list().then(show, explain); });
store.list().then(show, (error) => { $('count').hidden = true; explain(error); });
