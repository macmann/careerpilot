"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {ApplicantSettings} from "./delegation";
import { LeverSettings } from "./supervised";
import { StatusBadge } from "./ui";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";

type Session = { id: string; state: string; application_id: string; authenticated_at?: string | null; profile_id?: string | null };
const stateLabels: Record<string, string> = {
  running: "Automation running", pause_requested: "Waiting for a safe pause",
  paused: "Paused", takeover: "Human control active", observing: "Ready to observe",
  stopped: "Browser stopped", expired: "Browser session expired",
};
const active = (state: string) => ["observing", "paused", "takeover", "running", "pause_requested"].includes(state);
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "The browser worker did not respond.";

export function SessionFrame({ session, privateView = false, challenge }: { challenge?: string; session: Pick<Session, "id" | "state">; privateView?: boolean }) {
  const identity = useIdentity();
  const surface = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState("Connecting to Chromium…");
  const [retry, setRetry] = useState(0);
  const mode = session.state === "takeover" ? "control" : "observe";
  const starting = session.state === "running" || session.state === "pause_requested";
  useEffect(() => {
    const abort = new AbortController();
    let client: InstanceType<typeof import("@novnc/novnc").default> | undefined;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    function connectionFailed(message: string) {
      if (abort.signal.aborted) return;
      if (starting && attempts < 5) {
        setStatus("Waiting for Chromium…");
        retryTimer = setTimeout(() => { void attempt(); }, 600);
      } else {
        setStatus(message);
      }
    }
    async function connect() {
      const { default: RFB } = await import("@novnc/novnc");
      const path = `/${privateView ? "private-browser" : "browser"}/sessions/${session.id}`;
      const { ticket } = await api<{ ticket: string }>(`${path}/${challenge ? "challenge-ticket" : "stream-ticket"}`, {
        method: "POST", headers: { "x-csrf-token": identity.csrf },
        body: JSON.stringify(challenge ? {application: challenge} : { mode }), signal: abort.signal,
      });
      if (abort.signal.aborted || !surface.current) return;
      const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
      client = new RFB(surface.current, `${scheme}//${window.location.host}/api/v1${path}/stream/${mode}${challenge ? "/" + challenge : ""}`, {
        wsProtocols: ["binary", `cp-ticket.${ticket}`],
      });
      client.viewOnly = mode === "observe";
      client.scaleViewport = true;
      client.addEventListener("connect", () => setStatus(mode === "observe" ? "Watching Chromium" : "You control Chromium"));
      client.addEventListener("disconnect", () => {
        connectionFailed("The browser stream disconnected.");
      });
    }
    async function attempt() {
      attempts += 1;
      try {
        await connect();
      } catch (error) {
        connectionFailed(errorMessage(error));
      }
    }
    void attempt();
    return () => { abort.abort(); clearTimeout(retryTimer); client?.disconnect(); };
  }, [session.id, identity.csrf, mode, retry, starting, privateView, challenge]);

  return <div className="form">
    <p role="status">{status}</p>
    <div ref={surface} className="remote-browser" aria-label="Live Chromium display" />
    <div className="phase-actions">
      <button className="button" onClick={() => { setStatus("Connecting to Chromium…"); setRetry(value => value + 1); }}>Reconnect</button>
      <button className="button" onClick={() => { void surface.current?.requestFullscreen().catch(() => setStatus("Full screen is unavailable.")); }}>Full screen</button>
    </div>
  </div>;
}

