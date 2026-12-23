"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { TabSections } from "./tab-sections";
import { CalendarClock, ChevronLeft, ChevronRight, ClipboardList, Layers3, Search, SlidersHorizontal, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Feedback, SectionPanel, Heading, EmptyState, MetricCard, StatusBadge } from "./ui";
import { api } from "@/lib/api";
import { Editor, type Schema } from "./candidate";
import { JobAssessment } from "./assessments";
import { useIdentity } from "./shell";

type Values = Record<string, unknown>;
type JobFields = {language_requirements?:string;
  source?: string; publisher?: string; title?: string; employer?: string; country?: string; city?: string;
  location?: string; employment_type?: string; work_arrangement?: string;
  salary_min?: number; salary_max?: number; currency?: string; salary_period?: string;
  source_url?: string; application_url?: string; application_method?: string;
  requisition?: string; ats?: string; posted?: string; expires?: string;
};
type Vacancy = {candidate_status?:string;retrieval?:string;processing?:string;
  id: string; details: JobFields; state: string; availability: string; created_at: string;
  last_seen_at: string; platforms?: string[];
  assessment_summary?: { state: string; score: number | null; threshold: number | null; language: string | null }; decision: { reason?: string; application?: {
    applied_on: string; outcome: string; notes?: string;
  } };
};
type Description = {
  id: string; original: string; checksum: string; created_at: string;
  metadata: { complete: boolean; language?: string; method: string };
};
type JobDetail = Vacancy & {automatic_retrieval?:boolean;execution?:{id:string;state:string};enrichment?:{state:string;reason:string;search?:boolean;retry?:boolean;links?:string[];shared?:string};
  description: Description | null; threshold: number | null;
  versions: { id: string; created_at: string; metadata: Description["metadata"] }[];
  sources: { id: string; source: string; details: JobFields; created_at: string; last_seen_at: string }[];
  history: { id: string; event: string; created_at: string; details: Values }[];
};
type Report = {
  execution_id: string; created_at: string; report: {
    status: string; error?: string; duration_ms?: number; ai_calls: number;
    metrics: Record<string, number>;
    sources: Record<string, { status: string; error?: string; message?: string; requests: number; encountered?: number;
      new_vacancies?: number; consolidated?: number; jd_unchanged?: number; jd_changed?: number }>;
  };
};
type Stats = {
  vacancies: number; new_today: number; new_week: number; previously_applied: number;
  skipped: number; preference_filtered: number; missing_details: number; expired: number; pending_assessment: number;
  consolidated_listings: number; potential_duplicates: number; last_run: Report | null; next_run: string | null;
};
type Config = Record<"job-sources" | "discovery-limits" | "discovery-schedule", Values> & {
  next_execution_at: string | null; scheduler_available: boolean;
};
type SourceRegistry = { capabilities: Record<string, {
  name: string; methods: string[]; status: string; credential: string;
}> };
type QueryList = {
  queries: { id: string; value: Values; last_run_at: string | null }[];
  suggested_keywords: string[];
};
type Pair = { id: string; left_id: string; right_id: string; left_job: JobFields; right_job: JobFields };

const title = (value: string) => value.replace(/[-_]/g, " ").replace(/^./, c => c.toUpperCase());
const date = (value?: string | null) => value ? new Date(value).toLocaleString() : "—";

function useRead<T>(path: string, interval?: number, enabled = true) {
  return useQuery({ queryKey: ["jobs", path], queryFn: () => api<T>(path), refetchInterval: interval, enabled });
}

function useWrite<T = unknown>() {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, method = "POST", data }: { path: string; method?: string; data?: unknown }) =>
      api<T>(path, { method, headers: { "x-csrf-token": identity.csrf },
        body: data === undefined ? undefined : JSON.stringify(data) }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}



export function DiscoverySummary({ expanded = false }: { expanded?: boolean }) {
  const stats = useRead<Stats>("/discovery/statistics", 12000);
  const data = stats.data;
  return <section className={`panel phase-panel discovery-summary ${expanded ? "expanded" : ""}`}>
    <div className="section-row"><h2>Job discovery</h2>{!expanded && <Link href="/jobs" className="text-link">View discovered jobs <ChevronRight size={14} /></Link>}</div>
    <Feedback error={stats.error} waiting={stats.isPending} />
    {data && <>
      <dl className="stat-grid">{[
        { label: "Unique vacancies", value: data.vacancies, Icon: Layers3 },
        { label: "New today", value: data.new_today, Icon: Sparkles },
        { label: "New in the last seven days", value: data.new_week, Icon: CalendarClock },
        { label: "Pending assessment", value: data.pending_assessment, Icon: ClipboardList },
      ].map(({ label, value, Icon }) => <MetricCard key={label} label={label} value={value} icon={<Icon size={16} />} />)}</dl>
      <dl className="stat-breakdown">{([
        ["Previously applied", data.previously_applied], ["Consolidated listings", data.consolidated_listings],
        ["Potential duplicates", data.potential_duplicates], ["Skipped manually", data.skipped],
        ["Preference checks", data.preference_filtered], ["Expired", data.expired], ["Awaiting details", data.missing_details],
      ] as const).map(([label, count]) => <div key={label}><dt>{label}</dt><dd>{count.toLocaleString("en")}</dd></div>)}</dl>
      <footer className="stat-footer">
        <p className="schedule-line"><CalendarClock size={16} aria-hidden="true" /><span>Next scheduled run</span>
          {data.next_run ? <time dateTime={data.next_run}>{date(data.next_run)}</time> : <StatusBadge>Not scheduled</StatusBadge>}</p>
        {data.last_run && <p className="muted">Last run {date(data.last_run.created_at)} · {title(data.last_run.report.status)}
          {data.last_run.report.error && ` · ${data.last_run.report.error}`}</p>}
      </footer>
    </>}
  </section>;
}

