// The list, kept in this browser profile only. It is not synced and no website can read it.
import { readJob } from './jobs.js';

export const KEY = 'pathfinder.saved';
const UNREADABLE = 'pathfinder.unreadable';
export const VERSION = 1;

export class NewerData extends Error {
  constructor() { super('This list was made by a newer version. Update the extension to open it.'); }
}

export function createStore(area = chrome.storage.local, locks = navigator.locks) {
  async function read() {
    const data = (await area.get(KEY))[KEY];
    if (data === undefined) return { jobs: [], bad: [] };
    if (data && typeof data === 'object' && Number.isInteger(data.version) && data.version > VERSION) throw new NewerData();
    const rows = Array.isArray(data?.jobs) ? data.jobs : [data];
    const jobs = [], bad = [];
    for (const row of rows) { const job = readJob(row); (job ? jobs : bad).push(job ?? row); }
    return { jobs, bad };
  }
  return {
    list: async () => (await read()).jobs,
    // One change at a time, across every open popup and list page, or two quick saves could lose one.
    change: (edit) => locks.request('pathfinder.saved', async () => {
      const { jobs, bad } = await read();
      const next = edit(jobs);
      if (bad.length) { // never throw away what we could not read
        const kept = (await area.get(UNREADABLE))[UNREADABLE];
        await area.set({ [UNREADABLE]: [...(Array.isArray(kept) ? kept : []), ...bad].slice(-200) });
      }
      await area.set({ [KEY]: { version: VERSION, jobs: next } });
      return next;
    }),
  };
}
