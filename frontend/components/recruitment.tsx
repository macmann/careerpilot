"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { EmptyState, StatusBadge } from "./ui";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";

type RecruitmentEvent = {
  id: string; category: string; association: string; application_id: string | null; mailbox_id: string | null;
  vacancy?: string; occurred_at?: string; execution_state?: string; evidence: { subject?: string; suggestion?: string; interview_at?: string; suggested_application?: string };
};
type Application = { id: string; manifest: { title: string; employer?: string } };
const label = (name: string) => name.replaceAll("_", " ");
const date = (value: string) => new Date(value).toLocaleString();

function useWrite(group: string) {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, method = "POST", data }: { path: string; method?: string; data?: object }) => api<Record<string, unknown>>(path, {
      method, headers: { "x-csrf-token": identity.csrf }, body: JSON.stringify(data ?? {}),
    }),
    onSuccess: () => client.invalidateQueries({ queryKey: [group] }),
  });
}

export function RecruitmentPage({ interviews = false }: { interviews?: boolean }) {
  const [unmatched, setUnmatched] = useState(false);
  const [offset, setOffset] = useState(0);
  const category = interviews ? "interviews" : unmatched ? "unmatched" : "all";
  const messages = useQuery({
    queryKey: ["recruitment", category, offset],
    queryFn: () => api<RecruitmentEvent[]>(`/recruitment/events?kind=${category}&offset=${offset}`),
  });
  const applications = useQuery({
    queryKey: ["recruitment", "applications"],
    queryFn: () => api<Application[]>("/application-executions?limit=100"),
  });
  const write = useWrite("recruitment");
  const error = write.error ?? messages.error ?? applications.error;
  const [application, setApplication] = useState("");
  const heading = interviews ? "Interviews" : "Recruitment inbox";
  return <section className="phase-content">
    <div className="page-heading"><div><h1>{heading}</h1>
      <p>Review email evidence and record recruitment outcomes for your applications.</p></div></div>
    {error && <p role="alert" className="notice error">{error.message}</p>}
    <div className="phase-actions">
      <Link href={interviews ? "/mailbox" : "/interviews"} className="text-link">{interviews ? "Recruitment inbox" : "View interviews"}</Link>
      {!interviews && <label className="check"><input type="checkbox" checked={unmatched}
        onChange={event => { setUnmatched(event.target.checked); setOffset(0); }} />Unmatched messages only</label>}
    </div>
    {messages.isPending && <p role="status">Loading recruitment events…</p>}
    {messages.data?.length === 0 && <EmptyState title="No events in this view." />}
    <ul className="record-list">{messages.data?.map(item => <li className="panel phase-record work-card" key={item.id}>
      <h3>{item.evidence.subject ?? item.vacancy ?? label(item.category)}</h3>
      <p><StatusBadge tone={item.category === "rejected" ? "bad" : item.association === "unmatched" ? "warn" : "neutral"}>{label(item.category)}</StatusBadge> · {label(item.association)}{item.occurred_at && ` · ${date(item.occurred_at)}`}</p>
      {item.evidence.interview_at && <p>Interview time {date(item.evidence.interview_at)}</p>}
      {item.evidence.suggestion && <p>AI suggestion for review: {label(item.evidence.suggestion)}</p>}
      {item.vacancy && <p>Application: {item.vacancy}</p>}
      {item.category === "acknowledged" && item.execution_state === "submission_uncertain" &&
        <button className="button" disabled={write.isPending} onClick={() => write.mutate({
          path: `/recruitment/events/${item.id}/reconcile`,
        })}>Verify provider receipt</button>}
      {item.mailbox_id && <form className="phase-actions" onSubmit={event => {
        event.preventDefault();
        const value = new FormData(event.currentTarget).get("application");
        if (value) write.mutate({
          path: `/recruitment/events/${item.id}/association`, method: "PUT", data: { application_id: value },
        });
      }}>
        <label>Related application<select name="application" defaultValue={item.application_id ?? item.evidence.suggested_application ?? ""}>
          <option value="">Select an application</option>
          {applications.data?.map(application => <option value={application.id} key={application.id}>
            {application.manifest.title}{application.manifest.employer && ` · ${application.manifest.employer}`}
          </option>)}
        </select></label>
        <button className="button" disabled={write.isPending}>Save association</button>
        <button type="button" className="button" disabled={write.isPending} onClick={() => write.mutate({
          path: `/recruitment/events/${item.id}/association`, method: "PUT", data: { reject: true },
        })}>Dismiss association</button>
      </form>}
    </li>)}</ul>
    <div className="phase-actions">
      <button className="button" disabled={!offset} onClick={() => setOffset(offset - 50)}>Previous events</button>
      <button className="button" disabled={(messages.data?.length ?? 0) < 50} onClick={() => setOffset(offset + 50)}>Next events</button>
    </div>
    <section className="panel">
      <h2>Record an outcome</h2>
      <form className="form" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const interview = String(fields.get("interview") || "");
        write.mutate({ path: `/recruitment/applications/${application}/outcomes`, data: {
          category: fields.get("category"), ...(interview ? { interview_at: new Date(interview).toISOString() } : {}),
        } });
      }}>
        <label>Application<select required value={application} onChange={event => setApplication(event.target.value)}>
          <option value="">Select an application</option>
          {applications.data?.map(item => <option value={item.id} key={item.id}>{item.manifest.title}</option>)}
        </select></label>
        <label>Outcome<select name="category">{[
          "interview_confirmed", "interview_rescheduled", "interview_cancelled", "interview_completed",
          "offer", "offer_accepted", "offer_declined", "rejected", "withdrawn", "closed",
        ].map(value => <option value={value} key={value}>{label(value)}</option>)}</select></label>
        <label>Interview date and time<input name="interview" type="datetime-local" /></label>
        <button className="button primary" disabled={!application || write.isPending}>Record outcome</button>
      </form>
    </section>
  </section>;
}

