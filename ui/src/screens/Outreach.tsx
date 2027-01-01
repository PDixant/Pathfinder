import { useEffect, useLayoutEffect, useMemo, useRef, useState, type FocusEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type Connection, type Draft, type JobDetailsData, type JobRecruiter, type OutreachCompany, type OutreachData, type Person } from "../api";
import { Confirm, Empty, ErrorNote, External, Icon, SearchInput, Skeleton } from "../components/bits";
import { useClaudeConsent } from "../components/ClaudeConsent";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogPopup, DialogTitle } from "../components/ui/dialog";
import { ago, day, n, plural } from "../format";
import { toast } from "../live";
import { go, useRoute } from "../router";
import { useJobs } from "../queries";

const STAGES: { id: OutreachCompany["stage"]; title: string }[] = [
  { id: "follow_up", title: "Follow-ups due" },
  { id: "to_write", title: "To write" },
  { id: "drafts", title: "Drafts to send" },
  { id: "sent", title: "Waiting for a reply" },
  { id: "replied", title: "Replied" },
];

export const useOutreach = (includeSkipped = false) => useQuery({
  queryKey: ["outreach", includeSkipped ? "skipped" : "open"],
  queryFn: ({ signal }) => api<OutreachData>(includeSkipped ? "outreach?include_skipped=true" : "outreach", { signal }),
});

function outreachHash(includeSkipped: boolean, company?: string) {
  const params = new URLSearchParams();
  if (includeSkipped) params.set("skipped", "1");
  if (company) params.set("c", company);
  const query = params.toString();
  return `#/outreach${query ? `?${query}` : ""}`;
}

export function Outreach({ embedded = false }: { embedded?: boolean }) {
  const route = useRoute();
  const includeSkipped = route.params.get("skipped") === "1";
  const data = useOutreach(includeSkipped);
  const picked = route.params.get("c");
  const [rail, setRail] = useState("");
  const companies = data.data?.companies ?? [];
  const term = rail.trim().toLowerCase();
  const shown = term ? companies.filter((c) => c.company.toLowerCase().includes(term)) : companies;
  const skipped = data.data?.skipped ?? 0;
  const selected = shown.find((c) => c.company === picked) ?? shown.find((c) => c.stage !== "replied") ?? shown[0] ?? null;
  useEffect(() => {
    // Keep the company you're working on selected when the list re-sorts after writing or sending.
    if (selected && selected.company !== picked) {
      history.replaceState(null, "", outreachHash(includeSkipped, selected.company));
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    }
  }, [selected?.company, picked, includeSkipped]); // eslint-disable-line react-hooks/exhaustive-deps
  const showSkipped = () => go("outreach", { ...(includeSkipped ? {} : { skipped: "1" }), ...(picked ? { c: picked } : {}) });
  const hideSkipped = () => go("outreach", picked ? { c: picked } : {});

  return (
    <>
      <header className={embedded ? "page-head is-embedded" : "page-head"}>
        {embedded ? <h2 className="sr-only">Outreach</h2> : <h1>Outreach</h1>}
        {skipped > 0 && (
          <div className="head-actions">
            <button type="button" className="button small" aria-pressed={includeSkipped}
              onClick={includeSkipped ? hideSkipped : showSkipped}>
              {includeSkipped ? `Hide skipped (${n(skipped)})` : `Show skipped (${n(skipped)})`}
            </button>
          </div>
        )}
        <p className="lede">
          Write to a recruiter and an engineering lead at companies in this queue. A company lands here after you
          apply, or after you start outreach from a match. Drafts use your about-me file, your resume and the job.
          You review each one, send it from your own mail app, and mark it sent. Nothing is sent for you.
        </p>
      </header>
      <hr className="character" style={{ marginBottom: 24 }} />
      <ErrorNote error={data.error} onRetry={() => void data.refetch()} />
      {data.data && <Accounts data={data.data} />}
      {!data.data ? !data.error && <Skeleton height={320} style={{ borderRadius: 12 }} /> : !companies.length ? (
        skipped > 0 && !includeSkipped ? (
          <Empty title="Skipped roles are hidden"
            action={<button className="button" onClick={showSkipped}>Show skipped ({n(skipped)})</button>}>
            Roles you marked Skipped stay out of this queue until you show them.
          </Empty>
        ) : (
          <Empty title="Nothing to write yet"
            action={<button className="button primary" onClick={() => go("jobs")}>Open Jobs</button>}>
            Run a check, open a match, then write from that job or mark it Applied. Companies you write to or apply to show up here.
          </Empty>
        )
      ) : (
        <div className="outreach-layout">
          <nav className="outreach-list" aria-label="Companies">
            <SearchInput value={rail} onChange={setRail} label="Find a company" placeholder="Find a company" />
            {!shown.length ? (
              <Empty small title="No companies fit this search"
                action={<button type="button" className="button" onClick={() => setRail("")}>Clear search</button>}>
                Try part of the company name, or clear the search.
              </Empty>
            ) : STAGES.map((s) => {
              const items = shown.filter((c) => c.stage === s.id);
              if (!items.length) return null;
              return (
                <section key={s.id}>
                  <h2 className="eyebrow">{s.title} <span className="num">{items.length}</span></h2>
                  {items.map((c) => (
                    <button key={c.company} className={`outreach-item ${selected?.company === c.company ? "is-on" : ""}`}
                      aria-current={selected?.company === c.company ? "true" : undefined}
                      onClick={() => go("outreach", includeSkipped ? { c: c.company, skipped: "1" } : { c: c.company })}>
                      {c.company}
                      <small>{summaryOf(c)}</small>
                    </button>
                  ))}
                </section>
              );
            })}
          </nav>
          {selected && data.data && <Workspace key={selected.company} c={selected} data={data.data} />}
        </div>
      )}
    </>
  );
}

