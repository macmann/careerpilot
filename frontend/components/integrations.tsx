"use client";

import { Feedback, SectionPanel } from "./ui";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";
import { api } from "@/lib/api";
import { Editor, type Schema } from "./candidate";
import { useIdentity } from "./shell";

type Values = Record<string, unknown>;
type Provider = "adzuna" | "jooble" | "arbeitnow" | "greenhouse" | "lever" | "personio" | "rest" | "mcp" | "gmail";
type Integration = {
  id: string; provider: Provider; name: string; enabled: boolean; revision: number; settings: Values;
  shared?: boolean; has_credentials: boolean; health: { status?: string; authorized?: boolean; last_error?: string; last_success_at?: string };
};
export type Registry = {
  items: Integration[];
  available: { provider: Provider; name: string }[];
  providers: Record<Provider, { auth: string; geography: string[]; description: string }>;
  restricted: string[];
};
type Mail = { callback_url: string; scope: string; mailboxes: {
  integration_id: string; email: string; next_sync_at: string | null; last_sync_at: string | null;
}[] };
type City = { name: string; radius_km: number };
type Target = { country: string; nationwide: boolean; cities: City[] };
export type Geography = { targets: Target[]; work_arrangements: string[]; remote_scope: string; willing_to_relocate: boolean };
type Country = { code: string; name: string };
type Statistics = { integration_id: string; requests: number; requests_today: number;
  unknown_cost_requests: number; estimated_usd: number | null;
  source_listings?: number; unique_vacancies?: number; complete_jds?: number };
type ActionResult = { url?: string; status?: string; message?: string; results?: number; id?: string };
type Tool = { name: string; description: string; input_schema: Values };

const names: Record<Provider, string> = {
  adzuna: "Adzuna", jooble: "Jooble", arbeitnow: "Arbeitnow", greenhouse: "Greenhouse", lever: "Lever", personio: "Personio",
  rest: "Authorized REST API", mcp: "Remote MCP", gmail: "Gmail",
};
const title = (value: string) => value.replace(/[-_]/g, " ").replace(/^./, c => c.toUpperCase());
const date = (value?: string | null) => value ? new Date(value).toLocaleString() : "—";

