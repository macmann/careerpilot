"use client";

import { Feedback, SectionPanel, Heading } from "./ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type FormEvent } from "react";
import Link from "next/link";
import { TabSections } from "./tab-sections";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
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
type Fact = { id: string; cv_id?: string; value: Value; status: string; evidence: string | null; reconfirmation_required: boolean };
type Cv = { id: string; file_id: string; filename: string; active: boolean; extracted: boolean };
type Run = { run_type?:string; id: string; status: string; correlation_id?: string; error_summary?: string; result?: { suggestions?:number; stage?:string; completed?:number; sections?:number; partial?:boolean; counts?:Record<string,number>; professional_threshold?: number; daily_document_limit?: number; proposal?: Value; ambiguities?: string[]; changed_confirmed_fields?: string[] } };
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
  onboarding: { guided_step?: number; step: number; confirmed: boolean };
};

export const sections = {
  personal: "Personal Details", employment: "Employment", education: "Education",
  certifications: "Certifications", skills: "Skills", projects: "Projects",
  achievements: "Achievements", languages: "Languages", "work-authorization": "Work Authorization",
  "screening-answers": "Screening Answers",
};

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
      for (const key of [...refresh, "/profile/completeness", "/profile/setup", "agent"]) {
        void client.invalidateQueries({ queryKey: [key] });
      }
    },
  });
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
    schema.anyOf?.some(v=>v.format==="partial-date") ?
       (key==="end" && values.current ? null : <PartialDate key={key} name={labelFor(key)} value={values[key]} change={next=>change({...values,[key]:next})}/>) :
    <FieldControl key={key} name={labelFor(key)} schema={schema} root={root}
      value={values[key] ?? schema.default} required={model.required?.includes(key)}
      change={next => change({ ...values, [key]: next,...(key==="current"&&next?{end:null}:{}) })} />)}</div>;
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


export function Facts({ section }: { section: keyof typeof sections }) {
  const path = `/profile/knowledge/${section}`;
  const schema = useQuery(read<Schemas>("/profile/field-schemas"));
  const [offset, setOffset] = useState(0);
  const records = useQuery({ queryKey: [path, offset], queryFn: () => api<Fact[]>(`${path}?offset=${offset}`), refetchInterval: 5000 });
  const versions = useQuery({ ...read<Cv[]>("/profile/cv/versions"), enabled: !!records.data?.some(r => r.cv_id) });
  const action = useWrite([path,"/profile/cv-review"]);
  const model = schema.data?.facts[section];
  const [adding, setAdding] = useState(false);
  const titleField = { personal: "full_name", employment: "title", education: "qualification",
    "work-authorization": "country", "screening-answers": "category" }[section as string] ?? "name";
  return <SectionPanel title={sections[section]}>
    <Feedback error={schema.error ?? records.error ?? action.error} waiting={records.isPending} saved={action.isSuccess} />
    {records.data?.filter(record => !["rejected", "superseded"].includes(record.status)).map(record =>
      <details className="phase-record" key={record.id} open={record.status === "pending" || undefined}>
        <summary>{String(record.value[titleField] ?? sections[section])} · {record.status === "pending" ? "Pending verification" : labelFor(record.status)}</summary>
        {record.reconfirmation_required && <p className="notice">Your supporting evidence changed. Review and reconfirm this fact.</p>}
        {record.status === "pending" && <p className="muted">AI suggestion · Check the details before verifying.</p>}
        {record.status === "pending" && records.data?.some(other => ["verified", "corrected"].includes(other.status) &&
          (section === "personal" || other.value[titleField] === record.value[titleField])) &&
          <p role="alert" className="notice">Possible conflict. Compare the verified entry below. {section === "personal" ? "Verifying replaces your previous personal details." : "Reject duplicates."}</p>}
        {record.cv_id && <small>Source · {versions.data?.find(cv => cv.id === record.cv_id)?.filename ?? "Master CV"}</small>}
        {record.evidence && <blockquote>{record.evidence}</blockquote>}
        {model && <Editor model={model} initial={record.value} busy={action.isPending}
          title={record.status === "pending" ? "Verify fact" : "Save verified fact"} save={(value, done) =>
            action.mutate({ path: `${path}/${record.id}`, method: "PUT", data: { value } }, { onSuccess: done })} />}
        <button className="button" disabled={action.isPending} onClick={() => action.mutate({
          path: `${path}/${record.id}`, method: record.status === "pending" ? "PUT" : "DELETE",
          data: record.status === "pending" ? { reject: true } : undefined,
        })}>{record.status === "pending" ? "Reject suggestion" : "Remove fact"}</button>
      </details>)}
    {(offset > 0 || records.data?.length === 50) && <div className="pagination">
      <button className="button" disabled={!offset} onClick={() => setOffset(offset - 50)}>Previous</button>
      <button className="button" disabled={records.data?.length !== 50} onClick={() => setOffset(offset + 50)}>Next</button></div>}
    {model && (adding ? <Editor model={model} initial={{}} title="Add verified fact" busy={action.isPending}
      save={(value, done) => action.mutate({ path, method: "POST", data: { value } }, {
        onSuccess: () => { done(); setAdding(false); },
      })} /> : <button className="button" onClick={() => setAdding(true)}>Add fact</button>)}
  </SectionPanel>;
}

