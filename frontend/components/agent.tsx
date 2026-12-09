"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import type { FormEvent } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";

const modes = {
  discovery: "Discovery only",
  assessment: "Discovery and assessment",
  preparation: "Preparation only",
  supervised: "Supervised application",
  authorized: "Authorized fixture application",
};
const limits = {
  new_vacancy_limit: "Daily new vacancies",
  assessment_limit: "Daily assessments",
  document_limit: "Daily document preparations",
  application_limit: "Daily application preparations",
  submission_limit: "Daily submission reservations",
  pending_limit: "Maximum pending applications",
};
type Policy = {
  mode: keyof typeof modes;
  timezone: string;
  weekdays: number[];
  from_time: string;
  until_time: string;
  discovery_minutes: number;
  employer_feed_minutes: number;
  fixture_authorized: boolean;
  fixture_interview_available: boolean | null;
} & Record<keyof typeof limits, number>;
type Agent = {
  state: string;
  next_discovery_at: string | null;
  next_feed_at: string | null;
  policy: Policy;
  issues: { severity: string; message: string }[];
  counts: Record<string, number>;
  activity: { id: string; job_id: string; stage: string; title: string; run_status?: string; application_state?: string }[];
};
type Intervention = { id: string; state: string; title?: string; employer?: string; reason: string; href: string };
const text = (value: string) => value.replaceAll("_", " ");
const stageName: Record<string, string> = {
  assessment: "Assessment", documents: "Documents", application: "Application", browser: "Browser preparation", submission: "Submission",
};

export function useActionRequired(enabled = true) {
  return useQuery({
    queryKey: ["agent-inbox"], queryFn: () => api<Intervention[]>("/agent/action-required"),
    enabled, refetchInterval: 10000,
  });
}

function ActionItems({ inbox }: { inbox: ReturnType<typeof useActionRequired> }) {
  if (inbox.isPending) return <p className="loading" role="status">Checking for work that needs your attention…</p>;
  if (inbox.error) return <p className="notice error" role="alert">{inbox.error.message}</p>;
  if (!inbox.data?.length) return <div className="empty"><strong>You’re all caught up</strong>
    <p>Applications and documents that need a decision will appear here.</p></div>;
  return <ul className="record-list action-list">{inbox.data.map(item => <li key={item.id}>
    <Link className="text-link" href={item.href}>{item.title ?? "Application"}{item.employer && ` · ${item.employer}`}</Link>
    <p>{item.reason}</p>
  </li>)}</ul>;
}

export function ActionRequiredPage() {
  const inbox = useActionRequired();
  return <><div className="page-heading"><div><h1>Action Required</h1>
    <p>Review applications and documents waiting for your input.</p></div></div>
    <section className="panel" aria-label="Pending decisions"><ActionItems inbox={inbox} /></section></>;
}

