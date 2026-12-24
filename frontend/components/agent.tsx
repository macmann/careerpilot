"use client";
import {Delegation} from "./delegation";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { CheckCircle2, Clock3, Settings2, Workflow } from "lucide-react";
import type { FormEvent } from "react";
import { api } from "@/lib/api";
import { ErrorMessage, EmptyState, MetricCard, StatusBadge } from "./ui";
import { RegionalSelect } from "./regional-select";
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
export type Agent = {
  running?: {run_type:string;started_at:string} | null;
  state: string;
  next_discovery_at: string | null;
  next_feed_at: string | null;
  policy: Policy;
  issues: { severity: string; message: string }[];
  counts: Record<string, number>;
  activity: { id: string; job_id: string; stage: string; title: string; created_at?: string; run_status?: string; application_state?: string }[];
};
export type Intervention = {
  id: string;
  state: string;
  title?: string;
  employer?: string;
  affected_count?:number;
  affected?: {id:string;title?:string;employer?:string;href:string}[];
  reason: string;
  href: string;
  message_href?: string;
  status_label: string;
  key: string;
  revision: string;
  code: string;
  label: string;
  priority: string;
  consequence: string;
  lane: "attention" | "waiting";
  application_id?: string;
  job_id?: string;
  method?: string;
  question?: string;
  reuse_revision?: number;
  proposal?: Record<string, unknown>;
  excerpt?: string;
  attempted_at?: string;
  reference?: string;
};
const text = (value: string) => value.replaceAll("_", " ");
const stageName: Record<string, string> = {
  assessment: "Assessment", documents: "Documents", application: "Application", browser: "Browser preparation", submission: "Submission",
};

export function useActionRequired(enabled = true, poll = false, all = false) {
  return useQuery({
    queryKey: ["agent-inbox"], queryFn: () => api<Intervention[]>("/agent/action-required"),
    select: rows => all ? rows : rows.filter(row => row.lane !== "waiting"),
    refetchOnMount: "always", enabled, staleTime: 45000, refetchInterval: poll ? 20000 : false,
  });
}

function ActionItems({ inbox }: { inbox: ReturnType<typeof useActionRequired> }) {
  if (inbox.isPaused) return <p role="status">Decisions unavailable while offline.</p>;
  if (inbox.isPending) return <p className="loading" role="status">Checking for work that needs your attention…</p>;
  if (inbox.error) return <ErrorMessage error={inbox.error} />;
  if (inbox.isStale) return <p>Refreshing decisions…</p>;
  if (!inbox.data?.length) return <div className="compact-empty"><CheckCircle2 size={18} aria-hidden="true" /><p>You’re all caught up.</p></div>;
  return <ul className="record-list action-list">{inbox.data.map(item => <li key={item.key ?? item.id}>
    <Link className="text-link" href={item.href}>{item.title ?? "Application"}{item.employer && ` · ${item.employer}`}</Link>
    <p>{item.reason}</p>
  </li>)}</ul>;
}

export function useAgent(enabled = true, poll = false) {
  return useQuery({ enabled, queryKey: ["agent"], queryFn: () => api<Agent>("/agent"), staleTime: 45000, refetchInterval: poll ? 20000 : false });
}

