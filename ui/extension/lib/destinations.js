// Where a list can go. Today: a file the person saves. Nothing here opens a connection.
//
// Later, a "desktop" destination (native messaging) can be added with the same shape:
//   { id, label, send(envelope) -> Promise<{ accepted: string[] }> }
// Each must be chosen by the person, ask for its own optional permission then, and receive only a checked envelope.
import { LIMITS, readJob } from './jobs.js';

export const FORMAT = 'pathfinder-saved-jobs';
export const FORMAT_VERSION = 1;

export function makeEnvelope(jobs, { includeNotes = false, now = new Date() } = {}) {
  return {
    format: FORMAT, version: FORMAT_VERSION, exported_at: now.toISOString(), includes_notes: includeNotes,
    jobs: jobs.map(({ id, title, url, company, savedAt, notes }) => ({ id, title, url, company, saved_at: savedAt, ...(includeNotes ? { notes } : {}) })),
  };
}

// What a receiver should do before it believes a file or message. Unknown fields are refused, not ignored.
export function checkEnvelope(value) {
  const only = (object, names) => object && typeof object === 'object' && !Array.isArray(object) && Object.keys(object).every((k) => names.includes(k));
  if (!only(value, ['format', 'version', 'exported_at', 'includes_notes', 'jobs'])) throw new Error('not a saved jobs file');
  if (value.format !== FORMAT || value.version !== FORMAT_VERSION) throw new Error('unknown format or version');
  if (typeof value.includes_notes !== 'boolean' || !Array.isArray(value.jobs) || value.jobs.length > LIMITS.jobs) throw new Error('bad list');
  const names = ['id', 'title', 'url', 'company', 'saved_at', ...(value.includes_notes ? ['notes'] : [])];
  return value.jobs.map((row) => {
    const job = only(row, names) ? readJob({ ...row, savedAt: row.saved_at }) : null;
    if (!job) throw new Error('bad job');
    return job;
  });
}

export const file = {
  id: 'file', label: 'A file on this computer',
  async send(envelope, doc = document) {
    checkEnvelope(envelope);
    const link = doc.createElement('a');
    link.href = URL.createObjectURL(new Blob([JSON.stringify(envelope, null, 2)], { type: 'application/json' }));
    link.download = `pathfinder-saved-jobs-${envelope.exported_at.slice(0, 10)}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
    return { accepted: envelope.jobs.map((job) => job.id) };
  },
};