function saveFields(form: HTMLFormElement) {
  return Object.fromEntries([...new FormData(form)].filter(([, value]) => typeof value === "string" && value.trim()));
}

function PostingFields({ initial, jd, lockedSource }: { initial?: JobFields; jd?: Description | null; lockedSource?: boolean }) {
  const fields: [keyof JobFields, string, string?][] = [
    ["source_url", "Job posting URL", "url"], ["title", "Job title"], ["employer", "Employer"],
    ["location", "Location"], ["country", "Country"], ["city", "City"],
    ["employment_type", "Employment type"], ["work_arrangement", "Work arrangement"],
    ["application_url", "Application URL", "url"], ["requisition", "Employer requisition"],
    ["posted", "Posting date", "date"], ["expires", "Expiration date", "date"],
    ["salary_min", "Minimum salary", "number"], ["salary_max", "Maximum salary", "number"],
    ["currency", "Salary currency"], ["salary_period", "Salary period"],
  ];
  return <>
    <div className="field-grid">
      <label>Source platform<select name="source" defaultValue={initial?.source ?? "manual"}
        aria-readonly={lockedSource || undefined}>
        <option value="manual">Identify from URL or use manual</option>
        <option value="linkedin">LinkedIn</option><option value="indeed">Indeed</option>
        <option value="stepstone">Stepstone</option><option value="greenhouse">Greenhouse</option>
        <option value="lever">Lever</option>
      </select></label>
      {fields.map(([name, label, type]) => <label key={name}>{label}<input name={name}
        type={type ?? "text"} readOnly={lockedSource && name === "source_url"}
        defaultValue={initial?.[name] ?? undefined} maxLength={type === "url" ? 2048 : 250} /></label>)}
      <label>Application method<select name="application_method" defaultValue={initial?.application_method ?? "unknown"}>
        <option value="unknown">Unknown</option><option value="employer">Employer site</option>
        <option value="platform">Job board</option><option value="easy_apply">LinkedIn Easy Apply</option>
      </select></label>
    </div>
    <label>Description format<select name="description_format">
      <option value="text">Plain text</option><option value="html">Pasted HTML</option>
    </select></label>
    <label>Job description<textarea name="description" rows={8} maxLength={45000} defaultValue={jd?.original} /></label>
    <label>Description language<input name="description_language" maxLength={40} defaultValue={jd?.metadata.language ?? undefined} /></label>
  </>;
}

function postingData(form: HTMLFormElement) {
  const fields = saveFields(form) as Record<string, string | number>;
  for (const name of ["salary_min", "salary_max"]) {
    if (fields[name] !== undefined) fields[name] = Number(fields[name]);
  }
  return fields;
}

function ImportJobs({ onImported }: { onImported: (id: string) => void }) {
  const [kind, setKind] = useState("manual");
  const [alertFormat, setAlertFormat] = useState("text");
  const [content, setContent] = useState("");
  const input = useWrite<{ job_id?: string; jobs?: string[]; duplicate_import?: boolean; links?: number; retrieval?: string }>();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    let data: Values;
    if (kind === "application") {
      const fields = postingData(form);
      const { applied_on, notes, outcome, ...posting } = fields;
      data = { posting, applied_on, outcome, notes };
    } else data = kind === "alert" ? saveFields(form) : postingData(form);
    const route = kind === "alert" ? "import-alert" : kind === "application" ? "import-previous-application" : "import-url";
    input.mutate({ path: `/jobs/${route}`, data }, { onSuccess: result => {
      if (result.job_id) onImported(result.job_id);
      else { form.reset(); setContent(""); }
    } });
  }
  return <SectionPanel title="Import jobs">
    <label>Import method<select value={kind} onChange={event => { setKind(event.target.value); input.reset(); }}>
      <option value="manual">Job URL or description</option>
      <option value="alert">Native job alert</option>
      <option value="application">Previously applied job</option>
    </select></label>
    <form className="form" key={kind} onSubmit={submit}>
      {kind === "alert" ? <>
        <label>Alert format<select name="format" value={alertFormat} onChange={event => setAlertFormat(event.target.value)}>
          <option value="text">Plain text</option><option value="html">HTML</option><option value="eml">Email source (.eml)</option>
        </select></label>
        {alertFormat === "eml" && <label>Read an .eml file<input type="file" accept=".eml,message/rfc822"
          onChange={async event => { const file = event.target.files?.[0]; if (file && file.size <= 55000) setContent(await file.text()); }} /></label>}
        <label>Alert content<textarea name="content" maxLength={55000} rows={8} required value={content}
          onChange={event => setContent(event.target.value)} /></label>
      </> : <>
        <p>Paste a description to make a URL-only vacancy ready for review. Job board URLs are saved as links.</p>
        <PostingFields />
        {kind === "application" && <div className="field-grid">
          <label>Application date<input type="date" name="applied_on" required /></label>
          <label>Outcome<select name="outcome"><option value="submitted">Submitted</option>
            <option value="confirmed">Confirmed</option><option value="interview">Interview</option>
            <option value="rejected">Rejected by employer</option><option value="offer">Offer</option>
            <option value="withdrawn">Withdrawn</option><option value="unknown">Unknown</option>
          </select></label>
          <label>Notes<textarea name="notes" maxLength={2500} rows={3} /></label>
        </div>}
      </>}
      <button className="button primary" disabled={input.isPending}>Import {kind === "alert" ? "alert" : "job"}</button>
    </form>
    <Feedback error={input.error} />
    {input.data?.links && <p role="status">{input.data.duplicate_import ? "Alert already imported." : `Imported ${input.data.links} job links.`}</p>}
  </SectionPanel>;
}

