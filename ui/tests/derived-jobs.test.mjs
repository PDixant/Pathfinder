import test from "node:test";
import assert from "node:assert/strict";
import { foundGroups } from "../src/format.ts";
import { countedGroups } from "../src/screens/jobs/match-filters.ts";
import { matchingFollowUps, matchesSearch, searchWords } from "../src/screens/applications/search.ts";

test("group totals include off-page rows and cost one scan plus visible lookups", () => {
  const all = Array.from({ length: 1000 }, (_, key) => ({ key, group: key % 4 }));
  let calls = 0;
  const headers = countedGroups(all, row => { calls++; return row.group; }, (id, count) => ({ id, count }));
  const page = all.slice(20, 40).reverse();
  for (const row of page) assert.deepEqual(headers(row), { id: row.group, count: 250 });
  assert.equal(calls, all.length + page.length);
  assert.equal(headers(all[0]), headers(all[4]));
  const filtered = countedGroups(page, row => row.group, (id, count) => ({ id, count }));
  assert.deepEqual(filtered(all[0]), { id: 0, count: 5 });
  assert.equal(countedGroups([], row => row.group, assert.fail)(all[0]), null);
});

test("grouping takes one local day snapshot and handles run tolerance and invalid dates", () => {
  const now = new Date(2026, 2, 9, 0, 5).getTime();
  const classify = foundGroups(null, now);
  assert.equal(classify(new Date(2026, 2, 9, 0, 1).toISOString()), "today");
  assert.equal(classify(new Date(2026, 2, 8, 0, 1).toISOString()), "yesterday");
  assert.equal(classify(new Date(now - 7 * 86400000).toISOString()), "week");
  assert.equal(classify(new Date(now - 7 * 86400000 - 1).toISOString()), "older");
  for (const date of [null, undefined, "", "invalid"]) assert.equal(classify(date), "older");
  const run = foundGroups(new Date(now).toISOString(), now);
  assert.equal(run(new Date(now - 1000).toISOString()), "run");
  assert.equal(run(new Date(now - 1001).toISOString()), "today");
});

test("stage search is explicit and row text is only constructed once", () => {
  let reads = 0;
  const job = { get title() { reads++; return "Data Engineer"; }, company: "Maple", stack: ["C++"], locations: null };
  assert.equal(matchesSearch(job, false, searchWords(" ")), true);
  assert.equal(reads, 0);
  assert.equal(matchesSearch(job, false, searchWords(" C++   engineer MAPLE")), true);
  assert.equal(reads, 1);
  assert.equal(matchesSearch(job, false, ["new"]), false);
  assert.equal(matchesSearch(job, true, ["new"]), true);
});

test("follow-up search keeps row order and does not infer stage or search the stack", () => {
  const a = { title: "Developer", company: "Maple", stack: ["Ruby"] };
  const b = { title: "Developer", company: "Maple Labs", region: "Quebec", status: "Offer" };
  const rows = [b, a];
  assert.equal(matchingFollowUps(rows, "  "), rows);
  assert.deepEqual(matchingFollowUps(rows, "dev Maple"), rows);
  assert.deepEqual(matchingFollowUps(rows, "Quebec offer"), [b]);
  assert.deepEqual(matchingFollowUps(rows, "new"), []);
  assert.deepEqual(matchingFollowUps(rows, "ruby"), []);
});