export function LiveBrowserPage() {
  const application = useSearchParams().get("application");
  const [selected, setSelected] = useState("");
  const [profile, setProfile] = useState("");
  const identity = useIdentity();
  const client = useQueryClient();
  const settings = useQuery({
    queryKey: ["browser-settings"],
    queryFn: () => api<{ interactive_fixture_enabled: boolean; default_profile_id: string | null }>("/browser/settings"),
  });
  const sessions = useQuery({
    queryKey: ["browser-sessions"],
    queryFn: () => api<Session[]>("/browser/sessions"),
    enabled: settings.data?.interactive_fixture_enabled === true,
    refetchInterval: 3000,
  });
  const execution = useQuery({
    queryKey: ["applications", application],
    queryFn: () => api<{
      state: string; manifest: { title?: string; employer?: string; method: string };
    }>(`/application-executions/${application}`),
    enabled: Boolean(application),
    refetchInterval: 3000,
  });
  const action = useMutation({
    mutationFn: ({ suffix, method = "POST", start }: { suffix: string; method?: string; start?: boolean }) =>
      api<Session>(`/browser/sessions${suffix}`, {
        method, headers: { "x-csrf-token": identity.csrf },
        body: JSON.stringify(start ? { application_id: application, ...(profile ? { profile_id: profile } : {}) } : {}),
      }),
    onSuccess: (session) => {
      if (session.id) setSelected(session.id);
      return Promise.all([
        client.invalidateQueries({ queryKey: ["browser-sessions"] }),
        client.invalidateQueries({ queryKey: ["applications"] }),
      ]);
    },
  });
  const saveDefault = useMutation({
    mutationFn: (id: string | null) => api("/browser/default-profile", {
      method: "PUT", headers: { "x-csrf-token": identity.csrf }, body: JSON.stringify({ profile_id: id }),
    }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["browser-settings"] }),
  });
  const profiles = sessions.data?.filter(item => item.state !== "deleted" && (
    item.profile_id === item.id || (!item.profile_id && item.authenticated_at)
  )) ?? [];
  const chosen = sessions.data?.find(session => session.id === selected && session.state !== "deleted") ??
    sessions.data?.find(session => session.application_id === application && session.state !== "deleted") ??
    sessions.data?.find(session => active(session.state));
  return <div className="phase-content">
    <div className="page-heading"><div><h1>Live Browser</h1>
      <p>{execution.data?.manifest.title ?? "View a permitted browser session."}{execution.data?.manifest.employer && ` · ${execution.data.manifest.employer}`}</p></div></div>
    {settings.data?.interactive_fixture_enabled === false &&
      <PrivateBrowser />}
    {settings.data?.interactive_fixture_enabled && <>
      <label>Saved browser profile<select value={profile} onChange={event => setProfile(event.target.value)}>
        <option value="">Use the default or start a new profile</option>
        {profiles.map(item => <option value={item.id} key={item.id}>{item.id.slice(0, 8)}{settings.data?.default_profile_id === item.id ? " · Default" : ""}</option>)}
      </select></label>
      <div className="phase-actions">
        <button className="button" disabled={!profile || saveDefault.isPending}
          onClick={() => saveDefault.mutate(profile)}>Use as default</button>
        {settings.data.default_profile_id && <button className="button" disabled={saveDefault.isPending}
          onClick={() => saveDefault.mutate(null)}>Clear default</button>}
      </div>
      {application && execution.data?.manifest.method === "fixture_playwright" &&
        ["auth_required", "prepared", "approved", "needs_input"].includes(execution.data.state) && <button className="button primary" disabled={action.isPending}
        onClick={() => action.mutate({ suffix: "", start: true })}>Start review browser</button>}
      {execution.data?.state === "queued" && <p role="status">Waiting for the browser worker.</p>}
      {execution.data?.state === "auth_required" && <p role="status">Sign in to the controlled portal, then return control to continue.</p>}
      <label>Browser session<select value={chosen?.id ?? ""} onChange={(event) => setSelected(event.target.value)}>
        <option value="">Select a session</option>
        {sessions.data?.filter(item => item.state !== "deleted").map(item =>
          <option value={item.id} key={item.id}>{stateLabels[item.state] ?? item.state} · {item.id.slice(0, 8)}</option>)}
      </select></label>
      {chosen && <section className="panel">
        <div className="section-row"><h2>Browser session</h2><p role="status">
          <StatusBadge tone={chosen.state === "paused" ? "warn" : active(chosen.state) ? "info" : "neutral"}>{stateLabels[chosen.state] ?? chosen.state}</StatusBadge>
        </p></div>
        {chosen.authenticated_at && <p>Controlled portal sign-in verified.</p>}
        <div className="phase-actions">
          {active(chosen.state) ? ([
            ["pause", "Pause automation"], ["takeover", "Take control"],
            ["resume", "Return control"], ["stop", "Stop browser"],
          ] as const).filter(([command]) =>
            chosen.state === "running" || chosen.state === "pause_requested"
              ? command === "pause" || command === "takeover"
              : command !== "pause"
          ).map(([command, label]) => <button className={`button ${command === "takeover" ? "primary" : command === "stop" ? "danger" : ""}`} key={command}
            disabled={action.isPending} onClick={() => action.mutate({ suffix: `/${chosen.id}/${command}` })}>{label}</button>)
            : <>
              {execution.data?.manifest.method === "fixture_playwright" &&
                ["auth_required", "prepared", "approved", "needs_input"].includes(execution.data.state) &&
                <button className="button" disabled={action.isPending}
                  onClick={() => action.mutate({ suffix: `/${chosen.id}/restart` })}>Reopen saved browser</button>}
              <button className="button" disabled={action.isPending || chosen.state === "deleted"}
              onClick={() => action.mutate({ suffix: `/${chosen.id}/profile`, method: "DELETE" })}>Clear browser profile</button></>}
          <Link className="text-link" href="/applications">Back to applications</Link>
        </div>
        {active(chosen.state) && <SessionFrame key={chosen.id} session={chosen} />}
      </section>}
    </>}
    {(settings.error || sessions.error || action.error || saveDefault.error) &&
      <p className="notice error" role="alert">{errorMessage(settings.error ?? sessions.error ?? action.error ?? saveDefault.error)}</p>}
  </div>;
}

