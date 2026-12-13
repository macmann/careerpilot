"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent } from "react";
import Link from "next/link";
import { TabSections } from "./tab-sections";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { LocationPreferences } from "./integrations";
import { DocumentLibrary } from "./document-library";

type Value = Record<string, unknown>;
export type Schema = {
  type?: string; title?: string; enum?: string[]; const?: string; default?: unknown;
  minLength?: number; maxLength?: number; minimum?: number; maximum?: number;
  format?: string; properties?: Record<string, Schema>; required?: string[];
  items?: Schema; anyOf?: Schema[]; $ref?: string; $defs?: Record<string, Schema>;
  additionalProperties?: Schema; propertyNames?: Schema;
};
type Schemas = { facts: Record<string, Schema>; settings: Record<string, Schema> };
type Fact = { id: string; value: Value; status: string; evidence: string | null; reconfirmation_required: boolean };
type Cv = { id: string; file_id: string; filename: string; active: boolean; extracted: boolean };
type Run = { id: string; status: string; error_summary?: string; result?: { proposal?: Value; ambiguities?: string[]; changed_confirmed_fields?: string[] } };
type Provider = {
  name: string; kind: string; base_url: string; default_model: string | null;
  fallback_model: string | null; enabled: boolean; masked: string | null;
  connection: { status: string; models: string[]; tested_at?: string; message?: string };
};
type Usage = {
  id: string; task: string; model: string; created_at: string; success: boolean;
  usage: { total_tokens?: number } | null; estimated_cost: number | null;
};
type Readiness = {
  checks: Record<string, boolean>; completeness: number; active_cv: string | null;
  pending_count: number; reconfirmation_count: number; verified_count: number; ready_for_assessment: boolean;
  provider_status: string; model: string | null; mode: string; threshold: number | null;
  onboarding: { step: number; confirmed: boolean };
};

const sections = {
  personal: "Personal Details", employment: "Employment", education: "Education",
  certifications: "Certifications", skills: "Skills", projects: "Projects",
  achievements: "Achievements", languages: "Languages", "work-authorization": "Work Authorization",
  "screening-answers": "Screening Answers",
};

const steps = [
  "Personal information", "Master CV", "Professional profile", "Languages", "Job preferences",
  "Assessment policies", "Application documents", "Automation policies", "Connected accounts",
  "Review and confirmation",
];

const labelFor = (key: string) => key.replaceAll(/[-_]/g, " ").replace(/^./, c => c.toUpperCase());

function read<T>(path: string) {
  return { queryKey: [path], queryFn: () => api<T>(path) };
}

function useWrite(refresh: string[] = []) {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, method, data }: { path: string; method: string; data?: unknown }) =>
      api<unknown>(path, {
        method, headers: { "x-csrf-token": identity.csrf },
        body: data instanceof FormData ? data : data === undefined ? undefined : JSON.stringify(data),
      }),
    onSuccess: () => {
      for (const key of [...refresh, "/profile/completeness"]) {
        void client.invalidateQueries({ queryKey: [key] });
      }
    },
  });
}

function Message({ error, waiting, saved }: { error?: Error | null; waiting?: boolean; saved?: boolean }) {
  if (error) return <p className="notice error" role="alert">{error.message}</p>;
  if (waiting) return <p className="loading" role="status">Loading…</p>;
  if (saved) return <p className="notice success" role="status">Saved.</p>;
  return null;
}

function resolve(schema: Schema, root: Schema): Schema {
  if (schema.$ref) return root.$defs?.[schema.$ref.split("/").at(-1) ?? ""] ?? {};
  return schema;
}

function blank(schema: Schema, root: Schema): unknown {
  const field = resolve(schema, root);
  if (field.default !== undefined) return field.default;
  if (field.enum) return field.enum[0];
  if (field.type === "object") return {};
  if (field.type === "array") return [];
  if (field.type === "boolean") return false;
  return "";
}

