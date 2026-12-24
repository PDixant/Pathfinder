// Opening this popup is the click that lets us see one thing: the title and address of the tab in front.
// Nothing is read from inside the page, and nothing is saved until "Save job" is pressed.
import { BadInput, addJob, changeJob, cleanText, cleanUrl, findSame, makeJob, LIMITS } from './lib/jobs.js';
import { createStore, NewerData } from './lib/store.js';
import { AccountProblem, createAccount } from './lib/account.js';

const $ = (id) => document.getElementById(id);
const store = createStore();
const account = createAccount();
let existing = null;

const say = (text, kind = '') => { $('status').textContent = text; $('status').dataset.kind = kind; };
const explain = (error) => say([BadInput, NewerData, AccountProblem].some((kind) => error instanceof kind) ? error.message : 'That did not work. Nothing was changed.', 'problem');

async function start() {
  const jobs = await store.list();
  if (jobs.length) $('open-list').textContent = `See saved jobs (${jobs.length})`;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  let address;
  try { address = cleanUrl(tab?.url ?? ''); } catch {
    $('heading').textContent = 'Nothing to save here';
    return say('Open a job page on the web, then press the Pathfinder button again.');
  }
  existing = findSame(jobs, address);
  $('title').value = existing?.title ?? cleanText(tab.title, LIMITS.title);
  $('company').value = existing?.company ?? '';
  $('url').value = existing?.url ?? address;
  $('url-note').hidden = [...new URL(address).searchParams].length === [...new URL(tab.url).searchParams].length;
  if (existing) {
    $('heading').textContent = 'Already saved';
    $('save').textContent = 'Save changes';
    say(`You saved this on ${new Date(existing.savedAt).toLocaleDateString(undefined, { dateStyle: 'medium' })}.`);
  }
  $('form').hidden = false;
  $('title').focus();
  $('title').select();
}

$('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const values = { title: $('title').value, company: $('company').value, url: $('url').value };
  $('save').disabled = true;
  try {
    const job = existing ? null : makeJob(values);
    const jobs = await store.change((list) => (existing ? changeJob(list, existing.id, values) : addJob(list, job)));
    existing ??= job;
    $('heading').textContent = 'Saved';
    $('save').textContent = 'Save changes';
    $('open-list').textContent = `See saved jobs (${jobs.length})`;
    if (await account.connected()) {  // the list here comes first, so nothing is lost if this fails
      say('It is in your list. Sending it to your account…');
      await account.send(existing = jobs.find((other) => other.id === existing.id));
      say('It is in your list, and waiting for Pathfinder on your computer.', 'done');
    } else say('It is in your list, in this browser only.', 'done');
  } catch (error) { explain(error); }
  $('save').disabled = false;
});
$('title').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); $('form').requestSubmit(); } });

start().catch(explain);
