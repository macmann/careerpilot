"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { Editor, type Schema } from "./candidate";
import { useIdentity } from "./shell";
import { EmptyState, StatusBadge } from "./ui";

const root = "/profile/documents";
export const categories = {
  certification: "Professional certification", degree: "Degree or diploma", transcript: "Academic transcript",
  employment_reference: "Employment reference", arbeitszeugnis: "Arbeitszeugnis", language: "Language certificate",
  training: "Training certificate", portfolio: "Portfolio and projects", cover_letter: "Existing cover letter",
  other: "Other document",
};
type Category = keyof typeof categories;
type Values = Record<string, unknown>;
type Document = {
  id: string; updated_at: string; category: Category; title: string; filename: string; size: number; mime_type: string;
  status: string; quality: string | null; version: number; replaces_id: string | null; replacement_id?: string | null;
  issuer?: string | null; issue_date?: string | null; expiration_date?: string | null; language?: string | null;
  notes?: string; archived_at: string | null; error: string | null;
  verification: { pending: number; verified: number };
  ai_usage?: { calls: number; estimated_cost_usd: number | null; tokens: number | null };
  suggested_metadata?: { category: Category; title?: string; issuer?: string; issue_date?: string;
    expiration_date?: string; language?: string; writing_preferences?: string; uncertainty?: string } | null;
};
type Suggestion = {
  id: string; section: string; proposed: Values; reviewed?: Values; page: number; excerpt: string;
  model: string; uncertainty: string; status: string; verified_at: string | null;
  matches: { id: string; value: Values; conflict: boolean }[];
};

const label = (value: string) => value.replaceAll("_", " ");
const kilobytes = (size: number) => `${Math.ceil(size / 1024).toLocaleString()} KB`;
const detailLink = (id: string) => `/profile?tab=documents&document=${id}`;

function useLibraryWrite() {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, method = "POST", data }: { path: string; method?: string; data?: Values }) =>
      api(path, { method, headers: { "x-csrf-token": identity.csrf }, body: JSON.stringify(data ?? {}) }),
    onSuccess: () => client.invalidateQueries({
      predicate: query => ["library", "packages", "/profile/completeness"].includes(String(query.queryKey[0])),
    }),
  });
}

function Message({ error }: { error: unknown }) {
  return error ? <p className="notice error" role="alert">{error instanceof Error ? error.message : "The request failed."}</p> : null;
}

function CategoryOptions() {
  return <>{Object.entries(categories).map(([id, name]) => <option value={id} key={id}>{name}</option>)}</>;
}

function Upload({ replacement }: { replacement?: Document }) {
  const identity = useIdentity();
  const client = useQueryClient();
  const [picked, setPicked] = useState<File[]>([]);
  const [category, setCategory] = useState<Category>(replacement?.category ?? "other");
  const [feedback, setFeedback] = useState<string[]>([]);
  const upload = useMutation({
    mutationFn: async () => {
      const completed: string[] = [];
      for (const file of picked) {
        const payload = new FormData();
        payload.set("file", file);
        payload.set("category", category);
        if (replacement) payload.set("replaces_id", replacement.id);
        try {
          const result = await api<{ id: string; duplicate: boolean }>(root, {
            method: "POST", headers: { "x-csrf-token": identity.csrf }, body: payload,
          });
          completed.push(`${file.name} · ${result.duplicate ? "Already in your library" : "Uploaded"}`);
        } catch (error) {
          completed.push(`${file.name} · ${error instanceof Error ? error.message : "Upload failed"}`);
        }
      }
      return completed;
    },
    onSuccess: async messages => {
      setFeedback(messages);
      setPicked([]);
      await client.invalidateQueries({ queryKey: ["library"] });
    },
  });
  const select = (files: FileList) => setPicked(Array.from(files).slice(0, replacement ? 1 : 10));
  return <form className="form" data-unsaved={picked.length ? true : undefined} onSubmit={event => {
    event.preventDefault();
    upload.mutate();
  }}>
    <div className="file-drop" onDragOver={event => event.preventDefault()} onDrop={event => {
      event.preventDefault();
      if (!upload.isPending) select(event.dataTransfer.files);
    }}>
      <label>{replacement ? "Replacement file" : "Supporting documents"}
        <input key={feedback.join("|")} type="file" multiple={!replacement} accept=".pdf,.docx,.png,.jpg,.jpeg"
          disabled={upload.isPending} onChange={event => { if (event.target.files) select(event.target.files); }} />
      </label>
      <p className="muted">Drop {replacement ? "one file" : "up to 10 files"} here, or choose PDF, DOCX, PNG or JPEG files.</p>
    </div>
    {!replacement && <label>Upload category<select value={category} onChange={event => setCategory(event.target.value as Category)}>
      <CategoryOptions />
    </select></label>}
    {!!picked.length && <p>{picked.length} selected</p>}
    <button className="button primary" disabled={!picked.length || upload.isPending}>
      {upload.isPending ? "Uploading…" : replacement ? "Upload replacement and archive original" : "Upload documents"}
    </button>
    {!!picked.length && <button type="button" className="button" disabled={upload.isPending} onClick={event => {
      setPicked([]);
      const field = event.currentTarget.form?.querySelector<HTMLInputElement>("input[type=file]");
      if (field) field.value = "";
    }}>Clear selection</button>}
    {!!feedback.length && <ul className="record-list" role="status">{feedback.map(text => <li key={text}>{text}</li>)}</ul>}
  </form>;
}

