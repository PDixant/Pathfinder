import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { send, type Company } from "../api";
import { toast } from "../live";
import { n } from "../format";

/** The boards Pathfinder reads (server BOARD_CHOICES). */
const BOARDS = ["auto", "greenhouse", "ashby", "lever", "workday", "smartrecruiters", "workable", "gem", "bamboohr",
  "breezy", "rippling", "website"] as const;

type Check = { ok: boolean; provider?: string; slug?: string; jobs?: number; sample?: string[]; reason?: string };

/** 08 Task 7: fix a company that could not be read without leaving Companies.
 *  Edit the link, Test now (reads one board, saves nothing), then Save. The next run clears the issue. */
export function RecoverLink({ c, disabled }: { c: Company; disabled?: boolean }) {
  const client = useQueryClient();
  const [board, setBoard] = useState(c.board || "auto");
  const [slug, setSlug] = useState(c.slug || "");
  const [careers, setCareers] = useState(c.careers_url || "");
  const [state, setState] = useState<"idle" | "testing" | "saving">("idle");
  const [check, setCheck] = useState<Check | null>(null);
  const body = { board, slug: board === "website" ? "" : slug, careers_url: careers };
  const changed = board !== (c.board || "auto") || slug !== (c.slug || "") || careers !== (c.careers_url || "");

  async function testNow() {
    setState("testing");
    setCheck(null);
    try {
      setCheck(await send<Check>(`companies/check?name=${encodeURIComponent(c.company)}`, "POST", body));
    } catch (e) {
      setCheck({ ok: false, reason: e instanceof Error ? e.message : "Test now did not finish." });
    } finally {
      setState("idle");
    }
  }
  async function save() {
    setState("saving");
    try {
      const fields = check?.ok && check.provider && board === "auto" ? { ...body, board: check.provider, slug: check.slug || slug } : body;
      await send(`companies?name=${encodeURIComponent(c.company)}`, "PATCH", fields);
      await client.invalidateQueries({ queryKey: ["companies"] });
      toast(`Saved the link for ${c.company}. The next run reads it.`, "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "The link was not saved.", "bad");
    } finally {
      setState("idle");
    }
  }

  return (
    <section className="recover-link" aria-labelledby={`recover-${c.company}`}>
      <h3 id={`recover-${c.company}`}>Fix the link</h3>
      <div className="recover-fields">
        <label className="field-stack">Board
          <select value={board} onChange={(e) => { setBoard(e.target.value); setCheck(null); }} disabled={disabled}>
            {BOARDS.map((b) => <option key={b} value={b}>{b === "auto" ? "Find it for me" : b === "website" ? "Careers page only" : b}</option>)}
          </select>
        </label>
        {board !== "website" && board !== "auto" && (
          <label className="field-stack">Board name
            <input value={slug} onChange={(e) => { setSlug(e.target.value); setCheck(null); }} disabled={disabled}
              placeholder="As it appears in the board's address" />
          </label>
        )}
        <label className="field-stack recover-wide">Careers page
          <input type="url" value={careers} onChange={(e) => { setCareers(e.target.value); setCheck(null); }} disabled={disabled}
            placeholder="https://" />
        </label>
      </div>
      <p className="file-actions">
        <button type="button" className="button small" onClick={() => void testNow()} disabled={disabled || state !== "idle"}>
          {state === "testing" ? "Testing…" : "Test now"}
        </button>
        <button type="button" className="button small primary" onClick={() => void save()}
          disabled={disabled || state !== "idle" || (!changed && !(check?.ok && board === "auto"))}>
          {state === "saving" ? "Saving…" : "Save link"}
        </button>
      </p>
      <div role="status" aria-live="polite">
        {check && (check.ok ? (
          <div className="notice good recover-result">
            <p>Read {n(check.jobs ?? 0)} {check.jobs === 1 ? "job" : "jobs"} on {check.provider}{check.slug ? ` (${check.slug})` : ""}. Save to use this link.</p>
            {check.sample?.length ? <ul>{check.sample.map((t, i) => <li key={i}>{t}</li>)}</ul> : null}
          </div>
        ) : (
          <p className="notice bad recover-result">{check.reason || "Nothing was read with this link."}</p>
        ))}
      </div>
      <p className="hint">Test now reads this one board and saves nothing. Saving changes your company list; the next run reads it.</p>
    </section>
  );
}
