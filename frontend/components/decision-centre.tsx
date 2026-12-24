"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  ListChecks,
  History,
} from "lucide-react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { ErrorMessage, Heading } from "./ui";
import { useActionRequired, type Intervention } from "./agent";

const views = [
  ["attention", "Needs your attention", ListChecks],
  ["waiting", "Agent handling / waiting", Clock3],
  ["history", "Resolved history", History],
] as const;
const outcomes: Record<string, string> = {
  answer: "Answer saved",
  link: "Message linked",
  reject: "Rejected",
  accept: "Verified",
  reviewed: "Reviewed",
  confirm: "Confirmation recorded",
  submitted: "Submission confirmed",
  cancelled: "Cancelled",
};
const date = (value: string) => new Date(value).toLocaleString();
const context = (i: Intervention, path = i.href) =>
  path + (path.includes("?") ? "&" : "?") + "decision=" + i.key;

function useDecisionWrite(
  path: string,
  revision: string | number,
  method = "POST",
  notify?: (message: string) => void,
) {
  const client = useQueryClient();
  const identity = useIdentity();
  return useMutation({
    mutationFn: (data: Record<string, unknown>) =>
      api(path, {
        method,
        headers: { "x-csrf-token": identity.csrf },
        body: JSON.stringify({ revision, ...data }),
      }),
    onMutate: () => notify?.("Saving…"),
    onSuccess: (_, data) => notify?.(outcomes[String(data.action)] ?? "Saved"),
    onError: () => notify?.(""),
    onSettled: () => client.invalidateQueries(),
  });
}

type Answer = {
  revision: number;
  active: boolean;
  question: string;
  employer: string;
  answer: boolean;
  confirmed: string;
  expires: string;
  source: string;
};
function Saved() {
  const path = "/decisions/availability";
  const query = useQuery({
    queryKey: [path],
    queryFn: () => api<Answer | null>(path),
  });
  const saved = query.data;
  const write = useDecisionWrite(path, saved?.revision ?? 0, "PUT");
  if (query.error) return <ErrorMessage error={query.error} />;
  if (!saved) return null;
  return (
    <details className="panel decision-saved">
      <summary>
        Reusable answer · {saved.employer} ·{" "}
        {saved.active ? "Active" : "Inactive"}
      </summary>
      <p>
        {saved.question} <strong>{saved.answer ? "Yes" : "No"}</strong>
      </p>
      <p>
        Confirmed by you on {date(saved.confirmed)} in{" "}
        <Link
          className="text-link"
          href={"/applications?application=" + saved.source}
        >
          the original application
        </Link>
        . Revision {saved.revision} · Expires {date(saved.expires)}.
      </p>
      <p>
        {saved.active
          ? "Only this exact question with this employer in controlled applications. Changing it starts another 30 days. This never authorizes submission."
          : "We’ll ask again because the answer expired or your circumstances changed."}
      </p>
      <div className="decision-controls">
        {saved.active && (
          <button
            className="button"
            disabled={write.isPending}
            onClick={() => write.mutate({ answer: !saved.answer })}
          >
            Change to {saved.answer ? "No" : "Yes"}
          </button>
        )}
        <button
          className="button danger"
          disabled={write.isPending}
          onClick={() => write.mutate({ answer: null })}
        >
          Revoke reuse
        </button>
      </div>
      <ErrorMessage error={write.error} />
    </details>
  );
}

type RecordItem = {
  id: string;
  created_at: string;
  href: string;
  action: string;
  label: string;
};
function Resolved() {
  const [offset, set] = useState(0);
  const rows = useQuery({
    queryKey: ["decision-history", offset],
    queryFn: () => api<RecordItem[]>("/decisions/history?offset=" + offset),
  });
  return (
    <section className="panel">
      <h2>Resolved history</h2>
      {rows.isPending && <p role="status">Loading past decisions…</p>}
      <ErrorMessage error={rows.error} />
      {rows.data?.length === 0 && <p>No more decisions to show.</p>}
      <ul className="record-list">
        {rows.data?.map((row) => (
          <li key={row.id}>
            <Link className="text-link" href={row.href}>
              {row.label ?? "Application"}
            </Link>
            <p>
              {outcomes[row.action] ?? row.action} · {date(row.created_at)}
            </p>
          </li>
        ))}
      </ul>
      <div className="decision-controls">
        <button
          className="button"
          disabled={!offset}
          onClick={() => set(offset - 25)}
        >
          Previous
        </button>
        <button
          className="button"
          disabled={rows.data?.length !== 25}
          onClick={() => set(offset + 25)}
        >
          Next
        </button>
      </div>
    </section>
  );
}