function VacancyList({ onImport }: { onImport: () => void }) {
  const batch=useWrite<{count:number}>();
  const [focus,setFocus]=useState("");
  const [filter, setFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const list = useRead<{ items: Vacancy[]; total: number }>(`/jobs?offset=${offset}&${filter}`, 12000);
  const [advanced, setAdvanced] = useState(false);
  const activeFilters = Array.from(new URLSearchParams(filter))
    .filter(([name, value]) => name !== "order" || value !== "recent");
  const advancedCount = activeFilters.filter(([name]) => name !== "q" && name !== "state").length;
  const total = list.data?.total ?? 0;
  return <SectionPanel title="Vacancies">
    <form className="filter-form" onReset={() => { setFilter(""); setOffset(0); }} onSubmit={event => {
      event.preventDefault();
      const values = saveFields(event.currentTarget);
      setFilter(new URLSearchParams(values as Record<string, string>).toString());
      setOffset(0);
    }}>
      <div className="filter-toolbar">
        <label>Search vacancies<input name="q" maxLength={250} placeholder="Job title, employer or location" /></label>
        <label>Processing state<select name="state"><option value="">All</option>
          <option value="pending_assessment">Pending assessment</option><option value="details_pending">Awaiting details</option>
          <option value="applied">Previously applied</option><option value="skipped_manual">Skipped manually</option>
          <option value="skipped_preference">Excluded by preference</option>
          <option value="preference_review">Preference review</option><option value="requires_review">Requires review</option></select></label>
        <button type="button" className={`button filter-toggle ${advancedCount ? "filter-active" : ""}`}
          aria-label="Advanced filters" title="Advanced filters" aria-expanded={advanced}
          aria-controls="vacancy-advanced-filters" onClick={() => setAdvanced(!advanced)}>
          <SlidersHorizontal size={17} aria-hidden="true" />{advancedCount > 0 && <span aria-label={`${advancedCount} active filters`}>{advancedCount}</span>}</button>
        <button className="button primary">Apply filters</button>
      </div>
      <div id="vacancy-advanced-filters" className="filter-panel" hidden={!advanced}>
        <div className="field-grid">
          <label>Source<select name="source"><option value="">All sources</option>{["linkedin", "indeed", "stepstone", "greenhouse", "lever", "adzuna", "jooble", "arbeitnow", "personio", "rest", "mcp", "manual"]
            .map(source => <option key={source} value={source}>{title(source)}</option>)}</select></label>
          <label>Availability<select name="availability"><option value="">All</option>
            {["active", "unknown", "closed", "removed", "expired", "temporarily_unavailable"].map(status =>
              <option key={status} value={status}>{title(status)}</option>)}</select></label>
          {["employer", "title", "country", "city", "employment_type", "work_arrangement"].map(field =>
            <label key={field}>{title(field)}<input name={field} maxLength={80} /></label>)}
          <label>Discovered from<input type="date" name="discovered_after" /></label>
          <label>Posted from<input type="date" name="posted_after" /></label>
          <label>Sort<select name="order"><option value="recent">Newest first</option>
            <option value="oldest">Oldest first</option><option value="title">Title</option></select></label>
          <label className="check"><input type="checkbox" name="review" value="true" />Potential duplicates</label>
        </div>
      </div>
      {(advanced || activeFilters.length > 0) && <button className="button" type="reset">Reset filters</button>}
    </form>
    <Feedback error={list.error} waiting={list.isPending} />
    {list.data?.items.length === 0 && <div className="vacancy-empty"><Search size={22} aria-hidden="true" />
      {activeFilters.length ? <EmptyState title="No vacancies match these filters">Try broadening your search or reset your filters.</EmptyState>
        : <><EmptyState title="No discovered vacancies">Import a vacancy to start your workspace.</EmptyState>
          <button type="button" className="button" onClick={onImport}>Import a vacancy</button></>}
    </div>}
    <label>Focus on this page<select value={focus} onChange={event=>setFocus(event.target.value)}><option value="">All vacancies</option><option value="qualified">Qualified</option><option value="actionable">Needs attention</option></select></label>
      {list.data?.items.some(
        (j) =>
          j.retrieval &&
          !["retrieval_unavailable", "retrieving"].includes(j.retrieval),
      ) && (
        <button
          className="button"
          disabled={batch.isPending}
          onClick={() => batch.mutate({ path: "/jobs/retry-incomplete" })}
        >
          Retry incomplete vacancies · up to 10 from one source
        </button>
      )}
      {batch.data && (
        <p role="status">
          Queued {batch.data.count} for retrieval. Check progress in discovery
          history.
        </p>
      )}
      <Feedback error={batch.error} />
    <ul className="record-list">{list.data?.items.filter(job=>!focus || (focus==="qualified"?job.assessment_summary?.state==="qualified":(!job.details.employer || ["retrieval_unavailable","input_required","assessment_failed","requires_review","preference_review"].includes(job.retrieval??job.assessment_summary?.state??job.state)))).map(job => <li className="phase-record job-card" key={job.id}>
      <Link className="text-link" href={`/jobs/${job.id}`}>{job.details.title || "Untitled vacancy"}</Link>
      <p>{[job.details.employer, job.details.location ?? job.details.city, job.details.employment_type,
        job.details.work_arrangement].filter(Boolean).join(" · ")}</p>
      <div className="job-signals">
        <StatusBadge>{title(job.candidate_status??job.processing??job.retrieval??job.assessment_summary?.state ?? job.state)}</StatusBadge>
        {!job.details.employer&&<StatusBadge>Employer missing</StatusBadge>}
        {job.assessment_summary?.score != null && <span className="match-signal">
          <span>{job.assessment_summary.score}% professional match</span>
          <progress aria-label="Professional match" max={100} value={job.assessment_summary.score} />
        </span>}
        {job.assessment_summary?.language && <StatusBadge>Language {title(job.assessment_summary.language)}</StatusBadge>}
      </div>
      <small>{[title(job.availability), job.platforms?.map(title).join(", "),
        job.details.posted ? `Posted ${job.details.posted}` : null, `Discovered ${date(job.created_at)}`]
        .filter(Boolean).join(" · ")}</small>
    </li>)}</ul>
    {list.data && <footer className="results-toolbar">
      <small role="status">{total.toLocaleString("en")} matching vacancies</small>
      {(total > 25 || offset > 0) && <nav aria-label="Vacancy pagination" className="results-pages">
        <button className="button small-button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}><ChevronLeft size={15} aria-hidden="true" />Previous</button>
        <small>Page {Math.floor(offset / 25) + 1}{total > 0 && ` of ${Math.max(Math.ceil(total / 25), Math.floor(offset / 25) + 1)}`}</small>
        <button className="button small-button" disabled={offset + 25 >= total} onClick={() => setOffset(offset + 25)}>Next<ChevronRight size={15} aria-hidden="true" /></button>
      </nav>}
    </footer>}
  </SectionPanel>;
}

function DuplicateReview() {
  const [offset, setOffset] = useState(0);
  const pairs = useRead<Pair[]>(`/jobs/duplicates?offset=${offset}`);
  const write = useWrite();
  return <SectionPanel title="Potential duplicates">
    <Feedback error={pairs.error ?? write.error} waiting={pairs.isPending} saved={write.isSuccess} />
    {pairs.data?.length === 0 && <p className="muted">No vacancies need duplicate review.</p>}
    <ul className="record-list">{pairs.data?.map(pair => <li className="phase-record" key={pair.id}>
      <p><Link className="text-link" href={`/jobs/${pair.left_id}`}>{pair.left_job.title || "Untitled vacancy"}</Link>
        {" · "}{pair.left_job.employer || "Unknown employer"} · {pair.left_job.location || "Unknown location"}</p>
      <p><Link className="text-link" href={`/jobs/${pair.right_id}`}>{pair.right_job.title || "Untitled vacancy"}</Link>
        {" · "}{pair.right_job.employer || "Unknown employer"} · {pair.right_job.location || "Unknown location"}</p>
      <div className="phase-actions">{(["confirm", "reject"] as const).map(action => <button key={action} className="button"
        disabled={write.isPending} onClick={() => write.mutate({ path: `/jobs/duplicates/${pair.id}/${action}` })}>
        {action === "confirm" ? "Merge vacancies" : "Keep separate"}</button>)}</div>
    </li>)}</ul>
    {offset > 0 && <button className="button" onClick={() => setOffset(offset - 25)}>Previous</button>}
    {pairs.data?.length === 25 && <button className="button" onClick={() => setOffset(offset + 25)}>Next</button>}
  </SectionPanel>;
}

function QueryEditor({ schema }: { schema: Schema }) {
  const registry = useRead<QueryList>("/job-search-queries");
  const write = useWrite();
  const [adding, setAdding] = useState(false);
  return <SectionPanel title="Search queries">
    <Feedback error={registry.error ?? write.error} waiting={registry.isPending} saved={write.isSuccess} />
    {!!registry.data?.suggested_keywords.length && <p>Target titles from your preferences
      {" · "}{registry.data.suggested_keywords.join(", ")}</p>}
    {registry.data?.queries.map(query => <details className="phase-record" key={query.id}>
      <summary>{String(query.value.keywords)} · {query.value.enabled ? "Enabled" : "Disabled"}</summary>
      <p>Last used {date(query.last_run_at)}</p>
      <Editor model={schema} initial={query.value} busy={write.isPending}
        save={(value, done) => write.mutate({ path: `/job-search-queries/${query.id}`, method: "PUT", data: value }, { onSuccess: done })} />
      <div className="phase-actions"><button className="button" disabled={write.isPending || !query.value.enabled}
        onClick={() => write.mutate({ path: `/job-search-queries/${query.id}/run` })}>Run query</button>
      <button className="button" disabled={write.isPending} onClick={() => write.mutate({
        path: `/job-search-queries/${query.id}`, method: "DELETE",
      })}>Archive query</button></div>
    </details>)}
    {adding ? <Editor model={schema} initial={{}} busy={write.isPending} title="Add search query"
      save={(value, done) => write.mutate({ path: "/job-search-queries", data: value }, {
        onSuccess: () => { done(); setAdding(false); },
      })} /> : <button className="button" onClick={() => setAdding(true)}>New search query</button>}
  </SectionPanel>;
}

function RunReports() {
  const [offset, setOffset] = useState(0);
  const reports = useRead<Report[]>(`/discovery/runs?offset=${offset}`, 3500);
  const write = useWrite();
  return <SectionPanel title="Discovery runs">
    <button className="button primary" disabled={write.isPending} onClick={() => write.mutate({
      path: "/discovery/run",
    })}>Run discovery now</button>
    <Feedback error={reports.error ?? write.error} waiting={reports.isPending} />
    {reports.data?.length === 0 && <p className="muted">No discovery runs yet.</p>}
    {reports.data?.map(row => <details className="phase-record" key={row.execution_id}>
      <summary>{date(row.created_at)} · {title(row.report.status)}</summary>
      {row.report.error && <p className="notice error">{row.report.error}</p>}
      <p>AI calls {row.report.ai_calls}{row.report.duration_ms !== undefined ? ` · ${(row.report.duration_ms / 1000).toFixed(1)} seconds` : ""}</p>
      <dl className="job-stats">{Object.entries(row.report.metrics).map(([key, value]) =>
        <div key={key}><dt>{title(key)}</dt><dd>{value}</dd></div>)}</dl>
      <ul className="record-list">{Object.entries(row.report.sources).map(([source, result]) => <li key={source}>
        <p><strong>{source}</strong> · {title(result.status)}{(result.error ?? result.message) && ` · ${result.error ?? result.message}`}</p>
        <small>{result.requests} requests · {result.encountered ?? 0} listings · {result.new_vacancies ?? 0} new vacancies
          {" · "}{result.consolidated ?? 0} consolidated · {result.jd_unchanged ?? 0} unchanged JDs · {result.jd_changed ?? 0} revised JDs</small>
      </li>)}</ul>
      {["queued", "running"].includes(row.report.status) && <button className="button" disabled={write.isPending}
        onClick={() => write.mutate({ path: `/discovery/runs/${row.execution_id}/cancel` })}>Cancel discovery</button>}
    </details>)}
    {offset > 0 && <button className="button" onClick={() => setOffset(offset - 20)}>Previous</button>}
    {reports.data?.length === 20 && <button className="button" onClick={() => setOffset(offset + 20)}>Next</button>}
  </SectionPanel>;
}

function DiscoverySettings() {
  const sources = useRead<SourceRegistry>("/job-sources");
  const settings = useRead<Config>("/discovery/configuration");
  const schemas = useRead<Record<string, Schema>>("/discovery/field-schemas");
  const write = useWrite<{ status?: string; message?: string; listings?: number }>();
  const [testBoard, setTestBoard] = useState(false);
  const domains = { "job-sources": "Employer feeds", "discovery-schedule": "Discovery schedule",
    "discovery-limits": "Resource limits" } as const;
  return <>
    <SectionPanel title="Source availability">
      <Link className="text-link" href="/integrations?tab=job-sources">Configure discovery integrations</Link>
      <Feedback error={sources.error ?? settings.error ?? schemas.error} waiting={sources.isPending || settings.isPending} />
      <ul className="record-list">{Object.entries(sources.data?.capabilities ?? {}).map(([key, info]) =>
        <li className="phase-record" key={key}><strong>{info.name}</strong> · {info.status}
          <p>{info.methods.join(", ")} · {info.credential}</p></li>)}</ul>
      <button className="button" onClick={() => { setTestBoard(!testBoard); write.reset(); }}>Validate an employer feed</button>
      {testBoard && schemas.data?.board && <Editor model={schemas.data.board} initial={{}} busy={write.isPending}
        title="Check connection" save={(value, done) => write.mutate({ path: "/job-sources/validate", data: value }, { onSuccess: done })} />}
      {write.data?.status && <p role="status">{title(write.data.status)}
        {write.data.listings !== undefined && ` · ${write.data.listings} listings`}
        {write.data.message && ` · ${write.data.message}`}</p>}
    </SectionPanel>
    <Feedback error={write.error} saved={write.isSuccess && !write.data?.status} />
    {settings.data && schemas.data && Object.entries(domains).map(([key, heading]) =>
      <SectionPanel key={key} title={heading}>
        {key === "discovery-schedule" && <p>Next run {date(settings.data.next_execution_at)} ·
          {" "}{settings.data.scheduler_available ? "Scheduler enabled on server" : "Server scheduler disabled"}</p>}
        <Editor model={schemas.data[key]} initial={settings.data[key as keyof typeof domains]} busy={write.isPending}
          save={(value, done) => write.mutate({ path: `/discovery/configuration/${key}`, method: "PUT", data: value }, { onSuccess: done })} />
      </SectionPanel>)}
    {schemas.data?.query && <QueryEditor schema={schemas.data.query} />}
  </>;
}

export function DiscoveredJobs() {
  const router = useRouter();
  return <div className="phase-content">
    <Heading title="Jobs" description="Find vacancies from employer feeds and keep a history of jobs you import or review." />
    <TabSections label="Job discovery sections" tabs={[
      { id: "vacancies", label: "Vacancies", content: <><DiscoverySummary expanded /><VacancyList onImport={() => router.push("/jobs?tab=import")} /></> },
      { id: "import", label: "Import jobs", content: <ImportJobs onImported={id => router.push(`/jobs/${id}`)} /> },
      { id: "duplicates", label: "Duplicate review", content: <DuplicateReview /> },
      { id: "sources", label: "Discovery sources", content: <DiscoverySettings /> },
      { id: "history", label: "Discovery history", content: <RunReports /> },
    ]} />
  </div>;
}

function OriginalDescription({ text }: { text: string }) {
  const blocks = text.split(/\r?\n/);
  return (
    <article className="vacancy-copy">
      {blocks.map((raw, i) => {
        const line = raw.trim();
        if (!line) return null;
        if (/^([•*–-]|\d+[.)])\s/.test(line))
          return (
            <div key={i} className="vacancy-point">
              {line}
            </div>
          );
        if (
          line.length < 80 &&
          (/:$/.test(line) ||
            /^(responsibilities|requirements|qualifications|benefits|about (us|the role)|your profile|deine aufgaben|ihr profil|wir bieten|anforderungen)$/i.test(
              line,
            ))
        )
          return <h3 key={i}>{line}</h3>;
        return <p key={i}>{line}</p>;
      })}
    </article>
  );
}

