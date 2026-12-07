"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";

type Session = { id: string; state: string; application_id: string };
const active = (state: string) => ["observing", "paused", "takeover"].includes(state);
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "The browser worker did not respond.";

function SessionFrame({ session }: { session: Session }) {
  const identity = useIdentity();
  const ticket = useRef("");
  const [image, setImage] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [text, setText] = useState("");
  const path = `/browser/sessions/${session.id}`;
  useEffect(() => {
    let source = "";
    let renewAt = 0;
    let timer: ReturnType<typeof setTimeout>;
    const abort = new AbortController();
    async function refresh() {
      try {
        if (Date.now() >= renewAt) {
          const issued = await api<{ ticket: string }>(`${path}/access-ticket`, {
            method: "POST", headers: { "x-csrf-token": identity.csrf }, signal: abort.signal,
          });
          ticket.current = issued.ticket;
          renewAt = Date.now() + 45000;
        }
        const response = await fetch(`/api/v1${path}/frame`, {
          cache: "no-store", headers: { "x-browser-ticket": ticket.current }, signal: abort.signal,
        });
        if (!response.ok) throw new Error("The browser frame is unavailable. Reopen the session or stop it.");
        const next = URL.createObjectURL(await response.blob());
        if (abort.signal.aborted) URL.revokeObjectURL(next);
        else {
          if (source) URL.revokeObjectURL(source);
          source = next;
          setImage(next);
          setError(null);
        }
      } catch (failure) {
        if (!abort.signal.aborted) setError(failure);
      } finally {
        if (!abort.signal.aborted) timer = setTimeout(refresh, 1500);
      }
    }
    void refresh();
    return () => {
      abort.abort();
      clearTimeout(timer);
      if (source) URL.revokeObjectURL(source);
      ticket.current = "";
    };
  }, [path, identity.csrf]);

  const input = useMutation({
    mutationFn: (command: object) => api(`${path}/input`, {
      method: "POST", headers: { "x-csrf-token": identity.csrf, "x-browser-ticket": ticket.current },
      body: JSON.stringify(command),
    }),
  });
  const control = session.state === "takeover";
  return <div className="form">
    {image && <button className="browser-frame" disabled={!control || input.isPending}
      aria-label="Click within the controlled browser" onClick={(event) => {
        if (event.detail === 0) return;
        const bounds = event.currentTarget.getBoundingClientRect();
        input.mutate({
          x: Math.max(0, Math.min(1099, Math.floor((event.clientX - bounds.left) * 1100 / bounds.width))),
          y: Math.max(0, Math.min(719, Math.floor((event.clientY - bounds.top) * 720 / bounds.height))),
        });
      }}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={image} alt="Live view of the controlled application portal" />
    </button>}
    {control && <form className="form" onSubmit={(event) => {
      event.preventDefault();
      input.mutate({ text }, { onSuccess: () => setText("") });
    }}>
      <label>Text for the focused browser field<input value={text} maxLength={250}
        onChange={(event) => setText(event.target.value)} /></label>
      <div className="phase-actions">
        <button className="button" disabled={!text || input.isPending}>Send text</button>
        {["Tab", "Enter", "Backspace", "Escape", "ArrowDown", "ArrowUp"].map(key =>
          <button type="button" key={key} className="button" disabled={input.isPending}
            onClick={() => input.mutate({ key })}>{key}</button>)}
      </div>
    </form>}
    {(error || input.error) && <p className="notice error" role="alert">{errorMessage(error ?? input.error)}</p>}
    {!image && !error && <p role="status">Opening the live browser view…</p>}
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
  const chosen = sessions.data?.find(session => session.id === selected) ??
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
        <div className="phase-actions">
          {active(chosen.state) ? ([
            ["pause", "Pause"], ["takeover", "Take control"], ["resume", "Return to observation"], ["stop", "Stop browser"],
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