function summaryOf(c: OutreachCompany) {
  const open = c.drafts.filter((d) => d.status === "draft" || d.status === "opened").length;
  if (c.stage === "drafts") return plural(open, "draft");
  if (c.stage === "follow_up") return `sent ${ago(c.jobs.find((j) => j.outreach_sent)?.outreach_sent)}`;
  if (c.stage === "sent") return `sent ${ago(c.drafts.filter((d) => d.sent).pop()?.sent)}`;
  return plural(c.jobs.length, "job");
}

function Accounts({ data }: { data: OutreachData }) {
  return (
    <div className="accounts">
      <span>{data.hunter.key_set ? `${n(data.hunter.used)} of ${n(data.hunter.limit)} Hunter credits used this month` : "No Hunter key, so finding people is off"}</span>
      <span>{data.writer.key_set ? `Drafts written by ${data.writer.model}` : "No Anthropic key, so drafts come from your Claude agent"}</span>
      {(!data.hunter.key_set || !data.writer.key_set) && (
        <button className="text-button" onClick={() => go("settings", { tab: "keys" })}>Add keys in Settings</button>
      )}
    </div>
  );
}

export function useRefresh() {
  const client = useQueryClient();
  return () => {
    client.invalidateQueries({ queryKey: ["outreach"] });
    client.invalidateQueries({ queryKey: ["jobs"] });
    client.invalidateQueries({ queryKey: ["hunter-credits"] });
    return client.invalidateQueries({ queryKey: ["recruiter"] });
  };
}

/** onError: show the reason yourself, beside the button that failed. Then no note repeats it (inside a dialog a note
 *  can't be reached with the keyboard, and saying it in both places reads it out twice). */
export async function attempt<T>(fn: () => Promise<T>, done?: string, onError?: (reason: string) => void): Promise<T | undefined> {
  try {
    const out = await fn();
    if (done) toast(done, "good");
    return out;
  } catch (e) {
    const reason = e instanceof Error ? e.message : "That didn't go through. Try again.";
    if (onError) onError(reason);
    else toast(reason, "bad");
    return undefined;
  }
}

/** Why the button above didn't work. It stays until the next try, and is read out once. */
export function ActionError({ text }: { text: string | null | undefined }) {
  return text ? <p className="error-note" role="alert"><Icon name="alert" /><span>{text}</span></p> : null;
}

/** Quiet role note. Executives stay readable without a caution badge. */
export function ExecutiveNote() {
  return <span title="Executives at large companies rarely answer job emails">Executive</span>;
}