function FieldControl({ schema, root, value, change, name, required }: {
  schema: Schema; root: Schema; value: unknown; change: (next: unknown) => void;
  name: string; required?: boolean;
}) {
  const model = resolve(schema, root);
  const variants = model.anyOf?.filter(item => item.type !== "null");
  let type = resolve(variants?.[0] ?? model, root);
  if (variants && variants.length > 1) {
    type = variants.map(item => resolve(item, root)).find(item => item.type === typeof value) ?? type;
  }
  if (type.type === "array" && type.items) {
    const item = type.items;
    const values = Array.isArray(value) ? value : [];
    return <fieldset className="phase-fields"><legend>{name}</legend>
      {values.map((entry, index) => <div key={index} className="phase-array-item">
        <FieldControl schema={item} root={root} name={`${name} ${index + 1}`} required value={entry}
          change={next => change(values.map((old, i) => i === index ? next : old))} />
        <button type="button" className="button" onClick={() => change(values.filter((_, i) => i !== index))}>Remove</button>
      </div>)}
      <button type="button" className="button" onClick={() => change([...values, blank(item, root)])}>Add {name.toLowerCase()}</button>
    </fieldset>;
  }
  if (type.type === "object") {
    const values = value && typeof value === "object" ? value as Value : {};
    if (type.properties) return <fieldset className="phase-fields"><legend>{name}</legend>
      <SchemaFields model={type} root={root} values={values} change={change} />
    </fieldset>;
    if (type.additionalProperties) {
      const field = type.additionalProperties;
      return <fieldset className="phase-fields"><legend>{name}</legend>
        {Object.entries(values).map(([key, item]) => <div key={key} className="phase-array-item">
          <FieldControl schema={field} root={root} name={labelFor(key)} value={item}
            change={next => change({ ...values, [key]: next })} />
          <button type="button" className="button" onClick={() => change(Object.fromEntries(
            Object.entries(values).filter(([candidate]) => candidate !== key),
          ))}>Remove {labelFor(key)}</button>
        </div>)}
        <DictionaryKey keys={type.propertyNames?.enum} add={key => {
          if (!(key in values) && key.trim()) change({ ...values, [key]: blank(field, root) });
        }} />
      </fieldset>;
    }
  }
  if (type.type === "boolean" && (required || !variants)) {
    return <label className="check"><input type="checkbox" checked={Boolean(value)}
      onChange={event => change(event.currentTarget.checked)} />{name}</label>;
  }
  if (type.enum || type.type === "boolean") {
    const options = type.enum ?? ["true", "false"];
    return <label>{name}<select required={required} value={String(value ?? "")} onChange={event => {
      const next = event.target.value;
      change(next === "" ? null : type.type === "boolean" ? next === "true" : next);
    }}><option value="">Select</option>{options.map(option => <option key={option} value={option}>
      {labelFor(option)}
    </option>)}</select></label>;
  }
  if (type.type === "integer" || type.type === "number") {
    return <label>{name}<input required={required} type="number" step={type.type === "integer" ? "1" : "any"}
      min={type.minimum} max={type.maximum} value={typeof value === "number" ? value : ""}
      onChange={event => change(event.target.value === "" ? null : event.target.valueAsNumber)} /></label>;
  }
  const text = typeof value === "string" ? value : "";
  const update = (next: string) => change(next === "" && variants ? null : next);
  if ((type.maxLength ?? 0) > 500) return <label>{name}<textarea required={required}
    rows={4} maxLength={type.maxLength} value={text} onChange={event => update(event.target.value)} /></label>;
  return <label>{name}<input required={required} type={type.format === "email" ? "email" : "text"}
    maxLength={type.maxLength} minLength={type.minLength} value={text} onChange={event => update(event.target.value)} /></label>;
}

function DictionaryKey({ keys, add }: { keys?: string[]; add: (key: string) => void }) {
  const [key, setKey] = useState("");
  return <div className="phase-actions"><label>New entry
    {keys ? <select value={key} onChange={event => setKey(event.target.value)}><option value="">Select</option>
      {keys.map(choice => <option key={choice} value={choice}>{labelFor(choice)}</option>)}</select>
      : <input value={key} onChange={event => setKey(event.target.value)} />}
  </label><button type="button" className="button" disabled={!key.trim()} onClick={() => {
    add(key.trim()); setKey("");
  }}>Add entry</button></div>;
}