function MetadataEditor({ document }: { document: Document }) {
  const action = useLibraryWrite();
  const [useSuggestion, setUseSuggestion] = useState(false);
  const proposal = useSuggestion ? document.suggested_metadata : null;
  return <details>
    <summary className="text-link">Edit document details</summary>
    {document.suggested_metadata && <button className="button" type="button" onClick={() => setUseSuggestion(!useSuggestion)}>
      {useSuggestion ? "Restore saved values" : "Fill from AI suggestions"}
    </button>}
    <form className="form" key={String(useSuggestion)} onSubmit={event => {
      event.preventDefault();
      const fields = Object.fromEntries(new FormData(event.currentTarget));
      for (const name of ["issuer", "issue_date", "expiration_date", "language"]) {
        if (fields[name] === "") delete fields[name];
      }
      action.mutate({ path: `${root}/${document.id}`, method: "PUT", data: fields });
    }}>
      <div className="field-grid">
        <label>Title<input maxLength={255} name="title" defaultValue={proposal?.title ?? document.title} required /></label>
        <label>Category<select name="category" defaultValue={proposal?.category ?? document.category}><CategoryOptions /></select></label>
        <label>Issuing organization<input name="issuer" defaultValue={proposal?.issuer ?? document.issuer ?? ""} /></label>
        <label>Document language<input name="language" defaultValue={proposal?.language ?? document.language ?? ""} /></label>
        <label>Issue date<input name="issue_date" placeholder="YYYY-MM-DD" defaultValue={proposal?.issue_date ?? document.issue_date ?? ""} /></label>
        <label>Expiration date<input name="expiration_date" placeholder="YYYY-MM-DD" defaultValue={proposal?.expiration_date ?? document.expiration_date ?? ""} /></label>
      </div>
      <label>Candidate notes<textarea name="notes" maxLength={4000} defaultValue={document.notes ?? ""} /></label>
      <button className="button primary" disabled={action.isPending}>Save details</button>
      {action.isSuccess && <p role="status">Document details saved.</p>}
      <Message error={action.error} />
    </form>
  </details>;
}

function FactSummary({ value }: { value: Values }) {
  return <dl className="status-list">{Object.entries(value).filter(([, item]) =>
    item != null && item !== "" && (!Array.isArray(item) || item.length > 0),
  ).map(([key, item]) => <div key={key}><dt>{label(key)}</dt><dd>{Array.isArray(item) ? item.join(", ") : String(item)}</dd></div>)}</dl>;
}

function EvidenceReview({ document, item, model }: { document: Document; item: Suggestion; model?: Schema }) {
  const action = useLibraryWrite();
  const [editing, setEditing] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const canReview = !document.archived_at && ["pending", "deferred", "reconfirm"].includes(item.status);
  const conflict = item.matches.some(match => match.conflict);
  const save = (decision: string, value?: Values, fact_id?: string, done?: () => void) =>
    action.mutate({
      path: `${root}/${document.id}/evidence/${item.id}`,
      data: { decision, value, fact_id, acknowledge_conflict: confirmed },
    }, { onSuccess: () => { setEditing(false); done?.(); } });
  return <li className="phase-record">
    <strong>{label(item.section)}</strong> · {label(item.status)}
    <FactSummary value={item.reviewed ?? item.proposed} />
    <blockquote>{item.excerpt}</blockquote>
    <p className="muted">{document.title} · {document.mime_type.includes("wordprocessing") ? "Document section" : "Page"} {item.page} · {item.model}</p>
    {item.uncertainty && <p className="notice">{item.uncertainty}</p>}
    {conflict && <p className="notice">An existing profile fact differs. Link to it or confirm this is a distinct record.</p>}
    {item.matches.map(match => <details key={match.id}>
      <summary>Existing verified fact</summary><FactSummary value={match.value} />
      {canReview && <button className="button" disabled={action.isPending}
        onClick={() => save("link", match.value, match.id)}>Confirm and link to this fact</button>}
    </details>)}
    {canReview && <>
      {conflict && <label className="check"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />I confirm this is a separate profile fact</label>}
      <div className="phase-actions">
        <button className="button primary" disabled={action.isPending || (conflict && !confirmed)} onClick={() => save("accept")}>Accept</button>
        {model && <button className="button" disabled={action.isPending} onClick={() => setEditing(!editing)}>Edit and accept</button>}
        <button className="button" disabled={action.isPending} onClick={() => save("defer")}>Defer</button>
        <button className="button" disabled={action.isPending} onClick={() => save("reject")}>Reject</button>
      </div>
      {editing && model && <Editor model={model} initial={item.proposed} busy={action.isPending}
        title="Save and verify fact" save={(value, done) => save("accept", value, undefined, done)} />}
    </>}
    <Message error={action.error} />
  </li>;
}