export function VacancyDetails({ id }: { id: string }) {
  const locale = useQuery({
    queryKey: ["/settings"],
    queryFn: () => api<{ locale: string }>("/settings"),
  });
  const de = locale.data?.locale?.startsWith("de") ?? false;
  const t = (en: string, german: string) => (de ? german : en);
  const job = useRead<JobDetail>(`/jobs/${id}`, 6000);
  const write = useWrite<{ id?: string }>();
  const [selectedVersion, setSelectedVersion] = useState("");
  const version = useRead<Description>(
    `/jobs/${id}/versions/${selectedVersion}`,
    undefined,
    !!selectedVersion,
  );
  const [editing, setEditing] = useState(false);
  const [markApplied, setMarkApplied] = useState(false);
  const router = useRouter();
  const data = job.data;
  const description = selectedVersion ? version.data : data?.description;
  const destination = data?.details.application_url;
  const details = data?.details;
  const resolution = data?.history.find(row => row.event === "resolution");
  const attribution = resolution?.details.url;
  const source = details?.source_url ?? data?.sources.find((s) => s.details.source_url)?.details
    .source_url;
  const info = data?.enrichment;
  const available = ["retrieval_available", "retry_pending"].includes(
    info?.state ?? "",
  );
  const automatic = available && data?.automatic_retrieval;
  const retrieving = info?.state === "retrieving";
  const refresh = () => write.mutate({ path: `/jobs/${id}/refresh` });
  return (
    <div className="phase-content vacancy-view">
      <Link className="text-link" href="/jobs">
        Back to discovered jobs
      </Link>
      <Feedback
        error={job.error ?? write.error}
        waiting={job.isPending}
        saved={write.isSuccess}
      />
      {data && details && (
        <>
          <header className="vacancy-title">
            <div>
              <h1>
                {details.title || t("Untitled vacancy", "Stelle ohne Titel")}
              </h1>
              <p>
                {[
                  details.employer,
                  details.location || details.city,
                  details.work_arrangement,
                  details.employment_type,
                ]
                  .filter((v) => v && v !== "unknown")
                  .join("  ·  ")}
              </p>
              {source && (
                <a
                  href={source}
                  className="text-link"
                  target="_blank"
                  rel="noreferrer"
                >
                  {t("Open original vacancy", "Originalanzeige öffnen")} ↗
                </a>
              )}
            </div>
            <StatusBadge>
              {title(data.candidate_status ?? data.state)}
            </StatusBadge>
          </header>
          <div className="vacancy-layout">
            <div className="phase-content">
              {resolution && typeof attribution === "string" && !selectedVersion && data.description?.metadata.method===resolution?.details.method && (
                <section className="panel phase-panel">
                  <h2>{t("Where we found this job","Quellen der Stelle")}</h2>
                  <p>{t("Discovered through","Gefunden über")} {details.source==="linkedin"?"LinkedIn":title(details.source??"job alert")}.{" "}
                  <a className="text-link" href={attribution} target="_blank" rel="noreferrer">{t("Verified employer posting","Bestätigte Arbeitgeberanzeige")} ↗</a></p>
                  <details><summary>{t("Source details","Quellendetails")}</summary>
                  <p>{String(resolution.details.provider)} · {title(String(resolution.details.method))} · {new Date(resolution.created_at).toLocaleString()}</p></details>
                </section>
              )}
              {data.execution && (
                <Link
                  className="button primary"
                  href={`/applications?application=${data.execution.id}`}
                >
                  View application
                </Link>
              )}
              {info?.state ? (
                <section className="panel phase-panel">
                  <div className="fit-intro" role="status">
                    <Sparkles size={30} />
                    <div>
                      <small>
                        JobRovo · {t("Vacancy discovered", "Stelle gefunden")}
                      </small>
                      <h2>
                        {retrieving
                          ? t(
                              "Finding job details",
                              "Stellendetails werden gesucht",
                            )
                          : automatic
                            ? t(
                                "Waiting for automatic retrieval",
                                "Automatischer Abruf vorgemerkt",
                              )
                            : available
                              ? t(
                                  "Find the job description",
                                  "Stellenbeschreibung abrufen",
                                )
                              : t(
                                  "Job description needed",
                                  "Stellenbeschreibung erforderlich",
                                )}
                      </h2>
                      <p>
                        {automatic && !info.search
                          ? t(
                              "Your agent will check the employer feed on its next available run.",
                              "Der Agent prüft die Quelle beim nächsten Lauf.",
                            )
                          : info.reason}
                      </p>
                    </div>
                  </div>
                  {info.shared && <Link className="text-link" href="/settings?tab=vacancy-search">{t("Check search settings","Sucheinstellungen prüfen")}</Link>}
                  {!!info.links?.length && <details><summary>{t("Compare possible matches","Mögliche Treffer vergleichen")}</summary>
                    {info.links.map((link,index)=><p key={link}><a className="text-link" target="_blank" rel="noreferrer" href={link}>{t("Posting","Anzeige")} {index+1} · {new URL(link).hostname} ↗</a></p>)}
                  </details>}
                  {!retrieving && !automatic && (
                    <div className="phase-actions">
                      {available && (
                        <button
                          className="button primary"
                          disabled={write.isPending}
                          onClick={refresh}
                        >
                          {t("Retrieve job details", "Details abrufen")}
                        </button>
                      )}
                      <button
                        className={available ? "button" : "button primary"}
                        onClick={() => setEditing(!editing)}
                      >
                        {editing
                          ? t("Cancel", "Abbrechen")
                          : t(
                              "Add job description",
                              "Stellenbeschreibung hinzufügen",
                            )}
                      </button>
                      {info.state === "input_required" && info.retry !== false && !info.shared && (
                        <button
                          className="button"
                          disabled={write.isPending}
                          onClick={refresh}
                        >
                          {t("Retry retrieval", "Erneut abrufen")}
                        </button>
                      )}
                    </div>
                  )}
                </section>
              ) : (
                <JobAssessment jobId={id} employer={details.employer} de={de} />
              )}
              {editing && (
                <form
                  className="panel form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    write.mutate(
                      {
                        path: `/jobs/${id}/edit`,
                        data: postingData(event.currentTarget),
                      },
                      { onSuccess: () => setEditing(false) },
                    );
                  }}
                >
                  {info?.state ? (
                    <>
                      <label>
                        Job title
                        <input
                          required
                          name="title"
                          defaultValue={details.title}
                        />
                      </label>
                      <label>
                        Employer (optional)
                        <input
                          name="employer"
                          defaultValue={details.employer}
                        />
                      </label>
                      <label>
                        Job description
                        <textarea
                          required
                          autoFocus
                          name="description"
                          rows={10}
                          minLength={40}
                          maxLength={45000}
                          defaultValue={data.description?.original}
                        />
                      </label>
                    </>
                  ) : (
                    <PostingFields
                      initial={{
                        ...details,
                        source_url: data.sources[0]?.details.source_url,
                      }}
                      jd={data.description}
                      lockedSource
                    />
                  )}
                  <button className="button primary" disabled={write.isPending}>
                    Save vacancy
                  </button>
                </form>
              )}
              {description && !editing && (
                <SectionPanel
                  title={
                    description.metadata.complete
                      ? t("Job description", "Stellenbeschreibung")
                      : t("Description excerpt", "Auszug")
                  }
                >
                  {data.versions.length > 1 && (
                    <label>
                      JD revision
                      <select
                        value={selectedVersion}
                        onChange={(event) =>
                          setSelectedVersion(event.target.value)
                        }
                      >
                        <option value="">Selected for assessment</option>
                        {data.versions.map((row) => (
                          <option key={row.id} value={row.id}>
                            {date(row.created_at)} ·{" "}
                            {title(row.metadata.method)}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <Feedback
                    error={version.error}
                    waiting={!!selectedVersion && version.isPending}
                  />
                  <OriginalDescription text={description.original} />
                </SectionPanel>
              )}
            </div>
            <aside className="phase-content">
              {!details.employer && (
                <p className="notice">
                  You can assess this role now if the description is complete.
                  Confirm the employer before preparing documents.
                </p>
              )}
              <section className="panel">
                <h3>{t("Vacancy details", "Stellendetails")}</h3>
                <dl className="job-stats">
                  <div>
                    <dt>First discovered</dt>
                    <dd>{date(data.created_at)}</dd>
                  </div>
                  <div>
                    <dt>Last seen</dt>
                    <dd>{date(data.last_seen_at)}</dd>
                  </div>
                  {Object.entries({
                    posted: details.posted,
                    expires: details.expires,
                    language_requirements: details.language_requirements,
                    country: details.country,
                    requisition: details.requisition,
                    ats: details.ats,
                    application_method:
                      details.application_method === "unknown"
                        ? null
                        : details.application_method,
                    salary:
                      details.salary_min !== undefined &&
                      details.salary_min !== null
                        ? [
                            details.salary_min,
                            details.salary_max,
                            details.currency,
                            details.salary_period,
                          ]
                            .filter(Boolean)
                            .join(" · ")
                        : null,
                  })
                    .filter(([, value]) => value)
                    .map(([field, value]) => (
                      <div key={field}>
                        <dt>{title(field)}</dt>
                        <dd>{value}</dd>
                      </div>
                    ))}
                </dl>
                {destination && (
                  <a
                    className="text-link"
                    href={destination}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open application destination
                  </a>
                )}
                {data.decision.application && (
                  <p>
                    Previously applied on {data.decision.application.applied_on}{" "}
                    · {title(data.decision.application.outcome)}
                    {data.decision.application.notes &&
                      ` · ${data.decision.application.notes}`}
                  </p>
                )}
                {data.decision.reason && <p>{data.decision.reason}</p>}
              </section>
              <section className="panel phase-panel">
                <details>
                  <summary>{t("Vacancy actions", "Aktionen")}</summary>
                  {!info?.state && data.sources.length > 0 && (
                    <div className="phase-actions">
                      <button
                        className="button"
                        onClick={() => setEditing(!editing)}
                      >
                        {editing ? "Cancel" : "Edit job details"}
                      </button>
                      {data.sources.some((item) =>
                        ["greenhouse", "lever"].includes(item.source),
                      ) && (
                        <button
                          className="button"
                          disabled={write.isPending}
                          onClick={refresh}
                        >
                          Refresh from employer feed
                        </button>
                      )}
                    </div>
                  )}
                  {!["applied", "requires_review"].includes(data.state) && (
                    <div className="phase-actions">
                      <button
                        className="button"
                        disabled={write.isPending}
                        onClick={() => {
                          const skipping = data.state !== "skipped_manual";
                          const reason = skipping
                            ? window.prompt("Optional reason for skipping", "")
                            : "";
                          if (reason !== null)
                            write.mutate({
                              path: `/jobs/${id}/${skipping ? "skip" : "restore"}`,
                              data: { reason },
                            });
                        }}
                      >
                        {data.state === "skipped_manual"
                          ? "Restore vacancy"
                          : "Skip vacancy"}
                      </button>
                      {data.description?.metadata.complete ? (
                        <button
                          className="button"
                          disabled={write.isPending}
                          onClick={() =>
                            write.mutate({
                              path: `/jobs/${id}/request-assessment`,
                              data: {},
                            })
                          }
                        >
                          Request future assessment
                        </button>
                      ) : null}
                      <button
                        className="button"
                        onClick={() => setMarkApplied(!markApplied)}
                      >
                        Mark as previously applied
                      </button>
                    </div>
                  )}
                  {markApplied && (
                    <form
                      className="form"
                      onSubmit={(event) => {
                        event.preventDefault();
                        write.mutate(
                          {
                            path: `/jobs/${id}/applied`,
                            data: saveFields(event.currentTarget),
                          },
                          {
                            onSuccess: () => setMarkApplied(false),
                          },
                        );
                      }}
                    >
                      <label>
                        Application date
                        <input type="date" name="applied_on" required />
                      </label>
                      <label>
                        Notes
                        <textarea name="notes" rows={3} maxLength={2500} />
                      </label>
                      <button
                        className="button primary"
                        disabled={write.isPending}
                      >
                        Save previous application
                      </button>
                    </form>
                  )}
                </details>
                <details>
                  <summary>{t("Source listings", "Quellen")}</summary>
                  <ul className="record-list">
                    {data.sources.map((source) => (
                      <li className="phase-record" key={source.id}>
                        <strong>{title(source.source)}</strong>
                        {source.details.publisher &&
                          ` · ${source.details.publisher}`}
                        <p>
                          First seen {date(source.created_at)} · Last seen{" "}
                          {date(source.last_seen_at)}
                        </p>
                        <div className="phase-actions">
                          {source.details.source_url && (
                            <a
                              className="text-link"
                              href={source.details.source_url}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Open original listing
                            </a>
                          )}
                          {data.sources.length > 1 && (
                            <button
                              className="button"
                              disabled={write.isPending}
                              onClick={() =>
                                write.mutate(
                                  {
                                    path: `/jobs/${id}/separate`,
                                    data: { listing_id: source.id },
                                  },
                                  {
                                    onSuccess: (result) => {
                                      if (result.id)
                                        router.push(`/jobs/${result.id}`);
                                    },
                                  },
                                )
                              }
                            >
                              Separate listing
                            </button>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                </details>
                <details>
                  <summary>{t("Processing history", "Verlauf")}</summary>
                  <ul className="record-list">
                    {data.history.map((row) => (
                      <li key={row.id} className="phase-record">
                        <strong>{title(row.event)}</strong> ·{" "}
                        {date(row.created_at)}
                        {typeof row.details.reason === "string" &&
                          row.details.reason && <p>{row.details.reason}</p>}
                      </li>
                    ))}
                  </ul>
                </details>
              </section>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
