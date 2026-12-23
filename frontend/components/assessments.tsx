"use client";

import { Heading, Feedback, SectionPanel } from "./ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { TabSections } from "./tab-sections";
import { useEffect,useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { PrepareJobDocuments } from "./documents";

type SourceLink = { document_id: string; title: string; page: number };
type Requirement = {
  supporting_documents?: SourceLink[];
  id: string; category?: string; language?: string; description: string; evidence?: string;
  necessity: string; result: string; level?: string; lower?: string; upper?: string;
  code?: string; condition?: string; group?: string; interpretation?: string; confidence?: number;
};
type Gate = { status: string; requirements: Requirement[] };
type Match = {
  verified_months?: number;
  requirement: Requirement;
  status: string;
  explanation: string;
  candidate_ids: string[];
  supporting_documents?: SourceLink[];
};
type Coverage = {
  counts: Record<string, number>;
  excluded: number;
  limited: boolean;
  incomplete: boolean;
  profile_version?: number;
  cv_version?: number;
  updated?: string;
};
type Result = {
  error?: string;
  provisional?: boolean;
  coverage?: Coverage;
  input_id?: string;
  method?: string;
  outcome: string;
  reasons: string[];
  score?: number | null;
  threshold?: number | null;
  professional_gate?: string;
  language?: Gate;
  additional?: Gate;
  categories?: Record<string, { score: number; explanation: string }>;
  matches?: Match[];
  effective_weights?: Record<string, number>;
  configured_weights?: Record<string, number>;
};
type Decision = {
  id: string;
  created_at: string;
  result: Result;
  outcome: string;
};
type Detail = {
  coverage?: Coverage;
  method_changed?: boolean;
  run?: {
    id: string;
    status: string;
    stage?: string;
    item?: { state: string; error?: string };
  };
  verified_languages?: { name: string; level: string }[];
  state: string;
  current: boolean;
  blocking_reason: string | null;
  decision: Decision | null;
  artifacts: Record<
    string,
    {
      id: string;
      metadata: {
        provider: string;
        model: string;
        prompt: number;
        schema: number;
      };
    }
  >;
};
type AssessmentRun = {
  id: string; created_at: string; error_summary?: string | null;
  report: {business_status?:string;summary?:Record<string,number>; status: string; ai_calls: number; cached_stages: number; duration_ms?: number;
    items: { stage?:string;category?:string;job_id: string; state: string; cached_stages?: number; error?: string }[] };
};
type Settings = { consent: boolean; automatic: boolean; batch_size: number;
  ai_calls_per_run: number; declared_no_languages: boolean };
type Review = { id: string; job_id: string; vacancy: { title?: string; employer?: string };
  assessment: Result };
type Qualification = { job_id: string; qualification_key: string; vacancy: { title?: string; employer?: string };
  result: Result; qualified_at: string };
type Statistics = { runs: number; recorded_calls: number; cache_hits: number; observed_attempts: number;
  reported_tokens: number | null; estimated_cost_usd: number | null; attempts_without_cost: number;
  historical_outcomes: Record<string, number> };
const title = (value: string) => value.replace(/[-_]/g, " ").replace(/^./, c => c.toUpperCase());
const formatDate = (value: string) => new Date(value).toLocaleString();

function useAssessment<T>(path: string, interval?: number) {
  return useQuery({ queryKey: ["assessment", path], queryFn: () => api<T>(path), refetchInterval: interval });
}
function useWrite<T>() {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, data, method = "POST" }: { path: string; data?: unknown; method?: string }) =>
      api<T>(path, { method, headers: { "x-csrf-token": identity.csrf },
        body: data === undefined ? undefined : JSON.stringify(data) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["assessment"] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}
function Evidence({ evidence }: { evidence?: string }) {
  return evidence ? <blockquote>{evidence}</blockquote> : null;
}
function SupportingLinks({ sources }: { sources?: SourceLink[] }) {
  if (!sources?.length) return null;
  const unique = [...new Map(sources.map(source => [`${source.document_id}:${source.page}`, source])).values()];
  return <ul className="record-list">{unique.map(source =>
    <li key={`${source.document_id}:${source.page}`}><Link className="text-link"
      href={`/profile?tab=documents&document=${source.document_id}`}>{source.title} · Page or section {source.page}</Link></li>,
  )}</ul>;
}
function GateDetails({ name, gate }: { name: string; gate?: Gate }) {
  return <section className="phase-content"><h3>{name}</h3>
    {gate ? <>
      <p>{title(gate.status)}</p>
      {gate.requirements.length === 0 && <p>No mandatory requirements were extracted for this gate.</p>}
      <ul className="record-list">{gate.requirements.map(item => <li className="phase-record" key={item.id}>
        <strong>{item.language ? `${item.language} · ` : ""}{item.description}</strong>
        <p>{title(item.necessity)} · {title(item.result)}{item.level && ` · ${item.level}`}
          {item.lower && item.upper && ` · Estimated ${item.lower}–${item.upper}`}</p>
        <Evidence evidence={item.evidence} /><SupportingLinks sources={item.supporting_documents} />
      </li>)}</ul>
    </> : <p className="muted">Awaiting assessment.</p>}
  </section>;
}
function ProfessionalDetails({ result }: { result?: Result }) {
  return <section className="phase-content"><h3>Professional JD match</h3>
    {result?.score != null && <p><strong>{result.score}%</strong> · Threshold {result.threshold}% ·
      {" "}{title(result.professional_gate ?? "review")}</p>}
    {result?.score == null && <p className="muted">Awaiting a usable professional score.</p>}
    <ul className="record-list">{Object.entries(result?.categories ?? {}).map(([category, value]) => <li className="phase-record" key={category}>
      <strong>{title(category)} · {value.score}%</strong>
      <p>Configured weight {result?.configured_weights?.[category]}% · Effective weight {result?.effective_weights?.[category] ?? 0}%</p>
      <p>{value.explanation}</p>
    </li>)}</ul>
    {result?.matches?.length ? <details><summary>Requirement matches and evidence</summary>
      <ul className="record-list">{result.matches.map(match => <li className="phase-record" key={match.requirement.id}>
        <strong>{match.requirement.description}</strong> · {title(match.status)}
        <Evidence evidence={match.requirement.evidence} />
        <p>{match.explanation}</p>{match.verified_months!=null&&<p>Supported duration · {match.verified_months} months</p>}<SupportingLinks sources={match.supporting_documents} />
        {!!match.candidate_ids.length && <small>Verified fact references · {match.candidate_ids.join(", ")}</small>}
      </li>)}</ul>
    </details> : null}
  </section>;
}
function Eligibility({
  name,
  state,
  de,
}: {
  name: string;
  state?: string;
  de: boolean;
}) {
  const labels: Record<string, string> = de
    ? { pass: "Erfüllt", fail: "Nicht erfüllt", review: "Bitte prüfen" }
    : { pass: "Eligible", fail: "Not eligible", review: "Needs confirmation" };
  return (
    <div className="fit-line">
      <span>{name}</span>
      <strong data-gate={state}>
        {labels[state ?? ""] ?? (de ? "Nicht zutreffend" : "Not applicable")}
      </strong>
    </div>
  );
}

export function JobAssessment({
  jobId,
  employer,
  de,
}: {
  jobId: string;
  employer?: string;
  de: boolean;
}) {
  const t = (en: string, german: string) => (de ? german : en);
  const detail = useAssessment<Detail>(`/jobs/${jobId}/assessment`, 3500);
  const history = useAssessment<Decision[]>(
    `/jobs/${jobId}/assessment-history`,
    8000,
  );
  const write = useWrite<{ id: string }>();
  const run = detail.data?.run;
  const active =
    !!run && ["queued", "running"].includes(run.status) && !run.item;
  const error =
    run?.item?.error ??
    (detail.data?.current ? detail.data.decision?.result.error : undefined);
  const blocked = detail.data?.blocking_reason;
  const result =
    detail.data?.current && !active && !error
      ? detail.data.decision?.result
      : undefined;
  const stages: Record<string, string> = {
    prerequisites: t("Checking your profile", "Profil wird geprüft"),
    "job-requirements": t(
      "Understanding the role",
      "Stellenprofil wird analysiert",
    ),
    "language-requirements": t(
      "Checking language requirements",
      "Sprachen werden geprüft",
    ),
    "professional-assessment": t(
      "Comparing your experience",
      "Erfahrung wird verglichen",
    ),
    eligibility: t(
      "Checking mandatory requirements",
      "Voraussetzungen werden geprüft",
    ),
    finalizing: t("Preparing your recommendation", "Empfehlung wird erstellt"),
  };
  const failed = !!error || (run?.status === "failed" && !run.item);
  const client = useQueryClient();
  useEffect(() => {
    if (run?.id && !active)
      void client.invalidateQueries({ queryKey: ["jobs"] });
  }, [client, active, run?.id, run?.status]);
  const coverage = result?.coverage ?? detail.data?.coverage;
  const language =
    result?.language?.requirements.filter(
      (item) => !["optional", "preferred"].includes(item.necessity),
    ) ?? [];
  const label = active
    ? (stages[run?.stage ?? ""] ??
      t("Assessment queued", "Bewertung vorgemerkt"))
    : blocked
      ? t("Assessment blocked", "Bewertung pausiert")
      : failed
        ? t("Assessment failed", "Bewertung fehlgeschlagen")
        : result?.outcome === "qualified"
          ? t("Qualified", "Geeignet")
          : result?.outcome === "requires_review"
            ? t("Needs confirmation", "Bestätigung erforderlich")
            : result
              ? t("Not qualified", "Nicht geeignet")
              : t("Ready for assessment", "Bereit zur Bewertung");
  const strengths =
    result?.matches
      ?.filter((m) => ["matched", "transferable"].includes(m.status))
      .slice(0, 3) ?? [];
  const gaps =
    result?.matches
      ?.filter((m) => ["partial", "unmet", "insufficient"].includes(m.status))
      .sort(
        (a, b) =>
          Number(b.requirement.necessity === "mandatory") -
          Number(a.requirement.necessity === "mandatory"),
      )
      .slice(0, 3) ?? [];
  const submit = (action: string) =>
    write.mutate({ path: `/jobs/${jobId}/${action}` });
  return (
    <section className="panel phase-panel fit-panel">
      <Feedback
        error={detail.error ?? write.error}
        waiting={detail.isPending}
      />
      {detail.data && (
        <>
          <div role="status" className="fit-intro">
            {result?.score != null && (
              <div
                className="fit-score"
                style={{
                  background: `conic-gradient(var(--primary) ${result.score}%,var(--border) 0)`,
                }}
              >
                <strong>{result.score}%</strong>
              </div>
            )}
            <div>
              <small>
                {result
                  ? t("Professional match", "Fachliche Eignung") +
                    " · " +
                    t("Minimum", "Minimum") +
                    " " +
                    result.threshold +
                    "%"
                  : t("JobRovo assessment", "JobRovo Bewertung")}
              </small>
              <h2>{label}</h2>
              {active && (
                <p>
                  {t(
                    "Work continues if you leave this page.",
                    "Die Bewertung läuft im Hintergrund weiter.",
                  )}
                </p>
              )}
              {blocked && <p>{title(blocked)}</p>}
              {error && !active && <p>{error}</p>}
              {result && (
                <p>
                  {result.language?.status === "fail"
                    ? t(
                        "A mandatory language requirement is not met.",
                        "Eine Sprachvoraussetzung ist nicht erfüllt.",
                      )
                    : result.additional?.status === "fail"
                      ? t(
                          "A mandatory condition prevents preparation.",
                          "Eine Pflichtbedingung verhindert die Vorbereitung.",
                        )
                      : result.provisional
                        ? t(
                            "Provisional match. Confirm your experience before relying on this score.",
                            "Vorläufige Bewertung. Bitte Erfahrung bestätigen.",
                          )
                        : result.outcome === "qualified"
                          ? employer
                            ? t(
                                "Eligible for document preparation.",
                                "Unterlagen können vorbereitet werden.",
                              )
                            : t(
                                "Confirm the employer before preparing documents.",
                                "Bitte Arbeitgeber bestätigen.",
                              )
                          : result.outcome === "requires_review"
                            ? t(
                                "Resolve the open questions before continuing.",
                                "Bitte offene Fragen klären.",
                              )
                            : t(
                                "Below your minimum match. Preparation is on hold.",
                                "Unter Ihrem Mindestwert. Vorbereitung pausiert.",
                              )}
                </p>
              )}
              {!active && !result && !blocked && !failed && (
                <p>
                  {detail.data.method_changed
                    ? t(
                        "Matching has changed. Reassess to update this vacancy.",
                        "Die Bewertungsmethode hat sich geändert. Bitte neu bewerten.",
                      )
                    : coverage?.limited || coverage?.incomplete
                      ? t(
                          "Limited evidence. Review your experience for a more reliable match.",
                          "Wenige Nachweise. Bitte Erfahrung prüfen.",
                        )
                      : t(
                          "Your profile and the job description are available.",
                          "Profil und Stellenbeschreibung liegen vor.",
                        )}
                </p>
              )}
            </div>
          </div>
          {!active && !result && !blocked && (
            <button
              className="button primary"
              disabled={write.isPending}
              onClick={() => submit("assess")}
            >
              {failed
                ? t("Retry assessment", "Erneut versuchen")
                : detail.data.decision
                  ? t("Update assessment", "Bewertung aktualisieren")
                  : t("Assess vacancy", "Stelle bewerten")}
            </button>
          )}
          {blocked === "professional_threshold_required" && (
            <Link className="text-link" href="/settings?tab=assessment">
              Set your minimum score
            </Link>
          )}
          {(blocked?.startsWith("verified_") ||
            result?.provisional ||
            (!result &&
              !active &&
              (coverage?.limited || coverage?.incomplete))) && (
            <Link
              className="text-link"
              href={
                blocked?.includes("language")
                  ? "/profile?tab=languages"
                  : "/profile"
              }
            >
              {t("Review verified profile", "Profil prüfen")}
            </Link>
          )}
          {result && (
            <>
              <div>
                <Eligibility
                  de={de}
                  name={t("Professional fit", "Fachliche Eignung")}
                  state={result.professional_gate}
                />
                <Eligibility
                  de={de}
                  name={
                    language
                      .map((l) =>
                        [l.language, l.level].filter(Boolean).join(" "),
                      )
                      .join(", ") || t("Mandatory languages", "Pflichtsprachen")
                  }
                  state={language.length ? result.language?.status : undefined}
                />
                {result.additional?.requirements
                  .filter(
                    (r) => !["optional", "preferred"].includes(r.necessity),
                  )
                  .map((r) => (
                    <Eligibility
                      key={r.id}
                      de={de}
                      name={r.description}
                      state={r.result}
                    />
                  ))}
              </div>
              {language.length > 0 && (
                <small>
                  {t("Verified languages", "Bestätigte Sprachen")} ·{" "}
                  {detail.data.verified_languages
                    ?.map((v) => v.name + " " + v.level)
                    .join(", ") || t("None", "Keine")}
                </small>
              )}
              {strengths.length > 0 && (
                <div>
                  <h3>{t("Where you match", "Stärken")}</h3>
                  <ul>
                    {strengths.map((m) => (
                      <li key={m.requirement.id}>
                        {m.requirement.description}
                        {m.status === "transferable" &&
                          t(" · Transferable", " · Übertragbar")}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {gaps.length > 0 && (
                <div>
                  <h3>{t("What to check", "Zu prüfen")}</h3>
                  <ul>
                    {gaps.map((m) => (
                      <li key={m.requirement.id}>
                        {m.requirement.description} ·{" "}
                        {m.status === "insufficient"
                          ? t("Missing evidence", "Nachweis fehlt")
                          : m.status === "partial"
                            ? t("Partial match", "Teilweise erfüllt")
                            : t("Not met", "Nicht erfüllt")}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {result.outcome === "requires_review" && !result.provisional && (
                <Link className="text-link" href="/actions">
                  {t("Review decision", "Entscheidung prüfen")}
                </Link>
              )}
              {employer && result.outcome === "qualified" && (
                <details>
                  <summary>
                    {t(
                      "Prepare application documents",
                      "Bewerbungsunterlagen vorbereiten",
                    )}
                  </summary>
                  <PrepareJobDocuments jobId={jobId} />
                </details>
              )}
            </>
          )}
          {coverage && !active && (
            <details>
              <summary>
                {t("Profile evidence", "Profilnachweise")}
                {coverage.incomplete || coverage.limited
                  ? t(" · Limited", " · Eingeschränkt")
                  : null}
              </summary>
              <p>
                CV {coverage.cv_version ? "v" + coverage.cv_version : "—"} ·{" "}
                {t("Profile", "Profil")}{" "}
                {coverage.profile_version
                  ? "v" + coverage.profile_version
                  : "—"}{" "}
                {coverage.updated && " · " + formatDate(coverage.updated)}
              </p>
              {Object.entries(coverage.counts).map(([field, count]) => (
                <div className="fit-line" key={field}>
                  {title(field)}
                  <strong>{count}</strong>
                </div>
              ))}
              <p>
                {t(
                  "Pending, expired or awaiting reconfirmation",
                  "Offen, abgelaufen oder erneut zu bestätigen",
                )}{" "}
                · {coverage.excluded}
              </p>
            </details>
          )}
          {!!result && (
            <details>
              <summary>{t("Assessment details", "Bewertungsdetails")}</summary>
              <ProfessionalDetails result={result} />
              <GateDetails
                name="Mandatory language eligibility"
                gate={result.language}
              />
              <GateDetails
                name="Additional mandatory gates"
                gate={result.additional}
              />
              <p>
                Method {result.method} · Snapshot {result.input_id}
              </p>
              <div className="phase-actions">
                <button
                  className="button"
                  disabled={write.isPending}
                  onClick={() => submit("recalculate-eligibility")}
                >
                  Recalculate cached eligibility
                </button>
                <button
                  className="button"
                  disabled={write.isPending}
                  onClick={() => submit("reassess")}
                >
                  Request fresh assessment
                </button>
              </div>
            </details>
          )}
          {(!!history.data?.length || !!run || !!blocked) && (
            <details>
              <summary>
                {t(
                  "Activity and previous assessments",
                  "Aktivität und frühere Bewertungen",
                )}
              </summary>
              {run && (
                <p>
                  {run.status} · {run.stage} · {run.id}
                </p>
              )}
              {blocked && !active && (
                <button
                  className="button"
                  disabled={write.isPending}
                  onClick={() => submit("assess")}
                >
                  Assess vacancy
                </button>
              )}
              <Link className="text-link" href="/assessments">
                Assessments
              </Link>
              {!!Object.keys(detail.data?.artifacts ?? {}).length && (
                <details>
                  <summary>Assessment provenance</summary>
                  <ul className="record-list">
                    {Object.entries(detail.data?.artifacts ?? {}).map(
                      ([stage, item]) => (
                        <li className="phase-record" key={stage}>
                          {title(stage.replace(/_id$/, ""))} ·{" "}
                          {item.metadata.model}
                          {" · "}Prompt {item.metadata.prompt} · Schema{" "}
                          {item.metadata.schema}
                        </li>
                      ),
                    )}
                  </ul>
                </details>
              )}
              {!!history.data?.length && (
                <details>
                  <summary>Decision history</summary>
                  <ul className="record-list">
                    {history.data.map((item) => (
                      <li className="phase-record" key={item.id}>
                        <strong>{title(item.outcome)}</strong> ·{" "}
                        {formatDate(item.created_at)}
                        {item.result.score != null &&
                          ` · ${item.result.score}% professional match`}
                        {item.result.language &&
                          ` · Language ${title(item.result.language.status)}`}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </details>
          )}
        </>
      )}
    </section>
  );
}

export function AssessmentSummary() {
  const data = useAssessment<Statistics>("/assessments/statistics", 12000);
  return <SectionPanel title="Assessment activity">
    <Feedback error={data.error} waiting={data.isPending} />
    {data.data && <>
      <p>{data.data.runs} runs · {data.data.cache_hits} stages reused · {data.data.observed_attempts} provider attempts</p>
      <p>Provider-reported tokens {data.data.reported_tokens ?? "unavailable"} ·
        {" "}Estimated cost {data.data.estimated_cost_usd != null ? `USD ${Number(data.data.estimated_cost_usd).toFixed(4)}` : "unavailable"}</p>
      {data.data.attempts_without_cost > 0 && <p>{data.data.attempts_without_cost} attempts have no cost estimate.</p>}
    </>}
    <Link className="text-link" href="/assessments">View assessments</Link>
  </SectionPanel>;
}

function RunList() {
  const runs = useAssessment<AssessmentRun[]>("/assessments/runs", 3500);
  const write = useWrite<{ id?: string }>();
  const [search, setSearch] = useState("");
  function start(mode: string) {
    write.mutate({ path: "/assessments/batch", data: { mode, search } });
  }
  return <SectionPanel title="Assessment runs">
    <label>Filter pending vacancies<input value={search} maxLength={100} onChange={event => setSearch(event.target.value)} /></label>
    <div className="phase-actions">
      <button className="button primary" disabled={write.isPending} onClick={() => start("assess")}>Assess pending vacancies</button>
      <button className="button" disabled={write.isPending} onClick={() => start("recalculate")}>Recalculate cached eligibility</button>
    </div>
    <Feedback error={write.error ?? runs.error} waiting={runs.isPending} />
    {runs.data?.length === 0 && <p>No assessment runs yet.</p>}
    {runs.data?.map(run => <details className="phase-record" key={run.id}>
      <summary>{formatDate(run.created_at)} · {run.report.business_status ? "Assessment "+run.report.business_status : title(run.report.status)}</summary>
      <p>Execution · {title(run.report.status)} · Reference {run.id}</p>
      {run.report.summary&&<p>{Object.entries(run.report.summary).map(([k,v])=>title(k)+" "+v).join(" · ")}</p>}
      <p>AI calls {run.report.ai_calls} · Cached stages {run.report.cached_stages}</p>
      {run.error_summary && <p>{run.error_summary}</p>}
      <ul className="record-list">{run.report.items.map(item => <li key={item.job_id}>
        <Link className="text-link" href={`/jobs/${item.job_id}`}>Vacancy assessment</Link>
        {" · "}{title(item.state)}{item.category&&" · "+title(item.category)}{item.stage&&" · "+title(item.stage)}{item.error && ` · ${item.error}`}
      </li>)}</ul>
      {["queued", "running"].includes(run.report.status) && <button className="button" disabled={write.isPending}
        onClick={() => write.mutate({ path: `/assessments/runs/${run.id}/cancel` })}>Cancel assessment run</button>}
    </details>)}
  </SectionPanel>;
}

function AssessmentSettings() {
  const path = "/assessments/settings";
  const data = useAssessment<Settings>(path);
  const write = useWrite<Settings>();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    write.mutate({ path, method: "PUT", data: {
      consent: fields.get("consent") === "on", automatic: fields.get("automatic") === "on",
      declared_no_languages: fields.get("declared_no_languages") === "on",
      batch_size: Number(fields.get("batch_size")), ai_calls_per_run: Number(fields.get("ai_calls_per_run")),
    } });
  }
  return <SectionPanel title="Assessment settings">
    <p>Set professional weights, threshold, language policy, and hard filters under Settings.
      Provider, routing and budget controls are under Integrations.</p>
    <Feedback error={data.error ?? write.error} waiting={data.isPending} />
    {write.isSuccess && <p role="status">Assessment settings saved.</p>}
    {data.data && <form className="form" onSubmit={submit}>
      <label className="check"><input type="checkbox" name="consent" defaultChecked={data.data.consent} />
        Allow sending job description text and relevant verified professional facts to your selected AI provider</label>
      <label className="check"><input type="checkbox" name="automatic" defaultChecked={data.data.automatic} />
        Assess eligible pending vacancies after discovery</label>
      <label className="check"><input type="checkbox" name="declared_no_languages" defaultChecked={data.data.declared_no_languages} />
        Confirm that I have no language proficiency to record</label>
      <div className="field-grid">
        <label>Maximum vacancies per run<input name="batch_size" type="number" min={1} max={20} required defaultValue={data.data.batch_size} /></label>
        <label>Maximum AI calls per run<input name="ai_calls_per_run" type="number" min={1} max={60} required defaultValue={data.data.ai_calls_per_run} /></label>
      </div>
      <button className="button primary" disabled={write.isPending}>Save assessment settings</button>
    </form>}
  </SectionPanel>;
}

function ReviewQueue() {
  const reviews = useAssessment<Review[]>("/assessment-reviews", 10000);
  const write = useWrite<{ status: string }>();
  return <SectionPanel title="Assessment review">
    <Feedback error={reviews.error ?? write.error} waiting={reviews.isPending} />
    {reviews.data?.length === 0 && <p>No pending assessment reviews.</p>}
    {reviews.data?.map(review => <details className="phase-record" key={review.id}>
      <summary>{review.vacancy.title || "Vacancy"} · {review.vacancy.employer || "Unknown employer"}</summary>
      <Link className="text-link" href={`/jobs/${review.job_id}`}>Open original JD and assessment</Link>
      <GateDetails name="Language evidence" gate={review.assessment.language} />
      <GateDetails name="Additional eligibility evidence" gate={review.assessment.additional} />
      <form className="form" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const corrected = review.assessment.language?.requirements.map(item => {
          const selected = fields.get(`level-${item.id}`);
          return {
            description: item.description, necessity: item.necessity, evidence: item.evidence,
            language: item.language, code: item.code, condition: item.condition, group: item.group,
            level: selected || item.level, lower: selected ? null : item.lower,
            upper: selected ? null : item.upper,
            interpretation: selected ? "explicit" : item.interpretation, confidence: item.confidence,
          };
        });
        const hasCorrection = [...fields.entries()].some(([key, value]) => key.startsWith("level-") && value);
        write.mutate({ path: `/assessment-reviews/${review.id}/resolve`, data: {
          action: fields.get("action"), note: fields.get("note"),
          languages: hasCorrection ? { requirements: corrected } : undefined,
        } });
      }}>
        {review.assessment.language?.status === "review" &&
          review.assessment.language.requirements.filter(item => item.result === "review").map(item =>
            <label key={item.id}>Confirmed level for {item.language}
              <select name={`level-${item.id}`} defaultValue="">
                <option value="">Keep existing interpretation</option>
                {["A1", "A2", "B1", "B2", "C1", "C2", "native", "fluent", "professional"].map(level =>
                  <option value={level} key={level}>{title(level)}</option>)}
              </select>
            </label>)}
        <label>Review note<textarea name="note" required maxLength={1000} rows={3} /></label>
        <label>Review action<select name="action"><option value="resolved">Record review without changing eligibility</option>
          <option value="skip">Skip vacancy</option></select></label>
        <button className="button" disabled={write.isPending}>Save review</button>
      </form>
    </details>)}
  </SectionPanel>;
}

function QualifiedJobs() {
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const jobs = useAssessment<Qualification[]>(`/qualified-jobs?offset=${offset}`, 10000);
  return <SectionPanel title="Qualified vacancies">
    <Feedback error={jobs.error} waiting={jobs.isPending} />
    {jobs.data?.length === 0 && <p>No current qualified vacancies in this page.</p>}
    <ul className="record-list">{jobs.data?.map(item => <li className="phase-record" key={item.qualification_key}>
      <Link className="text-link" href={`/jobs/${item.job_id}`}>{item.vacancy.title || "Vacancy"}</Link>
      <p>{item.vacancy.employer} · {item.result.score}% professional match · Qualified {formatDate(item.qualified_at)}</p>
      <label className="document-selection"><input type="checkbox" checked={selected.includes(item.job_id)}
        disabled={selected.length >= 20 && !selected.includes(item.job_id)}
        onChange={(event) => {
          const checked = event.target.checked;
          setSelected(current => checked ? [...current, item.job_id] : current.filter(id => id !== item.job_id));
        }} />Select {item.vacancy.title || "vacancy"} for preparation</label>
    </li>)}</ul>
    <div className="phase-actions">
      <button className="button" disabled={!offset} onClick={() => setOffset(offset - 25)}>Previous</button>
      <button className="button" disabled={(jobs.data?.length ?? 0) < 25} onClick={() => setOffset(offset + 25)}>Next</button>
    </div>
    {selected.length > 0 && <PrepareJobDocuments jobIds={selected} />}
    <Link className="text-link" href="/documents">Prepare application documents</Link>
  </SectionPanel>;
}

export function AssessmentsPage() {
  return <div className="phase-content">
    <Heading title="Assessments" description="Compare verified professional evidence, mandatory languages, and other eligibility requirements." />
    <TabSections label="Assessment sections" tabs={[
      { id: "runs", label: "Runs and usage", content: <><AssessmentSummary /><RunList /></> },
      { id: "qualified", label: "Qualified vacancies", content: <QualifiedJobs /> },
      { id: "review", label: "Review queue", content: <ReviewQueue /> },
      { id: "settings", label: "Assessment settings", content: <AssessmentSettings /> },
    ]} />
  </div>;
}