function Match({ write }: { write: ReturnType<typeof useDecisionWrite> }) {
  const [offset, set] = useState(0);
  const rows = useQuery({
    queryKey: ["decision-apps", offset],
    queryFn: () =>
      api<{ id: string; manifest: { title: string; employer: string } }[]>(
        "/application-executions?limit=25&offset=" + offset,
      ),
  });
  return (
    <form
      className="form"
      onSubmit={(e) => {
        e.preventDefault();
        write.mutate({
          action: "link",
          application_id: new FormData(e.currentTarget).get("application"),
        });
      }}
    >
      <ErrorMessage error={rows.error} />
      <label>
        Related application
        <select key={offset} required name="application" defaultValue="">
          <option value="">Choose application</option>
          {rows.data?.map((row) => (
            <option key={row.id} value={row.id}>
              {row.manifest.title} · {row.manifest.employer}
            </option>
          ))}
        </select>
      </label>
      <div className="decision-controls">
        {!!offset && (
          <button
            className="button"
            type="button"
            onClick={() => set(offset - 25)}
          >
            Previous applications
          </button>
        )}
        {rows.data?.length === 25 && (
          <button
            className="button"
            type="button"
            onClick={() => set(offset + 25)}
          >
            More applications
          </button>
        )}
        <button className="button primary">Link message</button>
        <button
          type="button"
          className="button"
          onClick={() => write.mutate({ action: "reject" })}
        >
          Reject match
        </button>
      </div>
    </form>
  );
}

function describe(value: unknown): string {
  if (Array.isArray(value)) return value.map(describe).join(", ");
  if (value && typeof value === "object")
    return Object.entries(value)
      .map(([k, v]) => k.replaceAll("_", " ") + " · " + describe(v))
      .join(" / ");
  return typeof value === "boolean"
    ? value
      ? "Yes"
      : "No"
    : String(value ?? "—");
}

function Card({
  item: i,
  focused,
  notify,
}: {
  item: Intervention;
  focused: boolean;
  notify: (message: string) => void;
}) {
  const write = useDecisionWrite(
    "/decisions/items/" + i.key,
    i.revision,
    "POST",
    notify,
  );
  const urgent = i.state === "submission_uncertain";
  const waiting = i.lane === "waiting";
  function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    write.mutate(
      form.has("answer")
        ? {
            action: "answer",
            answer: form.get("answer") === "yes",
            reuse: form.has("reuse"),
          }
        : {
            action: "confirm",
            reference: form.get("reference"),
            confirmed: form.has("confirmed"),
          },
    );
  }
  const route = i.href.split("?")[0];
  const link = route.startsWith("/jobs/")
    ? i.code.startsWith("document_")
      ? "Review documents"
      : "Open job"
    : ((
        {
          "/integrations": waiting ? "View connections" : "Reconnect account",
          "/agent": "View agent activity",
          "/settings": "Review settings",
          "/profile": "Open profile",
          "/mailbox": "Read message",
          "/interviews": "View invitation",
          "/browser": "Open Live Browser",
        } as Record<string, string>
      )[route] ?? "Open application");
  return (
    <article
      className={
        "panel decision-card" +
        (urgent ? " critical" : "") +
        (focused ? " selected" : "")
      }
      aria-labelledby={"label-" + i.key}
    >
      <div className="decision-top">
        <span className="decision-priority">
          {urgent && <AlertTriangle size={16} />}
          {i.priority}
        </span>
        <span>{i.status_label}</span>
        {i.method && (
          <span>
            {i.method === "applicant-autopilot"
              ? "Delegated Autopilot"
              : i.method === "manual"
                ? "Manual application"
                : "Individual review"}
          </span>
        )}
        {i.attempted_at && <span>Attempted {date(i.attempted_at)}</span>}
      </div>
      <h2 id={"label-" + i.key}>{i.label}</h2>
      <strong>
        {i.title}
        {i.employer && " · " + i.employer}
      </strong>
      <p>{i.reason}</p>
      <p className="muted">{i.consequence}</p>
      {urgent && (
        <p className="notice error">
          Outcome unknown.{" "}
          {i.reference
            ? "Reference · " + i.reference
            : "No confirmation on file."}{" "}
          Check your email or the employer portal. If you are unsure, leave this
          open.
        </p>
      )}
      {urgent && i.message_href && (
        <Link className="text-link" href={context(i, i.message_href)}>
          Review linked acknowledgement before confirming
        </Link>
      )}
      {!waiting && (
        <fieldset disabled={write.isPending}>
          {i.code === "needs_input" && i.question && (
            <form className="form" onSubmit={send}>
              <label>
                {i.question}
                <select name="answer" defaultValue="" required>
                  <option value="">Choose your answer</option>
                  <option value="yes">Yes</option>
                  <option value="no">No</option>
                </select>
              </label>
              {i.reuse_revision !== undefined && (
                <label className="check">
                  <input type="checkbox" name="reuse" />
                  Save for 30 days for this exact question at {i.employer} in
                  controlled applications. This replaces any saved answer. Leave
                  unchecked for one use.
                </label>
              )}
              <button className="button primary">Save answer</button>
            </form>
          )}
          {i.proposal && (
            <>
              <dl>
                {Object.entries(i.proposal).map(([k, v]) => (
                  <div key={k}>
                    <dt>{k.replaceAll("_", " ")}</dt>
                    <dd>{describe(v)}</dd>
                  </div>
                ))}
              </dl>
              {i.excerpt && <blockquote>{i.excerpt}</blockquote>}
              <div className="decision-controls">
                <button
                  className="button primary"
                  onClick={() => write.mutate({ action: "accept" })}
                >
                  Verify information
                </button>
                <button
                  className="button"
                  onClick={() => write.mutate({ action: "reject" })}
                >
                  Reject suggestion
                </button>
              </div>
            </>
          )}
          {i.code === "association" && <Match write={write} />}
          {i.code === "invitation" && (
            <button
              className="button primary"
              onClick={() => write.mutate({ action: "reviewed" })}
            >
              Mark reviewed
            </button>
          )}
          {(urgent || i.state === "manual_handoff") && (
            <form className="form" onSubmit={send}>
              <label>
                Independent confirmation reference
                <input
                  name="reference"
                  maxLength={160}
                  required
                  pattern=".*\S.*"
                  placeholder="Receipt or acknowledgement number"
                />
              </label>
              <label className="check">
                <input name="confirmed" required type="checkbox" />I verified
                that this application was submitted. Record my confirmation.
              </label>
              <button className="button primary">
                Record confirmed submission
              </button>
            </form>
          )}
        </fieldset>
      )}
      <ErrorMessage error={write.error} />
      <div className="decision-controls">
        <Link
          className={
            waiting ||
            urgent ||
            i.proposal ||
            ["association", "invitation", "needs_input"].includes(i.code) ||
            i.state === "manual_handoff"
              ? "text-link"
              : "button primary"
          }
          href={context(i)}
        >
          {link} <ArrowUpRight size={15} />
        </Link>
        {i.application_id && route !== "/applications" && (
          <Link
            className="text-link"
            href={context(i, "/applications?application=" + i.application_id)}
          >
            View application
          </Link>
        )}
        {i.job_id && !route.startsWith("/jobs/") && (
          <Link className="text-link" href={context(i, "/jobs/" + i.job_id)}>
            View job
          </Link>
        )}
      </div>
    </article>
  );
}