function useRead<T>(path: string, interval?: number) {
  return useQuery({ queryKey: ["integrations", path], queryFn: () => api<T>(path), refetchInterval: interval });
}
function useWrite<T>() {
  const identity = useIdentity();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, data, method = "POST" }: { path: string; data?: unknown; method?: string }) =>
      api<T>(path, { method, headers: { "x-csrf-token": identity.csrf },
        body: data === undefined ? undefined : JSON.stringify(data) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["integrations"] });
      void client.invalidateQueries({queryKey:["agent-inbox"]});
      void client.invalidateQueries({ queryKey: ["/profile/setup"] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
}
const common = ["priority", "timeout_seconds", "max_pages", "page_size", "daily_limit", "monthly_limit", "cost_per_request_usd"];
const rest = ["endpoint", "auth", "query_parameter", "country_parameter", "location_parameter", "page_parameter", "mapping"];
const fields: Record<Provider, string[]> = {
  adzuna: [...common, "country"], jooble: [...common, "country"], arbeitnow: common,
  greenhouse: [...common, "board_account", "company", "country"],
  lever: [...common, "board_account", "board_region", "company", "country"],
  personio: [...common, "endpoint", "company", "country"],
  rest: [...common, ...rest, "country"], mcp: [...common, ...rest, "search_tool", "detail_tool", "detail_id_parameter", "max_detail_requests"],
  gmail: ["client_id", "mailbox_email", "monitor", "interval_minutes", "lookback_days", "included_labels",
    "excluded_labels", "senders", "allow_ai_alert_title_parsing", "subject_keywords", "max_messages", "max_message_kb",
    "recruitment_monitor", "recruitment_interval_minutes", "recruitment_lookback_days",
    "recruitment_max_messages", "recruitment_labels", "recruitment_excluded_labels",
    "recruitment_senders", "recruitment_subjects", "recruitment_automatic_matching", "recruitment_ai", "recruitment_subject_retention_days",
    "timeout_seconds", "daily_limit", "monthly_limit"],
};

function IntegrationEditor({ model, provider, record, close, platform = false }: {
  model: Schema; provider: Provider; record?: Integration; close: () => void; platform?: boolean;
}) {
  const write = useWrite<Integration>();
  const [name, setName] = useState(record?.name ?? names[provider]);
  const [enabled, setEnabled] = useState(record?.enabled ?? false);
  const [authorized, setAuthorized] = useState(record?.health.authorized ?? false);
  const [secret, setSecret] = useState("");
  const [applicationId, setApplicationId] = useState("");
  const allowedFields = platform
    ? provider === "gmail" ? ["client_id", "daily_limit", "monthly_limit"] : fields[provider]
    : provider === "gmail" ? fields.gmail.filter(key => key === "mailbox_email" || key.startsWith("recruitment_")
      || ["monitor", "interval_minutes", "lookback_days", "included_labels", "excluded_labels", "senders", "allow_ai_alert_title_parsing", "subject_keywords"].includes(key))
    : [];
  const filtered = { ...model, properties: Object.fromEntries(
    Object.entries(model.properties ?? {}).filter(([key]) => allowedFields.includes(key)),
  ) };
  return <div className="phase-content">
    <div className="field-grid">
      <label>Integration name<input maxLength={250} value={name} onChange={event => setName(event.target.value)} /></label>
      {platform && provider === "adzuna" && <label>Application ID<input type="password" autoComplete="new-password"
        value={applicationId} onChange={event => setApplicationId(event.target.value)} /></label>}
      {platform && !["arbeitnow", "greenhouse", "lever", "personio"].includes(provider) && <label>{provider === "gmail" ? "Google OAuth client secret" : "API key or bearer token"}
        <input type="password" autoComplete="new-password" value={secret}
          placeholder={record?.has_credentials ? "Credential saved" : undefined} onChange={event => setSecret(event.target.value)} /></label>}
      <label className="check"><input type="checkbox" checked={authorized}
        onChange={event => setAuthorized(event.target.checked)} />I confirm permission to retrieve and retain data from this provider</label>
      <label className="check"><input type="checkbox" checked={enabled}
        onChange={event => setEnabled(event.target.checked)} />Enable this integration</label>
    </div>
    <Editor model={filtered} initial={record?.settings ?? {}} busy={write.isPending} title="Save integration"
      save={(settings, done) => write.mutate({
        path: platform ? `/platform/providers/${provider}` : record ? `/integrations/${record.id}` : "/integrations", method: record || platform ? "PUT" : "POST",
        data: { name, enabled, authorized, provider, settings, secret: secret || undefined, application_id: applicationId || undefined },
      }, { onSuccess: () => { setSecret(""); setApplicationId(""); done(); close(); } })} />
    <Feedback error={write.error} />
    <button className="button" type="button" onClick={close}>Close editor</button>
  </div>;
}

function IntegrationActions({ record, mailbox }: { record: Integration; mailbox?: Mail["mailboxes"][number] }) {
  const action = useWrite<ActionResult>();
  const [tools, setTools] = useState<Tool[] | null>(null);
  const [labels, setLabels] = useState<{ id: string; name: string }[] | null>(null);
  const [actionError, setActionError] = useState<Error | null>(null);
  const [keywords, setKeywords] = useState("software");
  const [location, setLocation] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);
  const path = `/integrations/${record.id}`;
  const gmail = record.provider === "gmail";
  async function inspect(kind: "tools" | "labels") {
    setActionError(null);
    try {
      if (kind === "tools") setTools(await api<Tool[]>(`/integrations/mcp/${record.id}/tools`));
      else setLabels(await api<{ id: string; name: string }[]>(`/integrations/gmail/${record.id}/labels`));
    } catch (error) {
      setActionError(error instanceof Error ? error : new Error("Request failed"));
    }
  }
  return <>
    {gmail && mailbox && <p>Mailbox {mailbox.email} · Last synced {date(mailbox.last_sync_at)} · Next sync {date(mailbox.next_sync_at)}</p>}
    {!gmail && <div className="field-grid">
      <label>Test keywords<input value={keywords} maxLength={250} onChange={event => setKeywords(event.target.value)} /></label>
      <label>Test location<input value={location} maxLength={250} onChange={event => setLocation(event.target.value)} /></label>
    </div>}
    <div className="phase-actions">
      <button className="button" disabled={action.isPending} onClick={() => action.mutate({
        path: `${path}/test`, data: { keywords, location: location || null },
      })}>Test connection</button>
      {record.provider === "mcp" && <button className="button" onClick={() => void inspect("tools")}>Inspect available tools</button>}
      {gmail && <button className="button" disabled={action.isPending || !record.enabled} onClick={() => action.mutate({
        path: `/integrations/gmail/${record.id}/connect`,
      }, { onSuccess: result => { if (result.url) window.location.assign(result.url); } })}>{mailbox ? "Reconnect Gmail" : "Connect Gmail"}</button>}
      {gmail && mailbox && <>
        <button className="button" onClick={() => void inspect("labels")}>Inspect label IDs</button>
        <button className="button" disabled={action.isPending} onClick={() => action.mutate({
          path: `/integrations/gmail/${record.id}/disconnect`,
        })}>Disconnect Gmail</button>
        <button className="button" onClick={() => setHistoryOpen(!historyOpen)}>Synchronization history</button>
      </>}
      <button className="button" disabled={action.isPending || !record.enabled} onClick={() => action.mutate({
        path: gmail ? `/integrations/gmail/${record.id}/sync` : `/discovery/providers/${record.id}/run`,
      })}>{gmail ? "Sync job alerts" : "Run discovery"}</button>
      {gmail && mailbox && record.settings.recruitment_monitor === true && <button className="button"
        disabled={action.isPending || !record.enabled} onClick={() => action.mutate({
          path: `/recruitment/sync/${record.id}`,
        })}>Sync recruitment mail</button>}
      <button className="button" disabled={action.isPending} onClick={() => action.mutate({
        path: `${path}/${record.enabled ? "disable" : "enable"}`,
      })}>{record.enabled ? "Disable" : "Enable"}</button>
      {record.has_credentials && !record.shared && <button className="button" disabled={action.isPending} onClick={() => {
        if (window.confirm("Delete the saved credential and disable this integration?")) action.mutate({
          path: `${path}/credentials`, method: "DELETE",
        });
      }}>Delete credential</button>}
      <button className="button" disabled={action.isPending} onClick={() => {
        if (window.confirm("Archive this integration? Its discovery history will remain.")) action.mutate({ path, method: "DELETE" });
      }}>Archive</button>
    </div>
    <Feedback error={action.error ?? actionError} />
    {action.data?.status && <p role="status">{title(action.data.status)}
      {action.data.results !== undefined && ` · ${action.data.results} results`}
      {action.data.message && ` · ${action.data.message}`}</p>}
    {action.data?.id && <p role="status">Queued. Follow progress in <Link className="text-link" href="/jobs?tab=history">Jobs</Link>.</p>}
    {tools && <ul className="record-list">{tools.map(tool => <li className="phase-record" key={tool.name}>
      <strong>{tool.name}</strong><p>{tool.description}</p>
      <details><summary>Input schema</summary><pre className="job-description">{JSON.stringify(tool.input_schema, null, 2)}</pre></details>
    </li>)}</ul>}
    {labels && <ul className="record-list">{labels.map(label => <li key={label.id}>{label.name} · <code>{label.id}</code></li>)}</ul>}
    {historyOpen && <SyncHistory id={record.id} />}
  </>;
}