function SchemaFields({ model, root = model, values, change }: {
  model: Schema; root?: Schema; values: Value; change: (next: Value) => void;
}) {
  return <div className="field-grid">{Object.entries(model.properties ?? {}).map(([key, schema]) =>
    <FieldControl key={key} name={labelFor(key)} schema={schema} root={root}
      value={values[key] ?? schema.default} required={model.required?.includes(key)}
      change={next => change({ ...values, [key]: next })} />)}</div>;
}

function confirmDiscard() {
  const forms = Array.from(document.querySelectorAll("form[data-unsaved]"));
  const hasVisibleDraft = forms.some(form => form.getClientRects().length > 0);
  return !hasVisibleDraft || window.confirm("Discard your unsaved changes?");
}

export function Editor({ model, initial, save, busy, title = "Save" }: {
  model: Schema; initial: Value; save: (value: Value, done: () => void) => void;
  busy: boolean; title?: string;
}) {
  const [draft, setDraft] = useState<Value | null>(null);
  const dirty = draft !== null;
  useEffect(() => {
    if (!dirty) return;
    function protect(event: BeforeUnloadEvent) { event.preventDefault(); }
    function protectLink(event: MouseEvent) {
      const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
      if (!link || link.closest(".section-tabs")) return;
      if (!confirmDiscard()) { event.preventDefault(); event.stopPropagation(); }
    }
    window.addEventListener("beforeunload", protect);
    document.addEventListener("click", protectLink, true);
    return () => {
      window.removeEventListener("beforeunload", protect);
      document.removeEventListener("click", protectLink, true);
    };
  }, [dirty]);
  return <form className="form" data-unsaved={dirty || undefined} onSubmit={event => {
    event.preventDefault();
    save(draft ?? initial, () => setDraft(null));
  }}>
    <SchemaFields model={model} values={draft ?? initial} change={setDraft} />
    <div className="phase-actions"><button className="button primary" disabled={busy}>{title}</button>
      {dirty && <><button type="button" className="button" onClick={() => setDraft(null)}>Discard changes</button>
        <span className="muted" role="status">Unsaved changes</span></>}
    </div>
  </form>;
}

function Box({ title, children }: { title: string; children: React.ReactNode }) {
  const id = useId();
  return <section className="panel phase-panel" aria-labelledby={id}><h2 id={id}>{title}</h2>{children}</section>;
}

function Facts({ section }: { section: keyof typeof sections }) {
  const path = `/profile/knowledge/${section}`;
  const schema = useQuery(read<Schemas>("/profile/field-schemas"));
  const records = useQuery({ ...read<Fact[]>(path), refetchInterval: 5000 });
  const action = useWrite([path]);
  const model = schema.data?.facts[section];
  const [adding, setAdding] = useState(false);
  const titleField = { personal: "full_name", employment: "title", education: "qualification",
    "work-authorization": "country", "screening-answers": "category" }[section as string] ?? "name";
  return <Box title={sections[section]}>
    <Message error={schema.error ?? records.error ?? action.error} waiting={records.isPending} saved={action.isSuccess} />
    {records.data?.filter(record => !["rejected", "superseded"].includes(record.status)).map(record =>
      <details className="phase-record" key={record.id} open={record.status === "pending" || undefined}>
        <summary>{String(record.value[titleField] ?? sections[section])} · {record.status === "pending" ? "Pending verification" : labelFor(record.status)}</summary>
        {record.reconfirmation_required && <p className="notice">A different master CV is active. Review and reconfirm this fact.</p>}
        {record.evidence && <blockquote>{record.evidence}</blockquote>}
        {model && <Editor model={model} initial={record.value} busy={action.isPending}
          title={record.status === "pending" ? "Verify fact" : "Save verified fact"} save={(value, done) =>
            action.mutate({ path: `${path}/${record.id}`, method: "PUT", data: { value } }, { onSuccess: done })} />}
        <button className="button" disabled={action.isPending} onClick={() => action.mutate({
          path: `${path}/${record.id}`, method: record.status === "pending" ? "PUT" : "DELETE",
          data: record.status === "pending" ? { reject: true } : undefined,
        })}>{record.status === "pending" ? "Reject suggestion" : "Remove fact"}</button>
      </details>)}
    {model && (adding ? <Editor model={model} initial={{}} title="Add verified fact" busy={action.isPending}
      save={(value, done) => action.mutate({ path, method: "POST", data: { value } }, {
        onSuccess: () => { done(); setAdding(false); },
      })} /> : <button className="button" onClick={() => setAdding(true)}>Add fact</button>)}
  </Box>;
}

