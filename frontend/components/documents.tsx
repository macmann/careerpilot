"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { PrepareApplication } from "./applications";

type Claim = { evidence_id: string; text: string };
type Artifact = { format: string; sha256: string };
type Document = { id: string; approval: string; validation: { status: string }; artifacts: Artifact[] };
type Package = {
  id: string; job_id: string; status: string; quality_result: string;
  manifest: { title?: string; employer?: string };
  documents: Record<string, Document>;
  issues: { code: string; message: string; severity: string }[];
};
type DocumentDetail = { content: { mode: string; claims: Claim[]; motivation?: string }; master_text: string | null; rendered_text: string | null };
type PreparationRun = { id: string; job_ids: string[]; report: { status: string; ai_calls: number;
  items: { job_id: string; package_id?: string; state: string; content_reuse?: number; render_reuse?: number; error?: string }[] } };
type Style = { professional_context: string; preferred_phrases: string; phrases_to_avoid: string };

const label = (state: string) => state.replaceAll("_", " ");
const active = (state: string) => ["queued", "running", "cancelling"].includes(state);
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "The request failed.";

function useDocumentAction() {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, body, method = "POST" }: { path: string; body?: object; method?: string }) =>
      api(path, { method, headers: { "x-csrf-token": identity.csrf }, body: JSON.stringify(body ?? {}) }),
    onSuccess: () => client.invalidateQueries({
      predicate: (query) => ["documents", "packages","agent-inbox"].includes(String(query.queryKey[0])),
    }),
  });
}

export function PrepareJobDocuments({ jobId, jobIds }: { jobId?: string; jobIds?: string[] }) {
  const [requirement, setRequirement] = useState("unknown");
  const [letter, setLetter] = useState("policy");
  const action = useDocumentAction();
  const path = jobId ? `/jobs/${jobId}/documents/prepare` : "/documents/batch-prepare";
  const request = (regenerate?: "cv" | "letter") => action.mutate({
    path, body: { job_ids: jobIds, letter_requirement: requirement, include_letter: letter === "policy" ? null : letter === "include", regenerate },
  });
  return <form className="form" onSubmit={(event) => { event.preventDefault(); request(); }}>
    <div className="phase-actions">
      <label>Cover letter requirement<select value={requirement} onChange={(event) => setRequirement(event.target.value)}>
        <option value="unknown">Detect from vacancy or ask for review</option>
        <option value="required">Required</option><option value="optional">Optional</option>
        <option value="not_requested">Not requested</option>
      </select></label>
      <label>Cover letter choice<select value={letter} onChange={(event) => setLetter(event.target.value)}>
        <option value="policy">Use document settings</option>
        <option value="include">Request cover letter</option><option value="omit">Omit cover letter</option>
      </select></label>
    </div>
    <div className="phase-actions">
      <button className="button primary" disabled={action.isPending}>{jobId ? "Prepare documents" : jobIds?.length ? "Prepare selected vacancies" : "Prepare qualified batch"}</button>
      {jobId && <><button type="button" className="button" disabled={action.isPending} onClick={() => request("cv")}>Regenerate CV</button>
        <button type="button" className="button" disabled={action.isPending} onClick={() => request("letter")}>Regenerate cover letter</button>
        <Link className="text-link" href={`/documents?job_id=${jobId}`}>Review packages for this vacancy</Link></>}
    </div>
    {action.error && <p className="notice error" role="alert">{errorMessage(action.error)}</p>}
    {action.isSuccess && <p role="status">Preparation queued. Follow progress on the Documents page.</p>}
  </form>;
}

function EvidenceEditor({ document }: { document: Document }) {
  const detail = useQuery({
    queryKey: ["documents", "version", document.id],
    queryFn: () => api<DocumentDetail>(`/documents/versions/${document.id}?compare=true`),
  });
  if (detail.error) return <p role="alert">{errorMessage(detail.error)}</p>;
  if (!detail.data) return <p role="status">Loading evidence…</p>;
  return <EditForm key={document.id} document={document} detail={detail.data} />;
}

