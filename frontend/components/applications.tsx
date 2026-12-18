"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LeverReview } from "./supervised";
import { FormPreparation } from "./form-preparation";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { useState } from "react";
import { ErrorMessage, Heading, EmptyState, StatusBadge } from "./ui";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";

type Destination = { url: string; provider: string; source: string; methods: string[] };
type Artifact = { filename: string; download: string; sha256: string };
type Application = {
  id: string; state: string; manifest_key: string; authorization_current: boolean; browser_prepared_key?: string;
  approval?: { source?: string; snapshot?:{delegation?:number} }; job_id: string;
  manifest: { title: string; employer: string; destination: Destination; method: string;
    documents: Record<string, { artifacts: Artifact[] }>;
    identity?: { full_name: string; email: string };
    screening?: { question: string; answer: { value: boolean; source: string } | null } };
  receipt?: { reference: string; source: string };
};

const mode: Record<string, string> = {
  manual: "Manual application",
  fixture_api: "Controlled API test",
  fixture_adaptive: "Controlled adaptive Browser Use test",
  fixture_playwright: "Controlled Chromium test",
};
const stateLabels: Record<string, string> = {
  needs_input: "Screening answer required",
  prepared: "Awaiting application approval",
  auth_required: "Browser sign-in required",
  preparing: "Browser preparation running",
  paused: "Browser intervention pending",
  queued: "Waiting for the worker",
  submitting: "Submitting authorized application",
  submitted: "Application confirmed",
  blocked: "Blocked before submission",
  approved: "Application authorized",
  manual_handoff: "Candidate action required",
  submission_uncertain: "Submission needs verification",
};
const displayState = (state: string) => stateLabels[state] ?? state.replaceAll("_", " ");

function useWrite() {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, data }: { path: string; data?: object }) => api(path, {
      method: "POST", headers: { "x-csrf-token": identity.csrf }, body: JSON.stringify(data ?? {}),
    }),
    onSuccess: () => client.invalidateQueries({
      predicate: (query) => ["applications", "packages","agent-inbox"].includes(String(query.queryKey[0])),
    }),
  });
}

export function PrepareApplication({ packageId, jobId }: { packageId: string; jobId: string }) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState("");
  const [method, setMethod] = useState("");
  const action = useWrite();
  const query = useQuery({
    queryKey: ["applications", "destinations", packageId],
    queryFn: () => api<Destination[]>(`/application-packages/${packageId}/destinations`),
    enabled: open,
  });
  const choice = query.data?.find(item => item.url === selected) ?? query.data?.[0];
  const selectedMethod = choice?.methods.includes(method) ? method : choice?.methods[0];
  return <div className="phase-record">
    <button className="button" aria-expanded={open} onClick={() => setOpen(!open)}>Plan application</button>
    {open && <form className="form" onSubmit={(event) => {
      event.preventDefault();
      if (choice && selectedMethod) action.mutate({
        path: `/jobs/${jobId}/applications/prepare`,
        data: { package_id: packageId, destination: choice.url, method: selectedMethod },
      });
    }}>
      {query.isPending && <p role="status">Checking destinations…</p>}
      {query.data?.length === 0 && <p>Add a valid HTTPS application link to this vacancy.</p>}
      {choice && <>
        <label>Application destination<select value={choice.url} onChange={(event) => {
          setSelected(event.target.value); setMethod("");
        }}>{query.data?.map(item => <option key={item.url} value={item.url}>{item.url}</option>)}</select></label>
        <label>Application method<select value={selectedMethod} onChange={(event) => setMethod(event.target.value)}>
          {choice.methods.map(item => <option key={item} value={item}>{mode[item]}</option>)}
        </select></label>
        <button className="button primary" disabled={action.isPending}>Create application review</button>
      </>}
      <ErrorMessage error={query.error ?? action.error} />
      {action.isSuccess && <p role="status">Review created. <Link className="text-link" href="/applications">Open applications</Link></p>}
    </form>}
  </div>;
}

