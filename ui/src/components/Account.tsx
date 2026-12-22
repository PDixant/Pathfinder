import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type Job } from "../api";
import { APP_NAME } from "../brand";
import { toast } from "../live";
import { ErrorNote } from "./bits";
import { Button } from "./ui/button";

type Included = { feature: string; included: boolean; limit: number | null; used: number; resets_at: string | null };
type AccountInfo = {
  available: boolean; signing_in?: boolean; signed_in?: boolean; problem?: string; keeps?: boolean;
  profile?: { display_name: string; email: string | null; plan: string; plan_source: string; plan_ends_at: string | null; features: Included[] };
  options?: { product: string; kind: string }[];
};

/** Nothing about accounts shows unless this copy has an account service (jobwatcher/account.py). */
export const useAccount = () => useQuery({
  queryKey: ["account"], queryFn: () => api<AccountInfo>("account"), staleTime: 60_000, retry: false, refetchOnWindowFocus: true,
  refetchInterval: (q) => (q.state.data?.signing_in ? 1500 : false),
});

const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { dateStyle: "long" });
const FEATURES: Record<string, string> = { "lab.summary": "Posting summaries", "lab.notify": "Notices" };

export function AccountPanel() {
  const client = useQueryClient();
  const account = useAccount();
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const a = account.data;
  useEffect(() => { if (!a?.signed_in) setSure(false); }, [a?.signed_in]);
  if (!a?.available) return null;
  async function act(path: string, body: object = {}, done = "") {
    setBusy(true);
    try {
      await send(`account/${path}`, "POST", body);
      if (done) toast(done, "good");
    } catch (error) {
      toast(error instanceof Error ? error.message : "That didn't work.", "bad");
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["account"] });
    }
  }
  async function copyData() {
    try {
      await navigator.clipboard.writeText(JSON.stringify(await api("account/export"), null, 2));
      toast("Copied everything the account service stores about you.", "good");
    } catch (error) {
      toast(error instanceof Error ? error.message : "Couldn't copy it.", "bad");
    }
  }
  const p = a.profile;
  return (
    <section className="card settings-section" aria-labelledby="sec-account">
      <h2 id="sec-account">Account</h2>
      <p className="hint section-lead">Optional. {APP_NAME} finds and tracks jobs without an account, and your jobs, resume and keys stay on this computer.</p>
      <ErrorNote error={account.error} />
      {a.problem && <p role="status">{a.problem}</p>}
      {a.signing_in ? (
        <>
          <p role="status">Finish signing in in your browser.</p>
          <div className="card-foot"><Button type="button" variant="outline" onClick={() => act("cancel")}>Cancel</Button></div>
        </>
      ) : !a.signed_in ? (
        <>
          <div className="card-foot"><Button type="button" onClick={() => act("sign-in")} disabled={busy}>Sign in</Button></div>
          <p className="hint" style={{ marginTop: 16 }}>Opens your browser. {a.keeps ? "This computer's password store keeps you signed in."
            : "This computer has no password store, so you'll sign in again each time you open the app."}</p>
        </>
      ) : p && (
        <>
          <dl className="facts">
            <div><dt>Signed in as</dt><dd>{p.display_name || p.email || "you"}{p.display_name && p.email && <span className="quiet"> ({p.email})</span>}</dd></div>
            {p.features.filter((f) => f.included).map((f) => (
              <div key={f.feature}><dt>{FEATURES[f.feature] ?? f.feature}</dt>
                <dd>{f.limit == null ? "Included" : `${Math.max(0, f.limit - f.used)} of ${f.limit} left`}
                  {f.limit != null && f.resets_at && <span className="quiet"> until {day(f.resets_at)}</span>}</dd></div>
            ))}
            {p.plan_ends_at && <div><dt>{p.plan_source === "subscription" ? "Current period ends" : "Ends"}</dt><dd>{day(p.plan_ends_at)}</dd></div>}
          </dl>
          <div className="card-foot">
            {p.plan_source === "" && (a.options ?? []).map((o) => (
              <Button key={o.product} type="button" onClick={() => act("buy", { product: o.product })} disabled={busy}>
                {o.kind === "subscription" ? "See the subscription" : "See the one-time pass"}
              </Button>
            ))}
            {p.plan_source === "subscription" && <Button type="button" variant="outline" onClick={() => act("manage")} disabled={busy}>Manage subscription</Button>}
            <Button type="button" variant="outline" onClick={() => act("sign-out", {}, "Signed out.")} disabled={busy}>Sign out</Button>
          </div>
          {p.plan_source === "" && (a.options ?? []).length > 0 && <p className="hint">Opens the payment page in your browser. It shows the price before you pay.</p>}
          <details style={{ marginTop: 24 }}>
            <summary>Your data and other computers</summary>
            <div className="card-foot">
              <Button type="button" variant="outline" size="sm" onClick={copyData}>Copy my account data</Button>
              <Button type="button" variant="outline" size="sm" onClick={() => act("sign-out", { everywhere: true }, "Signed out everywhere.")} disabled={busy}>Sign out everywhere</Button>
              <Button type="button" variant={sure ? "destructive" : "outline"} size="sm" onClick={() => (sure ? act("delete", { sure: true }, "Account deleted.") : setSure(true))} disabled={busy}>
                {sure ? "Yes, delete my account" : "Delete account"}
              </Button>
            </div>
            {sure && <p className="hint" role="status" style={{ marginTop: 12 }}>This deletes the account and what it includes. It can't be undone. Your jobs and settings on this computer stay.</p>}
          </details>
        </>
      )}
    </section>
  );
}

/** Under a posting's description, only for people whose account includes it. Asking sends that posting's text, nothing else. */
export function PostingSummary({ job }: { job: Job }) {
  const client = useQueryClient();
  const account = useAccount();
  const [made, setMade] = useState<{ key: string; text: string }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  useEffect(() => setError(undefined), [job.key]);
  const f = account.data?.profile?.features.find((x) => x.feature === "lab.summary");
  if (!account.data?.signed_in || !f?.included) return null;
  const left = f.limit == null ? 1 : f.limit - f.used;
  const text = made?.key === job.key ? made.text : "";
  async function ask() {
    setBusy(true);
    setError(undefined);
    try {
      const got = await send<{ summary: string }>("account/summary", "POST", { key: job.key });
      setMade({ key: job.key, text: got.summary });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["account"] });
    }
  }
  return (
    <div style={{ marginBottom: 16 }}>
      {text ? <div className="reading" role="status">{text}</div> : (
        <>
          <Button type="button" variant="outline" size="sm" onClick={ask} loading={busy} disabled={busy || left < 1}>Summarize this posting</Button>
          <p className="hint" style={{ marginTop: 8 }}>{left < 1 ? `None left until ${f.resets_at ? day(f.resets_at) : "later"}.`
            : `Sends this posting's description to your account's summary service. Your resume and notes are not sent.${f.limit == null ? "" : ` ${left} left.`}`}</p>
        </>
      )}
      <ErrorNote error={error} />
    </div>
  );
}