export function Settings({ domain, title, proposal }: { domain: string; title: string; proposal?: Value }) {
  const path = `/preferences/${domain}`;
  const settings = useQuery(read<Value>(path));
  const schemas = useQuery(read<Schemas>("/profile/field-schemas"));
  const write = useWrite([path]);
  const model = schemas.data?.settings[domain];
  return <Box title={title}>
    <Message error={settings.error ?? schemas.error ?? write.error} waiting={settings.isPending} saved={write.isSuccess} />
    {model && settings.data && <Editor key={JSON.stringify(proposal)} model={model}
      initial={proposal ?? settings.data} busy={write.isPending}
      save={(value, done) => write.mutate({ path, method: "PUT", data: value }, { onSuccess: done })} />}
  </Box>;
}

function useRun(id: string | null) {
  return useQuery({
    ...read<Run>(`/executions/${id}`), enabled: !!id,
    refetchInterval: query => ["succeeded", "failed"].includes(query.state.data?.status ?? "") ? false : 1800,
  });
}

function RunFeedback({ run }: { run?: Run }) {
  return run && <p role="status" className={run.status === "failed" ? "notice error" : "notice"}>
    {labelFor(run.status)}{run.error_summary && ` · ${run.error_summary}`}
  </p>;
}

function MasterCv() {
  const path = "/profile/cv";
  const list = useQuery({ ...read<Cv[]>(`${path}/versions`), refetchInterval: 5000 });
  const action = useWrite([`${path}/versions`, "/files"]);
  const [job, setJob] = useState<string | null>(null);
  const [force, setForce] = useState(false);
  const [consent, setConsent] = useState(false);
  const run = useRun(job);
  function mutate(route: string, method: string, data?: unknown) {
    action.mutate({ path: route, method, data }, { onSuccess: result => {
      const receipt = result as Run | undefined;
      if (receipt?.status && receipt.id) setJob(receipt.id);
    } });
  }
  return <Box title="Master CV">
    <form className="form" onSubmit={event => {
      event.preventDefault(); const form = event.currentTarget;
      action.mutate({ path, method: "POST", data: new FormData(form) }, { onSuccess: () => form.reset() });
    }}>
      <label>PDF or DOCX <input name="file" type="file" required accept=".pdf,.docx" /></label>
      <button className="button primary" disabled={action.isPending}>Upload master CV</button>
    </form>
    <label className="check"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
      I agree to send extracted CV text to my configured AI provider for parsing.
    </label>
    <label className="check"><input type="checkbox" checked={force} onChange={event => setForce(event.target.checked)} />
      Parse again even if a result already exists
    </label>
    <Message error={list.error ?? action.error ?? run.error} waiting={list.isPending} />
    <RunFeedback run={run.data} />
    <ul className="record-list">{list.data?.map(cv => <li className="phase-record" key={cv.id}>
      <strong>{cv.filename}</strong> · {cv.active ? "Active" : "Earlier version"} · {cv.extracted ? "Text extracted" : "Awaiting extraction"}
      <div className="phase-actions">
        <a className="button" href={`/api/v1/files/${cv.file_id}`}>Download</a>
        {!cv.active && <button className="button" disabled={action.isPending} onClick={() =>
          mutate(`${path}/${cv.id}/activate`, "POST")}>Activate</button>}
        {!cv.extracted && <button className="button" disabled={action.isPending} onClick={() =>
          mutate(`${path}/${cv.id}/extract`, "POST")}>Extract text</button>}
        <button className="button" disabled={action.isPending || !cv.extracted || !consent} onClick={() =>
          mutate(`${path}/${cv.id}/parse`, "POST", { consent, force })}>Parse with AI</button>
        {!cv.active && <button className="button" disabled={action.isPending} onClick={() => {
          if (window.confirm("Delete the original file for this CV version?")) mutate(`${path}/${cv.id}`, "DELETE");
        }}>Delete version</button>}
      </div>
    </li>)}</ul>
    <p className="muted">Review suggestions with their source excerpts in the profile sections.</p>
  </Box>;
}