function LocalPreview({ document }: { document: Document }) {
  const text = useQuery({
    queryKey: ["library", "text", document.id],
    queryFn: () => api<{ pages: { page: number; text: string; method: string }[] }>(`${root}/${document.id}/text`),
  });
  return <div className="phase-content">
    <Message error={text.error} />
    {text.data?.pages.length === 0 && <p>Run local extraction to preview text from this document.</p>}
    {text.data?.pages.map(page => <details key={page.page}>
      <summary>Page or section {page.page} · {page.method}</summary>
      <p className="job-description">{page.text || "No readable text"}</p>
    </details>)}
  </div>;
}

function LibraryDetail({ id }: { id: string }) {
  const detail = useQuery({
    queryKey: ["library", "document", id],
    queryFn: () => api<Document & { proposals: Suggestion[] }>(`${root}/${id}`),
    refetchInterval: query => ["queued", "processing"].includes(query.state.data?.status ?? "") ? 2500 : false,
  });
  const schema = useQuery({
    queryKey: ["/profile/field-schemas"], queryFn: () => api<{ facts: Record<string, Schema> }>("/profile/field-schemas"),
  });
  const action = useLibraryWrite();
  const [consent, setConsent] = useState(false);
  const [preview, setPreview] = useState(false);
  const item = detail.data;
  if (!item) return <><Link className="text-link" href="/profile?tab=documents">Back to document library</Link>
    <Message error={detail.error} />{detail.isPending && <p role="status">Loading document…</p>}</>;
  const busy = action.isPending || ["queued", "processing"].includes(item.status);
  const process = (use_ai: boolean, force = false) => action.mutate({
    path: `${root}/${id}/process`, data: { use_ai, consent: use_ai && consent, force },
  });
  return <section className="panel phase-panel">
    <Link className="text-link" href="/profile?tab=documents">Back to document library</Link>
    <h2>{item.title}</h2>
    <p>{categories[item.category]} · Version {item.version} · {kilobytes(item.size)} · {label(item.status)}</p>
    {item.replaces_id && <Link className="text-link" href={detailLink(item.replaces_id)}>Previous version</Link>}
    {item.replacement_id && <Link className="text-link" href={detailLink(item.replacement_id)}>Replacement version</Link>}
    {item.error && <p role="status" className="notice">{item.error}</p>}
    {item.quality && <p>Text quality · {label(item.quality)}</p>}
    {!!item.ai_usage?.calls && <p>{item.ai_usage.calls} AI calls · {item.ai_usage.tokens ?? "Unknown"} reported tokens · {item.ai_usage.estimated_cost_usd == null ? "Cost unavailable" : `USD ${item.ai_usage.estimated_cost_usd} estimated`}</p>}
    <div className="phase-actions">
      <a className="button" href={`/api/v1${root}/${id}/download`}>Download original</a>
      {item.mime_type.startsWith("image/") && <a className="button" target="_blank" rel="noreferrer" href={`/api/v1${root}/${id}/download?preview=true`}>Preview image</a>}
      <button className="button" aria-expanded={preview} onClick={() => setPreview(!preview)}>Preview extracted text</button>
    </div>
    {preview && <LocalPreview document={item} />}
    {!item.archived_at && <>
      <MetadataEditor key={item.updated_at ?? item.id} document={item} />
      <div className="phase-actions">
        <button className="button" disabled={busy} onClick={() => process(false)}>Extract text locally</button>
        {item.status === "queued" && <button className="button" disabled={action.isPending}
          onClick={() => action.mutate({ path: `${root}/${id}/cancel` })}>Cancel queued processing</button>}
      </div>
      <label className="check"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />Allow sending selected document text to your selected AI provider</label>
      <div className="phase-actions">
        <button className="button primary" disabled={busy || !consent} onClick={() => process(true)}>Extract facts with AI</button>
        {item.quality && <button className="button" disabled={busy || !consent} onClick={() => process(true, true)}>Reprocess with AI</button>}
      </div>
      <details><summary className="text-link">Upload a new version</summary><Upload replacement={item} /></details>
    </>}
    {item.suggested_metadata?.uncertainty && <p className="muted">{item.suggested_metadata.uncertainty}</p>}
    {item.suggested_metadata?.writing_preferences && <p>Suggested writing preferences · {item.suggested_metadata.writing_preferences}</p>}
    <h3>Supporting facts</h3>
    <p>Verification records your review of the evidence. It does not authenticate a certificate or reference.</p>
    <ul className="record-list">{item.proposals.map(proposal =>
      <EvidenceReview key={proposal.id} item={proposal} document={item} model={schema.data?.facts[proposal.section]} />,
    )}</ul>
    {!item.proposals.length && <p className="muted">No fact suggestions are available for this document.</p>}
    <div className="phase-actions">
      {!item.archived_at && <button className="button" disabled={busy} onClick={() => {
        if (window.confirm("Archive this document? Facts that relied on it may need reconfirmation.")) {
          action.mutate({ path: `${root}/${id}/archive` });
        }
      }}>Archive document</button>}
      <button className="button danger" disabled={busy} onClick={() => {
        if (window.confirm("Delete this original and its unverified suggestions? Documents referenced by verified facts or approved packages must be archived.")) {
          action.mutate({ path: `${root}/${id}`, method: "DELETE" }, {
            onSuccess: () => window.history.pushState(null, "", "/profile?tab=documents"),
          });
        }
      }}>Delete document</button>
    </div>
    <Message error={action.error ?? detail.error} />
  </section>;
}