export function Settings({ domain, title, proposal }: { domain: string; title: string; proposal?: Value }) {
  const path = `/preferences/${domain}`;
  const settings = useQuery(read<Value>(path));
  const schemas = useQuery(read<Schemas>("/profile/field-schemas"));
  const write = useWrite([path]);
  const model = schemas.data?.settings[domain];
  return <SectionPanel title={title}>
    <Feedback error={settings.error ?? schemas.error ?? write.error} waiting={settings.isPending} saved={write.isSuccess} />
    {model && settings.data && <Editor key={JSON.stringify(proposal)} model={model}
      initial={proposal ?? settings.data} busy={write.isPending}
      save={(value, done) => write.mutate({ path, method: "PUT", data: value }, { onSuccess: done })} />}
  </SectionPanel>;
}

export function useRun(id: string | null) {
  return useQuery({
    ...read<Run>(`/executions/${id}`), enabled: !!id,
    refetchInterval: query => ["succeeded", "failed"].includes(query.state.data?.status ?? "") ? false : 1800,
  });
}

export function RunFeedback({ run }: { run?: Run }) {
  return run && <p role="status" className={run.status === "failed" ? "notice error" : "notice"}>
    {labelFor(run.status)}{run.error_summary && ` · ${run.error_summary}`}
  </p>;
}

type Suggestion = Fact & { section: keyof typeof sections; bulk: boolean; existing: Value[] };
const factLine = (value: Value) =>
  Object.entries(value)
    .filter(([, v]) => v != null && String(v) !== "" && v !== false)
    .map(([k, v]) => labelFor(k) + " · " + String(v))
    .join(" / ");

