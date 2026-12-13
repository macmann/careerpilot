"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { StatusBadge } from "./ui";

type Result = { id: string; module: string; title: string; status: string; detail?: string;
  expected?: string; reproduce?: string; severity?: string; screenshot?: boolean; duration_ms?: number; layer?: string; classification?: string };
type RunSummary = {
  planned: number; executed: number; execution_coverage: number | null; executed_pass_rate: number | null;
  release_ready: boolean; gates: Record<string, string>;
};
type Run = { id: string; mode: string; status: string; origin: string; revision: string;
  created_at: string; started_at?: string; finished_at?: string; outcome_detail?: string; analysis?: Record<string, string>; results: Result[]; summary: RunSummary };
type Overview = { enabled: boolean; online: boolean; origin: string; revision: string; prerequisites: string[]; modules: string[]; runs: Run[] };
const presets = {
  "Authentication and security": ["authentication", "authorization"],
  "Platform administration": ["platform"],
  "Multi-user isolation": ["isolation", "authorization"],
  "Candidate profile": ["candidate"],
  "Document processing": ["documents"],
  "Job discovery": ["jobs"],
  "Assessment": ["assessment"],
  "Application preparation": ["applications"],
  "Integrations": ["integrations"],
  "Agent and scheduler": ["agent", "operations"],
  "Controlled browser execution": ["browser"],
};
const percent = (ratio: number | null) => ratio === null ? "Unavailable" : `${(ratio * 100).toFixed(1)}%`;
const states = ["PASS", "FAIL", "BLOCKED", "SKIPPED", "NOT RUN", "PENDING", "RUNNING"];