type PrivateState = { form?: boolean; state: string; session?: string; host?: string | null; saved?: boolean };
const privateLabels: Record<string, string> = {
  available: "Browser available", unavailable: "Browser service unavailable", busy: "Browser busy",
  ready: "Browser session open", observing: "Browser session open", expired: "Session expired",
  closed: "Browser closed", failed: "Browser interrupted", restricted: "Browser access unavailable for this account",
};

function PrivateBrowser() {
  const identity = useIdentity();
  const client = useQueryClient();
  const [watch, setWatch] = useState("");
  const queryKey = ["private-browser", identity.workspace_id, identity.id];
  const query = useQuery({
    queryKey, queryFn: () => api<PrivateState>("/private-browser"), refetchInterval: 5000, retry: false,
  });
  const action = useMutation({
    mutationFn: (id: string) => api<PrivateState>("/private-browser" + (
      id === "delete" ? "/profile" : id ? "/sessions/" + id : "/sessions"
    ), {
      method: id ? "DELETE" : "POST", headers: { "x-csrf-token": identity.csrf },
      body: id ? undefined : JSON.stringify({ destination: "display-check" }),
    }),
    onSuccess: async (result) => {
      await client.cancelQueries({ queryKey });
      client.setQueryData(queryKey, result);
      setWatch(result.session ?? "");
    },
    onError: () => client.invalidateQueries({ queryKey }),
  });
  const data = query.isError ? undefined : query.data;
  const state = data?.state ?? "unavailable";
  const id = data?.session;
  const permitted = !["unavailable", "restricted"].includes(state);
  return <section className="panel form">
    <h2 role="status">{query.isLoading ? "Checking availability…" : action.isPending ?
      (action.variables ? "Finishing…" : "Preparing your browser…") : privateLabels[state]}</h2>
    <p>{data?.form ? "Observing a controlled application form. Submission and sign-in are disabled." : permitted ? "Private display check only. This read-only session cannot sign in or submit an application." :
      "You can still review and apply for jobs manually."}</p>
    {data?.host && <p>Approved test site · {data.host}</p>}
    {action.error && <p role="alert">{errorMessage(action.error)}</p>}
    {permitted && <div className="phase-actions">
      {id ? <>
        {watch !== id && <button className="button" onClick={() => setWatch(id)}>Observe</button>}
        <button className="button" disabled={action.isPending} onClick={() => action.mutate(id)}>Close browser</button>
      </> : <>
        <button className="button primary" disabled={action.isPending || state === "busy"}
          onClick={() => action.mutate("")}>{data?.saved ? "Reopen session" : "Open display check"}</button>
        {data?.saved && <button className="button" disabled={action.isPending || state === "busy"}
          onClick={() => { if (window.confirm("Delete your saved display check profile?")) action.mutate("delete"); }}>Delete profile</button>}
      </>}
    </div>}
    {id && watch === id && <SessionFrame privateView session={{ id, state: "observing" }} />}
    <Link href="/applications" className="text-link">Back to applications</Link>
  </section>;
}

export function BrowserInfrastructure() {
  const query = useQuery({
    queryKey: ["platform", "private-browser"],
    queryFn: () => api<PrivateState & {
      active?: number; profile_bytes?: number; duration: number; idle: number; retention?: number;
      destination: string; error?: string; allowed: boolean;
    }>("/platform/private-browser"), refetchInterval: 15000,
  });
  const data = query.isError ? undefined : query.data;
  return <section className="panel form">
    <h2>Private browser</h2>
    <LeverSettings />
    <ApplicantSettings />
    <p role="status">{query.isLoading ? "Checking runtime…" : data?.state === "disabled" ? "Disabled in deployment" :
      privateLabels[data?.state ?? "unavailable"]}</p>
    {data && <>
      <p>Approved destination · {data.destination} · Access policy {data.allowed ? "enabled" : "disabled"}</p>
      <p>Maximum {data.duration}s · Idle {data.idle}s</p>
      {data.active !== undefined && <p>{data.active} of 1 sessions active · Profiles {data.profile_bytes} bytes · Retention {data.retention} days</p>}
      {data.error && <p role="alert">{data.error}</p>}
    </>}
    <p className="muted">Deployment settings control access and retention. The isolated display cannot submit. Provider API permissions are separate.</p>
  </section>;
}