export function JobPreferences() {
  const write = useWrite();
  const [id, setId] = useState<string | null>(null);
  const [proposal, setProposal] = useState<Value>();
  const run = useRun(id);
  return <>
    <Settings domain="jobs" title="Job Preferences" proposal={proposal} />
    <Settings domain="instructions" title="Natural language instructions" />
    <Box title="Interpret instructions">
      <p>Send your saved instructions and job preferences to the configured AI provider for a proposal.</p>
      <button className="button" disabled={write.isPending} onClick={() => write.mutate({
        path: "/preferences/interpret", method: "POST", data: { consent: true },
      }, { onSuccess: value => setId((value as Run).id) })}>Send and interpret</button>
      <Message error={write.error ?? run.error} /><RunFeedback run={run.data} />
      {run.data?.result?.proposal && <>
        {!!run.data.result.changed_confirmed_fields?.length && <p>Changes to confirmed settings
          {" · "}{run.data.result.changed_confirmed_fields.map(labelFor).join(", ")}</p>}
        {!!run.data.result.ambiguities?.length && <ul>{run.data.result.ambiguities.map((item, index) =>
          <li key={index}>{item}</li>)}</ul>}
        <button className="button" onClick={() => setProposal(run.data?.result?.proposal)}>Load proposal for review</button>
      </>}
    </Box>
  </>;
}

export function Assessment() {
  return <>
    <Settings domain="professional-threshold" title="Professional JD Matching · Minimum score" />
    <Settings domain="professional-scoring" title="Professional JD Matching · Scoring weights" />
    <Settings domain="language-policy" title="Language Eligibility · Mandatory language policy" />
    <Facts section="languages" />
    <Box title="Policy example"><p>A candidate with A1 German fails a mandatory B2 German requirement even with a 95% professional score.</p></Box>
  </>;
}