function CvReview() {
  const path = "/profile/cv-review";
  const suggestions = useQuery({ ...read<Suggestion[]>(path), refetchInterval: 8000 });
  const schema = useQuery(read<Schemas>("/profile/field-schemas"));
  const write = useWrite([path, ...Object.keys(sections).map((section) => "/profile/knowledge/" + section)]);
  const entries = suggestions.data ?? [];
  const bulk = entries.filter((row) => row.bulk).map((row) => row.id);
  if (!entries.length) return <Feedback error={suggestions.error} waiting={false} />;
  return (
    <section className="phase-content">
      <h3>Structured profile extracted · Awaiting candidate review</h3>
      <p>
        Check {entries.length} suggestions against the active CV. Only confirmed facts can support an
        assessment.
      </p>
      <Feedback error={write.error ?? schema.error} waiting={write.isPending} />
      {bulk.length > 0 && (
        <button
          className="button"
          disabled={write.isPending}
          onClick={() => write.mutate({ path, method: "POST", data: bulk })}
        >
          Confirm {bulk.length} directly quoted skills
        </button>
      )}
      {entries.map((row) => {
        const model = schema.data?.facts[row.section];
        const change = (data: unknown) =>
          write.mutate({ path: "/profile/knowledge/" + row.section + "/" + row.id, method: "PUT", data });
        return (
          <article className="phase-record" key={row.id}>
            <strong>{sections[row.section]}</strong>
            {["employment","projects","achievements"].includes(row.section) ? <>
              <dl className="job-stats">{Object.entries(row.value).filter(([,v])=>v!=null&&v!==false&&String(v)!=="").map(([key,v])=>
                <div key={key} style={{gridColumn:"1 / -1"}}><dt>{labelFor(key)}</dt><dd style={{whiteSpace:"pre-line"}}>{Array.isArray(v)?v.join(", "):String(v)}</dd></div>)}</dl>
              {!row.value.responsibilities&&!row.value.description&&<p className="notice">Check for missing duties or outcomes. Add them in Edit suggestion to support matching.</p>}
            </>:<p>{factLine(row.value)}</p>}
            <blockquote>{row.evidence}</blockquote>
            {row.existing.length > 0 && (
              <div className="notice">
                Compare with verified information.{" "}
                {row.section === "personal" ? "Confirmation replaces personal details." : "Reject duplicates."}
                {row.existing.map((v, i) => (
                  <p key={i}>{factLine(v)}</p>
                ))}
              </div>
            )}
            {row.section === "languages" && row.value.level === "unknown" && (
              <p>Confirm your proficiency in Edit before using this language for eligibility.</p>
            )}
            <div className="phase-actions">
              <button className="button" disabled={write.isPending} onClick={() => change({})}>
                Confirm {sections[row.section].toLowerCase()}
              </button>
              <button className="button" disabled={write.isPending} onClick={() => change({ reject: true })}>
                Reject
              </button>
            </div>
            {model && (
              <details>
                <summary>Edit suggestion</summary>
                <Editor
                  model={model}
                  initial={row.value}
                  busy={write.isPending}
                  title="Save and confirm"
                  save={(value) => change({ value })}
                />
              </details>
            )}
          </article>
        );
      })}
    </section>
  );
}

function PartialDate({
  name,
  value,
  change,
}: {
  name: string;
  value: unknown;
  change: (next: unknown) => void;
}) {
  const [year = "", month = "", day = ""] = String(value ?? "").split("-");
  return (
    <fieldset className="phase-fields">
      <legend>{name}</legend>
      <label>
        Year
        <input
          inputMode="numeric"
          placeholder="YYYY"
          maxLength={4}
          pattern="[0-9]{4}"
          value={year}
          onChange={(e) =>
            change(e.target.value ? [e.target.value, month, day].filter(Boolean).join("-") : null)
          }
        />
      </label>
      <label>
        Month (optional)
        <select
          disabled={year.length !== 4}
          value={month}
          onChange={(e) => change([year, e.target.value, e.target.value && day].filter(Boolean).join("-"))}
        >
          <option value="">Year only</option>
          {Array.from({ length: 12 }, (_, i) => (
            <option key={i} value={String(i + 1).padStart(2, "0")}>
              {new Date(2020, i, 1).toLocaleString("en", { month: "long" })}
            </option>
          ))}
        </select>
      </label>
      <label>
        Day (optional)
        <select
          disabled={!month}
          value={day}
          onChange={(e) => change([year, month, e.target.value].filter(Boolean).join("-"))}
        >
          <option value="">Unspecified</option>
          {Array.from({ length: 31 }, (_, i) => (
            <option key={i} value={String(i + 1).padStart(2, "0")}>
              {i + 1}
            </option>
          ))}
        </select>
      </label>
    </fieldset>
  );
}