function AffectedVacancies({item, notify}:{item:Intervention;notify:(message:string)=>void}){
  const [picked,setPicked]=useState<string[]>([]);
  const {csrf}=useIdentity();
  const client=useQueryClient();
  const retry=useMutation({mutationFn:()=>api<{id:string;count:number}>("/jobs/retry-incomplete",{
    method:"POST",headers:{"x-csrf-token":csrf},body:JSON.stringify({jobs:picked}),
  }),onSuccess:result=>{
    setPicked([]);
    notify(result.count+" vacancies queued for retrieval.");
    void client.invalidateQueries({queryKey:["agent-inbox"]});
  }});
  const eligible=item.code==="vacancy_descriptions";
  return <>
    <ul className="record-list">{item.affected?.map(v=><li key={v.id}>
      {eligible && <label className="check"><input type="checkbox" checked={picked.includes(v.id)}
        disabled={retry.isPending || (picked.length>=10 && !picked.includes(v.id))}
        aria-label={"Retry " + (v.title ?? "vacancy")} onChange={event=>setPicked(event.target.checked?[...picked,v.id]:picked.filter(id=>id!==v.id))} /></label>}
      <Link className="text-link" href={v.href}>{v.title ?? "Open vacancy"}{v.employer && " · " + v.employer}</Link>
    </li>)}</ul>
    {eligible && <div className="phase-actions">
      <button className="button primary" disabled={!picked.length || retry.isPending}
        onClick={()=>retry.mutate()}>Retry selected{picked.length ? " ("+picked.length+")" : ""}</button>
      <small>Only selected vacancies with approved sources can be queued. Search limits apply.</small>
    </div>}
    <ErrorMessage error={retry.error}/>
  </>;
}