function ApplicationCard({ item }: { item: Application }) {
  const action = useWrite();
  const [confirmed, setConfirmed] = useState(false);
  const [reference, setReference] = useState("");
  const [answer, setAnswer] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);
  const history = useQuery({
    queryKey: ["applications", "events", item.id],
    queryFn: () => api<{ id: string; event: string; created_at: string; details?: { reason?: string } }[]>(`/application-executions/${item.id}/events`),
    enabled: historyOpen,
  });
  const recruitment = useQuery({
    queryKey: ["recruitment", "timeline", item.id],
    queryFn: () => api<{ id: string; category: string; occurred_at?: string }[]>(`/recruitment/applications/${item.id}/timeline`),
    enabled: historyOpen,
  });
  const path = `/application-executions/${item.id}`;
  const authorize = (command: string) => {
    action.mutate({ path: `${path}/${command}`, data: { manifest_key: item.manifest_key, authorize: true } });
    setConfirmed(false);
  };
  const direct = item.approval?.source?.startsWith("applicant-");
  const supervised = direct || item.approval?.source === "lever-supervised";
  const automated = item.manifest.method !== "manual";
  const browserMethod = ["fixture_playwright", "fixture_adaptive"].includes(item.manifest.method);
  const test = item.manifest.destination.provider === "synthetic";
  const hasOptions = ["external","lever"].includes(item.manifest.destination.provider) && item.state === "prepared";
  const canApprove = item.state === "prepared" || (item.state === "approved" && !item.authorization_current);
  const canResolve = ["manual_handoff", "submission_uncertain"].includes(item.state);
  const tone = item.state === "submitted" ? "good" : item.state === "blocked" ? "bad" :
    canResolve || ["needs_input", "auth_required", "paused"].includes(item.state) ? "warn" :
    ["preparing", "queued", "submitting"].includes(item.state) ? "info" : "neutral";
  return <li className="panel phase-record work-card">
    <h3>{item.manifest.title ?? "Application"}{item.manifest.employer && ` · ${item.manifest.employer}`}</h3>
    <p role="status"><StatusBadge tone={tone}>{test && item.state === "prepared" ? "Test preparation" : displayState(item.state)}</StatusBadge> <span className="muted">{direct ? item.approval?.snapshot?.delegation ? "Autopilot · delegation "+item.approval.snapshot.delegation : "Supervised · employer form" : supervised ? "Supervised · Lever EU" : test ? "Controlled form" : hasOptions ? "Application options" : mode[item.manifest.method]}</span></p>
    <p className="document-master-text">{item.manifest.destination.url}</p>
    {(browserMethod && ["queued", "preparing", "paused", "auth_required"].includes(item.state) ||
      item.manifest.method === "fixture_playwright" && ["needs_input", "prepared", "approved"].includes(item.state)) &&
      <Link className="text-link" href={`/browser?application=${item.id}`}>Inspect in Live Browser</Link>}
    <details open={item.state === "manual_handoff" || undefined}><summary>Review exact documents</summary>
      <ul className="record-list">{Object.values(item.manifest.documents).flatMap(doc => doc.artifacts).map(file =>
        <li key={file.download}><a className="text-link" href={file.download}>{file.filename}</a>
          <small className="document-master-text"> SHA-256 {file.sha256}</small></li>)}</ul>
    </details>
    {item.manifest.identity && <p>{item.manifest.identity.full_name} · {item.manifest.identity.email}</p>}
    {item.manifest.screening && ["needs_input", "prepared", "approved"].includes(item.state) &&
      <form className="form" onSubmit={(event) => {
        event.preventDefault();
        if (answer !== "") {
          action.mutate({ path: `${path}/answer`, data: { answer: answer === "yes" } });
          setConfirmed(false);
          setAnswer("");
        }
      }}>
        <label>{item.manifest.screening.question}
          <select value={answer} onChange={(event) => setAnswer(event.target.value)} required>
            <option value="">{item.manifest.screening.answer ?
              `Current answer ${item.manifest.screening.answer.value ? "Yes" : "No"}` : "Choose an answer"}</option>
            <option value="yes">Yes</option><option value="no">No</option>
          </select>
        </label>
        <button className="button" disabled={answer === "" || action.isPending}>Save screening answer</button>
      </form>}
    {browserMethod && ["prepared", "paused"].includes(item.state) && item.browser_prepared_key !== item.manifest_key &&
      <button className="button" disabled={action.isPending}
        onClick={() => action.mutate({ path: `${path}/prepare-browser` })}>Run browser preparation</button>}
    {item.manifest.destination.provider === "lever" && item.state === "prepared" && <LeverReview id={item.id} />}
    {item.manifest.destination.provider === "external" && item.state === "prepared" && <LeverReview id={item.id} direct />}
    {supervised && <p role="status">{({
      queued:direct?"Authorized for one employer application. You can cancel until sending starts.":"Approved for one Lever application. You can cancel until sending starts.",
      submitting:"Sending your approved details and CV. Closing this page will not cancel delivery.",
      submitted:"Application confirmed.",
      submission_uncertain:"Your details may have reached the employer. Check for confirmation before taking further action. JobRovo will not resend.",
      cancelled:"Cancelled before sending.",
    } as Record<string,string>)[item.state]}</p>}
    {test && item.state === "prepared" && <FormPreparation id={item.id} job={item.job_id} />}
    {!test && canApprove && <div className="form">
      {hasOptions && <strong>Manual application</strong>}
      <label className="document-selection"><input type="checkbox" checked={confirmed}
        onChange={(event) => setConfirmed(event.target.checked)} />I authorize this destination, method, and document package</label>
      <button className="button primary" disabled={!confirmed || action.isPending} onClick={() => authorize("approve")}>Authorize application</button>
    </div>}
    {item.state === "approved" && item.authorization_current &&
      <button className="button primary" disabled={action.isPending} onClick={() => authorize("submit")}>
        {automated ? "Submit to controlled portal" : "Start manual handoff"}
      </button>}
    {["needs_input", "prepared", "approved", "queued", "preparing", "paused", "blocked", "auth_required"].includes(item.state) &&
      <button className="button" disabled={action.isPending}
        onClick={() => action.mutate({ path: `${path}/cancel` })}>Cancel application</button>}
    {item.state === "manual_handoff" && <div>
      <p>{item.manifest.destination.methods?.some(method => method !== "manual")
        ? "This application was set up for manual submission."
        : "JobRovo has no authorized automation method for this destination."} Complete the application on the employer’s website.</p>
      <ul>
        <li><a className="text-link" href={item.manifest.destination.url}
          target="_blank" rel="noopener noreferrer">Open application website</a></li>
        <li><Link className="text-link" href={`/jobs/${item.job_id}`}>Review the job description, assessment and eligibility</Link></li>
      </ul>
      {item.manifest.screening?.answer && <p>{item.manifest.screening.question} {item.manifest.screening.answer.value ? "Yes" : "No"}</p>}
    </div>}
    {canResolve && <form className="form" onSubmit={(event) => {
      event.preventDefault();
      action.mutate({ path: `${path}/resolve`, data: { submitted: true, reference } });
    }}>
      <label>Confirmation reference<input value={reference} maxLength={160} required={item.state === "submission_uncertain"}
        onChange={(event) => setReference(event.target.value)} /></label>
      <label className="document-selection"><input type="checkbox" required />I verified that the application was submitted</label>
      <div className="phase-actions">
        <button className="button primary" disabled={action.isPending}>Record confirmed submission</button>
        {item.state === "manual_handoff" && <button className="button" type="button" disabled={action.isPending}
          onClick={() => action.mutate({ path: `${path}/resolve`, data: { submitted: false } })}>Confirm no application was sent</button>}
      </div>
    </form>}
    {item.state === "submission_uncertain" && automated &&
      <button className="button" disabled={action.isPending}
        onClick={() => action.mutate({ path: `${path}/reconcile` })}>Check portal confirmation</button>}
    <details onToggle={(event) => setHistoryOpen(event.currentTarget.open)}>
      <summary>Application history</summary>
      {recruitment.data?.length ? <><h4>Recruitment outcomes</h4>
        <ul>{recruitment.data.map(event => <li key={event.id}>
          {event.category.replaceAll("_", " ")}{event.occurred_at && ` · ${new Date(event.occurred_at).toLocaleString()}`}
        </li>)}</ul></> : null}
      <ErrorMessage error={history.error} />
      <ul>{history.data?.map(entry => <li key={entry.id}>
        {displayState(entry.event)} · {new Date(entry.created_at).toLocaleString()}
        {entry.details?.reason && <p>{entry.details.reason}</p>}
      </li>)}</ul>
    </details>
    {item.receipt && <p>Confirmation source {item.receipt.source.replaceAll("_", " ")}{item.receipt.reference && ` · ${item.receipt.reference}`}</p>}
    <ErrorMessage error={action.error} />
  </li>;
}

