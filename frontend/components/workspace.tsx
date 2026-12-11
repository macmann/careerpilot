"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BellRing, BriefcaseBusiness, Check, CircleHelp, Clock3, FileText, ListChecks, Play, Plus, ScanSearch, UserRound } from "lucide-react";
import Link from "next/link";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError, type Identity } from "@/lib/api";
import { navigation } from "@/lib/navigation";
import { AIUsage, Assessment, CandidateProfile, CandidateReadiness, DocumentSettings, JobPreferences, ProviderSettings, Settings as DomainSettings } from "./candidate";
import { AssessmentSummary, AssessmentsPage } from "./assessments";
import { IntegrationHub, LocationPreferences, PlatformProviders } from "./integrations";
import { DiscoveredJobs, DiscoverySummary } from "./jobs";
import { useIdentity } from "./shell";
import { PreparedDocuments } from "./documents";
import { ApplicationsPage } from "./applications";
import { ActionRequiredPage, AgentPanel, useActionRequired } from "./agent";
import { RecruitmentAnalytics, RecruitmentPage, TelegramSettings } from "./recruitment";
import { LiveBrowserPage } from "./browser";
import { QACenter } from "./qa";
import { TabSections } from "./tab-sections";
import { useSearchParams } from "next/navigation";
import { RegionalSelect } from "./regional-select";

type Profile = { display_name: string; locale: string; timezone: string; country: string; city: string; description: string };
type Settings = { timezone: string; locale: string; execution_enabled: boolean; notifications_enabled: boolean; diagnostic_interval_minutes: number };
type Schedule = { enabled: boolean; timezone: string; interval_minutes: number;
  next_execution_at: string | null; last_execution_at: string | null };
type Run = { id: string; run_type: string; status: string; trigger_type: string; created_at: string; error_summary: string | null; result: Health | null };
type Audit = { id: string; event_type: string; created_at: string };
type Document = { id: string; original_filename: string; size: number; created_at: string };
type Allowance = { daily_usd?: number | null; monthly_usd?: number | null; daily_requests?: number | null; discovery_providers?: string[] | null };
type Account = { id: string; email: string; display_name: string; status: string; onboarded: boolean;
  must_change_password: boolean; last_login_at: string | null; allowance: Allowance | null;
  requests_today: number; estimated_usd_today: number | null };
type UsageSummary = { requests: number; estimated_usd: number | null; unknown_cost_requests: number };
type Health = Record<string, boolean | null>;

const labels: Record<string, string> = {
  backend: "Backend API", frontend: "Web interface", postgresql: "PostgreSQL", migrations: "Database schema",
  redis: "Redis", storage: "File storage", worker: "Background worker", scheduler: "Scheduler",
};

function useApi<T>(path: string, interval?: number) {
  return useQuery({
    queryKey: [path], queryFn: () => api<T>(path), refetchInterval: interval,
  });
}

function useAction<T = unknown>(path: string, method: string, refresh?: string[]) {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body?: object | FormData) => api<T>(path, {
      method, headers: { "x-csrf-token": identity.csrf },
      body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
    }),
    onSuccess: () => refresh?.forEach((key) => client.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).split("?")[0] === key,
    })),
  });
}

function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  if (error instanceof ApiError && error.status === 401) {
    return <p className="notice error" role="alert">Your session expired. <Link href="/login">Sign in again</Link>.</p>;
  }
  return <p className="notice error" role="alert">{error instanceof Error ? error.message : "The request failed."}
    {error instanceof ApiError && error.correlation && <small>Reference {error.correlation}</small>}</p>;
}

function Loading() {
  return <p className="loading" role="status">Loading…</p>;
}