export function AgentPanel({ settings = false }: { settings?: boolean }) {
  const identity = useIdentity();
  const client = useQueryClient();
  const agent = useQuery({ queryKey: ["agent"], queryFn: () => api<Agent>("/agent"), refetchInterval: 10000 });
  const inbox = useActionRequired(!settings);
  const capacity = useQuery({
    queryKey: ["agent-browser-capacity"],
    queryFn: () => api<{ status: string }>("/agent/browser-capacity"),
    enabled: !settings && Boolean(agent.data && ["supervised", "authorized"].includes(agent.data.policy.mode)),
    refetchInterval: 15000,
  });
  const write = useMutation({
    mutationFn: ({ action, policy }: { action?: string; policy?: Policy }) => api<Agent>(
      action ? `/agent/control/${action}` : "/agent/settings",
      {
        method: action ? "POST" : "PUT", headers: { "x-csrf-token": identity.csrf },
        body: JSON.stringify(policy ?? {}),
      },
    ),
    onSuccess: (value) => { client.setQueryData(["agent"], value); },
  });
  const value = agent.data;
  const error = write.error ?? agent.error ?? inbox.error;

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!value) return;
    const fields = new FormData(event.currentTarget);
    const answer = fields.get("interview");
    const policy = {
      ...value.policy,
      mode: fields.get("mode") as Policy["mode"],
      timezone: String(fields.get("timezone")),
      weekdays: fields.getAll("weekdays").map(Number),
      from_time: String(fields.get("from_time")),
      until_time: String(fields.get("until_time")),
      discovery_minutes: Number(fields.get("discovery_minutes")),
      employer_feed_minutes: Number(fields.get("employer_feed_minutes")),
      fixture_authorized: fields.has("fixture_authorized"),
      fixture_interview_available: answer === "" ? null : answer === "yes",
    };
    (Object.keys(limits) as Array<keyof typeof limits>).forEach(key => { policy[key] = Number(fields.get(key)); });
    write.mutate({ policy });
  }

  return <section className="panel">
    <h2>{settings ? "Agent settings" : "JobRovo agent"}</h2>
    {error && <p role="alert" className="notice error">{error.message}</p>}
    {agent.isPending && <p role="status">Loading agent…</p>}
    {value && (settings ? <form key={JSON.stringify(value.policy)} className="form" onSubmit={save}>
      <label>Operation mode<select name="mode" defaultValue={value.policy.mode}>
        {Object.entries(modes).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
      </select></label>
      <div className="field-grid">
        <label>Scheduling time zone<input name="timezone" required defaultValue={value.policy.timezone} /></label>
        <label>Discovery interval (minutes)<input name="discovery_minutes" type="number" min={15} max={1440} required defaultValue={value.policy.discovery_minutes} /></label>
        <label>Employer feed interval (minutes)<input name="employer_feed_minutes" type="number" min={15} max={1440} required defaultValue={value.policy.employer_feed_minutes} /></label>
        <label>Operating hours start<input name="from_time" type="time" required defaultValue={value.policy.from_time.slice(0, 5)} /></label>
        <label>Operating hours end<input name="until_time" type="time" required defaultValue={value.policy.until_time.slice(0, 5)} /></label>
      </div>
      <fieldset><legend>Operating days</legend>
        {["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((day, index) =>
          <label className="check" key={day}><input name="weekdays" type="checkbox" value={index} defaultChecked={value.policy.weekdays.includes(index)} />{day}</label>)}
      </fieldset>
      <div className="field-grid">{(Object.keys(limits) as Array<keyof typeof limits>).map(key =>
        <label key={key}>{limits[key]}<input name={key} type="number" min={1} required defaultValue={value.policy[key]} /></label>)}</div>
      <label>Interview availability for controlled fixtures<select name="interview" defaultValue={value.policy.fixture_interview_available === null ? "" : value.policy.fixture_interview_available ? "yes" : "no"}>
        <option value="">Ask each time</option><option value="yes">Available</option><option value="no">Unavailable</option>
      </select></label>
      <label className="check"><input name="fixture_authorized" type="checkbox" defaultChecked={value.policy.fixture_authorized} />Allow automatic submissions to the isolated test portal</label>
      <button className="button primary" disabled={write.isPending}>Save agent settings</button>
    </form> : <>
      <p role="status"><span className={`badge ${value.state === "active" ? "good" : "neutral"}`}><i />{text(value.state)}</span> · {modes[value.policy.mode]}</p>
      {capacity.data && <p>Browser {capacity.data.status}</p>}
      {value.next_discovery_at && value.state === "active" && <p>Next discovery API run {new Date(value.next_discovery_at).toLocaleString()}</p>}
      {value.next_feed_at && value.state === "active" && <p>Next employer feed run {new Date(value.next_feed_at).toLocaleString()}</p>}
      <div className="phase-actions">
        {value.state !== "active" && <button className="button primary" disabled={write.isPending || value.issues.some(issue => issue.severity === "blocking")}
          onClick={() => write.mutate({ action: value.state === "paused" ? "resume" : "activate" })}>
          {value.state === "paused" ? "Resume JobRovo" : "Activate JobRovo"}
        </button>}
        {value.state === "active" && <>
          <button className="button" disabled={write.isPending} onClick={() => write.mutate({ action: "pause" })}>Pause</button>
          <button className="button" disabled={write.isPending} onClick={() => write.mutate({ action: "discover" })}>Run discovery now</button>
          <button className="button" disabled={write.isPending} onClick={() => write.mutate({ action: "gmail" })}>Sync Gmail now</button>
          <button className="button" disabled={write.isPending} onClick={() => write.mutate({ action: "process" })}>Process eligible work</button>
        </>}
        {["active", "paused"].includes(value.state) && <button className="button" disabled={write.isPending} onClick={() => write.mutate({ action: "emergency-stop" })}>Stop agent</button>}
        <Link className="text-link" href="/settings#agent">Agent settings</Link>
      </div>
      {value.issues.length > 0 && <ul className="record-list">{value.issues.map(issue =>
        <li key={issue.message}><strong>{issue.severity === "blocking" ? "Required" : "Review"}</strong> · {issue.message}</li>)}</ul>}
      <div className="section-row"><h3>Action required</h3><Link className="text-link" href="/actions">View queue</Link></div>
      <ActionItems inbox={inbox} />
      <h3>Pipeline activity</h3>
      {Object.keys(value.counts).length > 0 && <p>{Object.entries(value.counts).map(([stage, count]) => `${stageName[stage] ?? stage} ${count}`).join(" · ")}</p>}
      <ul className="record-list">{value.activity.map(item => <li key={item.id}>
        <Link className="text-link" href={`/jobs/${item.job_id}`}>{item.title ?? "Vacancy"}</Link>
        <p>{stageName[item.stage] ?? item.stage} · {text(item.application_state ?? item.run_status ?? "queued")}</p>
      </li>)}</ul>
    </>)}
  </section>;
}