function SyncHistory({ id }: { id: string }) {
  const data = useRead<{ execution_id: string; created_at: string; execution_status: string;
    source_report?: { status?: string; messages_processed?: number; messages_pending?: number; error?: string } }[]>(
    `/integrations/gmail/${id}/sync-history`, 5000,
  );
  return <div className="phase-content"><Feedback error={data.error} waiting={data.isPending} />
    {!data.data?.length && <p>No synchronization history yet.</p>}
    <ul className="record-list">{data.data?.map(row => <li key={row.execution_id} className="phase-record">
      <strong>{date(row.created_at)} · {title(row.source_report?.status ?? row.execution_status)}</strong>
      <p>{row.source_report?.messages_processed ?? 0} messages processed · {row.source_report?.messages_pending ?? 0} pending</p>
      {row.source_report?.error && <p>{row.source_report.error}</p>}
    </li>)}</ul>
  </div>;
}

function subscribeToLocation(callback: () => void) {
  window.addEventListener("popstate", callback);
  return () => window.removeEventListener("popstate", callback);
}

function readOAuthStatus() {
  return new URLSearchParams(window.location.search).get("gmail") ?? "";
}

const providerGroups = {
  sources: (provider: Provider) => provider !== "mcp" && provider !== "gmail",
  mcp: (provider: Provider) => provider === "mcp",
  email: (provider: Provider) => provider === "gmail",
};
const groupTitles = { sources: "Job source integrations", mcp: "Remote MCP integrations", email: "Email integrations" };