export function AgentPanel({ settings = false }: { settings?: boolean }) {
  const identity = useIdentity();
  const client = useQueryClient();
  const agent = useAgent();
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
    onSuccess: (value) => { client.setQueryData(["agent"], value); void client.invalidateQueries({queryKey:["agent-inbox"]}); void client.invalidateQueries({queryKey:["/profile/setup"]}); },
  });
  const value = agent.isSuccess && !agent.isStale && !agent.isPaused ? agent.data : undefined;
  const error = write.error ?? agent.error;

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
    <div className="panel-heading">
      <div><h2>{settings ? "Agent settings" : "JobRovo agent"}</h2>
      {!settings && value && <p role="status">{modes[value.policy.mode]} <StatusBadge tone={value.state === "active" ? "good" : "neutral"}>{value.state === "incomplete" ? "Setup required" : text(value.state)}</StatusBadge></p>}</div>
      {!settings && <Link className="button" href="/settings?tab=agent-policy"><Settings2 size={16} aria-hidden="true" />Agent settings</Link>}
    </div>
    <ErrorMessage error={error} />
    {agent.isPaused && <p role="status">Agent status unavailable while offline.</p>}
    {write.isPending && <p role="status">Updating agent…</p>}
    {write.isSuccess && !error && <p className="notice success" role="status">{settings ? "Agent settings saved." : "Agent updated."}</p>}
    {agent.isStale && agent.isSuccess && <p role="status">Waiting for a fresh agent update…</p>}
    {agent.isLoading && <p role="status">Loading agent…</p>}
    {value && (settings ? <form key={JSON.stringify(value.policy)} className="form" onSubmit={save}>
      <label>Operation mode<select name="mode" defaultValue={value.policy.mode}>
        {Object.entries(modes).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
      </select></label>
      <div className="field-grid">
        <RegionalSelect name="timezone" label="Scheduling time zone" kind="timezone" initial={value.policy.timezone} />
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
      <button className="button primary" disabled={write.isPending || !agent.isSuccess || agent.isPaused}>Save agent settings</button>
    </form> : <>
      <section className="dashboard-section">
      <div className="section-row"><h3>Agent readiness</h3><StatusBadge tone={value.issues.some(issue => issue.severity === "blocking") ? "warn" : "good"}>
        {value.issues.some(issue => issue.severity === "blocking") ? "Setup required" : "Ready"}</StatusBadge></div>
      {value.issues.length > 0 && <ul className="record-list readiness-list">{value.issues.map(issue =>
        <li key={issue.message}><StatusBadge tone="warn">{issue.severity === "blocking" ? "Required" : "Review"}</StatusBadge><span>{issue.message}</span></li>)}</ul>}
      {capacity.data && <p className="muted">{capacity.data.status === "disabled" ? "Browser automation is unavailable. You can still prepare and review applications." : `Browser capacity: ${text(capacity.data.status)}`}</p>}
      {value.next_discovery_at && value.state === "active" && <p className="schedule-line"><Clock3 size={15} aria-hidden="true" />Next job search <time dateTime={value.next_discovery_at}>{new Date(value.next_discovery_at).toLocaleString()}</time></p>}
      {value.next_feed_at && value.state === "active" && <p className="schedule-line"><Clock3 size={15} aria-hidden="true" />Next employer update <time dateTime={value.next_feed_at}>{new Date(value.next_feed_at).toLocaleString()}</time></p>}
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
        {["active", "paused"].includes(value.state) && <button className="button danger" disabled={write.isPending} onClick={() => { if(confirmStop()) write.mutate({ action: "emergency-stop" }); }}>Stop agent</button>}
      </div>
      </section>
      <section className="dashboard-section">
        <div className="section-row"><h3>Decisions</h3><Link className="text-link" href="/actions">Review decisions</Link></div>
        <ActionItems inbox={inbox} />
      </section>
      <section className="dashboard-section">
        <div className="section-row"><h3>Recent activity</h3></div>
        <dl className="stat-grid">{Object.entries(stageName).map(([stage, label]) =>
          <MetricCard key={stage} label={label} value={value.counts[stage] ?? 0} icon={<Workflow size={15} />} />)}</dl>
        {value.activity.length ? <ul className="record-list">{value.activity.map(item => <li className="report-row" key={item.id}>
          <div><Link className="text-link" href={`/jobs/${item.job_id}`}>{item.title ?? "Vacancy"}</Link>
            <small>{stageName[item.stage] ?? text(item.stage)}{item.created_at && <> · <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time></>}</small></div>
          <StatusBadge>{text(item.application_state ?? item.run_status ?? "queued")}</StatusBadge>
        </li>)}</ul> : <EmptyState title="No activity yet">You’ll see jobs here when your agent starts working on them.</EmptyState>}
      </section>
    </>)}
    {settings && value && <Delegation/>}
  </section>;
}

export function confirmStop(){
  return window.confirm("Stop future agent work? Tasks already underway may finish. Check any uncertain submissions before retrying.");
}