export function DocumentLibrary({ onboarding = false }: { onboarding?: boolean }) {
  const identifier = useSearchParams().get("document");
  const [category, setCategory] = useState("");
  const [filter, setFilter] = useState("active");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const params = new URLSearchParams({ q: search, offset: String(offset) });
  if (category) params.set("category", category);
  if (filter === "archived") params.set("archived", "true");
  if (filter === "pending") params.set("pending", "true");
  const enabled = !identifier || onboarding;
  const documents = useQuery({
    queryKey: ["library", params.toString()], enabled,
    queryFn: () => api<Document[]>(`${root}?${params}`),
    refetchInterval: query => query.state.data?.some(item => ["queued", "processing"].includes(item.status)) ? 2500 : false,
  });
  const stats = useQuery({
    queryKey: ["library", "statistics"], enabled,
    queryFn: () => api<{ active: number; archived: number; pending: number }>(`${root}/statistics`),
  });
  if (identifier && !onboarding) return <LibraryDetail key={identifier} id={identifier} />;
  return <section className="panel phase-panel">
    <h2>Supporting document library</h2>
    {onboarding && <p>Optional. Add certificates, degrees or reference letters now, or return to My profile later.</p>}
    {stats.data && <div className="dashboard-grid">
      <p><strong>{stats.data.active}</strong> active documents</p>
      <p><strong>{stats.data.pending}</strong> facts to review</p>
      <p><strong>{stats.data.archived}</strong> archived documents</p>
    </div>}
    <details open><summary>Upload supporting documents</summary><Upload /></details>
    <div className="field-grid">
      <label className="select-label">Search documents<input type="search" maxLength={100} value={search}
        onChange={event => { setSearch(event.target.value); setOffset(0); }} /></label>
      <label className="select-label">Filter by category<select value={category} onChange={event => { setCategory(event.target.value); setOffset(0); }}>
        <option value="">All categories</option><CategoryOptions />
      </select></label>
    </div>
    <div className="phase-actions">{[["active", "All documents"], ["pending", "Pending verification"], ["archived", "Archived"]].map(([value, name]) =>
      <button key={value} className={`button ${filter === value ? "primary" : ""}`} aria-pressed={filter === value}
        onClick={() => { setFilter(value); setOffset(0); }}>{name}</button>,
    )}</div>
    <Message error={documents.error ?? stats.error} />
    {documents.isPending && <p role="status">Loading documents…</p>}
    {documents.data?.length === 0 && <EmptyState title="No documents in this view" />}
    <ul className="record-list">{documents.data?.map(item => <li key={item.id} className="record-summary">
      <div><Link className="text-link" href={detailLink(item.id)}>{item.title}</Link>
        <small>{categories[item.category]} · Version {item.version} · {kilobytes(item.size)}</small>
        {!!item.verification.pending && <small>{item.verification.pending} suggestions to review</small>}
      </div>
      <StatusBadge>{label(item.status)}</StatusBadge>
    </li>)}</ul>
    {(offset > 0 || documents.data?.length === 50) && <div className="phase-actions">
      <button className="button" disabled={!offset} onClick={() => setOffset(offset - 50)}>Previous documents</button>
      <button className="button" disabled={documents.data?.length !== 50} onClick={() => setOffset(offset + 50)}>Next documents</button>
    </div>}
  </section>;
}
