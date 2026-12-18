import type { Job, Pay, Verdict } from "../api";
import { Icon } from "./bits";

const VERDICT: Record<Verdict, { label: string; tone: string }> = {
  APPLY: { label: "Apply", tone: "good" },
  STRETCH: { label: "Stretch", tone: "warn" },
  SKIP: { label: "Skip", tone: "bad" },
};

/** Claude's verdict as the row's one badge, with the score beside it in tabular figures. */
export function FitBadge({ fit, score = true }: { fit: Job["fit"]; score?: boolean }) {
  if (!fit) return <span className="quiet">Not scored</span>;
  const v = VERDICT[fit.verdict] ?? VERDICT.STRETCH;
  return (
    <span className="fit-cell" title={fit.summary}>
      <span className={`badge ${v.tone}`}>{v.label}</span>
      {score && <span className="num">{fit.score}</span>}
    </span>
  );
}

export const verdictWord = (v: Verdict | undefined) => (v ? VERDICT[v]?.label : "");

const short = (x: number) => (x >= 1000 ? `${Math.round(x / 1000)}k` : String(x));

/** "$135k–$165k". The currency and "a year" or "an hour" go on the line below. */
export function payRange(pay: Pay | null | undefined): string {
  if (!pay) return "";
  return pay.min === pay.max ? `$${short(pay.min)}` : `$${short(pay.min)}–$${short(pay.max)}`;
}
export const payUnit = (pay: Pay) => `${pay.currency} ${pay.period === "hour" ? "an hour" : "a year"}`;
export function payText(pay: Pay | null | undefined): string {
  return pay ? `${payRange(pay)} ${payUnit(pay)}` : "";
}

const WORKPLACE: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", "on-site": "On-site" };

/** Small facts read from the posting, as one quiet line under the title. Warnings carry an icon. */
export function Flags({ job }: { job: Job }) {
  const plain: string[] = [];
  const good: string[] = [];
  const warn: { text: string; title?: string }[] = [];
  if (job.level === "Senior/Lead") plain.push("Senior/Lead");
  if (job.workplace) plain.push(WORKPLACE[job.workplace]);
  if (job.connections) good.push(`${job.connections} ${job.connections === 1 ? "person" : "people"} you know`);
  if (job.years) {
    if (job.years_over) warn.push({ text: `Asks ${job.years}+ yrs`, title: "More years of experience than you set in Settings" });
    else plain.push(`${job.years}+ yrs`);
  }
  for (const a of job.work_auth ?? []) warn.push({ text: a.label });
  if (job.relocation) good.push("Relocation help");
  if (job.reposted) plain.push("Reposted");
  if (job.long_open) plain.push(`Open ${job.open_days} days`);
  if (job.tailored) good.push("Resume tailored");
  if (job.copies) plain.push(`Posted ${job.copies + 1} times`);
  if (job.opened && job.status === "New") plain.push(job.opened > 1 ? `Opened ${job.opened} times` : "Opened");
  if (!plain.length && !good.length && !warn.length) return null;
  return (
    <span className="flags-line">
      {warn.map((w) => <span key={w.text} className="warn" title={w.title}><Icon name="alert" size={13} />{w.text}</span>)}
      {[...plain, ...good].length > 0 && <span>{[...plain, ...good].join(" · ")}</span>}
    </span>
  );
}

export const WORKPLACES = WORKPLACE;

// The score is a sum of points (about -5 to 14 in practice). It's shown out of 100, with the words at
// even marks: 75 and up is strong, 60 good, 40 fair.
const SCALE: [points: number, shown: number][] = [[-5, 0], [1.5, 40], [4.5, 60], [7, 75], [14, 100]];

/** The match score out of 100. Higher points never show as a lower score. */
export function outOf100(points: number): number {
  if (points <= SCALE[0][0]) return 0;
  for (let i = 1; i < SCALE.length; i++) {
    const [from, a] = SCALE[i - 1], [to, b] = SCALE[i];
    // rounded down, so a score just short of a mark doesn't show as having reached it
    if (points < to) return Math.floor(a + ((points - from) / (to - from)) * (b - a));
  }
  return 100;
}

/** How well a job fits: strong, good, fair or weak, from its points. */
export function matchWord(score: number): { label: string; tone: string } {
  if (score >= 7) return { label: "Strong", tone: "positive" };
  if (score >= 4.5) return { label: "Good", tone: "info" };
  if (score >= 1.5) return { label: "Fair", tone: "" };
  return { label: "Weak", tone: "quiet" };
}

/** The match column: the word, and the biggest reason under it. */
export function MatchCell({ job }: { job: Job }) {
  if (!job.rank) return null;
  const { label, tone } = matchWord(job.rank.score);
  const top = job.rank.reasons[0];
  return (
    <span className="cell-stack match-cell" title={`${outOf100(job.rank.score)} out of 100, from these points:\n` + job.rank.reasons.map(([t, p]) => `${p > 0 ? "+" : ""}${p}  ${t}`).join("\n")}>
      <span className={`match-word ${tone}`}>{label} <span className="num">{outOf100(job.rank.score)}</span></span>
      {top && <span className="cell-sub">{top[0].split(/\s+/).slice(0, 3).join(" ")}</span>}
    </span>
  );
}

/** Every reason for the score, biggest first, so the ranking can be checked and tuned. */
export function MatchReasons({ job }: { job: Job }) {
  if (!job.rank || !job.rank.reasons.length) return null;
  const { label } = matchWord(job.rank.score);
  return (
    <div className="match-reasons">
      <span className="eyebrow">How it ranks: {label.toLowerCase()} match, {outOf100(job.rank.score)} out of 100</span>
      <ul>
        {job.rank.reasons.map(([text, pts]) => (
          <li key={text}><span className={`num ${pts > 0 ? "up" : "down"}`}>{pts > 0 ? "+" : "−"}{Math.abs(pts)}</span> {text}</li>
        ))}
      </ul>
    </div>
  );
}