function Heading({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="page-heading"><div><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}

function Panel({ title, description, action, children }: { title: string; description?: string; action?: ReactNode; children: ReactNode }) {
  return <section className="panel"><div className="panel-heading"><div><h2>{title}</h2>
    {description && <p>{description}</p>}</div>{action}</div>{children}</section>;
}

function stateClass(value: string) {
  if (["succeeded", "Online", "Complete", "active"].includes(value)) return "good";
  if (["failed", "Unavailable", "disabled"].includes(value)) return "bad";
  if (["queued", "running", "Pending", "Setup needed"].includes(value)) return "warn";
  return "neutral";
}

function Badge({ value }: { value: string }) {
  return <span className={`badge ${stateClass(value)}`}><i />{value.charAt(0).toUpperCase() + value.slice(1)}</span>;
}

function useDate() {
  const prefs = useApi<Settings>("/settings");
  const locale = prefs.data?.locale.replaceAll("_", "-");
  try {
    const formatter = new Intl.DateTimeFormat(locale, {
      dateStyle: "medium", timeStyle: "short", timeZone: prefs.data?.timezone ?? "UTC",
    });
    return (value: string) => formatter.format(new Date(value));
  } catch {
    return (value: string) => new Date(value).toISOString();
  }
}

function ComponentList({ values }: { values: Health }) {
  return <ul className="status-list">{Object.entries(values).map(([name, value]) => <li key={name}>
    <span><span className={`service-dot ${value === true ? "good" : value === false ? "bad" : "neutral"}`} />
      {labels[name] ?? name}</span><Badge value={value === true ? "Online" : value === false ? "Unavailable" : "Disabled"} />
  </li>)}</ul>;
}

function ExecutionList({ rows }: { rows: Run[] }) {
  const date = useDate();
  if (!rows.length) return <div className="empty"><Clock3 size={24} /><strong>No executions yet</strong>
    <p>Diagnostic runs will appear here after they are queued.</p></div>;
  return <ul className="record-list">{rows.map((run) => <li key={run.id}><details>
    <summary className="record-summary"><div><strong>{run.run_type === "diagnostic" ? "System diagnostic" : run.run_type.replaceAll("-", " ")}</strong>
      <small>{run.trigger_type === "scheduled" ? "Scheduled" : "Manual"} · {date(run.created_at)}</small></div>
      <Badge value={run.status} /></summary>
    {run.error_summary && <p className="notice error">{run.error_summary}</p>}
    {run.run_type === "diagnostic" && run.result && <ComponentList values={run.result} />}
    <small className="muted">Execution {run.id}</small>
  </details></li>)}</ul>;
}

function RunAction() {
  const run = useAction<{ id: string }>("/admin/diagnostics", "POST", ["/executions", "/audit-events"]);
  return <div className="run-action"><button className="button primary" disabled={run.isPending}
    onClick={() => run.mutate()}><Play size={16} /> {run.isPending ? "Queuing…" : "Run diagnostic"}</button>
    {run.isSuccess && <small role="status">Queued. The result appears in execution history.</small>}
    <ErrorMessage error={run.error} /></div>;
}

function AuditList() {
  const audit = useApi<Audit[]>("/audit-events?limit=8", 10000);
  const date = useDate();
  return <><ErrorMessage error={audit.error} />{audit.isPending && <Loading />}
    {audit.data?.length === 0 && <div className="empty"><ListChecks size={23} /><strong>No audit events yet</strong></div>}
    {audit.data && <ul className="record-list">{audit.data.map((event) => <li key={event.id} className="record-summary">
      <strong>{event.event_type.replaceAll(".", " ").replaceAll("_", " ")}</strong><small>{date(event.created_at)}</small>
    </li>)}</ul>}</>;
}

export function Dashboard() {
  const identity = useIdentity();
  const profile = useApi<Profile | null>("/profile");
  const settings = useApi<Settings>("/settings");
  const health = useApi<Health>(identity.platform_admin ? "/admin/system" : "/status", 10000);
  const runs = useApi<Run[]>("/executions?limit=5", 4000);
  const admin = identity.platform_admin;
  const jobs = useApi<{ vacancies: number }>("/discovery/statistics", 12000);
  const applications = useQuery({
    queryKey: ["recruitment", "analytics", 30],
    queryFn: () => api<{ real: { submitted: number; interviews: number } }>("/recruitment/analytics?days=30"),
  });
  const actions = useActionRequired();
  const loaded = profile.isSuccess && settings.isSuccess;
  const metric = (value: number | undefined, waiting: boolean) => waiting ? "…" : value ?? "Unavailable";
  const tiles = [
    { title: "Discovered vacancies", value: metric(jobs.data?.vacancies, jobs.isPending),
      detail: "Unique vacancies in your workspace", icon: ScanSearch, href: "/jobs" },
    { title: "Confirmed applications", value: metric(applications.data?.real.submitted, applications.isPending),
      detail: "Real submissions · last 30 days", icon: BriefcaseBusiness, href: "/analytics" },
    { title: "Action required", value: metric(actions.data?.length, actions.isPending),
      detail: "Applications and documents to review", icon: BellRing, href: "/actions" },
  ];
  return <>
    <Heading title="Dashboard" description={`Welcome, ${identity.display_name}. Review your job search and see what needs your attention.`} action={admin && <RunAction />} />
    <div className="metric-grid">{tiles.map(({ title, value, detail, icon: Icon, href }) =>
      <Link className="panel metric" key={title} href={href}><div><span className="tile-icon"><Icon size={20} aria-hidden="true" /></span><ArrowRight size={16} aria-hidden="true" /></div>
        <h2>{title}</h2><strong>{value}</strong><p>{detail}</p></Link>)}</div>
    <AgentPanel />
    <div className="dashboard-grid">
      <CandidateReadiness />
      <DiscoverySummary />
      <AssessmentSummary />
      <Panel title="Workspace onboarding" description="Set up your profile and review your preferences.">
        {!loaded && <><ErrorMessage error={profile.error ?? settings.error} />
          {(profile.isPending || settings.isPending) && <Loading />}</>}
        {loaded && <ul className="step-list">
          <li><span className="step-icon done"><Check size={17} /></span><div><strong>Secure your account</strong>
            <small>Your workspace password is configured.</small></div><Badge value="Complete" /></li>
          <li><span className={`step-icon ${profile.data ? "done" : ""}`}>{profile.data ? <Check size={17} /> : <UserRound size={17} />}</span>
            <div><strong>Set up your candidate profile</strong><small>Add your name, location and application locale.</small></div>
            <Link href="/profile?tab=personal" className="text-link">{profile.data ? "Edit" : "Set up"} <ArrowRight size={14} /></Link></li>
          <li><span className="step-icon"><ListChecks size={17} /></span><div><strong>Review agent settings</strong>
            <small>Check timezone and execution preferences.</small></div><Link href="/settings" className="text-link">Review <ArrowRight size={14} /></Link></li>
        </ul>}
      </Panel>
      <Panel title="System health" description="Current service connectivity.">
        <ErrorMessage error={health.error} />{health.isPending && <Loading />}
        {health.data && <ComponentList values={health.data} />}
      </Panel>
      <Panel title="Recent executions" action={<Link className="text-link" href="/executions">View history <ArrowRight size={15} /></Link>}>
        <ErrorMessage error={runs.error} />{runs.isPending && <Loading />}{runs.data && <ExecutionList rows={runs.data} />}
      </Panel>
      {admin && <Panel title="Recent audit events" description="Security and workspace activity."><AuditList /></Panel>}
    </div>
  </>;
}

function formValues(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return Object.fromEntries(new FormData(event.currentTarget).entries());
}

function ActionStatus({ action, success = "Saved." }: { action: { error: unknown; isSuccess: boolean }; success?: string }) {
  return <><ErrorMessage error={action.error} />{action.isSuccess && <p role="status" className="notice success">{success}</p>}</>;
}

export function PasswordChange({ onChange }: { onChange?: (identity: Identity) => void }) {
  const action = useAction<Identity>("/auth/change-password", "POST");
  return <form className="form" onSubmit={(event) => {
    const form = event.currentTarget;
    action.mutate(formValues(event), { onSuccess: (identity) => {
      form.reset();
      if (onChange) onChange(identity);
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- Reset client state at the session boundary.
      else window.location.assign("/");
    } });
  }}><label>Current password<input name="current_password" required type="password" autoComplete="current-password" /></label>
    <label>New password<input name="new_password" required type="password" autoComplete="new-password" minLength={12} maxLength={128} />
      <small>Use 12 to 128 characters.</small></label>
    <ActionStatus action={action} success="Password updated." />
    <button className="button primary" disabled={action.isPending}>Change password</button>
  </form>;
}

function LegacyProfile() {
  const profile = useApi<Profile | null>("/profile");
  const settings = useApi<Settings>("/settings");
  const action = useAction<Profile>("/profile", "PUT", ["/profile", "/audit-events"]);
  return <><Panel title="Workspace profile"><ErrorMessage error={profile.error ?? settings.error} />
      {(profile.isPending || settings.isPending) && <Loading />}
      {profile.isSuccess && settings.isSuccess && <form className="form" onSubmit={(event) => action.mutate(formValues(event))}>
        <div className="field-grid">
          <label>Display name<input name="display_name" required maxLength={120} defaultValue={profile.data?.display_name} /></label>
          <RegionalSelect name="locale" label="Application locale" kind="locale" initial={profile.data?.locale ?? settings.data.locale}
            hint="Used for application preferences. Verified language proficiency is managed separately." />
          <label>Country<input name="country" maxLength={80} defaultValue={profile.data?.country} /></label>
          <label>City<input name="city" maxLength={100} defaultValue={profile.data?.city} /></label>
          <RegionalSelect name="timezone" label="Timezone" kind="timezone" initial={profile.data?.timezone ?? settings.data.timezone} />
        </div>
        <label>Profile description<textarea name="description" rows={4} maxLength={4000} defaultValue={profile.data?.description} /></label>
        <ActionStatus action={action} /><button className="button primary" disabled={action.isPending}>Save profile</button>
      </form>}
    </Panel>
  </>;
}

function SettingsPage() {
  const localeId = useId();
  const identity = useIdentity();
  const settings = useApi<Settings>("/settings");
  const action = useAction<Settings>("/settings", "PUT", ["/settings", "/schedules", "/audit-events"]);
  return <><Panel title="General preferences"><ErrorMessage error={settings.error} />{settings.isPending && <Loading />}
      {settings.data && <form className="form" onSubmit={(event) => {
        const input = formValues(event);
        action.mutate({ timezone: input.timezone, locale: input.locale,
          diagnostic_interval_minutes: identity.platform_admin ? Number(input.diagnostic_interval_minutes) : settings.data.diagnostic_interval_minutes,
          execution_enabled: identity.platform_admin ? input.execution_enabled === "on" : settings.data.execution_enabled, notifications_enabled: input.notifications_enabled === "on" });
      }}>
        <div className="field-grid">
          <RegionalSelect name="timezone" label="Application timezone" kind="timezone" initial={settings.data.timezone} />
          <div className="form-field">
            <label htmlFor={localeId}>Interface locale</label>
            <input id={localeId} name="locale" required defaultValue={settings.data.locale} aria-describedby={`${localeId}-hint`} />
            <small id={`${localeId}-hint`}>Used for date and time formatting.</small>
          </div>
          {identity.platform_admin && <label>Diagnostic interval (minutes)<input name="diagnostic_interval_minutes" required type="number" min={1} max={1440}
            defaultValue={settings.data.diagnostic_interval_minutes} /></label>}
        </div>
        {identity.platform_admin && <label className="check"><input name="execution_enabled" type="checkbox" defaultChecked={settings.data.execution_enabled} />
          Enable diagnostic execution</label>}
        <label className="check"><input name="notifications_enabled" type="checkbox" defaultChecked={settings.data.notifications_enabled} />
          Save notification preference for future delivery</label>
        <ActionStatus action={action} /><button className="button primary" disabled={action.isPending}>Save settings</button>
      </form>}
    </Panel>
    <Panel title="Security"><Link href="/account" className="text-link">Account security <ArrowRight size={15} /></Link></Panel>
  </>;
}

function DeleteButton({ path, name, refresh }: { path: string; name: string; refresh: string }) {
  const action = useAction(path, "DELETE", [refresh, "/audit-events"]);
  return <div><button className="button danger" disabled={action.isPending} onClick={() => {
    if (window.confirm(`Delete ${name}?`)) action.mutate();
  }}>Delete</button><ErrorMessage error={action.error} /></div>;
}

function usePage() {
  return useState(0);
}

function Pagination({ offset, setOffset, count }: { offset: number; setOffset: (offset: number) => void; count: number }) {
  if (offset === 0 && count < 25) return null;
  return <div className="pagination">
    <button className="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>Previous</button>
    <button className="button" disabled={count < 25} onClick={() => setOffset(offset + 25)}>Next</button>
  </div>;
}

function DocumentsPage() {
  const [offset, setOffset] = usePage();
  return <><Heading title="Documents" description="Review tailored CVs and cover letters, approve application packages and manage private files." />
    <TabSections label="Document sections" tabs={[
      { id: "application", label: "Application documents", content: <PreparedDocuments /> },
      { id: "upload", label: "Upload", content: <DocumentUpload onUploaded={() => setOffset(0)} /> },
      { id: "stored", label: "Stored documents", content: <StoredDocuments offset={offset} setOffset={setOffset} /> },
    ]} />
  </>;
}

function DocumentUpload({ onUploaded }: { onUploaded: () => void }) {
  const upload = useAction("/files", "POST", ["/files", "/audit-events"]);
  return <Panel title="Upload document"><form className="form" onSubmit={(event) => {
      event.preventDefault();
      const form = event.currentTarget;
      upload.mutate(new FormData(form), { onSuccess: () => { form.reset(); onUploaded(); } });
    }}><label>PDF file<input type="file" name="file" accept=".pdf,application/pdf" required /></label>
      <ActionStatus action={upload} success="File uploaded." /><button className="button primary" disabled={upload.isPending}>Upload PDF</button>
    </form></Panel>;
}

function StoredDocuments({ offset, setOffset }: { offset: number; setOffset: (offset: number) => void }) {
  const documents = useApi<Document[]>(`/files?offset=${offset}`);
  return <Panel title="Stored documents"><ErrorMessage error={documents.error} />{documents.isPending && <Loading />}
      {documents.data?.length === 0 && <div className="empty"><FileText size={24} /><strong>No documents on this page</strong></div>}
      {documents.data && <><ul className="record-list">{documents.data.map((file) => <li className="record-summary" key={file.id}>
        <div><a className="text-link" href={`/api/v1/files/${file.id}`}>{file.original_filename}</a><small>{file.size.toLocaleString()} bytes</small></div>
        <DeleteButton path={`/files/${file.id}`} refresh="/files" name={file.original_filename} />
      </li>)}</ul><Pagination offset={offset} setOffset={setOffset} count={documents.data.length} /></>}
    </Panel>;
}

function PersonalUsage() {
  const usage = useApi<{ today: UsageSummary; allowance: Allowance }>("/platform/usage");
  const totals = usage.data?.today;
  const allowance = usage.data?.allowance;
  return <Panel title="Your AI usage" description="Usage estimates for today in UTC. Your administrator manages service allowances.">
    <ErrorMessage error={usage.error} />{usage.isPending && <Loading />}
    {totals && <p>{totals.requests} requests · {totals.estimated_usd ?? "Unavailable"} USD estimated · {totals.unknown_cost_requests} unpriced requests</p>}
    {allowance && <p>Daily request allowance {allowance.daily_requests ?? "Platform limits apply"} · Daily USD allowance {allowance.daily_usd ?? "Platform limits apply"}</p>}
    <AIUsage />
  </Panel>;
}

function IntegrationsPage() {
  const query = useSearchParams();
  return <><Heading title="Connected accounts" description="Connect personal services and choose job providers made available to you." />
    <TabSections vertical label="Connected account sections" fallback={query.has("gmail") ? "email" : undefined} tabs={[
      { id: "email", label: "Email", content: <IntegrationHub group="email" /> },
      { id: "job-sources", label: "Job sources", content: <IntegrationHub group="sources" /> },
      { id: "mcp", label: "Approved connectors", content: <IntegrationHub group="mcp" /> },
      { id: "notifications", label: "Notifications", content: <TelegramSettings /> },
      { id: "usage", label: "Usage", content: <PersonalUsage /> },
    ]} />
  </>;
}

function ExecutionsPage() {
  const identity = useIdentity();
  const [offset, setOffset] = usePage();
  const runs = useApi<Run[]>(`/executions?offset=${offset}`, 4000);
  return <><Heading title="Execution History" description="View diagnostic and candidate processing results."
    action={identity.platform_admin && <RunAction />} />
    <Panel title="Execution runs"><ErrorMessage error={runs.error} />{runs.isPending && <Loading />}
      {runs.data && <><ExecutionList rows={runs.data} /><Pagination offset={offset} setOffset={setOffset} count={runs.data.length} /></>}</Panel></>;
}

function ScheduleEditor() {
  const schedule = useApi<Schedule>("/schedules");
  const date = useDate();
  const action = useAction("/schedules", "PUT", ["/schedules", "/audit-events"]);
  return <Panel title="Diagnostic schedule" description="Run diagnostics at fixed intervals. The display timezone uses an IANA identifier.">
    <ErrorMessage error={schedule.error} />{schedule.isPending && <Loading />}
    {schedule.data && <><ul className="status-list">
      <li><span>Next scheduled check</span><strong>{schedule.data.next_execution_at ? date(schedule.data.next_execution_at) : "Disabled"}</strong></li>
      <li><span>Last scheduled run</span><strong>{schedule.data.last_execution_at ? date(schedule.data.last_execution_at) : "No runs yet"}</strong></li>
    </ul><form className="form" onSubmit={(event) => {
      const values = formValues(event);
      action.mutate({ enabled: values.enabled === "on", interval_minutes: Number(values.interval_minutes), timezone: values.timezone });
    }}><div className="field-grid">
      <label>Interval (minutes)<input type="number" name="interval_minutes" min={1} max={1440} required defaultValue={schedule.data.interval_minutes} /></label>
      <RegionalSelect name="timezone" label="Schedule timezone" kind="timezone" initial={schedule.data.timezone} /></div>
      <label className="check"><input type="checkbox" name="enabled" defaultChecked={schedule.data.enabled} /> Enable scheduled diagnostics</label>
      <ActionStatus action={action} /><button className="button primary" disabled={action.isPending}>Save schedule</button>
    </form></>}
  </Panel>;
}

function TemporaryPassword({ value, clear }: { value?: string; clear: () => void }) {
  if (!value) return null;
  return <div className="notice" role="status">
    <p>Share this one-time sign-in password through a private channel.</p>
    <p><code>{value}</code></p>
    <button className="button" type="button" onClick={clear}>Hide password</button>
  </div>;
}

function ManageAccount({ user }: { user: Account }) {
  const base = `/platform/users/${user.id}`;
  const status = useAction(base, "PATCH", ["/platform/users", "/platform/overview"]);
  const reset = useAction<{ temporary_password: string }>(`${base}/reset`, "POST", ["/platform/users"]);
  const allowance = useAction(`${base}/allowance`, "PUT", ["/platform/users"]);
  const providers = ["adzuna", "jooble", "arbeitnow", "greenhouse", "lever", "personio", "rest", "mcp"];
  return <div className="phase-content">
    <div className="phase-actions">
      <button className="button" disabled={status.isPending} onClick={() => status.mutate({ status: user.status === "active" ? "disabled" : "active" })}>{user.status === "active" ? "Disable account" : "Enable account"}</button>
      <button className="button" disabled={reset.isPending} onClick={() => {
        if (window.confirm("Reset this account’s password and end its sessions?")) reset.mutate();
      }}>Reset access</button>
    </div>
    <ErrorMessage error={status.error ?? reset.error} />
    <TemporaryPassword value={reset.data?.temporary_password} clear={reset.reset} />
    <details><summary className="text-link">Service allowances</summary>
      <form className="form" onSubmit={event => {
        const fields = formValues(event);
        const limit = (field: string) => fields[field] === "" ? null : Number(fields[field]);
        const selected = String(fields.discovery_providers).split(",").map(value => value.trim()).filter(Boolean);
        allowance.mutate({ daily_usd: limit("daily_usd"), monthly_usd: limit("monthly_usd"), daily_requests: limit("daily_requests"),
          discovery_providers: fields.restricted === "on" ? selected : null });
      }}>
        <div className="field-grid">
          <label>Daily AI budget (USD)<input type="number" step="0.01" min="0" name="daily_usd" defaultValue={user.allowance?.daily_usd ?? ""} /></label>
          <label>Monthly AI budget (USD)<input type="number" step="0.01" min="0" name="monthly_usd" defaultValue={user.allowance?.monthly_usd ?? ""} /></label>
          <label>Daily AI requests<input type="number" min="0" name="daily_requests" defaultValue={user.allowance?.daily_requests ?? ""} /></label>
          <label>Allowed provider IDs<input name="discovery_providers" defaultValue={user.allowance?.discovery_providers?.join(", ") ?? ""} /><small>{providers.join(", ")}</small></label>
        </div>
        <label className="check"><input type="checkbox" name="restricted" defaultChecked={user.allowance?.discovery_providers != null} />Restrict discovery to the listed providers</label>
        <ActionStatus action={allowance} /><button className="button primary" disabled={allowance.isPending}>Save allowances</button>
      </form>
    </details>
  </div>;
}

function Accounts() {
  const [offset, setOffset] = usePage();
  const users = useApi<Account[]>(`/platform/users?offset=${offset}`);
  const create = useAction<{ temporary_password: string }>("/platform/users", "POST", ["/platform/users", "/platform/overview"]);
  return <Panel title="Candidate accounts" description="Each new candidate receives a private workspace and changes their temporary password at first sign-in.">
    <details className="account-editor"><summary className="text-link"><Plus size={16} /> Add account</summary>
      <form className="form" onSubmit={event => {
        const form = event.currentTarget;
        create.mutate(formValues(event), { onSuccess: () => form.reset() });
      }}><div className="field-grid">
        <label>Display name<input name="display_name" required maxLength={120} /></label>
        <label>Email address<input name="email" type="email" required /></label>
      </div><button className="button primary" disabled={create.isPending}>Create account</button>
        <ActionStatus action={create} success="Account created." /></form>
      <TemporaryPassword value={create.data?.temporary_password} clear={create.reset} />
    </details>
    <ErrorMessage error={users.error} />{users.isPending && <Loading />}
    {users.data && <><ul className="record-list">{users.data.map(user => <li className="account-editor" key={user.id}>
      <div className="record-summary"><div><strong>{user.display_name}</strong><small>{user.email}</small>
        <small>{user.must_change_password ? "Temporary access" : user.onboarded ? "Onboarding complete" : "Onboarding in progress"}</small>
        <small>{user.requests_today} AI requests today · {user.estimated_usd_today ?? "Unavailable"} USD estimated</small></div><Badge value={user.status} /></div>
      <ManageAccount user={user} />
    </li>)}</ul><Pagination offset={offset} setOffset={setOffset} count={users.data.length} /></>}
  </Panel>;
}

function PlatformOverview() {
  const overview = useApi<{ registered: number; active: number; today: UsageSummary;
    discovery_today: { provider: string; requests: number; estimated_usd: number | null }[];
    services: { ai: boolean; telegram: boolean; providers: string[] } }>("/platform/overview");
  return <Panel title="Platform usage" description="Aggregate estimated usage for today in UTC.">
    <ErrorMessage error={overview.error} />{overview.isPending && <Loading />}
    {overview.data && <><p>AI {overview.data.services.ai ? "configured" : "setup required"} · Telegram {overview.data.services.telegram ? "configured" : "setup required"}</p>
      <p>Enabled providers {overview.data.services.providers.join(", ") || "None configured"}</p>
      <p>{overview.data.active} active of {overview.data.registered} registered candidates</p>
      <p>{overview.data.today.requests} AI requests · {overview.data.today.estimated_usd ?? "Unavailable"} USD estimated · {overview.data.today.unknown_cost_requests} unpriced requests</p>
      <ul className="record-list">{overview.data.discovery_today.map(item => <li key={item.provider}>
        {item.provider} · {item.requests} requests · {item.estimated_usd ?? "Unavailable"} USD estimated
      </li>)}</ul></>}
  </Panel>;
}

function PlatformTelegram() {
  const bot = useApi<{ bot_name: string | null }>("/platform/telegram");
  const save = useAction("/platform/telegram", "PUT", ["/platform/telegram"]);
  return <Panel title="Shared Telegram bot">
    <ErrorMessage error={bot.error} /><p>{bot.data?.bot_name ? `Configured bot @${bot.data.bot_name}` : "Configure a dedicated bot to enable candidate pairing."}</p>
    <form className="form" onSubmit={event => {
      const form = event.currentTarget;
      save.mutate(formValues(event), { onSuccess: () => form.reset() });
    }}>
      <label>Bot token<input name="token" type="password" autoComplete="new-password" required /></label>
      <ActionStatus action={save} /><button className="button primary" disabled={save.isPending}>Verify and save</button>
    </form>
  </Panel>;
}

function PlatformPolicies() {
  const policy = useApi<{ maximum_mode: string; daily_vacancies: number; daily_applications: number }>("/platform/policy");
  const save = useAction("/platform/policy", "PUT", ["/platform/policy"]);
  return <Panel title="Platform discovery and automation limits">
    <ErrorMessage error={policy.error} />{policy.data && <form className="form" onSubmit={event => {
      const fields = formValues(event);
      save.mutate({ maximum_mode: fields.maximum_mode, daily_vacancies: Number(fields.daily_vacancies),
        daily_applications: Number(fields.daily_applications) });
    }}>
      <label>Maximum agent mode<select name="maximum_mode" defaultValue={policy.data.maximum_mode}>
        {["discovery", "assessment", "preparation", "supervised", "authorized"].map(mode => <option key={mode}>{mode}</option>)}
      </select></label>
      <label>Daily new vacancies per candidate<input name="daily_vacancies" type="number" min={1} max={1000} defaultValue={policy.data.daily_vacancies} required /></label>
      <label>Daily agent applications per candidate<input name="daily_applications" type="number" min={1} max={20} defaultValue={policy.data.daily_applications} required /></label>
      <ActionStatus action={save} /><button className="button primary" disabled={save.isPending}>Save platform limits</button>
    </form>}
  </Panel>;
}

function Administration() {
  return <><Heading title="Platform administration" description="Manage shared services, candidate access, and operations." />
    <TabSections vertical label="Administration sections" legacy={{ qa: "debug" }} tabs={[
      { id: "overview", label: "Overview", content: <PlatformOverview /> },
      { id: "users", label: "Users", content: <Accounts /> },
      { id: "ai", label: "AI configuration", content: <><ProviderSettings /><DomainSettings domain="ai-routing" title="Per-task model routing" /></> },
      { id: "discovery", label: "Discovery providers", content: <PlatformProviders group="sources" /> },
      { id: "oauth", label: "OAuth applications", content: <PlatformProviders group="email" /> },
      { id: "mcp", label: "MCP connectors", content: <PlatformProviders group="mcp" /> },
      { id: "notifications", label: "Notification infrastructure", content: <PlatformTelegram /> },
      { id: "browser", label: "Browser infrastructure", content: <DomainSettings domain="adaptive-browser" title="Adaptive browser settings" /> },
      { id: "policies", label: "Platform policies", content: <PlatformPolicies /> },
      { id: "usage", label: "Usage and costs", content: <><PlatformOverview /><DomainSettings domain="ai-budgets" title="Global AI budgets and pricing" /></> },
      { id: "operations", label: "Operations", content: <><RunAction /><AdministrationHealth /><ScheduleEditor /><Panel title="Audit events"><AuditList /></Panel></> },
      { id: "debug", label: "Debug", content: <QACenter /> },
    ]} />
  </>;
}

function AdministrationHealth() {
  const health = useApi<Health>("/admin/system", 10000);
  const frontend = useQuery({ queryKey: ["frontend-health"], refetchInterval: 10000,
    queryFn: async () => {
      const probe = await fetch("/health", { cache: "no-store" });
      return probe.ok && (await probe.json()).status === "ok";
    },
  });
  return <Panel title="Service health"><ErrorMessage error={health.error} />{health.isPending && <Loading />}
      {health.data && <ComponentList values={{
        ...(frontend.isPending ? {} : { frontend: frontend.data === true }), ...health.data,
      }} />}</Panel>;
}

export function Section({ section }: { section: string }) {
  const identity = useIdentity();
  const item = navigation.find(({ path }) => path === `/${section}`);
  if (item?.admin && !identity.platform_admin) {
    return <Heading title="Access restricted" description="You need administrator access to view this page." />;
  }
  if (item?.planned) return <><Heading title={item.label} description="Planned for a future release." />
    <Panel title="Module unavailable"><div className="empty"><CircleHelp size={24} />
      <Link className="text-link" href="/">Return to dashboard <ArrowRight size={15} /></Link></div></Panel></>;
  switch (section) {
    case "profile": return <CandidateProfile legacy={<LegacyProfile />} />;
    case "jobs": return <DiscoveredJobs />;
    case "assessments": return <AssessmentsPage />;
    case "settings": return <><Heading title="Agent Settings" description="Set your operating policy and workspace preferences." />
      <TabSections vertical label="Settings sections" legacy={{ agent: "agent-policy", general: "general", locations: "locations", preferences: "job-preferences" }} tabs={[
        { id: "general", label: "General", description: "Set the workspace locale and timezone used to display dates and times.",
          content: <SettingsPage /> },
        { id: "agent-policy", label: "Agent policy", description: "Choose an operating mode, schedule and workload limits for the agent.",
          content: <AgentPanel settings /> },
        { id: "job-preferences", label: "Job preferences", description: "Define the roles and conditions the agent should look for when reviewing jobs.",
          content: <JobPreferences /> },
        { id: "locations", label: "Locations", description: "Choose target countries and cities, and which work arrangements to consider.",
          content: <LocationPreferences /> },
        { id: "job-discovery", label: "Job discovery", description: "Choose which sources the agent can use to find vacancies.",
          content: <><DomainSettings domain="sources" title="Job Sources" /><Link className="button" href="/jobs?tab=sources">Manage employer feeds and discovery queries</Link></> },
        { id: "assessment", label: "Assessment", description: "Set professional scoring and mandatory language rules independently.",
          content: <Assessment /> },
        { id: "documents", label: "Documents", description: "Set how tailored documents may use verified candidate information.",
          content: <DocumentSettings /> },
        { id: "automation", label: "Automation", description: "Choose when the agent should pause for review or request approval.",
          content: <DomainSettings domain="automation" title="Automation Settings" /> },
      ]} /></>;
    case "documents": return <DocumentsPage />;
    case "applications": return <ApplicationsPage />;
    case "agent": return <><Heading title="Agent" description="Manage discovery, preparation and application workflows." /><AgentPanel /></>;
    case "actions": return <ActionRequiredPage />;
    case "browser": return <LiveBrowserPage />;
    case "integrations": return <IntegrationsPage />;
    case "mailbox": return <RecruitmentPage />;
    case "interviews": return <RecruitmentPage interviews />;
    case "analytics": return <RecruitmentAnalytics />;
    case "executions": return <ExecutionsPage />;
    case "administration": return <Administration />;
    case "account": return <><Heading title="Account Security" description="Manage your workspace password." />
      <Panel title="Change password"><PasswordChange /></Panel></>;
    default: return null;
  }
}
