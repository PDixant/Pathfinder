// What a saved job is, and how anything becomes one. No browser features here, so all of it can be tested in Node.

export const LIMITS = { title: 300, company: 160, notes: 2000, url: 2000, jobs: 2000 };

// Added by newsletters and ads. Leaving them in would save the same job twice.
const TRACKING = /^(utm_\w+|gclid|fbclid|msclkid|mc_cid|mc_eid|igshid|trk|trackingid|refid)$/i;
// Private codes that some links carry. A saved list or an exported file is the wrong place for them.
const PRIVATE = /^(access_?token|auth_?token|id_?token|token|session_?id|session|sid|password|otp|email)$/i;

export class BadInput extends Error {}

// Control and direction characters can make a title look like something it is not.
export function cleanText(value, max) {
  if (typeof value !== 'string') return '';
  const text = value.replace(/[\u0000-\u0008\u000B-\u001F\u007F-\u009F\u200B-\u200F\u202A-\u202E\u2060-\u2069\uFEFF]/g, ' ');
  const flat = max === LIMITS.notes ? text.trim() : text.replace(/\s+/g, ' ').trim();
  return [...flat].slice(0, max).join('');
}

// Returns the address to keep, or throws. Only ordinary web pages.
export function cleanUrl(value) {
  if (typeof value !== 'string' || value.length > 8000) throw new BadInput('This address is too long to save.');
  let url;
  try { url = new URL(value.trim()); } catch { throw new BadInput('This is not a web address.'); }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') throw new BadInput('Only web pages can be saved.');
  if (!url.hostname) throw new BadInput('This is not a web address.');
  url.username = url.password = '';
  for (const name of [...url.searchParams.keys()]) if (TRACKING.test(name) || PRIVATE.test(name)) url.searchParams.delete(name);
  if (!/^#(\/|!)/.test(url.hash)) url.hash = ''; // some job sites keep the job after "#/"
  if (url.href.length > LIMITS.url) throw new BadInput('This address is too long to save.');
  return url.href;
}

// Two addresses with the same key are the same job page.
export function sameJobKey(href) {
  const url = new URL(cleanUrl(href));
  const query = [...url.searchParams].map(([k, v]) => `${k}=${v}`).sort().join('&');
  return `${url.hostname.replace(/^www\./, '')}${url.port ? `:${url.port}` : ''}${url.pathname.replace(/\/+$/, '')}?${query}${url.hash}`;
}

export function makeJob({ title, url, company = '', notes = '' }, now = new Date(), id = crypto.randomUUID()) {
  const job = { id, title: cleanText(title, LIMITS.title), url: cleanUrl(url), company: cleanText(company, LIMITS.company), notes: cleanText(notes, LIMITS.notes), savedAt: now.toISOString() };
  if (!job.title) throw new BadInput('Give the job a title.');
  return job;
}

// Storage and files are input too. Returns a clean copy, or null when it is not a saved job.
export function readJob(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const at = new Date(value.savedAt);
  if (typeof value.id !== 'string' || !/^[0-9a-f-]{36}$/i.test(value.id) || Number.isNaN(at.getTime())) return null;
  try { return makeJob(value, at, value.id); } catch { return null; }
}

export function findSame(jobs, url) {
  let key;
  try { key = sameJobKey(url); } catch { return null; }
  return jobs.find((job) => sameJobKey(job.url) === key) ?? null;
}

export function addJob(jobs, job) {
  if (findSame(jobs, job.url)) throw new BadInput('This job is already in your list.');
  if (jobs.length >= LIMITS.jobs) throw new BadInput(`The list is full (${LIMITS.jobs} jobs). Export it, then delete some.`);
  return [job, ...jobs];
}

export function changeJob(jobs, id, change) {
  const old = jobs.find((job) => job.id === id);
  if (!old) throw new BadInput('This job is no longer in your list.');
  const next = makeJob({ ...old, ...change }, new Date(old.savedAt), id);
  const same = findSame(jobs.filter((job) => job.id !== id), next.url);
  if (same) throw new BadInput('Another saved job has this address.');
  return jobs.map((job) => (job.id === id ? next : job));
}