type Metrics = Record<string, number | null>;
type Attribution = {
  sources: { source: string; fixture: boolean; confirmed: number }[];
  costs: { domain: string; operation: string; requests: number; unknown: number; estimate: string | null }[];
};
export function RecruitmentAnalytics() {
  const [days, setDays] = useState(30);
  const data = useQuery({
    queryKey: ["recruitment", "analytics", days],
    queryFn: () => api<{ real: Metrics; fixture: Metrics; attribution: Attribution }>(`/recruitment/analytics?days=${days}`),
  });
  return <section className="phase-content">
    <div className="page-heading"><div><h1>Application analytics</h1><p>Review confirmed submissions, recruitment outcomes, and recorded costs by period.</p></div></div>
    <label>Submission cohort<select value={days} onChange={event => setDays(Number(event.target.value))}>
      <option value={30}>Last 30 days</option><option value={90}>Last 90 days</option><option value={365}>Last year</option>
    </select></label>
    {data.error && <p role="alert">{data.error.message}</p>}
    {data.isPending && <p role="status">Loading application analytics…</p>}
    {data.data && [["Real applications", data.data.real], ["Controlled fixtures", data.data.fixture]].map(([heading, metrics]) =>
      <section className="panel" key={String(heading)}><h2>{String(heading)}</h2>
        <dl className="job-stats">{Object.entries(metrics).map(([key, value]) => <div key={key}><dt>{label(key)}</dt>
          <dd>{value === null ? "Insufficient data" : key.endsWith("_rate") ? `${Math.round(value * 100)}%` : value}</dd></div>)}</dl></section>)}
    {data.data?.attribution && <>
      <section className="panel"><h2>First observed source</h2>
        {data.data.attribution.sources.length === 0 && <p>No confirmed applications in this cohort.</p>}
        <ul className="record-list">{data.data.attribution.sources.map(item =>
          <li key={`${item.source}-${item.fixture}`}>{label(item.source)} · {item.fixture ? "Fixture" : "Real"} · {item.confirmed} confirmed</li>)}</ul>
      </section>
      <section className="panel"><h2>Observed usage costs</h2>
        <p>These are estimates for the selected period across all activity. Match costs to a provider invoice for actual billing.</p>
        <ul className="record-list">{data.data.attribution.costs.map(item =>
          <li key={`${item.domain}-${item.operation}`}>{item.domain} · {label(item.operation)} · {item.requests} requests
            {item.estimate !== null && ` · Estimated USD ${item.estimate}`}
            {item.unknown !== 0 && ` · ${item.unknown} unknown costs`}</li>)}</ul>
      </section>
    </>}
  </section>;
}