export function IntegrationHub({ group }: { group: keyof typeof providerGroups }) {
  const focus = useSearchParams().get("connection");
  const registry = useRead<Registry>("/integrations", 12000);
  const schema = useRead<{ provider: Schema }>("/integrations/field-schemas");
  const mail = useQuery({ queryKey: ["integrations", "/integrations/gmail"],
    queryFn: () => api<Mail>("/integrations/gmail"), enabled: group === "email" });
  const stats = useRead<Statistics[]>("/discovery/provider-statistics", 12000);
  const providers = (registry.data?.available ?? []).filter(item =>
    providerGroups[group](item.provider) && !registry.data?.items.some(record => record.shared && record.provider === item.provider));
  const [choice, setProvider] = useState<Provider>();
  const provider = providers.find(item => item.provider === choice)?.provider ?? providers[0]?.provider;
  const [editing, setEditing] = useState<string | null>(null);
  const oauth = useSyncExternalStore(subscribeToLocation, readOAuthStatus, () => "");
  return <div className="phase-content">
    <SectionPanel title={groupTitles[group]}>
      {group === "sources" && <p>Authorize job APIs and employer feeds. Configure public boards under <Link className="text-link" href="/jobs?tab=sources">Jobs</Link>.</p>}
      {group === "mcp" && <p>Manage authorized remote MCP tools used for job discovery.</p>}
      {group === "email" && <p>Authorize Gmail for native job alerts and recruitment monitoring.</p>}
      <Feedback error={registry.error ?? schema.error ?? mail.error} waiting={registry.isPending} />
      {group === "email" && oauth && <p role="status" className={oauth === "connected" ? "notice success" : "notice error"}>
        {oauth === "connected" ? "Gmail mailbox connected." : "Gmail authorization failed. Check the callback URL and expected mailbox, then reconnect."}
      </p>}
      <div className="phase-actions">
        {providers.length > 1 && <label>Integration provider<select value={provider} onChange={event => setProvider(event.target.value as Provider)}>
          {providers.map(item => <option value={item.provider} key={item.provider}>{item.name}</option>)}
        </select></label>}
        {provider && <button className="button primary" disabled={!schema.data} onClick={() => setEditing("new")}>
          {providers.length > 1 ? "Add integration" : `Add ${names[provider]} integration`}
        </button>}
        {!provider && !registry.isPending && <p className="muted">No additional providers are available for this account.</p>}
      </div>
      {editing === "new" && schema.data && provider && <IntegrationEditor key={provider} model={schema.data.provider}
        provider={provider} close={() => setEditing(null)} />}
      {group === "sources" && registry.data?.restricted.length ? <p>Restricted access · {registry.data.restricted.join(", ")}</p> : null}
    </SectionPanel>
    {group === "email" && <SectionPanel title="Gmail permissions">
      <p>JobRovo uses read-only Gmail access. You can limit job alerts and recruitment monitoring with separate filters. The platform manages the Google OAuth application.</p>
    </SectionPanel>}
    {registry.data?.items.filter(record => providerGroups[group](record.provider)).sort((a,b) => Number(b.id === focus) - Number(a.id === focus)).map(record => {
      const meter = stats.data?.find(item => item.integration_id === record.id);
      return <SectionPanel key={record.id} title={record.name}>
        <p>{names[record.provider]} · {title(record.health.status ?? "configured")} · {record.enabled ? "Enabled" : "Disabled"}</p>
        <p>{registry.data.providers[record.provider].auth} · Geography {registry.data.providers[record.provider].geography.join(", ")}</p>
        <p>{meter?.requests ?? 0} observed requests · {meter?.requests_today ?? 0} today ·
          {" "}{meter?.estimated_usd != null ? `Estimated USD ${meter.estimated_usd}` : "Cost unknown"}
          {meter?.unknown_cost_requests ? ` · ${meter.unknown_cost_requests} requests without a cost estimate` : ""}</p>
        {meter?.unique_vacancies !== undefined && <p>{meter.source_listings} source listings ·
          {" "}{meter.unique_vacancies} unique vacancies · {meter.complete_jds} with a complete JD</p>}
        {record.health.last_error && <p className="notice error">{record.health.last_error}</p>}
        {(record.shared || record.provider === "gmail") && <button className="button" onClick={() => setEditing(editing === record.id ? null : record.id)}>Edit integration</button>}
        {editing === record.id && schema.data && <IntegrationEditor model={schema.data.provider} provider={record.provider}
          record={record} close={() => setEditing(null)} />}
        <IntegrationActions record={record} mailbox={mail.data?.mailboxes.find(box => box.integration_id === record.id)} />
      </SectionPanel>;
    })}
  </div>;
}