export function ProviderSettings() {
  const modelsId = useId();
  const path = "/integrations/ai/provider";
  const provider = useQuery(read<Provider>(path));
  const write = useWrite([path]);
  const entry = provider.data;
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    write.mutate({ path, method: "PUT", data: {
      name: data.name, kind: data.kind, base_url: data.base_url,
      api_key: data.api_key || undefined, default_model: data.default_model || null,
      fallback_model: data.fallback_model || null, enabled: data.enabled === "on",
    } }, { onSuccess: () => { const key = form.elements.namedItem("api_key") as HTMLInputElement; key.value = ""; } });
  }
  return <>
    <Box title="AI provider">
      <Message error={provider.error ?? write.error} waiting={provider.isPending} saved={write.isSuccess} />
      {entry && <>
        <form className="form" key={JSON.stringify(entry)} onSubmit={submit}>
          <div className="field-grid">
            <label>Provider name<input name="name" required defaultValue={entry.name} /></label>
            <label>Provider type<select name="kind" defaultValue={entry.kind}><option value="openai">OpenAI</option>
              <option value="openai-compatible">OpenAI-compatible</option></select></label>
            <label>Compatible provider base URL<input name="base_url" type="url" required defaultValue={entry.base_url} /></label>
            <label>API key<input name="api_key" type="password" autoComplete="new-password" placeholder={entry.masked ?? ""} /></label>
            <label>Default model<input name="default_model" list={modelsId} defaultValue={entry.default_model ?? ""} /></label>
            <label>Fallback model<input name="fallback_model" list={modelsId} defaultValue={entry.fallback_model ?? ""} /></label>
            <datalist id={modelsId}>{entry.connection.models.map(model => <option key={model} value={model} />)}</datalist>
          </div>
          <label className="check"><input name="enabled" type="checkbox" defaultChecked={entry.enabled} />Enabled</label>
          <button className="button primary" disabled={write.isPending}>Save provider</button>
        </form>
        <p role="status">{labelFor(entry.connection.status)}{entry.connection.message && ` · ${entry.connection.message}`}</p>
        <div className="phase-actions"><button className="button" disabled={!entry.enabled || write.isPending}
          onClick={() => write.mutate({ path: `${path}/test`, method: "POST" })}>Test connection</button>
          <button className="button" disabled={!entry.masked || write.isPending}
            onClick={() => write.mutate({ path, method: "DELETE" })}>Delete key</button>
          {!entry.masked && <button className="button" disabled={write.isPending}
            onClick={() => write.mutate({ path: `${path}/import`, method: "POST" })}>Import my legacy configuration</button>}
        </div>
      </>}
    </Box>
  </>;
}

export function AIUsage() {
  const usage = useQuery({ ...read<Usage[]>("/integrations/ai/usage"), refetchInterval: 10000 });
  return <Box title="Recent AI usage">
    <Message error={usage.error} waiting={usage.isPending} />
    {usage.data?.length === 0 && <p className="muted">No AI requests recorded yet.</p>}
    <ul className="record-list">{usage.data?.map(item => <li key={item.id} className="phase-record">
      {labelFor(item.task)} · {item.model} · {item.success ? "Succeeded" : "Failed"} ·
      {" "}{item.usage?.total_tokens ?? "Unknown"} tokens ·
      {" "}{item.estimated_cost === null ? "Unknown cost" : `USD ${item.estimated_cost}`}
    </li>)}</ul>
  </Box>;
}

export function CandidateReadiness() {
  const state = useQuery(read<Readiness>("/profile/completeness"));
  const value = state.data;
  return <Box title="Candidate readiness">
    <Message error={state.error} waiting={state.isPending} />
    {value && <>
      <p>{value.completeness}% complete · {value.verified_count} verified facts · {value.pending_count} pending suggestions</p>
      <ul className="status-list">{Object.entries(value.checks).map(([key, done]) =>
        <li key={key}><span>{labelFor(key)}</span><strong>{done ? "Complete" : "Required"}</strong></li>)}</ul>
      {value.reconfirmation_count > 0 && <p>{value.reconfirmation_count} facts require reconfirmation for the active CV.</p>}
      <p>{value.active_cv ? "Active master CV selected" : "No active master CV"} ·
        {" "}{value.ready_for_assessment ? "Profile ready for future assessments" : "Profile setup or verification required"}</p>
      <p>AI provider {labelFor(value.provider_status).toLowerCase()}{value.model && ` · ${value.model}`} ·
        {" "}{labelFor(value.mode)} mode · Threshold {value.threshold === null ? "unset" : `${value.threshold}%`}</p>
      <p>Onboarding {value.onboarding.confirmed ? "confirmed" : `step ${value.onboarding.step} of 10`}. Job discovery is available under Discovered Jobs. Track execution under Applications.</p>
    </>}
  </Box>;
}

export function DocumentSettings() {
  return <>
    <Settings domain="documents" title="Document Settings" />
    <Box title="Protected CV facts"><p>Employer names, official titles, dates, qualifications, certifications, verified skills and languages, numerical achievements, work authorization, and candidate identity are protected.</p></Box>
  </>;
}

