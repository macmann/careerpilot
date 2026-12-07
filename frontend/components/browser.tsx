"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";

type Session = { id: string; state: string; application_id: string; authenticated_at?: string | null };
const active = (state: string) => ["observing", "paused", "takeover"].includes(state);
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "The browser worker did not respond.";

function SessionFrame({ session }: { session: Session }) {
  const identity = useIdentity();
  const surface = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState("Connecting to Chromium…");
  const [retry, setRetry] = useState(0);
  const mode = session.state === "takeover" ? "control" : "observe";
  useEffect(() => {
    const abort = new AbortController();
    let client: InstanceType<typeof import("@novnc/novnc").default> | undefined;
    async function connect() {
      const module = await import("@novnc/novnc");
      const path = `/browser/sessions/${session.id}`;
      const { ticket } = await api<{ ticket: string }>(`${path}/stream-ticket`, {
        method: "POST", headers: { "x-csrf-token": identity.csrf },
        body: JSON.stringify({ mode }), signal: abort.signal,
      });
      if (abort.signal.aborted || !surface.current) return;
      const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
      client = new module.default(surface.current, `${scheme}//${window.location.host}/api/v1${path}/stream/${mode}`, {
        wsProtocols: ["binary", `cp-ticket.${ticket}`],
      });
      client.viewOnly = mode === "observe";
      client.scaleViewport = true;
      client.addEventListener("connect", () => setStatus(mode === "observe" ? "Watching Chromium" : "You control Chromium"));
      client.addEventListener("disconnect", () => {
        if (!abort.signal.aborted) setStatus("The browser stream disconnected.");
      });
    }
    void connect().catch((error: unknown) => {
      if (!abort.signal.aborted) setStatus(errorMessage(error));
    });
    return () => { abort.abort(); client?.disconnect(); };
  }, [session.id, identity.csrf, mode, retry]);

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
  const identity = useIdentity();
  const client = useQueryClient();
  const settings = useQuery({
    queryKey: ["browser-settings"],
    queryFn: () => api<{ interactive_fixture_enabled: boolean }>("/browser/settings"),
  });
  const sessions = useQuery({
    queryKey: ["browser-sessions"],
    queryFn: () => api<Session[]>("/browser/sessions"),
    enabled: settings.data?.interactive_fixture_enabled === true,
    refetchInterval: 3000,
  });
  const action = useMutation({
    mutationFn: ({ suffix, method = "POST", start }: { suffix: string; method?: string; start?: boolean }) =>
      api<Session>(`/browser/sessions${suffix}`, {
        method, headers: { "x-csrf-token": identity.csrf },
        body: JSON.stringify(start ? { application_id: application } : {}),
      }),
    onSuccess: (session) => {
      if (session.id) setSelected(session.id);
      return client.invalidateQueries({ queryKey: ["browser-sessions"] });
    },
  });
  const chosen = sessions.data?.find(session => session.id === selected && session.state !== "deleted") ??
    sessions.data?.find(session => session.application_id === application && session.state !== "deleted") ??
    sessions.data?.find(session => active(session.state));
  return <div className="phase-content">
    <div className="page-heading"><div><h1>Live Browser</h1>
      <p>Inspect a controlled portal before an authorized test submission.</p></div></div>
    {settings.data?.interactive_fixture_enabled === false &&
      <p>Interactive browser review is available in the controlled test environment.</p>}
    {settings.data?.interactive_fixture_enabled && <>
      {application && <button className="button primary" disabled={action.isPending}
        onClick={() => action.mutate({ suffix: "", start: true })}>Start review browser</button>}
      <label>Browser session<select value={chosen?.id ?? ""} onChange={(event) => setSelected(event.target.value)}>
        <option value="">Select a session</option>
        {sessions.data?.filter(item => item.state !== "deleted").map(item =>
          <option value={item.id} key={item.id}>{item.state} · {item.id.slice(0, 8)}</option>)}
      </select></label>
      {chosen && <section className="panel">
        <h2>Browser session</h2><p role="status">{chosen.state}</p>
        {chosen.authenticated_at && <p>Controlled portal sign-in verified.</p>}
        <div className="phase-actions">
          {active(chosen.state) ? ([
            ["pause", "Pause"], ["takeover", "Take control"], ["resume", "Return control"], ["stop", "Stop browser"],
          ] as const).map(([command, label]) => <button className="button" key={command}
            disabled={action.isPending} onClick={() => action.mutate({ suffix: `/${chosen.id}/${command}` })}>{label}</button>)
            : <>
              <button className="button" disabled={action.isPending || chosen.state === "deleted"}
                onClick={() => action.mutate({ suffix: `/${chosen.id}/restart` })}>Reopen saved browser</button>
              <button className="button" disabled={action.isPending || chosen.state === "deleted"}
              onClick={() => action.mutate({ suffix: `/${chosen.id}/profile`, method: "DELETE" })}>Clear browser profile</button></>}
          <Link className="text-link" href="/applications">Back to applications</Link>
        </div>
        {active(chosen.state) && <SessionFrame key={chosen.id} session={chosen} />}
      </section>}
    </>}
    {(settings.error || sessions.error || action.error) &&
      <p className="notice error" role="alert">{errorMessage(settings.error ?? sessions.error ?? action.error)}</p>}
  </div>;
}