export function MasterCv({ limit }: { limit?: number }) {
  const client = useQueryClient();
  const [picked, pick] = useState<File>();
  const recent = useQuery({
    ...read<{id: string; cv_id: string; run_type: string; status: string}[]>("/profile/setup/processing"),
    enabled: !!limit, refetchInterval: 5000,
  });
  const path = "/profile/cv";
  const list = useQuery({ ...read<Cv[]>(`${path}/versions`), refetchInterval: 5000 });
  const action = useWrite([`${path}/versions`, "/files","/profile/cv-review"]);
  const [job, setJob] = useState<string | null>(null);
  const [replacement, setReplacement] = useState(false);
  const active = list.data?.find(cv => cv.active);
  const [force, setForce] = useState(false);
  const [consent, setConsent] = useState(false);
  const run = useRun(job ?? recent.data?.find(item => item.cv_id === active?.id && item.run_type.startsWith("cv-"))?.id ?? null);
  const processing = ["queued", "running"].includes(run.data?.status ?? "");
  useEffect(() => {
    if (["succeeded","failed"].includes(run.data?.status ?? "")) {
      void client.invalidateQueries({ predicate: q => String(q.queryKey[0]).startsWith("/profile/") && q.queryKey[0] !== "/profile/setup/processing" || q.queryKey[0]==="agent-inbox" });
    }
  }, [run.data?.id, run.data?.status, client]);
  function mutate(route: string, method: string, data?: unknown) {
    action.mutate({ path: route, method, data }, { onSuccess: result => {
      const receipt = result as Run | undefined;
      if(route.endsWith("/stop")) void client.invalidateQueries({queryKey:["/executions",run.data?.id]});
      if (receipt?.status && receipt.id) {setJob(receipt.id);}
    } });
  }
  const parse = (cv: Cv) => mutate(path + "/" + cv.id + "/parse", "POST", {consent, force: force || !!run.data?.result?.partial});
  const interpretConsent = <label className="check"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
    I agree to send extracted CV text to my selected AI service for profile suggestions.
  </label>;
  return <SectionPanel title={limit ? "Start with your CV" : "Master CV"}>
    {limit && !active && <p>Upload your CV to bring your experience, skills and education into your profile.</p>}
    {limit && (!active || replacement) && interpretConsent}
    {(!limit || (!active || replacement) && !processing) && <form className="form" data-unsaved={picked ? true : undefined} onSubmit={event => {
      event.preventDefault();
      if (!picked || action.isPending) return;
      const form = event.currentTarget;
      const data = new FormData();
      data.set("file", picked);
      action.mutate({ path, method: "POST", data }, { onSuccess: result => {
        setReplacement(false);
        pick(undefined);
        form.reset();
        if (limit) {
          const cv = result as Cv;
          const start = () => {
            if (consent) parse(cv);
            else mutate(path + "/" + cv.id + "/extract", "POST");
          };
          setJob(null);
          if (cv.active) start();
          else action.mutate({path:path + "/" + cv.id + "/activate",method:"POST"}, {onSuccess:start});
        }
      } });
    }}>
      <label className="file-drop" onDragOver={event => event.preventDefault()} onDrop={event => {
        event.preventDefault();
        if (!action.isPending) pick(event.dataTransfer.files[0]);
      }}>
        Drop your CV here or choose a file
        <input name="file" type="file" accept=".pdf,.docx" disabled={action.isPending}
          onChange={event => pick(event.target.files?.[0])} />
        <small>PDF or DOCX{limit && ` · Up to ${limit} MB · Text is extracted privately`}</small>
        {picked && <strong>{picked.name}</strong>}
      </label>
      <button className="button primary" disabled={!picked || processing || action.isPending}>
        {action.isPending && picked ? "Uploading…" : "Upload master CV"}</button>
      {picked && <button className="button" type="reset" disabled={action.isPending} onClick={() => pick(undefined)}>Clear selection</button>}
    </form>}
    {list.data?.length ? <>
      {(!limit || !replacement) && !processing && (!run.data || run.data.run_type !== "cv-parsing" || run.data.status !== "succeeded" || run.data.result?.partial) && interpretConsent}
      {!processing && <p><Link className="text-link" href="/settings?mode=easy">Manage your AI connection</Link></p>}
      {!limit && <label className="check"><input type="checkbox" checked={force} onChange={event => setForce(event.target.checked)} />
        Parse again even if a result already exists
      </label>}
    </> : null}
    <Feedback error={list.error ?? action.error ?? run.error} waiting={list.isPending} />
    {processing && <div className="cv-progress" role="status">
      <strong>{run.data?.status === "queued" ? "Waiting for the worker" : run.data?.result?.stage === "interpreting" ? "Understanding your career history" : run.data?.run_type ? "Reading your document" : "Processing your CV"}</strong>
      {run.data?.result?.sections && <span>{run.data.result.completed ?? 0} of {run.data.result.sections} sections reviewed</span>}
      <span>You can leave and return later.</span>
      {active && run.data?.run_type === "cv-parsing" && <button className="button" disabled={action.isPending} onClick={() => mutate(path + "/" + active.id + "/stop", "POST")}>Stop analysis</button>}
    </div>}
    {run.data?.status === "failed" && <div className="notice error" role="status">
      <strong>{run.data.error_summary ?? "Analysis was interrupted. Retry to continue."}</strong>
      <p>Your original CV is still saved.</p>
      {run.data.correlation_id && <small>Support reference <code>{run.data.correlation_id}</code></small>}
    </div>}
    {run.data?.result?.partial && <p className="notice warn">Some career history may be missing. Review the suggestions and reprocess the saved CV if needed.</p>}
    {run.data?.result?.counts && <ul className="cv-counts" aria-label="Information found">
      {Object.entries(run.data.result.counts).map(([section,count]) => <li key={section}><strong>{count}</strong> {labelFor(section)}</li>)}
    </ul>}
    <ul className="record-list">{list.data?.filter(cv => !limit || cv.active).map(cv => <li className="phase-record" key={cv.id}>
      <strong>{cv.filename}</strong> · {cv.active ? "Active" : "Inactive"} · {cv.extracted ? "Text extracted" : "Awaiting extraction"}
      <div className="phase-actions">
        <a className="button" href={`/api/v1/files/${cv.file_id}`}>Download</a>
        {!cv.active && <button className="button" disabled={action.isPending} onClick={() =>
          mutate(`${path}/${cv.id}/activate`, "POST")}>Activate</button>}
        {!cv.extracted && (!limit || !processing) && <button className="button" disabled={action.isPending || processing} onClick={() =>
          mutate(`${path}/${cv.id}/extract`, "POST")}>Extract text</button>}
        {(!limit || !processing && (run.data?.run_type !== "cv-parsing" || run.data.status !== "succeeded" || run.data.result?.partial)) &&
          <button className={limit ? "button primary" : "button"} disabled={action.isPending || processing || !consent} onClick={() => parse(cv)}>
            {run.data?.status==="failed" || run.data?.result?.partial ? "Retry CV analysis" : "Parse with AI"}
          </button>}
        {limit && !processing && <button className="button" onClick={() => setReplacement(!replacement)}>{replacement ? "Keep current CV" : "Replace CV"}</button>}
        {!cv.active && <button className="button" disabled={action.isPending} onClick={() => {
          if (window.confirm("Delete the original file for this CV version?")) mutate(`${path}/${cv.id}`, "DELETE");
        }}>Delete version</button>}
      </div>
    </li>)}</ul>
    {run.data?.result?.suggestions===0 && <p>No supported facts found. Check your CV or enter missing details.</p>}
    {list.data?.some(cv=>cv.extracted)&&<CvReview/>}
  </SectionPanel>;
}

