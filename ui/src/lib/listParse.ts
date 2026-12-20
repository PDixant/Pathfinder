/** A setting's whole value as one CSV line: items split by commas, and an item with a comma, quote or
 *  line break in it wrapped in quotes (its quotes doubled), so it pastes cleanly into a spreadsheet. */
export function asCsv(items: unknown[]) {
  return items.map((item) => {
    const text = String(item ?? "");
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  }).join(", ");
}

function parseCsvLine(line: string): string[] {
  const out: string[] = [];
  let cur = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (quoted) {
      if (ch === '"') {
        if (line[i + 1] === '"') {
          cur += '"';
          i += 1;
        } else quoted = false;
      } else cur += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === "," || ch === "\t") {
      const text = cur.trim();
      if (text) out.push(text);
      cur = "";
    } else cur += ch;
  }
  const text = cur.trim();
  if (text) out.push(text);
  return out;
}

/** Quoted CSV, or one item per line. A spreadsheet column paste is one item per line. */
export function parseListText(raw: string): string[] {
  const text = raw.replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
  if (!text) return [];
  const lines = text.split("\n").map((line) => line.trim()).filter(Boolean);
  const items = lines.length > 1 ? lines.flatMap(parseCsvLine) : parseCsvLine(text);
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of items) {
    const key = item.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(item);
  }
  return out;
}

export function mergeList(current: string[], incoming: string[]): { next: string[]; added: number; already: number } {
  const have = new Set(current.map((item) => item.toLowerCase()));
  const next = [...current];
  let added = 0;
  let already = 0;
  for (const item of incoming) {
    const key = item.toLowerCase();
    if (have.has(key)) {
      already += 1;
      continue;
    }
    have.add(key);
    next.push(item);
    added += 1;
  }
  return { next, added, already };
}

export function pasteCountNote(added: number, already: number) {
  if (!added && !already) return "Nothing new to add.";
  if (!already) return `Added ${added}.`;
  if (!added) return `Added 0, ${already} ${already === 1 ? "was" : "were"} already there.`;
  return `Added ${added}, ${already} ${already === 1 ? "was" : "were"} already there.`;
}

const SITE_LABELS: Record<string, string> = {
  "jobs.ashbyhq.com": "Ashby",
  "greenhouse.io": "Greenhouse",
  "jobs.lever.co": "Lever",
  "apply.workable.com": "Workable",
  "jobs.smartrecruiters.com": "SmartRecruiters",
  "myworkdayjobs.com": "Workday",
  "jobs.gem.com": "Gem",
  "ats.rippling.com": "Rippling",
  "breezy.hr": "Breezy HR",
  "bamboohr.com": "BambooHR",
};

function shortOr(items: string[], noun: string) {
  const kept = items.filter(Boolean);
  if (kept.length <= 2) return kept.join(" or ");
  return `${kept[0]} or ${kept.length - 1} more ${noun}`;
}

/** Readable sentence for a built or pasted search. The exact query stays one click away. */
export function searchSentence(query: string) {
  const text = query.split(/\s+/).filter(Boolean).join(" ");
  const sites = Object.entries(SITE_LABELS)
    .filter(([host]) => text.includes(`site:${host}`))
    .map(([, name]) => name);
  const titles = [...text.matchAll(/intitle:"([^"]+)"/g)].map((m) => m[1]);
  const looseTitles = titles.length ? titles : [...text.matchAll(/intitle:([^\s)]+)/g)].map((m) => m[1]);
  const quoted = [...text.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  const extras = quoted.filter((item) => !looseTitles.includes(item));
  const site = sites.length ? sites.join(" or ") : "Google";
  const titleBit = shortOr(looseTitles, "titles");
  const placeBit = shortOr(extras, "places");
  if (looseTitles.length && extras.length) return `${titleBit} on ${site}, ${placeBit}`;
  if (looseTitles.length) return `${titleBit} on ${site}`;
  if (extras.length) return `${site} jobs mentioning ${placeBit}`;
  if (sites.length) return `${site} jobs`;
  return text || "Google search";
}
