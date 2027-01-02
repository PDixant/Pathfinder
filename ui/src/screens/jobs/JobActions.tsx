import type { Job, JobEdit, Meta } from "../../api";
import { ApplicationStatus, isApplication } from "../../components/ApplicationStatus";
import { External, Icon } from "../../components/bits";
import { BlockedAction } from "../../components/BlockedAction";
import { go } from "../../router";

export function tailoringHelp(missingTex: boolean) {
  return {
    label: missingTex ? "Tailor resume needs your .tex resume" : "Tailor resume needs an active AI",
    reason: missingTex
      ? "Pathfinder tailors your LaTeX resume to each job. Upload it once in Search setup."
      : "Tailor resume needs an active AI. Set one under Settings, Connections.",
    actionLabel: missingTex ? "Add resume" : "Add key",
  };
}

export function StatusSelect({ job, meta, onEdit, reveal = true }: { job: Job; meta?: Meta; onEdit: (c: JobEdit) => void; reveal?: boolean }) {
  return (
    <ApplicationStatus variant="triage" reveal={reveal} title={job.title} status={job.status} choices={meta?.statuses}
      onChange={(status) => onEdit({ status })} />
  );
}

export function OutreachSelect({ job, meta, onEdit, quiet }: { job: Job; meta?: Meta; onEdit: (c: JobEdit) => void; quiet?: boolean }) {
  return (
    <select className={quiet ? `inline-select ${job.outreach ? "" : "is-empty"}` : undefined} value={job.outreach}
      aria-label={`Outreach for ${job.title}`} onChange={(e) => onEdit({ outreach: e.target.value })}>
      <option value="">{quiet ? "None" : "No outreach"}</option>
      {(meta?.outreach ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
    </select>
  );
}

/** The sheet's foot: the one thing to do next, anchored low, and where the application stands. */
/** D2: when you applied, for applications made outside Pathfinder. Follow-ups count from this date. */
function AppliedDate({ job, onEdit }: { job: Job; onEdit: (c: JobEdit) => void }) {
  const value = (job.applied ?? "").slice(0, 10);
  const today = new Date().toISOString().slice(0, 10);
  return (
    <label className="applied-date">
      <span>Applied on</span>
      <input type="date" value={value} max={today} aria-describedby={`applied-hint-${job.key}`}
        onChange={(e) => { if (e.target.value && e.target.value !== value) onEdit({ applied: e.target.value }); }} />
      <span id={`applied-hint-${job.key}`} className="sr-only">Follow-ups count from this date.</span>
    </label>
  );
}

export function JobFoot({ job, meta, onEdit, onConvert, convertBlocked, missingTex }: {
  job: Job; meta?: Meta; onEdit: (c: JobEdit) => void; onConvert: () => void; convertBlocked: boolean; missingTex: boolean;
}) {
  // Phase 2 UX (A3): while a job waits for a decision the footer is the decision only; outreach and the tailored resume
  // belong to preparing an application, so they appear once the job is Interested or later (both stay in the panel body).
  const deciding = job.status === "New" || job.status === "Old";
  return (
    <>
      <External href={job.url} className="button primary" log={{ key: job.key, place: "job details" }}>Open the posting <Icon name="external" /></External>
      <StatusSelect reveal job={job} meta={meta} onEdit={onEdit} />
      {isApplication(job.status, job.applied, job.application_recorded) && job.applied && <AppliedDate job={job} onEdit={onEdit} />}
      {!deciding && <OutreachSelect job={job} meta={meta} onEdit={onEdit} />}
      {!deciding && <BlockedAction
        blocked={convertBlocked}
        className="button small"
        {...tailoringHelp(missingTex)}
        onAction={() => (missingTex ? go("setup") : go("settings", { tab: "connections" }))}
        onClick={onConvert}
      >
        Tailor resume
      </BlockedAction>}
    </>
  );
}
