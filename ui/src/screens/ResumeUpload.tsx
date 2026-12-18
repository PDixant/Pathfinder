import { useRef, useState, type DragEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, upload } from "../api";
import { Icon } from "../components/bits";
import { useRunActions } from "../components/RunControls";
import { n, when } from "../format";
import { toast } from "../live";

// Your resume, in one place: Pathfinder saves it where fit scores, emails and tailoring look, and reads
// your skills from it to filter and order matches. Reading it happens on this computer.

type SavedFile = { name: string; saved: string } | null;
type Resume = { pdf: SavedFile; tex: SavedFile; skills: string[]; min_skills: number };

export function ResumeUpload() {
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { start } = useRunActions();
  const resume = useQuery({ queryKey: ["resume"], queryFn: () => api<Resume>("resume") });
  const r = resume.data;

  async function choose(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setProblem(null);
    try {
      const got = await upload<Resume & { kind: "pdf" | "tex"; found: string[]; readable: boolean }>(`resume?filename=${encodeURIComponent(file.name)}`, file);
      client.setQueryData(["resume"], got);
      for (const key of ["settings", "ai", "jobs", "found-on-google", "summary"]) client.invalidateQueries({ queryKey: [key] });
      if (got.found.length) {
        toast(`Resume saved, and ${n(got.found.length)} skills read from it.`, "good",
          { label: "Re-filter now", run: () => { start("refilter"); } });
      } else if (got.readable) {
        toast("LaTeX resume saved for tailoring. Your skills are still the ones from your PDF.", "good");
      } else {
        setProblem("Saved, but no skills could be read from it. If it's a scan or a picture, export it again as text, or add your skills below.");
      }
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "That didn't upload. Try again.");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  function drop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    if (!busy) void choose(e.dataTransfer.files?.[0]);
  }

  return (
    <div className="resume-upload">
      <div className={`resume-drop ${over ? "is-over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)} onDrop={drop}>
        <div>
          <p className="resume-now">
            {r?.pdf ? <><Icon name="check" /> {r.pdf.name}, saved {when(r.pdf.saved)}</> : r ? "No resume yet" : ""}
          </p>
          {r?.tex && <p className="hint">{r.tex.name} for tailored resumes, saved {when(r.tex.saved)}</p>}
          <p className="hint">{r?.pdf && !r.skills.length ? "Upload it again here and Pathfinder reads your skills from it."
            : "Drop a PDF here, or choose one. Add a .tex too if you want tailored resumes."}</p>
        </div>
        <input ref={input} type="file" accept=".pdf,.tex" hidden aria-label="Resume file" onChange={(e) => choose(e.target.files?.[0])} />
        <button type="button" className={r?.pdf ? "button small" : "button primary"} disabled={busy} onClick={() => input.current?.click()}>
          {busy ? "Reading" : r?.pdf ? "Replace resume" : "Upload resume"}
        </button>
      </div>
      {problem && <p className="resume-problem" role="alert"><Icon name="alert" />{problem}</p>}
      <p className="hint">
        Your resume stays on this computer. Claude only sees it when you use fit scores, emails or tailoring. Replacing it keeps the old one in resume/previous.
      </p>
    </div>
  );
}