export function QACenter() {
  const identity = useIdentity();
  const client = useQueryClient();
  const [selected, setSelected] = useState<string>();
  const [modules, setModules] = useState<string[]>([]);
  const [filter, setFilter] = useState("");
  const [retention, setRetention] = useState(14);
  const [telegram, setTelegram] = useState(false);
  const [useAI, setUseAI] = useState(false);
  const [clock, setClock] = useState(0);
  useEffect(() => {
    const interval = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(interval);
  }, []);
  const query = useQuery({ queryKey: ["qa"], queryFn: () => api<Overview>("/admin/qa"), refetchInterval: 2500 });
  const action = useMutation({
    mutationFn: ({ mode, cancel, sourceRun, scenarios }: { mode?: string; cancel?: string; sourceRun?: string; scenarios?: string[] }) => api<Run>(
      cancel ? `/admin/qa/runs/${cancel}/cancel` : "/admin/qa/runs", {
        method: "POST", headers: { "x-csrf-token": identity.csrf },
        body: JSON.stringify({ mode, modules, source_run: sourceRun, scenarios, retention_days: retention, telegram, ai_analysis: useAI }),
      }),
    onSuccess: (run) => {
      if (run.id) setSelected(run.id);
      return client.invalidateQueries({ queryKey: ["qa"] });
    },
  });
  const data = query.data;
  const active = data?.runs.find(run => !run.finished_at);
  const run = data?.runs.find(run => run.id === selected) ?? active ?? data?.runs[0];
  const latest = data?.runs.find(run => run.finished_at);
  const busy = action.isPending || !data?.online || Boolean(active);
  const current = run?.results.find(result => result.status === "RUNNING");
  const started = run ? Date.parse(run.started_at ?? run.created_at) : 0;
  const elapsed = run && Math.max(0, Math.floor(((run.finished_at ? Date.parse(run.finished_at) : clock || started) - started) / 1000));
  const latestDuration = latest?.finished_at && Math.floor(
    (Date.parse(latest.finished_at) - Date.parse(latest.started_at ?? latest.created_at)) / 1000,
  );
  return <section className="panel phase-panel" id="qa" aria-labelledby="qa-heading">
    <h2 id="qa-heading">QA Automation</h2>
    <p>{data?.origin}{data && ` · Revision ${data.revision}`}</p>
    <p role="status">{!data ? "Checking QA runner…" : !data.enabled ? "QA disabled" : data.online ? "Runner online" : "Runner offline"}</p>
    {(query.error || action.error) && <p className="notice error" role="alert">{(query.error ?? action.error)?.message}</p>}
    {latest && <div>
      <p role="status">Last QA notification · {latest.status} · {latestDuration}s · Run {latest.id}</p>
      <p>{["PASS", "FAIL", "BLOCKED"].map(status => `${latest.results.filter(result => result.status === status).length} ${status}`).join(" · ")}</p>
      <button className="button" onClick={() => setSelected(latest.id)}>Review latest report</button>
    </div>}
    <div className="phase-actions">
      <button className="button primary" disabled={busy} onClick={() => action.mutate({ mode: "full" })}>Run Full QA</button>
      <button className="button" disabled={busy} onClick={() => action.mutate({ mode: "smoke" })}>Run Smoke Tests</button>
      <button className="button danger" disabled={!active || active.status === "cancelling" || action.isPending}
        onClick={() => active && action.mutate({ cancel: active.id })}>Cancel active execution</button>
    </div>
    <details>
      <summary className="text-link">Modules and report settings</summary>
      <div className="form">
        <label>Suite preset<select defaultValue="" onChange={event => {
          const preset = presets[event.target.value as keyof typeof presets];
          if (preset) setModules(preset.filter(module => data?.modules.includes(module)));
        }}>
          <option value="">Choose a suite preset</option>
          {Object.keys(presets).map(name => <option key={name}>{name}</option>)}
        </select></label>
        <fieldset><legend>Select modules</legend>{data?.modules.map(module =>
          <label key={module} className="check"><input type="checkbox" checked={modules.includes(module)}
            onChange={event => setModules(event.target.checked ? [...modules, module] : modules.filter(value => value !== module))} />{module}</label>)}</fieldset>
        <label>Report retention in days<input type="number" min={1} max={90} value={retention}
          onChange={event => setRetention(event.target.valueAsNumber || 14)} /></label>
        <label className="check"><input type="checkbox" checked={telegram} onChange={event => setTelegram(event.target.checked)} />
          Notify my paired Telegram chat</label>
        <label className="check"><input type="checkbox" checked={useAI} onChange={event => setUseAI(event.target.checked)} />
          Analyze failures with my configured AI provider and budget</label>
        <button className="button" disabled={busy || modules.length === 0} onClick={() => action.mutate({ mode: "selected" })}>Run Selected Modules</button>
      </div>
    </details>
    {Boolean(data?.prerequisites.length) && <details>
      <summary className="text-link">Isolated and live test prerequisites</summary>
      <ul>{data?.prerequisites.map(item => <li key={item}>{item}</li>)}</ul>
    </details>}
    {run && <>
      <label>Execution history<select value={run.id} onChange={event => setSelected(event.target.value)}>
        {data?.runs.map(item => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString()} · {item.mode} · {item.status}</option>)}
      </select></label>
      <p role="status"><StatusBadge>{run.status}</StatusBadge> · {elapsed}s · Revision {run.revision}</p>
      {run.outcome_detail && <p>{run.outcome_detail}</p>}
      <p>Executed {run.summary.executed} of {run.summary.planned} · Coverage {percent(run.summary.execution_coverage)}
        {" · "}Executed pass rate {percent(run.summary.executed_pass_rate)}</p>
      <details>
        <summary className="text-link">{run.summary.release_ready ? "Release gates passed" : "Release gates incomplete or failed"}</summary>
        <ul>{Object.entries(run.summary.gates).map(([name, status]) =>
          <li key={name}>{name.replaceAll("-", " ")} · {status}</li>)}</ul>
      </details>
      {current && <p role="status">{current.module} · {current.title}</p>}
      <dl className="job-stats">{states.map(state => <div key={state}><dt>{state}</dt><dd>{run.results.filter(result => result.status === state).length}</dd></div>)}</dl>
      <div className="phase-actions">{["html", "json", "md"].map(format =>
        <a key={format} className="button" href={`/api/v1/admin/qa/runs/${run.id}/report/${format}`}>Download {format.toUpperCase()}</a>)}</div>
      {run.analysis && <details><summary className="text-link">Optional AI suggestions</summary>
        {Object.entries(run.analysis).map(([key, value]) => <p key={key}><strong>{key.replaceAll("_", " ")} </strong>{value}</p>)}
      </details>}
      <div className="phase-actions">
        <label>Filter results<select value={filter} onChange={event => setFilter(event.target.value)}>
          <option value="">All results</option>
          {states.map(state => <option key={state}>{state}</option>)}
        </select></label>
        <button className="button" disabled={busy || !run.finished_at || !run.results.some(item => item.status === "FAIL")}
          onClick={() => action.mutate({ mode: "regression", sourceRun: run.id })}>Re-run failed tests</button>
      </div>
      <ol className="record-list">{run.results.filter(item => !filter || item.status === filter).map(result => <li key={result.id} className="phase-record">
        <StatusBadge tone={result.status === "PASS" ? "good" : result.status === "FAIL" ? "bad" : "neutral"}>{result.status}</StatusBadge>
        {" "}<strong>{result.module} · {result.title}</strong>
        {result.layer && <p>{result.layer} {result.classification && `· ${result.classification}`}</p>}
        {result.status === "FAIL" && run.finished_at && <button className="button" disabled={busy}
          onClick={() => action.mutate({ mode: "regression", sourceRun: run.id, scenarios: [result.id] })}>Re-run this check</button>}
        {result.detail && <p>{result.detail}</p>}
        {result.severity && <p>Severity {result.severity} · {result.reproduce}</p>}
        {result.screenshot && run.finished_at && <details>
          <summary className="text-link">View failure screenshot</summary>
          {/* eslint-disable-next-line @next/next/no-img-element -- Private evidence is fetched directly with the session cookie. */}
          <img alt={`Failure evidence for ${result.title}`} loading="lazy"
            src={`/api/v1/admin/qa/runs/${run.id}/evidence/${result.id}`} />
        </details>}
      </li>)}</ol>
    </>}
  </section>;
}