function Choice({ person, on, onToggle, compact = false }: {
  person: Person; on: boolean; onToggle: (on: boolean) => void; compact?: boolean;
}) {
  return (
    <li>
      <label className={`person-choice ${on ? "is-on bracketed" : ""}`}>
        <input type="checkbox" checked={on} onChange={(e) => onToggle(e.target.checked)} />
        <span className="person">
          <strong>{person.name || person.email}</strong>
          {(person.position || !compact) && <span className="secondary">{person.position || "Role unknown"}</span>}
          {!compact && (
            <span className="person-tags">
              {person.kind && <span>{person.kind}</span>}
              {person.executive && <ExecutiveNote />}
              <span>{[person.email, person.verification].filter(Boolean).join(", ")}</span>
            </span>
          )}
        </span>
      </label>
    </li>
  );
}

/** Recommended (the picks: a recruiter, then an engineering lead) stays open. Everyone else is collapsed. */
function PeoplePicker({ people, suggested, chosen, onToggle }: {
  people: Person[]; suggested: string[]; chosen: string[]; onToggle: (email: string, on: boolean) => void;
}) {
  const picks = new Set(suggested.map((email) => email.toLowerCase()));
  let recommended = people.filter((p) => picks.has(p.email.toLowerCase()));
  let other = people.filter((p) => !picks.has(p.email.toLowerCase()));
  if (!recommended.length) {
    recommended = people.filter((p) => !p.executive && (p.kind === "recruiter" || p.kind === "engineering leader"));
    const keep = new Set(recommended.map((p) => p.email));
    other = people.filter((p) => !keep.has(p.email));
  }
  if (!recommended.length) {
    return (
      <ul className="person-list">
        {people.map((p) => <Choice key={p.email} person={p} on={chosen.includes(p.email)} onToggle={(on) => onToggle(p.email, on)} />)}
      </ul>
    );
  }
  return (
    <>
      <div className="contact-group">
        <h4 className="eyebrow">Recommended <span className="num">{recommended.length}</span></h4>
        <ul className="person-list">
          {recommended.map((p) => <Choice key={p.email} person={p} on={chosen.includes(p.email)} onToggle={(on) => onToggle(p.email, on)} />)}
        </ul>
      </div>
      {other.length > 0 && (
        <details className="other-contacts">
          <summary>Other contacts <span className="num">({other.length})</span></summary>
          <ul className="person-list">
            {other.map((p) => <Choice key={p.email} person={p} on={chosen.includes(p.email)} onToggle={(on) => onToggle(p.email, on)} />)}
          </ul>
        </details>
      )}
      <p className="hint">Picked for you: a recruiter first, then an engineering leader. Executives are left out unless nobody else was found.</p>
    </>
  );
}