type PlatformProvider = {
  provider: Provider;
  configuration: { name: string; enabled: boolean; settings: Values } | null;
  has_credentials: boolean;
  callback_url?: string;
  scope?: string;
};

export function PlatformProviders({ group }: { group: keyof typeof providerGroups }) {
  const registry = useRead<PlatformProvider[]>("/platform/providers");
  const schema = useRead<{ provider: Schema }>("/integrations/field-schemas");
  const [editing, setEditing] = useState<Provider>();
  const test = useWrite<{ status: string; message?: string }>();
  const [testing, setTesting] = useState<Provider>();
  return <div className="phase-content">
    <Feedback error={registry.error ?? schema.error} waiting={registry.isPending} />
    {registry.data?.filter(item => providerGroups[group](item.provider)).map(item =>
      <SectionPanel key={item.provider} title={names[item.provider]}>
        <p>{item.configuration?.enabled ? "Enabled" : "Unavailable"}</p>
        {item.callback_url && <><p>Register this exact redirect URI in Google Cloud.</p><code className="job-description">{item.callback_url}</code><p>{item.scope}</p></>}
        <button className="button" disabled={!schema.data} onClick={() => setEditing(item.provider)}>Configure provider</button>
        {item.provider !== "gmail" && item.configuration?.enabled && <button className="button" disabled={test.isPending}
          onClick={() => { setTesting(item.provider); test.mutate({ path: `/platform/providers/${item.provider}/test` }); }}>Test connection</button>}
        {testing === item.provider && <><Feedback error={test.error} waiting={test.isPending} />
          {test.data && <p role="status">{title(test.data.status)}{test.data.message && ` · ${test.data.message}`}</p>}</>}
        {editing === item.provider && schema.data && <IntegrationEditor platform provider={item.provider} model={schema.data.provider}
          record={item.configuration ? { ...item.configuration, id: item.provider, provider: item.provider, revision: 1,
            has_credentials: item.has_credentials, health: { authorized: item.configuration.enabled } } : undefined}
          close={() => setEditing(undefined)} />}
      </SectionPanel>)}
  </div>;
}

function CountryCities({ target, change }: { target: Target; change: (item: Target) => void }) {
  const [city, setCity] = useState("");
  const [radius, setRadius] = useState("0");
  const choices = useRead<{ name: string }[]>(`/geography/cities?country=${target.country}`);
  const datalist = `cities-${target.country}`;
  return <>
    <label className="check"><input type="checkbox" checked={target.nationwide}
      onChange={event => change({ ...target, nationwide: event.target.checked })} />Nationwide search</label>
    {!target.nationwide && <>
      <ul className="record-list">{target.cities.map((item, index) => <li className="phase-record" key={item.name}>
        {item.name} · {item.radius_km === 0 ? "City only" : `${item.radius_km} km`}
        <button className="button" onClick={() => change({
          ...target, cities: target.cities.filter((_, position) => position !== index),
        })}>Remove city</button>
      </li>)}</ul>
      <div className="phase-actions">
        <label>City or custom location<input list={datalist} value={city} maxLength={250} onChange={event => setCity(event.target.value)} /></label>
        <datalist id={datalist}>{choices.data?.map(item => <option key={item.name} value={item.name} />)}</datalist>
        <label>Radius in km<input type="number" min={0} max={250} value={radius} onChange={event => setRadius(event.target.value)} /></label>
        <button className="button" disabled={!city.trim() || Number(radius) < 0 || Number(radius) > 250 ||
          target.cities.some(item => item.name.toLowerCase() === city.trim().toLowerCase())}
          onClick={() => { change({ ...target, cities: [...target.cities, { name: city.trim(), radius_km: Number(radius) }] }); setCity(""); }}>
          Add city
        </button>
      </div>
    </>}
  </>;
}

