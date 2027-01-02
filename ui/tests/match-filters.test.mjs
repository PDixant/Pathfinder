import test from "node:test";
import assert from "node:assert/strict";
import { updatePicks, regionFilter, hashFilters, matchQuality, NO_FILTERS, postedWithin } from "../src/screens/jobs/match-filters.ts";

test("unrelated links leave saved filters alone", () => {
  assert.equal(hashFilters(new URLSearchParams("tab=list&q="), NO_FILTERS), null);
});

test("a deep link widens visibility and preserves unrelated preferences", () => {
  const saved = { ...NO_FILTERS, regions: ["CA"], found: "recent", scoreMin: 0, posted: "week" };
  const link = new URLSearchParams("region=US&opened=1&q=C%2B%2B&found=any&posted=invalid");
  assert.deepEqual(hashFilters(link, saved), {
    ...saved, regions: ["US"], opened: true, text: "C++", closed: true, repeats: true, found: "",
  });
  assert.deepEqual(saved.regions, ["CA"]);
  assert.equal(saved.found, "recent");
});

test("posting windows include the boundary and allow a day for date-only listings", () => {
  const now = Date.parse("2026-12-24T00:00:00Z");
  assert.equal(postedWithin("2026-12-23T00:00:00Z", "day", now), true);
  assert.equal(postedWithin("2026-12-22T23:59:59Z", "day", now), false);
  assert.equal(postedWithin("2026-12-23", "day", new Date(2026, 11, 24, 23).getTime()), true);
  assert.equal(postedWithin(null, "week", now), false);
  assert.equal(postedWithin("unknown", "week", now), false);
  assert.equal(postedWithin(null, "", now), true);
});

test("score bands include their lower cutoffs", () => {
  assert.deepEqual([null, 1.49, 1.5, 4.5, 7].map(matchQuality), ["Weak", "Weak", "Fair", "Good", "Strong"]);
});

test("indexed region filtering preserves explicit and grouped nominations", () => {
  const rows = ["Toronto", "Ottawa", "Nominated", "", "Other places"];
  for (let mask = 0; mask < 32; mask++) {
    const regions = rows.filter((_, i) => mask & (1 << i));
    const keep = regionFilter(regions);
    for (const region of rows) {
      const place = !region || region === "Nominated" ? "Other places" : region;
      assert.equal(keep(region), !regions.length || regions.includes(region) || regions.includes(place));
    }
  }
});

test("row and page picks preserve off-page selections, order and previous snapshots", () => {
  const selected = new Set(["hidden", "b", "a"]);
  assert.deepEqual(updatePicks(selected, ["a", "b", "d", "c", "d"], true), ["hidden", "b", "a", "d", "c"]);
  assert.deepEqual(updatePicks(selected, ["a", "b", "d", "c", "d"], false), ["hidden"]);
  assert.deepEqual(updatePicks(selected, ["b"], false), ["hidden", "a"]);
  assert.deepEqual(updatePicks(selected, [], true), [...selected]);
  assert.deepEqual([...selected], ["hidden", "b", "a"]);
});