function Workspace({ c, data }: { c: OutreachCompany; data: OutreachData }) {
  const jobs = useJobs();
  const refresh = useRefresh();
  const followUp = c.stage === "follow_up";
  const open = c.drafts.filter((d) => d.status === "draft" || d.status === "opened");
  const sent = useMemo(() => c.drafts.filter((d) => d.status === "sent" || d.status === "replied"), [c.drafts]);
  const recipients: Person[] = useMemo(() => {
    if (followUp) {
      const seen = new Set<string>();
      return sent.filter((d) => !d.follow_up && !seen.has(d.to_email) && seen.add(d.to_email)).map((d) => ({
        name: d.to_name, position: d.position, email: d.to_email, kind: d.kind, executive: false, confidence: 0,
        verification: "", linkedin: "",
      }));
    }
    return c.contacts?.people ?? [];
  }, [c, followUp, sent]);
  const [chosen, setChosen] = useState<string[]>([]);
  useEffect(() => setChosen(followUp ? recipients.map((p) => p.email) : c.contacts?.suggested ?? []), [c.company, c.contacts, followUp]); // eslint-disable-line react-hooks/exhaustive-deps
  const [busy, setBusy] = useState("");
  const consent = useClaudeConsent();

  async function findPeople() {
    setBusy("find");
    await attempt(() => send("outreach/contacts", "POST", { company: c.company }));
    setBusy("");
    refresh();
  }
  async function write() {
    if (!(await consent.ensure())) return;
    setBusy("write");
    const made = await attempt(() => send<Draft[]>("outreach/write", "POST", { company: c.company, emails: chosen, follow_up: followUp }));
    setBusy("");
    if (made) toast(`${plural(made.length, "draft")} written. Review ${made.length === 1 ? "it" : "them"} below.`, "good");
    refresh();
  }

  const canWrite = followUp || c.stage === "to_write" || (c.stage === "drafts" && !open.length);
  const { known, jobKey } = useMemo(() => {
    let known = 0;
    let jobKey: string | undefined;
    for (const job of jobs.data ?? []) {
      if (job.company !== c.company) continue;
      jobKey ??= job.key;
      known = Math.max(known, job.connections);
    }
    return { known, jobKey };
  }, [jobs.data, c.company]);
  const people = useQuery({
    queryKey: ["job-details", jobKey],
    queryFn: () => api<JobDetailsData>(`jobs/details?key=${encodeURIComponent(jobKey!)}`),
    enabled: Boolean(jobKey) && known > 0,
  });
  const toggle = (email: string, on: boolean) => setChosen(on ? [...chosen, email] : chosen.filter((x) => x !== email));
  const showPin = canWrite && recipients.length > 0 && data.writer.key_set;
  return (
    <section className="card workspace" aria-labelledby="ws-title">
      {consent.dialog}
      <div className="workspace-main">
      <header className="card-head" style={{ alignItems: "flex-end" }}>
        <h2 id="ws-title">{c.company}</h2>
        {c.stage !== "replied" && sent.length > 0 && (
          <button className="button small" onClick={() => attempt(() => send("outreach/replied", "POST", { company: c.company }), "Marked as replied.").then(refresh)}>
            They replied
          </button>
        )}
      </header>
      <ul className="job-lines">
        {c.jobs.map((j) => (
          <li key={j.key}>
            <External href={j.url} log={{ key: j.key, place: "outreach" }}>{j.title}</External>{" "}
            <span className="quiet">{j.region}{j.applied ? `, applied ${day(j.applied)}` : `, ${j.status}`}{j.outreach ? `, ${j.outreach}` : ""}</span>
          </li>
        ))}
      </ul>
      {(c.skipped ?? 0) > 0 && c.jobs.every((j) => j.status.toLowerCase() !== "skipped") && (
        <p className="hint">{plural(c.skipped ?? 0, "skipped role is", "skipped roles are")} hidden. Show skipped to include {c.skipped === 1 ? "it" : "them"}.</p>
      )}
      {known > 0 && <PeopleYouKnow company={c.company} people={people.data?.people ?? []} count={known} />}
      {jobKey && <OutreachRecruiter jobKey={jobKey} company={c.company} hunter={data.hunter.key_set} />}

      {canWrite && !followUp && (
        <div className="workspace-section contact-pane">
          <h3>Who to write to</h3>
          <div className="contact-scroll">
            {!c.contacts ? (
              <div className="write-row" style={{ marginTop: 0 }}>
                <button className="button" onClick={findPeople} disabled={busy !== "" || !data.hunter.key_set}>
                  {busy === "find" ? "Finding people" : `Find people at ${c.company}`}
                </button>
                <span className="hint">Uses one Hunter credit. The result is kept for 60 days.</span>
              </div>
            ) : recipients.length ? (
              <PeoplePicker people={recipients} suggested={c.contacts.suggested} chosen={chosen} onToggle={toggle} />
            ) : (
              <p className="hint">Hunter found nobody at {c.contacts.domain || c.company}{c.contacts.error ? ` (${c.contacts.error})` : ""}. Try LinkedIn:</p>
            )}
            {recipients.some((p) => p.executive) && (
              <p className="hint">Executives at large companies rarely answer job emails.</p>
            )}
            <p className="linkedin-links">
              {c.linkedin.map((url, i) => <External key={url} href={url}>{i ? "Engineering managers on LinkedIn" : "Recruiters on LinkedIn"}</External>)}
            </p>
          </div>
          {recipients.length > 0 && !data.writer.key_set && <div className="write-row"><NoWriter data={data} /></div>}
        </div>
      )}
      {followUp && (
        <div className="workspace-section contact-pane">
          <h3>Follow up with</h3>
          <div className="contact-scroll">
            <ul className="person-list">
              {recipients.map((p) => (
                <Choice key={p.email} person={p} on={chosen.includes(p.email)} onToggle={(on) => toggle(p.email, on)} compact />
              ))}
            </ul>
          </div>
          {recipients.length > 0 && !data.writer.key_set && <div className="write-row"><NoWriter data={data} /></div>}
        </div>
      )}

      {open.length > 0 && (
        <div className="workspace-section">
          <h3>Drafts</h3>
          {open.map((d, i) => <DraftForm key={d.id} d={d} gmail={data.gmail} first={i === 0} />)}
        </div>
      )}
      {sent.length > 0 && (
        <details className="workspace-section sent-list">
          <summary>Sent ({sent.length})</summary>
          <ul>
            {sent.map((d) => (
              <li key={d.id}>{d.subject} <span className="quiet">to {d.to_name || d.to_email}, {day(d.sent)}{d.status === "replied" ? ", replied" : ""}</span></li>
            ))}
          </ul>
        </details>
      )}
      </div>
      {showPin && (
        <div className="outreach-pin">
          <button className="button primary" onClick={write} disabled={!chosen.length || busy !== ""}>
            {busy === "write" ? "Claude is writing, about 20 seconds" : `Write ${plural(chosen.length, followUp ? "follow-up" : "draft")} with Claude`}
          </button>
        </div>
      )}
    </section>
  );
}