function EditForm({ detail, document }: { detail: DocumentDetail; document: Document }) {
  const [claims, setClaims] = useState(detail.content.claims);
  const [motivation, setMotivation] = useState(detail.content.motivation ?? "");
  const action = useDocumentAction();
  return <>
    <p>Mode {label(detail.content.mode)}</p>
    {detail.rendered_text && <details open><summary>Prepared document text</summary><p className="document-master-text">{detail.rendered_text}</p></details>}
    <ul className="record-list">{claims.map((claim, index) => <li className="phase-record" key={claim.evidence_id}>
      <p>{claim.text}</p>
      <div className="phase-actions">
        <button className="button" disabled={!index} onClick={() => setClaims(current => {
          const updated = [...current];
          [updated[index - 1], updated[index]] = [updated[index], updated[index - 1]];
          return updated;
        })}>Move up</button>
        <button className="button" disabled={claims.length < 2}
          onClick={() => setClaims(current => current.filter(item => item.evidence_id !== claim.evidence_id))}>Remove claim</button>
      </div>
    </li>)}</ul>
    {detail.content.mode === "letter" && <label>Personal motivation<textarea value={motivation}
      maxLength={1400} onChange={(event) => setMotivation(event.target.value)} /></label>}
    {!!claims.length && <button className="button" disabled={action.isPending} onClick={() => action.mutate({
      path: `/documents/versions/${document.id}/edit`,
      body: { claims, ...(detail.content.mode === "letter" ? { motivation } : {}) },
    })}>Render edited version</button>}
    {detail.master_text && <details><summary>Compare with master CV text</summary><p className="document-master-text">{detail.master_text}</p></details>}
    {action.error && <p role="alert" className="notice error">{errorMessage(action.error)}</p>}
    {action.isSuccess && <p role="status">Revision queued for validation.</p>}
  </>;
}

function DocumentVersion({ kind, document, status }: { kind: string; document: Document; status: string }) {
  const [evidence, setEvidence] = useState(false);
  const action = useDocumentAction();
  return <div className="phase-record">
    <strong>{kind === "cv" ? "CV" : "Cover letter"}</strong>
    <p>Validation {label(document.validation.status)} · Approval {label(document.approval)}</p>
    <div className="phase-actions">
      {document.artifacts.some(item => item.format === "pdf") &&
        <a className="button" target="_blank" rel="noopener noreferrer"
          href={`/api/v1/documents/versions/${document.id}/download?format=pdf&preview=true`}>Preview PDF</a>}
      {document.artifacts.map(item => <a className="button" key={item.format}
        href={`/api/v1/documents/versions/${document.id}/download?format=${item.format}`}
        title={`SHA-256 ${item.sha256}`}>Download {item.format.toUpperCase()}</a>)}
      <button className="button" onClick={() => setEvidence(!evidence)} aria-expanded={evidence}>Verified evidence and edits</button>
      {["awaiting_approval", "ready"].includes(status) && <>
        {document.approval !== "approved" && <button className="button primary" disabled={action.isPending}
          onClick={() => action.mutate({ path: `/documents/versions/${document.id}/approve` })}>Approve version</button>}
        <button className="button" disabled={action.isPending}
          onClick={() => action.mutate({ path: `/documents/versions/${document.id}/reject` })}>Reject version</button>
      </>}
    </div>
    {evidence && <EvidenceEditor document={document} />}
    {action.error && <p role="alert" className="notice error">{errorMessage(action.error)}</p>}
  </div>;
}

type SupportingRequirement = { id: string; credential?: string; requirement: string; required: boolean };
type SupportingFile = { id: string; title: string; filename: string; category: string; version: number; size: number;
  selected?: boolean; verified?: boolean; recommendations?: SupportingRequirement[] };
type Supporting = {
  documents: SupportingFile[]; available: SupportingFile[]; destinations: { url: string; provider: string }[];
  revision: number | null; destination: string | null; manifest_key: string | null;
  requirements: SupportingRequirement[]; missing: SupportingRequirement[]; issues: string[];
  approved: boolean; total_size: number; base_status: string;
};

