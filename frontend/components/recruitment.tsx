"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { TabSections } from "./tab-sections";
import { BriefcaseBusiness, CalendarCheck, MailCheck, Trophy } from "lucide-react";
import { useState, type FormEvent } from "react";
import { EmptyState, MetricCard, StatusBadge } from "./ui";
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
const cohortCounts = [
  ["submitted", "Confirmed submissions", BriefcaseBusiness],
  ["responses", "Applications with responses", MailCheck],
  ["interviews", "Applications with interviews", CalendarCheck],
  ["offers", "Applications with offers", Trophy],
] as const;
const cohortDetails = {
  rejections: "Applications rejected", response_rate: "Response rate", interview_rate: "Interview rate",
  offer_rate: "Offer rate", rejection_rate: "Rejection rate", mean_first_response_hours: "Average first response",
  response_time_sample: "Response time sample",
};
function formatMetric(key: string, value: number | null | undefined) {
  if (value == null) return "Unavailable";
  if (key.endsWith("_rate")) return new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 }).format(value);
  return key === "mean_first_response_hours" ? `${value.toLocaleString("en")} h` : value.toLocaleString("en");
}

function RecruitmentCohort({ title, metrics, fixture = false }: { title: string; metrics: Metrics; fixture?: boolean }) {
  return <section className="panel phase-panel">
    <div className="section-row"><h2>{title}</h2><StatusBadge tone={fixture ? "neutral" : "info"}>{fixture ? "Test data" : "Real data"}</StatusBadge></div>
    <dl className="stat-grid">{cohortCounts.map(([key, title, Icon]) =>
      <MetricCard key={key} label={title} value={formatMetric(key, metrics[key])} icon={<Icon size={16} />} />)}</dl>
    <div className="dashboard-section"><h3>Recruitment performance</h3>
      <dl className="stat-breakdown">{Object.entries(cohortDetails).map(([key, title]) =>
        <div key={key}><dt>{title}</dt><dd>{formatMetric(key, metrics[key])}</dd></div>)}</dl></div>
  </section>;
}

export function RecruitmentAnalytics() {
  const [days, setDays] = useState(30);
  const data = useQuery({
    queryKey: ["recruitment", "analytics", days],
    queryFn: () => api<{ real: Metrics; fixture: Metrics; attribution: Attribution }>(`/recruitment/analytics?days=${days}`),
  });
  const result = data.data;
  return <section className="phase-content">
    <div className="page-heading"><div><h1>Application analytics</h1><p>Review confirmed submissions, recruitment outcomes, and recorded costs by period.</p></div>
      <label className="select-label">Submission cohort<select value={days} onChange={event => setDays(Number(event.target.value))}>
        <option value={30}>Last 30 days</option><option value={90}>Last 90 days</option><option value={365}>Last year</option>
      </select></label></div>
    {data.error && <p className="notice error" role="alert">{data.error.message}</p>}
    {data.isPending && <p className="loading" role="status">Loading application analytics…</p>}
    {result && <TabSections label="Analytics sections" tabs={[
      { id: "recruitment", label: "Recruitment performance", content: <RecruitmentCohort title="Real applications" metrics={result.real} /> },
      { id: "source-attribution", label: "Source attribution", content: <section className="panel phase-panel"><h2>First observed source</h2>
          {result.attribution.sources.length === 0 && <EmptyState title="No source attribution yet">Sources appear after confirmed applications are recorded.</EmptyState>}
          <ul className="record-list">{result.attribution.sources.map(item =>
            <li className="report-row" key={`${item.source}-${item.fixture}`}><div><strong>{label(item.source)}</strong>
              <small>{item.fixture ? "Controlled fixture" : "Real application"}</small></div>
              <span>{item.confirmed.toLocaleString("en")} confirmed</span></li>)}</ul>
        </section> },
      { id: "usage-costs", label: "Usage costs", content: <section className="panel phase-panel"><h2>Observed usage costs</h2>
          <p className="muted">Estimates across all activity in the selected period. Check your provider invoice for actual billing.</p>
          {result.attribution.costs.length === 0 && <EmptyState title="No usage recorded" />}
          <ul className="record-list">{result.attribution.costs.map(item =>
            <li className="report-row" key={`${item.domain}-${item.operation}`}><div><strong>{item.domain} · {label(item.operation)}</strong>
              <small>{item.requests.toLocaleString("en")} requests{item.unknown !== 0 && ` · ${item.unknown} unknown costs`}</small></div>
              <span>{item.estimate === null ? "Unavailable" : `USD ${item.estimate}`}</span></li>)}</ul>
        </section> },
      { id: "fixtures", label: "Controlled fixtures", content: <RecruitmentCohort title="Controlled fixtures" metrics={result.fixture} fixture /> },
    ]} />}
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