function Onboarding({ legacy }: { legacy: React.ReactNode }) {
  const state = useQuery(read<Readiness>("/profile/completeness"));
  const write = useWrite();
  const step = state.data?.onboarding.step ?? 1;
  const confirmed = state.data?.onboarding.confirmed ?? false;
  function jump(next: number, done = confirmed) {
    if (!confirmDiscard()) return;
    write.mutate({ path: "/preferences/onboarding", method: "PUT", data: { step: next, confirmed: done } });
  }
  const wizard = {
    1: <>{legacy}<Facts section="personal" /></>, 2: <><MasterCv /><DocumentLibrary onboarding /></>,
    3: <>{(["employment", "education", "certifications", "skills", "projects", "achievements"] as const)
      .map(section => <Facts key={section} section={section} />)}<Facts section="work-authorization" />
      <Facts section="screening-answers" /></>,
    4: <><Facts section="languages" /><Facts section="work-authorization" /></>,
    5: <><JobPreferences /><LocationPreferences /></>, 6: <Assessment />,
    7: <Settings domain="documents" title="Application documents" />,
    8: <><Settings domain="automation" title="Automation policies" /><Settings domain="sources" title="Job sources" />
      </>,
    9: <Box title="Optional connected accounts"><p>You can continue without connecting an external account.</p>
      <Link className="text-link" href="/integrations?tab=email">Connect Gmail</Link>
      <Link className="text-link" href="/integrations?tab=notifications">Set up notifications</Link>
    </Box>, 10: <CandidateReadiness />,
  } as Record<number, React.ReactNode>;
  return <>
    <Box title={`Step ${step} of 10 · ${steps[step - 1]}`}>
      <label>Go to step<select value={step} disabled={write.isPending} onChange={event => jump(Number(event.target.value))}>
        {steps.map((name, index) => <option key={name} value={index + 1}>{name}</option>)}
      </select></label>
      <Message error={write.error} saved={write.isSuccess} />
    </Box>
    <div className="phase-content" key={step}>{wizard[step]}</div>
    <div className="phase-actions">
      {step > 1 && <button className="button" disabled={write.isPending} onClick={() => jump(step - 1)}>Back</button>}
      {step < 10 && <button className="button primary" disabled={write.isPending} onClick={() => jump(step + 1)}>
        {step === 9 ? "Continue to review" : "Save progress and continue"}
      </button>}
      {step === 10 && <button className="button primary" disabled={write.isPending}
        onClick={() => jump(10, true)}>Confirm verified profile</button>}
    </div>
  </>;
}

export function CandidateProfile({ legacy }: { legacy: React.ReactNode }) {
  return <div className="phase-content">
    <div className="page-heading"><div><h1>Candidate Profile</h1><p>Manage your verified facts, master CV, and onboarding.</p></div></div>
    <TabSections label="Profile sections" tabs={[
      { id: "overview", label: "Overview", content: <>
        <CandidateReadiness />
        <div className="phase-actions">
          <a className="button" href="/api/v1/profile/export" download="careerpilot-profile.json">Export profile</a>
          <Link className="button primary" href="/profile?tab=onboarding">Open onboarding</Link>
        </div>
      </> },
      { id: "personal", label: "Personal", content: <>{legacy}<Facts section="personal" /></> },
      { id: "experience", label: "Experience", content: <><Facts section="employment" /><Facts section="projects" /><Facts section="achievements" /><Facts section="skills" /></> },
      { id: "qualifications", label: "Qualifications", content: <><Facts section="education" /><Facts section="certifications" /></> },
      { id: "languages", label: "Languages", content: <Facts section="languages" /> },
      { id: "documents", label: "Documents", content: <><DocumentLibrary /><details className="panel" open><summary>Master CV versions</summary><MasterCv /></details></> },
      { id: "eligibility", label: "Eligibility", content: <><Facts section="work-authorization" /><Facts section="screening-answers" /></> },
      { id: "onboarding", label: "Onboarding", content: <Onboarding legacy={legacy} /> },
    ]} />
  </div>;
}
