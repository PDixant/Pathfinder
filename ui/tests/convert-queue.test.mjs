import test from "node:test";
import assert from "node:assert/strict";
import { newConversions } from "../src/convert-queue.ts";

test("active, waiting and repeated selections consume no extra requests", () => {
  const waiting = new Set(["b"]);
  const first = { key: "c", title: "first" };
  const jobs = [{ key: "a" }, first, { key: "b" }, { key: "c" }, { key: "d" }];
  const fresh = newConversions(jobs, "a", waiting);
  assert.deepEqual(fresh, [first, jobs[4]]);
  assert.equal(fresh[0], first);
  assert.deepEqual([...waiting], ["b"]);
  assert.deepEqual(newConversions(jobs, null, new Set()), [jobs[0], first, jobs[2], jobs[4]]);
});

test("a large selection makes one waiting lookup per candidate", () => {
  const jobs = Array.from({ length: 10000 }, (_, i) => ({ key: String(i) }));
  let probes = 0;
  const waiting = { has(key) { probes++; return Number(key) % 2 === 0; } };
  assert.equal(newConversions(jobs, null, waiting).length, 5000);
  assert.equal(probes, jobs.length);
});