export function JobPreferences() {
  const write = useWrite();
  const [id, setId] = useState<string | null>(null);
  const [proposal, setProposal] = useState<Value>();
  const run = useRun(id);
  return <>
    <Settings domain="jobs" title="Job Preferences" proposal={proposal} />
    <Settings domain="instructions" title="Natural language instructions" />
    <SectionPanel title="Interpret instructions">
      <p>Send your saved instructions and job preferences to the configured AI provider for a proposal.</p>
      <button className="button" disabled={write.isPending} onClick={() => write.mutate({
        path: "/preferences/interpret", method: "POST", data: { consent: true },
      }, { onSuccess: value => setId((value as Run).id) })}>Send and interpret</button>
      <Feedback error={write.error ?? run.error} /><RunFeedback run={run.data} />
      {run.data?.result?.proposal && <>
        {!!run.data.result.changed_confirmed_fields?.length && <p>Changes to confirmed settings
          {" · "}{run.data.result.changed_confirmed_fields.map(labelFor).join(", ")}</p>}
        {!!run.data.result.ambiguities?.length && <ul>{run.data.result.ambiguities.map((item, index) =>
          <li key={index}>{item}</li>)}</ul>}
        <button className="button" onClick={() => setProposal(run.data?.result?.proposal)}>Load proposal for review</button>
      </>}
    </SectionPanel>
  </>;
}

export function Assessment() {
  return <>
    <Settings domain="professional-threshold" title="Professional JD Matching · Minimum score" />
    <Settings domain="professional-scoring" title="Professional JD Matching · Scoring weights" />
    <Settings domain="language-policy" title="Language Eligibility · Mandatory language policy" />
    <Facts section="languages" />
    <SectionPanel title="Policy example"><p>A candidate with A1 German fails a mandatory B2 German requirement even with a 95% professional score.</p></SectionPanel>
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
    <SectionPanel title="AI provider">
      <Feedback error={provider.error ?? write.error} waiting={provider.isPending} saved={write.isSuccess} />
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
    </SectionPanel>
  </>;
}