function SupportingAttachments({ packageId }: { packageId: string }) {
  const [open, setOpen] = useState(false);
  const path = `/application-packages/${packageId}/supporting`;
  const query = useQuery({ queryKey: ["packages", "supporting", packageId], queryFn: () => api<Supporting>(path), enabled: open });
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="text-link">Supporting attachments and package download</summary>
    {query.isPending && <p role="status">Loading supporting attachments…</p>}
    {query.error && <p role="alert">{errorMessage(query.error)}</p>}
    {query.data && <SupportingSelection key={`${packageId}:${query.data.revision}`} path={path} pack={query.data} />}
  </details>;
}

function SupportingSelection({ path, pack }: { path: string; pack: Supporting }) {
  const action = useDocumentAction();
  const [selected, setSelected] = useState(pack.documents.map(doc => doc.id));
  const [destination, setDestination] = useState(pack.destination ?? pack.destinations[0]?.url ?? "");
  const changed = selected.slice().sort().join() !== pack.documents.map(doc => doc.id).sort().join() ||
    destination !== pack.destination;
  return <div className="phase-content">
    <p>{Math.ceil(pack.total_size / 1024).toLocaleString()} KB in the saved package · {pack.approved ? "Approved" : "Approval pending"}</p>
    {pack.requirements.length > 0 && <ul className="record-list">{pack.requirements.map(rule =>
      <li key={`${rule.id}:${rule.credential ?? ""}`}><strong>{rule.required ? "Required" : "Requested"}</strong> · {rule.requirement}</li>,
    )}</ul>}
    {pack.missing.map(rule => <p role="status" className="notice" key={`${rule.id}:${rule.credential ?? ""}`}>Missing required document · {rule.requirement}</p>)}
    {pack.issues.map(issue => <p key={issue} className="notice">{issue}</p>)}
    {!pack.available.length && <Link className="text-link" href="/profile?tab=documents">Manage candidate documents</Link>}
    {pack.available.map(doc => <div key={doc.id} className="phase-record">
      <label className="document-selection"><input type="checkbox" checked={selected.includes(doc.id)}
        onChange={event => setSelected(event.target.checked ? [...selected, doc.id] : selected.filter(id => id !== doc.id))} />
        {doc.title}</label>
      <small>{label(doc.category)} · Version {doc.version} · {Math.ceil(doc.size / 1024)} KB · {doc.verified ? "Linked to verified facts" : "No verified fact links"}{doc.selected ? pack.approved ? " · Approved selection" : " · Saved selection" : ""}</small>
      {doc.recommendations?.map(rule => <p key={`${rule.id}:${rule.credential ?? ""}`}>Recommended for this {rule.required ? "required" : "requested"} evidence · {rule.requirement}</p>)}
    </div>)}
    <label className="select-label">Manual application destination<select value={destination} onChange={event => setDestination(event.target.value)}>
      {!pack.destinations.length && <option value="">No authorized manual destination</option>}
      {pack.destinations.map(choice => <option key={choice.url} value={choice.url}>{choice.url}</option>)}
    </select></label>
    <div className="phase-actions">
      <button className="button" disabled={action.isPending || !changed || !destination || selected.length > 12}
        onClick={() => action.mutate({ path, method: "PUT", body: { document_ids: selected, destination } })}>Save attachment selection</button>
      {pack.manifest_key && !pack.approved && !changed && <button className="button primary"
        disabled={action.isPending || pack.base_status !== "ready" || !!pack.issues.length || !!pack.missing.length}
        onClick={() => action.mutate({ path: `${path}/approve`, body: { manifest_key: pack.manifest_key } })}>Approve exact files and destination</button>}
      {pack.approved && !changed && <a className="button" href={`/api/v1${path}/archive`}>Download approved ZIP</a>}
    </div>
    {action.error && <p role="alert" className="notice error">{errorMessage(action.error)}</p>}
  </div>;
}

