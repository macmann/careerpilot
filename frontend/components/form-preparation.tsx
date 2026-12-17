"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { SessionFrame } from "./browser";
import { ErrorMessage, StatusBadge } from "./ui";

type Question = {
  id: string; label: string; purpose?: string; proposed?: string; required: boolean;
  status?: string; action: string; options: string[]; reason?: string; step?: number;
  document?: { filename: string; version: string; sha256: string };
};
type Checkpoint = {
  challenge?: boolean; state: string; revision?: string; fields?: Question[]; completed?: Question[];
  step?: number; steps?: number; session?: string; browser?: string;
  score?: number; language?: string; eligibility?: string; errors?: string[];
};
const labels: Record<string, string> = {
  available: "Prepare a test form", disabled: "Test preparation unavailable", busy: "Browser busy",
  inspected: "Review the questions", waiting: "Information needed", review_ready: "Ready for review",
  interrupted: "Preparation interrupted", auth_required: "Sign-in or verification required",
  validation_failed: "Check your information", blocked: "Preparation stopped for safety",
  unsupported: "This form needs manual review", stale: "Application details changed",
};

export function FormPreparation({ id, job }: { id: string; job: string }) {
  const identity = useIdentity();
  const client = useQueryClient();
  const queryKey = ["form", identity.id, id];
  const path = "/application-executions/" + id + "/form";
  const query = useQuery({
    queryKey, queryFn: () => api<Checkpoint>(path),
    refetchInterval: q => q.state.data?.session && q.state.data.browser !== "closed" ? 15000 : false,
  });
  const [control,setControl] = useState(false);
  const [consent, setConsent] = useState(false);
  const data = query.data;
  const action = useMutation({
    mutationFn: async ({ command, answers }: { command: string; answers?: Record<string, string> }) => {
      const headers = { "x-csrf-token": identity.csrf };
      if (command === "close") {
        await api("/private-browser/sessions/" + data?.session, { method: "DELETE", headers });
        return api<Checkpoint>(path);
      }
      return api<Checkpoint>(path, { method: "POST", headers,
        body: JSON.stringify({ action: command, revision: data?.revision, answers, consent: command === "open" && consent }) });
    },
    onSuccess: async result => {
      await client.cancelQueries({ queryKey });
      client.setQueryData(queryKey, result);
      setConsent(false);
      setControl(false);
    },
    onSettled: () => client.invalidateQueries({ predicate: q =>
      ["form", "private-browser", "agent", "applications"].includes(String(q.queryKey[0])) }),
  });
  if (!data || query.error) return query.error ? <ErrorMessage error={query.error} /> : <p>Checking preparation…</p>;
  const { state, fields = [], completed = [] } = data;
  const live = data.session && data.browser !== "closed" && state !== "busy";
  const active = live && ["inspected", "waiting"].includes(state);
  const resolved = !fields.some(f => f.action === "resolve");
  const pending = action.isPending;
  return <section className="form preparation" aria-label="Form preparation">
    <h4 role="status">{pending ? action.variables.command === "open" ? "Opening and reading the form…" :
      action.variables.command === "close" ? "Closing browser…" : "Completing your information…" : labels[state]}</h4>
    <p>Controlled test only. Nothing will be submitted.</p>
    {data.score != null && <p className="muted">Match {data.score}% · Language {data.language?.replaceAll("_", " ")} · Additional eligibility {data.eligibility?.replaceAll("_", " ")}</p>}
    {live && data.challenge && state === "auth_required" && <>
      <p>Offline verification only. Use the test digits shown in Chromium. Never enter real credentials. Control expires in 90 seconds.</p>
      {control && data.session ? <>
        <SessionFrame privateView challenge={id} session={{id:data.session,state:"takeover"}} />
        <button className="button primary" disabled={pending} onClick={()=>action.mutate({command:"return"})}>Return control</button>
        <button className="button" onClick={()=>setControl(false)}>Disconnect</button>
      </> : <button className="button" onClick={()=>setControl(true)}>Take control</button>}
    </>}
    {state === "auth_required" && !data.challenge && <p>Continue manually on the employer’s website. Do not enter credentials here.</p>}
    {state === "interrupted" && <p>The browser closed. Start again to check the latest information and rebuild the form.</p>}
    {state === "busy" && <p>Close your existing browser session or try again later.</p>}
    {state === "stale" && <p>Review your profile and document package before starting again.</p>}
    {state === "blocked" && <p>The website attempted an action outside the preparation permissions.</p>}
    {data.errors?.map((error,i) => <p role="alert" key={i}>{error}</p>)}
    {live && <div className="phase-actions">
      {!control && <Link href="/browser" className="text-link">Observe in Live Browser</Link>}
      <button className="button" disabled={pending} onClick={() => action.mutate({ command: "close" })}>Close browser</button>
    </div>}
    {(active || state === "review_ready") && <form className="form" key={data.revision} onSubmit={event => {
      event.preventDefault();
      if (active && resolved) action.mutate({ command: "complete", answers: Object.fromEntries(new FormData(event.currentTarget)) as Record<string,string> });
    }}>
      <strong>Step {data.step} of {data.steps} · {completed.length} completed</strong>
      <ul className="record-list">{[...completed, ...fields].map(f => <li key={(f.step ?? data.step) + "-" + f.id}>
        <strong>{f.label || "Unrecognized question"}</strong> {f.required ? "· Required" : "· Optional"}
        {f.proposed && <p>{f.proposed}</p>}
        {f.document && <details><summary>{f.document.filename}</summary>
          <small>Version {f.document.version} · SHA-256 {f.document.sha256}</small></details>}
        {f.status ? <StatusBadge tone="good">{f.status.replaceAll("_"," ")}</StatusBadge> :
          f.action === "answer" ? <label>{f.reason} Used only for this application.
            {f.options.length ? <select required name={f.id} defaultValue=""><option value="">Choose an answer</option>
              {f.options.map(x => <option key={x}>{x}</option>)}</select> :
              <input required name={f.id} maxLength={600} type={f.purpose === "availability" ? "date" : f.purpose === "salary" ? "number" : "text"} />}
          </label> : <p className="muted">{f.action === "skip" ? "Skipped" : f.reason ?? (f.document ? "Selected for attachment" : "Verified information")}</p>}
      </li>)}</ul>
      {active && resolved && <button className="button primary" disabled={pending}>Complete this step</button>}
    </form>}
    {!live && state !== "disabled" && <>
      <label className="document-selection"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
        Allow the configured AI to classify an unfamiliar contact label for this test. Only the label is shared.</label>
      <button className="button primary" disabled={pending} onClick={() => action.mutate({ command: "open" })}>
        {state === "available" ? "Inspect form" : "Restart preparation"}</button>
    </>}
    <div className="phase-actions"><Link href={"/jobs/" + job} className="text-link">Review job and documents</Link>
      <Link href="/profile" className="text-link">My profile</Link>
      {!live && <Link href="/browser" className="text-link">Browser status</Link>}</div>
    <ErrorMessage error={action.error} />
  </section>;
}