export function LocationPreferences({ selected, onChange }: { selected?: Geography; onChange?: (next: Geography) => void } = {}) {
  const existing = useRead<Geography>("/preferences/locations");
  const countries = useRead<Country[]>("/geography/countries");
  const [draft, update] = useState<Geography | null>(null);
  const setDraft = onChange ?? update;
  const [country, setCountry] = useState("");
  const write = useWrite<Geography>();
  const value = selected ?? draft ?? existing.data;
  const lookup = (code: string) => countries.data?.find(item => item.code === code)?.name ?? code;
  const formats = [["onsite", "On-site"], ["hybrid", "Hybrid"], ["remote", "Remote"]];
  return <SectionPanel title="Search geography">
    <Feedback error={existing.error ?? countries.error ?? write.error} waiting={existing.isPending} />
    {onChange && <p>These are eligibility filters. Add countries by name, then narrow to cities if needed. Leave arrangements unchecked for flexibility.</p>}
    {value && <>
      <div className="phase-actions">
        <label>Country code or name<input list="job-discovery-countries" value={country} onChange={event => setCountry(event.target.value)} /></label>
        <datalist id="job-discovery-countries">{countries.data?.map(item =>
          <option value={item.name} key={item.code}>{item.code}</option>)}</datalist>
        <button className="button" disabled={!country.trim()} onClick={() => {
          const selected = countries.data?.find(item => item.code.toLowerCase() === country.trim().toLowerCase()
            || item.name.toLowerCase() === country.trim().toLowerCase());
          if (selected && !value.targets.some(item => item.country === selected.code)) {
            setDraft({ ...value, targets: [...value.targets, { country: selected.code, nationwide: true, cities: [] }] });
            setCountry("");
          }
        }}>Add country</button>
      </div>
      {value.targets.map((target, index) => <div className="phase-record" key={target.country}>
        <h3>{lookup(target.country)}</h3>
        <CountryCities target={target} change={item => setDraft({
          ...value, targets: value.targets.map((before, position) => position === index ? item : before),
        })} />
        <button className="button" onClick={() => setDraft({
          ...value, targets: value.targets.filter(item => item.country !== target.country),
        })}>Remove country</button>
      </div>)}
      <fieldset className="phase-fields"><legend>Work arrangements</legend>
        {formats.map(([key, label]) => <label key={key} className="check"><input type="checkbox"
          checked={value.work_arrangements.includes(key)} onChange={event => setDraft({
            ...value, work_arrangements: event.target.checked ? [...value.work_arrangements, key]
              : value.work_arrangements.filter(item => item !== key),
          })} />{label}</label>)}
      </fieldset>
      <label>Remote eligibility<select value={value.remote_scope} onChange={event => setDraft({ ...value, remote_scope: event.target.value })}>
        <option value="target_countries">Require known eligibility for target countries</option>
        <option value="worldwide">Require worldwide eligibility</option><option value="any">Allow unspecified remote scope</option>
      </select></label>
      <label className="check"><input type="checkbox" checked={value.willing_to_relocate}
        onChange={event => setDraft({ ...value, willing_to_relocate: event.target.checked })} />Willing to relocate</label>
      {!onChange && <button className="button primary" disabled={write.isPending} onClick={() => write.mutate({
        path: "/preferences/locations", method: "PUT", data: value,
      }, { onSuccess: () => update(null) })}>Save search geography</button>}
      {draft && <p role="status">Unsaved geography changes</p>}
      {write.isSuccess && !draft && <p role="status">Search geography saved.</p>}
    </>}
  </SectionPanel>;
}