export function ApplicationsPage() {
  const selected = useSearchParams().get("application");
  const [offset, setOffset] = useState(0);
  const [actionOnly, setActionOnly] = useState(false);
  const query = useQuery({
    queryKey: ["applications", offset, selected],
    queryFn: async () => selected ? [await api<Application>(`/application-executions/${encodeURIComponent(selected)}`)] : api<Application[]>(`/application-executions?offset=${offset}`),
    refetchInterval: 5000,
  });
  const entries = query.data?.filter(item => !actionOnly ||
    ["needs_input", "prepared", "approved", "blocked", "manual_handoff", "submission_uncertain", "auth_required", "paused"].includes(item.state));
  return <div className="phase-content">
    <Heading title="Applications" description="Approve application plans from ready document packages and track submissions." />
    {selected && <Link href="/applications" className="text-link">All applications</Link>}
    <Link className="text-link" href="/browser">Check browser availability</Link>
    <div className="phase-actions">
      <label className="document-selection"><input type="checkbox" checked={actionOnly}
        onChange={(event) => setActionOnly(event.target.checked)} />Show action required</label>
    </div>
    {query.isPending && <p role="status">Loading applications…</p>}
    <ErrorMessage error={query.error} />
    {entries?.length === 0 && <EmptyState title="No applications in this view">Plans from ready document packages will appear here.</EmptyState>}
    <ul className="record-list">{entries?.map(item => <ApplicationCard key={item.id} item={item} />)}</ul>
    {(offset > 0 || (query.data?.length ?? 0) >= 25) && <div className="phase-actions">
      <button className="button" disabled={!offset} onClick={() => setOffset(offset - 25)}>Previous applications</button>
      <button className="button" disabled={(query.data?.length ?? 0) < 25}
        onClick={() => setOffset(offset + 25)}>Next applications</button>
    </div>}
  </div>;
}
