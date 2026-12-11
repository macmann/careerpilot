"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BellRing, BriefcaseBusiness, Check, CircleHelp, Clock3, FileText, ListChecks, Play, Plus, ScanSearch, UserRound } from "lucide-react";
import Link from "next/link";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError, type Identity } from "@/lib/api";
import { navigation } from "@/lib/navigation";
import { AIUsage, Assessment, CandidateProfile, CandidateReadiness, DocumentSettings, JobPreferences, ProviderSettings, Settings as DomainSettings } from "./candidate";
import { AssessmentSummary, AssessmentsPage } from "./assessments";
import { IntegrationHub, LocationPreferences } from "./integrations";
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
type Credential = { id: string; provider: string; masked: string };
type Account = { id: string; email: string; display_name: string; role: string; status: string };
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
  const health = useApi<Health>(identity.role === "admin" ? "/admin/system" : "/status", 10000);
  const runs = useApi<Run[]>("/executions?limit=5", 4000);
  const admin = identity.role === "admin";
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
  const settings = useApi<Settings>("/settings");
  const action = useAction<Settings>("/settings", "PUT", ["/settings", "/schedules", "/audit-events"]);
  return <><Panel title="General preferences"><ErrorMessage error={settings.error} />{settings.isPending && <Loading />}
      {settings.data && <form className="form" onSubmit={(event) => {
        const input = formValues(event);
        action.mutate({ timezone: input.timezone, locale: input.locale,
          diagnostic_interval_minutes: Number(input.diagnostic_interval_minutes),
          execution_enabled: input.execution_enabled === "on", notifications_enabled: input.notifications_enabled === "on" });
      }}>
        <div className="field-grid">
          <RegionalSelect name="timezone" label="Application timezone" kind="timezone" initial={settings.data.timezone} />
          <div className="form-field">
            <label htmlFor={localeId}>Interface locale</label>
            <input id={localeId} name="locale" required defaultValue={settings.data.locale} aria-describedby={`${localeId}-hint`} />
            <small id={`${localeId}-hint`}>Used for date and time formatting.</small>
          </div>
          <label>Diagnostic interval (minutes)<input name="diagnostic_interval_minutes" required type="number" min={1} max={1440}
            defaultValue={settings.data.diagnostic_interval_minutes} /></label>
        </div>
        <label className="check"><input name="execution_enabled" type="checkbox" defaultChecked={settings.data.execution_enabled} />
          Enable diagnostic execution</label>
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

function CredentialEditor({ provider }: { provider: string }) {
  const action = useAction(`/credentials/${provider}`, "PUT", ["/credentials", "/audit-events"]);
  return <form className="form" onSubmit={(event) => {
    const form = event.currentTarget;
    action.mutate(formValues(event), { onSuccess: () => form.reset() });
  }}>
    <label>Credential<input type="password" name="secret" autoComplete="off" maxLength={8192} required /></label>
    <ActionStatus action={action} /><button className="button primary" disabled={action.isPending}>Save credential</button>
  </form>;
}

function IntegrationsPage() {
  const query = useSearchParams();
  return <><Heading title="Integrations" description="Configure providers, external connections and credentials." />
    <TabSections vertical label="Integration sections" fallback={query.has("gmail") ? "email" : undefined} tabs={[
      { id: "ai-provider", label: "AI provider", content: <ProviderSettings /> },
      { id: "model-routing", label: "Model routing", content: <DomainSettings domain="ai-routing" title="Per-task model routing" /> },
      { id: "usage", label: "Usage and budgets", content: <><DomainSettings domain="ai-budgets" title="AI budgets and model pricing" /><AIUsage /></> },
      { id: "job-sources", label: "Job sources", content: <IntegrationHub group="sources" /> },
      { id: "mcp", label: "MCP integrations", content: <IntegrationHub group="mcp" /> },
      { id: "email", label: "Email", content: <IntegrationHub group="email" /> },
      { id: "notifications", label: "Notifications", content: <TelegramSettings /> },
      { id: "credentials", label: "Credentials", content: <Credentials /> },
    ]} />
  </>;
}

function Credentials() {
  const credentials = useApi<Credential[]>("/credentials");
  const [provider, setProvider] = useState("openai-compatible");
  return <>
    <Panel title="Credential vault"><label className="select-label">Provider<select value={provider} onChange={(event) => setProvider(event.target.value)}>
      <option value="openai-compatible">OpenAI-compatible</option><option value="gmail">Gmail</option>
      <option value="microsoft-graph">Microsoft Graph</option><option value="telegram">Telegram</option>
    </select></label><CredentialEditor key={provider} provider={provider} /></Panel>
    <Panel title="Stored credentials"><ErrorMessage error={credentials.error} />{credentials.isPending && <Loading />}
      {credentials.data?.length === 0 && <p className="muted">No credentials stored.</p>}
      <ul className="record-list">{credentials.data?.map((row) => <li className="record-summary" key={row.id}>
        <div><strong>{row.provider}</strong><small>{row.masked}</small></div>
        <DeleteButton path={`/credentials/${row.provider}`} refresh="/credentials" name={row.provider} />
      </li>)}</ul></Panel>
  </>;
}

function ExecutionsPage() {
  const identity = useIdentity();
  const [offset, setOffset] = usePage();
  const runs = useApi<Run[]>(`/executions?offset=${offset}`, 4000);
  return <><Heading title="Execution History" description="View diagnostic and candidate processing results."
    action={identity.role === "admin" && <RunAction />} />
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

function ManageAccount({ user }: { user: Account }) {
  const action = useAction(`/users/${user.id}`, "PATCH", ["/users", "/audit-events"]);
  return <form className="form inline-form" onSubmit={(event) => action.mutate(formValues(event))}>
    <label>Role<select name="role" defaultValue={user.role}><option value="user">Standard user</option><option value="admin">Administrator</option></select></label>
    <label>Status<select name="status" defaultValue={user.status}><option value="active">Active</option><option value="disabled">Disabled</option></select></label>
    <button className="button" disabled={action.isPending}>Update account</button><ActionStatus action={action} />
  </form>;
}

function Accounts() {
  const identity = useIdentity();
  const [offset, setOffset] = usePage();
  const users = useApi<Account[]>(`/users?offset=${offset}`);
  const create = useAction("/users", "POST", ["/users", "/audit-events"]);
  return <Panel title="Workspace accounts" description="Create candidate accounts and manage workspace access.">
    <details className="account-editor"><summary className="text-link"><Plus size={16} /> Add account</summary>
      <form className="form" onSubmit={(event) => {
        const form = event.currentTarget;
        create.mutate(formValues(event), { onSuccess: () => form.reset() });
      }}><div className="field-grid">
        <label>Display name<input name="display_name" required maxLength={120} /></label>
        <label>Email address<input name="email" type="email" required /></label>
        <label>Temporary password<input name="password" type="password" required minLength={12} maxLength={128} autoComplete="new-password" /></label>
      </div><button className="button primary" disabled={create.isPending}>Create account</button>
        <ActionStatus action={create} success="Account created." /></form>
    </details>
    <ErrorMessage error={users.error} />{users.isPending && <Loading />}
    {users.data && <><ul className="record-list">{users.data.map((user) => <li className="account-editor" key={user.id}>
      <div className="record-summary"><div><strong>{user.display_name}</strong><small>{user.email}</small></div><Badge value={user.status} /></div>
      {user.id !== identity.id && <ManageAccount user={user} />}
    </li>)}</ul><Pagination offset={offset} setOffset={setOffset} count={users.data.length} /></>}
  </Panel>;
}

function Administration() {
  return <><Heading title="Administration" description="Manage system health, diagnostic schedules, and workspace accounts." action={<RunAction />} />
    <TabSections label="Administration sections" legacy={{ qa: "debug" }} tabs={[
      { id: "overview", label: "Overview", content: <AdministrationHealth /> },
      { id: "users", label: "Users", content: <Accounts /> },
      { id: "schedules", label: "Schedules", content: <ScheduleEditor /> },
      { id: "audit-logs", label: "Audit logs", content: <Panel title="Audit events"><AuditList /></Panel> },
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
  if (item?.admin && identity.role !== "admin") {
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
        { id: "browser", label: "Browser", description: "Set the limits and behavior of adaptive browser sessions.",
          content: <DomainSettings domain="adaptive-browser" title="Browser Automation" /> },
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