type Telegram = {
  bot_name: string | null; paired: boolean; pending: boolean;
  preferences: { enabled: boolean; daily: boolean; weekly: boolean; timezone: string; muted: string[];
    quiet_from: number | null; quiet_until: number | null };
};
export function TelegramSettings() {
  const settings = useQuery({ queryKey: ["telegram"], queryFn: () => api<Telegram>("/recruitment/telegram") });
  const history = useQuery({
    queryKey: ["telegram", "history"],
    queryFn: () => api<{ id: string; category: string; status: string; attempts: number; failure?: string; delivered_at?: string }[]>("/recruitment/notifications"),
    refetchInterval: 10000,
  });
  const write = useWrite("telegram");
  const [pairing, setPairing] = useState("");
  const [feedback, setFeedback] = useState("");
  const data = settings.data;
  const error = settings.error ?? history.error ?? write.error;
  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const token = String(fields.get("token") || "");
    const hour = (value: string) => fields.get(value) === "" ? null : Number(fields.get(value));
    write.mutate({ path: "/recruitment/telegram", method: "PUT", data: {
      ...(token ? { token } : {}), enabled: fields.has("enabled"), daily: fields.has("daily"),
      weekly: fields.has("weekly"), timezone: fields.get("timezone"),
      quiet_from: hour("quiet_from"), quiet_until: hour("quiet_until"),
      muted: fields.getAll("muted"),
    } }, { onSuccess: () => {
      const field = form.elements.namedItem("token") as HTMLInputElement;
      field.value = "";
      setFeedback("Telegram settings saved.");
    } });
  }
  return <section className="panel">
    <h2>Telegram notifications</h2>
    <p>Create a bot with BotFather, save its token, then pair your private chat.</p>
    {error && <p role="alert" className="notice error">{error.message}</p>}
    {feedback && <p role="status">{feedback}</p>}
    {data && <>
      <form className="form" onSubmit={save} key={JSON.stringify(data.preferences)}>
        <label>Bot token<input name="token" type="password" autoComplete="new-password" placeholder={data.bot_name ? "Enter a replacement token" : ""} /></label>
        <label className="check"><input name="enabled" type="checkbox" defaultChecked={data.preferences.enabled} />Enable notifications</label>
        <label className="check"><input name="daily" type="checkbox" defaultChecked={data.preferences.daily} />Daily summary</label>
        <label className="check"><input name="weekly" type="checkbox" defaultChecked={data.preferences.weekly} />Weekly summary</label>
        <label>Notification time zone<input required name="timezone" defaultValue={data.preferences.timezone} /></label>
        <div className="field-grid">
          <label>Quiet hours start<input type="number" min={0} max={23} name="quiet_from" defaultValue={data.preferences.quiet_from ?? ""} /></label>
          <label>Quiet hours end<input type="number" min={0} max={23} name="quiet_until" defaultValue={data.preferences.quiet_until ?? ""} /></label>
        </div>
        <label>Muted categories<select name="muted" multiple defaultValue={data.preferences.muted}>
          {["interview_invited", "interview_confirmed", "interview_rescheduled", "interview_cancelled", "offer", "rejected",
            "auth_required", "paused", "needs_input", "prepared", "submitted", "submission_uncertain", "acknowledged",
          ].map(value => <option key={value} value={value}>{label(value)}</option>)}</select></label>
        <button className="button primary" disabled={write.isPending}>Verify and save</button>
      </form>
      {data.bot_name && <p>@{data.bot_name} · {data.paired ? "Private chat connected" : "Pair a private chat"}</p>}
      <div className="phase-actions">
        {data.bot_name && <button className="button" disabled={write.isPending}
          onClick={() => write.mutate({ path: "/recruitment/telegram/pair" }, {
            onSuccess: response => { setPairing(String(response.url)); setFeedback("Open Telegram and press Start."); },
          })}>Start pairing</button>}
        {pairing && <a className="text-link" href={pairing} target="_blank" rel="noopener noreferrer">Open Telegram bot</a>}
        {data.pending && <button className="button" disabled={write.isPending}
          onClick={() => write.mutate({ path: "/recruitment/telegram/pair/check" }, {
            onSuccess: response => { if (response.paired) setPairing(""); setFeedback(response.paired ? "Private chat paired." : "Press Start in Telegram, then check pairing again."); },
          })}>Check pairing</button>}
        {data.paired && <>
          <button className="button" disabled={write.isPending || !data.preferences.enabled}
            onClick={() => write.mutate({ path: "/recruitment/telegram/test" }, { onSuccess: () => setFeedback("Test notification queued.") })}>Send test notification</button>
          <button className="button" disabled={write.isPending}
            onClick={() => write.mutate({ path: "/recruitment/telegram/pair", method: "DELETE" }, {
              onSuccess: () => { setPairing(""); setFeedback("Private chat disconnected."); },
            })}>Disconnect chat</button>
        </>}
      </div>
    </>}
    {history.data?.length ? <ul className="record-list">{history.data.map(item => <li key={item.id}>{label(item.category)} · {label(item.status)}{item.delivered_at && ` · ${date(item.delivered_at)}`}
      {item.failure && ` · ${label(item.failure)}`}</li>)}</ul> : null}
  </section>;
}