export function AIUsage() {
  const usage = useQuery({ ...read<Usage[]>("/integrations/ai/usage"), refetchInterval: 10000 });
  return <SectionPanel title="Recent AI usage">
    <Feedback error={usage.error} waiting={usage.isPending} />
    {usage.data?.length === 0 && <p className="muted">No AI requests recorded yet.</p>}
    <ul className="record-list">{usage.data?.map(item => <li key={item.id} className="phase-record">
      {labelFor(item.task)} · {item.model} · {item.success ? "Succeeded" : "Failed"} ·
      {" "}{item.usage?.total_tokens ?? "Unknown"} tokens ·
      {" "}{item.estimated_cost === null ? "Unknown cost" : `USD ${item.estimated_cost}`}
    </li>)}</ul>
  </SectionPanel>;
}

export function CandidateReadiness() {
  const state = useQuery(read<Readiness>("/profile/completeness"));
  const value = state.data;
  return <SectionPanel title="Candidate readiness">
    <Feedback error={state.error} waiting={state.isPending} />
    {value && <>
      <progress className="profile-progress" aria-label="Profile completeness" value={value.completeness} max={100} />
      <p>{value.completeness}% complete · {value.verified_count} verified facts · {value.pending_count} pending suggestions</p>
      <ul className="status-list">{Object.entries(value.checks).map(([key, done]) =>
        <li key={key}><span>{labelFor(key)}</span><strong>{done ? "Complete" : "Required"}</strong></li>)}</ul>
      {value.reconfirmation_count > 0 && <p>{value.reconfirmation_count} facts require reconfirmation for the active CV.</p>}
      <p>{value.active_cv ? "Active master CV selected" : "No active master CV"} ·
        {" "}{value.ready_for_assessment ? "Profile ready for future assessments" : "Profile setup or verification required"}</p>
      <details><summary className="text-link">Assessment configuration</summary><p>AI provider {labelFor(value.provider_status).toLowerCase()}{value.model && ` · ${value.model}`} ·
        {" "}{labelFor(value.mode)} mode · Threshold {value.threshold === null ? "unset" : `${value.threshold}%`}</p></details>
      <p>Onboarding {value.onboarding.confirmed ? "confirmed" : value.onboarding.guided_step ? `step ${value.onboarding.guided_step} of 4` : "in progress"}. Job discovery is available under Jobs. Track execution under Applications.</p>
    </>}
  </SectionPanel>;
}

export function DocumentSettings() {
  return <>
    <Settings domain="documents" title="Document Settings" />
    <SectionPanel title="Protected CV facts"><p>Employer names, official titles, dates, qualifications, certifications, verified skills and languages, numerical achievements, work authorization, and candidate identity are protected.</p></SectionPanel>
  </>;
}

export function CandidateProfile({ legacy }: { legacy: React.ReactNode }) {
  return <div className="phase-content">
    <Heading title="My profile" description="Manage your verified facts, master CV, and onboarding." />
    <TabSections label="Profile sections" tabs={[
      { id: "overview", label: "Overview", content: <>
        <CandidateReadiness />
        <div className="phase-actions">
          <a className="button" href="/api/v1/profile/export" download="careerpilot-profile.json">Export profile</a>
          <Link className="button primary" href="/setup">Open onboarding</Link>
        </div>
      </> },
      { id: "personal", label: "Personal", content: <>{legacy}<Facts section="personal" /></> },
      { id: "experience", label: "Experience", content: <><Facts section="employment" /><Facts section="projects" /><Facts section="achievements" /><Facts section="skills" /></> },
      { id: "qualifications", label: "Qualifications", content: <><Facts section="education" /><Facts section="certifications" /></> },
      { id: "languages", label: "Languages", content: <Facts section="languages" /> },
      { id: "documents", label: "Documents", content: <><DocumentLibrary /><details className="panel" open><summary>Master CV versions</summary><MasterCv /></details></> },
      { id: "eligibility", label: "Eligibility", content: <><Facts section="work-authorization" /><Facts section="screening-answers" /></> },
    ]} />
  </div>;
}