function PeopleYouKnow({ company, people, count }: { company: string; people: Connection[]; count: number }) {
  return (
    <section className="known-note" aria-labelledby="known-title">
      <h3 id="known-title">People you know</h3>
      <p>You know {plural(count, "person", "people")} at {company} on LinkedIn. A referral usually beats a cold email.</p>
      {people.length > 0 && (
        <ul className="rows">
          {people.map((p) => (
            <li key={p.url || `${p.first}-${p.last}`}>
              <External href={p.url}>{[p.first, p.last].filter(Boolean).join(" ") || "Open profile"}</External>
              {p.position && <span className="quiet"> {p.position}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function OutreachRecruiter({ jobKey, company, hunter }: { jobKey: string; company: string; hunter: boolean }) {
  const refresh = useRefresh();
  const rec = useQuery({
    queryKey: ["recruiter", jobKey],
    queryFn: () => api<JobRecruiter>(`jobs/recruiter?key=${encodeURIComponent(jobKey)}`),
  });
  const [site, setSite] = useState(rec.data?.domain ?? "");
  const [name, setName] = useState("");
  const [position, setPosition] = useState("");
  const [email, setEmail] = useState("");
  const [adding, setAdding] = useState(false);
  useEffect(() => { if (rec.data?.domain) setSite(rec.data.domain); }, [rec.data?.domain]);
  const data = rec.data;
  if (!data) return null;
  const copyEmail = (address: string) => navigator.clipboard.writeText(address)
    .then(() => toast(`${address} copied.`, "good"), () => toast(`Copying didn't work. The address is ${address}`, "bad"));
  return (
    <section className="workspace-section" aria-labelledby="recruiter-actions">
      <h3 id="recruiter-actions">Recruiter</h3>
      <p className="hint">
        {data.domain ? <>Their website: <strong>{data.domain}</strong>.</> : `Pathfinder doesn't know ${company}'s website yet.`}
      </p>
      <div className="write-row">
        <label className="field-stack">Website
          <input value={site} onChange={(e) => setSite(e.target.value)} placeholder="acme.com" spellCheck={false} />
        </label>
        <button type="button" className="button small" disabled={!site.trim()}
          onClick={() => attempt(() => send("jobs/recruiter/website", "POST", { key: jobKey, website: site.trim() }), "Website saved.").then(refresh)}>
          Save website
        </button>
        {hunter && data.contacts && data.domain && data.contacts.domain !== data.domain && (
          <button type="button" className="text-button"
            onClick={() => attempt(() => send("outreach/contacts", "POST", { company }), "Asked Hunter again.").then(refresh)}>
            Ask Hunter again with this website (1 credit)
          </button>
        )}
      </div>
      {data.people.filter((p) => p.source === "you" && p.verification === "not checked").map((p) => (
        <p key={p.email} className="hint">
          {p.name}: {p.email}{" "}
          {hunter && <button type="button" className="text-button"
            onClick={() => attempt(() => send("jobs/recruiter/check", "POST", { key: jobKey, email: p.email }), "Checked.").then(refresh)}>
            Check it (half a credit)
          </button>}
          {" "}
          <button type="button" className="text-button" onClick={() => copyEmail(p.email)}>Copy email</button>
        </p>
      ))}
      {data.people.filter((p) => p.source !== "you").slice(0, 4).map((p) => (
        <p key={p.email} className="hint">
          {p.name}: {p.email}{" "}
          <button type="button" className="text-button" onClick={() => copyEmail(p.email)}>Copy email</button>
        </p>
      ))}
      {!adding ? (
        <p className="hint">Found someone yourself? <button type="button" className="text-button" onClick={() => setAdding(true)}>Work out their email from their name</button></p>
      ) : (
        <form className="add-person" onSubmit={(e) => {
          e.preventDefault();
          attempt(() => send("jobs/recruiter/person", "POST", { key: jobKey, name, position, email }), "Added.").then(() => {
            setAdding(false); setName(""); setPosition(""); setEmail(""); refresh();
          });
        }}>
          <h3>Someone you found</h3>
          <div className="add-person-fields">
            <label className="field-stack">Name<input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" /></label>
            <label className="field-stack">Job title (optional)<input value={position} onChange={(e) => setPosition(e.target.value)} autoComplete="off" /></label>
            <label className="field-stack">Email<input value={email} onChange={(e) => setEmail(e.target.value)} type="email" autoComplete="off" spellCheck={false} /></label>
          </div>
          <div className="write-row">
            <button className="button small" disabled={!name.trim() || !email.trim()}>Add {name.trim().split(" ")[0] || "them"}</button>
            <button type="button" className="text-button" onClick={() => setAdding(false)}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}

function NoWriter({ data }: { data: OutreachData }) {
  const refresh = useRefresh();
  return (
    <div>
      <p className="hint">
        Add an Anthropic key in Settings to write drafts here. Or make a packet for your Claude agent, then load the
        emails.json it writes.
      </p>
      <div className="form-actions" style={{ marginTop: 16 }}>
        <button className="button" onClick={() => attempt(() => send<{ folder: string }>("outreach/packet", "POST")).then((r) => r && toast(`Packet ready in ${r.folder}. Give your Claude agent its INSTRUCTIONS.md.`, "good"))}>
          Make a packet
        </button>
        {data.packets.filter((p) => p.has_emails).slice(0, 3).map((p) => (
          <button key={p.folder} className="text-button" onClick={() => attempt(() => send("outreach/import", "POST", { folder: p.folder }), `Loaded drafts from ${p.name}.`).then(refresh)}>
            Load {p.name}
          </button>
        ))}
      </div>
    </div>
  );
}

export function DraftForm({ d, gmail, first }: { d: Draft; gmail: boolean; first: boolean }) {
  const client = useQueryClient();
  const refresh = useRefresh();
  type DraftText = Pick<Draft, "subject" | "body">;
  const [edit, setEdit] = useState<Partial<Record<keyof DraftText, { value: string }>>>({});
  const [saveError, setSaveError] = useState<string | null>(null);
  const [actError, setActError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [askSent, setAskSent] = useState(false);
  const acting = useRef(false);
  const saved = useRef<DraftText>(d);
  const queued = useRef<{ input: DraftText; done: Promise<void> } | null>(null);
  const subject = edit.subject?.value ?? d.subject;
  const body = edit.body?.value ?? d.body;
  const sameText = (a: DraftText, b: DraftText) => a.subject === b.subject && a.body === b.body;
  useLayoutEffect(() => { saved.current = { subject: d.subject, body: d.body }; }, [d.subject, d.body]);

  function save() {
    const input = { subject, body };
    const previous = queued.current;
    if (previous && sameText(input, previous.input)) return previous.done;
    const done = (previous?.done.catch(() => undefined) ?? Promise.resolve()).then(async () => {
      if (!sameText(input, saved.current)) {
        const fresh = await send<Draft>(`outreach/drafts/${d.id}`, "PATCH", input);
        await client.cancelQueries({ queryKey: ["outreach"] });
        saved.current = { subject: fresh.subject, body: fresh.body };
        client.setQueriesData<OutreachData>({ queryKey: ["outreach"] }, (data) => data && ({
          ...data, companies: data.companies.map((c) => ({
            ...c, drafts: c.drafts.map((draft) => draft.id === d.id ? fresh : draft),
          })),
        }));
      }
      setEdit((current) => ({
        subject: current.subject === edit.subject ? undefined : current.subject,
        body: current.body === edit.body ? undefined : current.body,
      }));
      setSaveError(null);
    }).catch((e) => {
      setSaveError(e instanceof Error ? e.message : "The draft wasn't saved. Try again.");
      throw e;
    }).finally(() => { if (queued.current?.done === done) queued.current = null; });
    queued.current = { input, done };
    return done;
  }
  function blur(e: FocusEvent) {
    // A handoff click saves once and can report failure before issuing its POST.
    if (!(e.relatedTarget instanceof HTMLElement && e.relatedTarget.dataset.draftHandoff === String(d.id))) {
      void save().catch(() => undefined);
    }
  }
  async function act(path: string, done: string) {
    if (acting.current) return;
    acting.current = true;
    setBusy(true);
    setActError(null);
    try {
      await save();
      if (await attempt(() => send(`outreach/drafts/${d.id}/${path}`, "POST"), done, setActError)) {
        refresh();
        if (path === "open" || path === "gmail") setAskSent(true);
      }
    } catch {
      // Keep the draft and the failed edit in the form. Nothing was handed off.
    } finally {
      acting.current = false;
      setBusy(false);
    }
  }
  const copy = (text: string, what: string) => navigator.clipboard?.writeText(text).then(() => toast(`${what} copied.`, "good"));
  return (
    <article className="draft" aria-label={`Draft to ${d.to_name || d.to_email}`}>
      <div className="draft-body">
      <p className="draft-to">
        To <strong>{d.to_name || d.to_email}</strong> <span className="quiet">&lt;{d.to_email}&gt;{d.position ? `, ${d.position}` : ""}</span>
        {d.follow_up ? <span className="badge">Follow-up</span> : d.status === "opened" ? <span className="badge info">Opened in mail</span> : null}
      </p>
      <label className="field-stack">Subject<input value={subject} readOnly={busy}
        onChange={(e) => { const value = e.target.value; setEdit((current) => ({ ...current, subject: { value } })); }} onBlur={blur} /></label>
      <label className="field-stack">Email
        <textarea value={body} readOnly={busy} rows={Math.min(16, Math.max(7, body.split("\n").length + 2))}
          onChange={(e) => { const value = e.target.value; setEdit((current) => ({ ...current, body: { value } })); }} onBlur={blur} />
      </label>
      {saveError && <p className="error-note" role="alert">Draft not saved. {saveError}</p>}
      <p className="hint">
        {n(body.trim().split(/\s+/).length)} words.{d.attach ? ` Attaches ${d.attach.split("/").pop()}; check it's attached before you send.` : ""}
      </p>
      {d.linkedin_note && (
        <p className="linkedin-note"><span className="quiet">LinkedIn note:</span> {d.linkedin_note}{" "}
          <button className="text-button" onClick={() => copy(d.linkedin_note, "LinkedIn note")}>Copy</button></p>
      )}
      </div>
      <div className="form-actions">
        <button className={first ? "button primary" : "button"} disabled={busy} data-draft-handoff={d.id}
          onClick={() => act("open", "Opened in your mail app as a draft.")}>Open in mail app <Icon name="external" /></button>
        {gmail && <button className="button" disabled={busy} data-draft-handoff={d.id}
          onClick={() => act("gmail", "Saved to Gmail Drafts.")}>Gmail draft</button>}
        <button className="button" onClick={() => copy(`Subject: ${subject}\n\n${body}`, "Email")}>Copy</button>
        <button className="button" disabled={busy} data-draft-handoff={d.id}
          onClick={() => act("sent", "Marked sent. A follow-up is suggested if there's no reply.")}>I sent it</button>
        <Confirm label="Delete" disabled={busy} question={`Delete this draft to ${d.to_name || d.to_email}? You can't undo this.`} yes="Delete draft"
          onYes={() => { setActError(null); void attempt(() => send(`outreach/drafts/${d.id}`, "DELETE"), "Draft deleted.", setActError).then(refresh); }} />
      </div>
      <ActionError text={actError} />
      <Dialog open={askSent} onOpenChange={setAskSent}>
        <DialogPopup>
          <DialogHeader>
            <DialogTitle>Did you send it?</DialogTitle>
            <DialogDescription>
              Your mail app opened with the draft to {d.to_name || d.to_email}. Pathfinder cannot see your mail, so tell it when you send.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <button type="button" className="button" onClick={() => setAskSent(false)}>Not yet</button>
            <button type="button" className="button primary" disabled={busy} onClick={() => { setAskSent(false); void act("sent", "Marked sent. A follow-up is suggested if there's no reply."); }}>I sent it</button>
          </DialogFooter>
        </DialogPopup>
      </Dialog>
    </article>
  );
}