function WritingPreferences() {
  const style = useQuery({ queryKey: ["documents", "writing-style"], queryFn: () => api<Style>("/documents/writing-style") });
  const action = useDocumentAction();
  return <details className="panel"><summary>Writing style preferences</summary>
    {style.data && <form className="form" onSubmit={(event) => {
      event.preventDefault();
      action.mutate({ path: "/documents/writing-style", method: "PUT", body: Object.fromEntries(new FormData(event.currentTarget)) });
    }}>
      {([["professional_context", "Professional context", 2000], ["preferred_phrases", "Preferred phrases", 1000],
        ["phrases_to_avoid", "Phrases to avoid", 1000]] as const).map(([field, caption, length]) =>
        <label key={field}>{caption}<textarea name={field} maxLength={length} defaultValue={style.data[field]} /></label>)}
      <button className="button" disabled={action.isPending}>Save writing preferences</button>
    </form>}
    {action.isSuccess && <p role="status">Writing preferences saved.</p>}
    {(action.error || style.error) && <p role="alert">{errorMessage(action.error ?? style.error)}</p>}
  </details>;
}

export function PreparedDocuments() {
  const job = useSearchParams().get("job_id") ?? "";
  const [offset, setOffset] = useState(0);
  const packages = useQuery({
    queryKey: ["packages", job, offset],
    queryFn: () => api<Package[]>(`/application-packages?offset=${offset}${job ? `&job_id=${encodeURIComponent(job)}` : ""}`),
    refetchInterval: 5000,
  });
  const runs = useQuery({
    queryKey: ["documents", "runs"],
    queryFn: () => api<PreparationRun[]>("/documents/runs?limit=10"),
    refetchInterval: 3500,
  });
  const action = useDocumentAction();
  return <div className="phase-content">
    <section className="panel"><h2>Prepare application documents</h2>
      <PrepareJobDocuments jobId={job || undefined} />
    </section>
    <WritingPreferences />
    <section className="panel"><h2>Application packages</h2>
      {packages.error && <p role="alert">{errorMessage(packages.error)}</p>}
      {packages.isPending && <p role="status">Loading packages…</p>}
      {packages.data?.length === 0 && <p>No application packages to review.</p>}
      <ul className="record-list">{packages.data?.map(item => <li className="phase-record" key={item.id}>
        <Link className="text-link" href={`/jobs/${item.job_id}`}>{item.manifest.title ?? "Vacancy"}</Link>
        {item.manifest.employer && <p>{item.manifest.employer}</p>}
        <p><strong>{label(item.status)}</strong> · Quality {label(item.quality_result)}</p>
        {item.status === "ready" && <PrepareApplication packageId={item.id} jobId={item.job_id} />}
        <ul>{item.issues.map((issue, index) => <li key={`${issue.code}-${index}`}>{issue.message}</li>)}</ul>
        {Object.entries(item.documents).map(([kind, document]) =>
          <DocumentVersion key={document.id} kind={kind} document={document} status={item.status} />)}
        {item.status !== "stale" && <SupportingAttachments packageId={item.id} />}
      </li>)}</ul>
      <div className="phase-actions">
        <button className="button" disabled={!offset} onClick={() => setOffset(offset - 25)}>Previous packages</button>
        <button className="button" disabled={(packages.data?.length ?? 0) < 25} onClick={() => setOffset(offset + 25)}>Next packages</button>
      </div>
    </section>
    <section className="panel"><h2>Preparation runs</h2>
      {(runs.error || action.error) && <p role="alert">{errorMessage(runs.error ?? action.error)}</p>}
      {runs.data?.length === 0 && <p>No preparation runs yet.</p>}
      <ul className="record-list">{runs.data?.map(run => <li className="phase-record" key={run.id}>
        <p><strong>{label(run.report.status)}</strong> · {run.report.items.length} of {run.job_ids.length} vacancies processed · {run.report.ai_calls} AI calls</p>
        <ul>{run.report.items.map(item => <li key={item.job_id}>
          <Link className="text-link" href={`/jobs/${item.job_id}`}>Vacancy</Link> · {label(item.state)}
          {item.error && ` · ${item.error}`}
        </li>)}</ul>
        {active(run.report.status) && <button className="button" disabled={action.isPending || run.report.status === "cancelling"}
          onClick={() => action.mutate({ path: `/documents/runs/${run.id}/cancel` })}>Cancel preparation</button>}
      </li>)}</ul>
    </section>
  </div>;
}