export function ActionRequiredPage() {
  const target = useSearchParams().get("decision");
  const [notice, setNotice] = useState("");
  const [selected, setView] = useState<string>();
  const inbox = useActionRequired(true, true, true);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState("priority");
  const [page, setPage] = useState(0);
  const rows = inbox.data ?? [];
  const attention = rows.filter((i) => i.lane !== "waiting");
  const waiting = rows.filter((i) => i.lane === "waiting");
  const view =
    selected ??
    (waiting.some((i) => i.key === target) ? "waiting" : "attention");
  const pinned = attention.filter((i) => i.state === "submission_uncertain");
  const list = (
    view === "attention" ? attention : view === "waiting" ? waiting : []
  )
    .filter(i => !pinned.includes(i) && (!filter || i.code===filter))
    .filter(i => [i.title,i.employer,i.label,i.reason,...(i.affected ?? []).map(v=>[v.title,v.employer].join(" "))].join(" ").toLowerCase().includes(search.trim().toLowerCase()))
    .sort((a,b) => Number(b.key===target)-Number(a.key===target) ||
      (sort==="affected" ? (b.affected_count??1)-(a.affected_count??1) : 0));
  const types = [...new Map((view==="waiting"?waiting:attention).map(i=>[i.code,i.label])).entries()];
  const lastPage=Math.max(0,Math.ceil(list.length/12)-1);
  const currentPage=Math.min(page,lastPage);
  return (
    <div className="decision-centre">
      <Heading
        title="Decisions"
        description="Review what needs your input and follow the work your agent is handling."
      />
      <div className="decision-views" role="group" aria-label="Decision views">
        {views.map(([key, title, Icon]) => (
          <button
            key={key}
            aria-pressed={key === view}
            onClick={() => {
              setNotice("");
              setView(key);
              setFilter("");
              setPage(0);
            }}
          >
            <Icon size={18} />
            {title}
            {inbox.isSuccess && !inbox.isPaused && key !== "history" && (
              <span>
                {key === "attention" ? attention.length : waiting.length}
              </span>
            )}
          </button>
        ))}
      </div>
      <div role="status" className={notice ? "notice success" : "sr-only"}>
        {notice}
      </div>
      {inbox.isPaused ? (
        <p role="status">
          Decisions unavailable while offline. Reconnect to check current
          status.
        </p>
      ) : inbox.error ? (
        <ErrorMessage error={inbox.error} />
      ) : inbox.isPending ? (
        <p role="status">Checking your decisions…</p>
      ) : (
        <>
          {target && !rows.some((i) => i.key === target) && (
            <p role="status">
              That decision is no longer pending. Check resolved history for
              updates.
            </p>
          )}
          {pinned.map(i => <Card key={i.revision} item={i} focused={target===i.key} notify={setNotice} />)}
          {view!=="history" && !!(view==="attention"?attention:waiting).length &&
            <div className="decision-tools">
              <label>Find a decision<input type="search" value={search} onChange={event=>{setSearch(event.target.value); setPage(0);}} /></label>
              <label>Category<select value={filter} onChange={event=>{setFilter(event.target.value); setPage(0);}}>
                <option value="">All categories</option>{types.map(([code,label])=><option key={code} value={code}>{label}</option>)}
              </select></label>
              <label>Sort<select value={sort} onChange={event=>{setSort(event.target.value);setPage(0);}}>
                <option value="priority">Priority</option><option value="affected">Most affected vacancies</option>
              </select></label>
            </div>}
          <div className="decision-inbox">
            {list.slice(currentPage*12,currentPage*12+12).map(i => !i.affected && i.code !== "details_pending" ? (
              <Card key={i.revision} item={i} focused={target===i.key} notify={setNotice} />
            ) : (
              <details key={i.key} className="panel decision-row" open={target===i.key || undefined}>
                <summary><strong>{i.title ?? i.label}</strong> · {i.affected_count ? i.affected_count + " affected vacancies" : i.status_label}</summary>
                <div className="decision-affected">
                  <p>{i.reason}</p>
                  {i.affected && <AffectedVacancies item={i} notify={setNotice} />}
                  <Link className="button" href={context(i)}>{i.href.startsWith("/settings") ? "Review settings" : i.href.startsWith("/setup") ? "Review your profile" : i.href==="/jobs" ? "Review and retry vacancies" : "Open details"}</Link>
                </div>
              </details>
            ))}
          </div>
          {lastPage>0 && <div className="decision-pages">
            <button className="button" disabled={currentPage===0} onClick={()=>setPage(currentPage-1)}>Previous</button>
            <span>Page {currentPage+1} of {lastPage+1}</span>
            <button className="button" disabled={currentPage===lastPage} onClick={()=>setPage(currentPage+1)}>Next</button>
          </div>}
          {view === "history" ? (
            <Resolved />
          ) : !list.length && (!pinned.length || view === "waiting") ? (
            <div className="panel compact-empty" role="status">
              <CheckCircle2 size={20} />
              {search || filter ? "No decisions match these filters." : view === "attention"
                ? "You’re all caught up."
                : "No work waiting right now."}
            </div>
          ) : null}
          <Saved />
        </>
      )}
    </div>
  );
}
