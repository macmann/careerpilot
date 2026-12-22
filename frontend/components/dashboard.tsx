"use client";
import {HomeMail} from "./easy";
import {Delegation} from "./delegation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Pause,
  Play,
  Settings2,
  Sparkles,
  MapPin,
  BriefcaseBusiness,
  CalendarDays,
  Send,
  FileCheck2,
  Search,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { confirmStop, useAgent, useActionRequired, type Agent } from "./agent";
import { choices, schedule, type Data as SetupData } from "./setup";
import { ErrorMessage, Heading, Loading, Panel, StatusBadge } from "./ui";

type Data = Pick<
  SetupData,
  "step" | "confirmed" | "state" | "jobs" | "locations" | "minimum" | "effective" | "policy"
>;
const strategy = "/settings?tab=strategy";
const plan = "/settings?tab=schedule";
const steps = ["Your profile", "Career goals", "Automation", "Review and activate"];
const modes: Record<string, string[]> = {
  ...choices,
  discovery: ["Discovery only", "Search for vacancies without assessing or applying."],
  supervised: ["Supervised preparation", "Prepare applications for your review and handoff."],
  authorized: ["Controlled testing", "Manage this existing test plan in Agent activity."],
};
const working: Record<string, string> = {
  "job-discovery": "Searching for opportunities",
  "job-assessment": "Reviewing job suitability",
  "document-preparation": "Preparing documents",
};
function time(value: string, zone: string) {
  return new Date(value).toLocaleString("en-GB", {
    timeZone: zone,
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}
function Resolution({ message }: { message: string }) {
  const admin = /platform|workspace|scheduled|isolated/i.test(message);
  const href = message.includes("OpenAI") ? "/settings?mode=easy" : message.includes("source")
    ? "/integrations?tab=job-sources"
    : message.includes("consent")
      ? plan
      : message.includes("geographic")
        ? strategy
        : message.includes("CV")
          ? "/profile?tab=documents"
          : "/setup";
  return (
    <li>
      {message}{" "}
      {admin ? (
        <strong>Contact your administrator.</strong>
      ) : (
        <Link href={href} className="text-link">
          Resolve <ArrowRight size={14} />
        </Link>
      )}
    </li>
  );
}

export function AgentStatus({ agent, data, asOf }: { agent: Agent; data?: Data; asOf: number }) {
  const { csrf } = useIdentity();
  const client = useQueryClient();
  const health = useQuery({
    queryKey: ["/status"],
    queryFn: () => api<{ worker: boolean; scheduler: boolean; backend: boolean }>("/status"),
    staleTime: 60000,
    refetchInterval: 30000,
  });
  const control = useMutation({
    mutationFn: (action: string) =>
      api<Agent>("/agent/control/" + action, { method: "POST", headers: { "x-csrf-token": csrf }, body: "{}" }),
    onSuccess: (value) => {
      client.setQueryData(["agent"], value);
      void client.invalidateQueries({ queryKey: ["/profile/setup"] });
    },
    onError: () => void client.invalidateQueries({ queryKey: ["agent"] }),
  });
  const active = agent.state === "active",
    paused = agent.state === "paused";
  const failures = agent.issues.filter((i) => i.severity === "blocking");
  const healthy =
    health.isSuccess &&
    !health.isStale &&
    !health.isPaused &&
    health.data.backend &&
    health.data.worker &&
    health.data.scheduler;
  const mode =
    data?.state === "unconfigured" && !active && !paused ? undefined : (data?.effective.mode ?? agent.policy.mode);
  const [name, scope] = mode
    ? modes[mode]
    : ["Choose an automation plan", "Confirm your preferred level of help in Automation plan."];
  const ready = data?.confirmed && healthy && !failures.length && mode && mode !== "authorized";
  const zone = agent.policy.timezone;
  const next = [agent.next_discovery_at, agent.next_feed_at]
    .filter((v): v is string => !!v && Date.parse(v) > asOf)
    .sort((a, b) => Date.parse(a) - Date.parse(b))[0];
  const running = agent.running && healthy ? working[agent.running.run_type] : null;
  const status = active
    ? "Active"
    : paused
      ? "Paused"
      : agent.state === "stopped"
        ? "Stopped"
        : agent.state === "ready"
          ? "Ready"
          : "Setup required";
  const headline = active
    ? running || (failures.length || !healthy ? "Check your search" : "Waiting for the next scheduled search")
    : paused
      ? "Future work is paused"
      : ready
        ? "Ready to begin"
        : data?.confirmed
          ? "Setup complete · agent inactive"
          : data
            ? "Finish setup to get started"
            : "Checking your configuration";
  return (
    <section className="panel agent-summary" aria-label="JobRovo agent">
      <div className="section-row">
        <div className="agent-name">
          <span className="tile-icon">
            <Bot size={23} />
          </span>
          <h2>JobRovo agent</h2>
          <StatusBadge tone={active && healthy && !failures.length ? "good" : failures.length ? "warn" : "neutral"}>
            {status}
          </StatusBadge>
        </div>
        <Link href={mode ? plan : "/settings?tab=agent-policy"} className="text-link">
          <Settings2 size={16} /> Agent settings
        </Link>
      </div>
      <div role="status">
        <h3>{headline}</h3>
        <Delegation compact/>
        {mode && (
          <p>
            <strong>{name}</strong> · {scope}
          </p>
        )}
        {!mode && data?.confirmed && <p>{scope}</p>}
        {active && (
          <p>
            {next ? "Next check due " + time(next, zone) + " · " + zone : "No future check time recorded."}{" "}
            Operating hours · {schedule(agent.policy)}
          </p>
        )}
        {paused && <p>Work already underway may finish. Resume when you’re ready for new work.</p>}
        {!active && running && <p>Work already in progress · {running}</p>}
      </div>
      {active && agent.running && running && (
        <p className="muted">
          Started {time(agent.running.started_at, zone)} · {zone}
        </p>
      )}
      {health.isPending && !health.isPaused ? (
        <p role="status">Checking services…</p>
      ) : (
        !healthy && (
          <p role="alert" className="notice error">
            {health.isSuccess && health.data.worker === false ? "Background processing is unavailable. " : ""}
            {health.isSuccess && health.data.scheduler !== true ? "Scheduled searches are unavailable. " : ""}
            Service availability cannot be confirmed. Updates may be delayed.
          </p>
        )
      )}
      <ErrorMessage error={health.error ?? control.error} />
      {(data?.confirmed || active || paused) && failures.length > 0 && (
        <ul className="blockers">
          {failures.map((i) => (
            <Resolution key={i.message} message={i.message} />
          ))}
        </ul>
      )}
      <div className="phase-actions">
        {active ? (
          <button className="button" disabled={control.isPending} onClick={() => control.mutate("pause")}>
            <Pause size={16} />
            Pause future work
          </button>
        ) : ready ? (
          <button
            className="button primary"
            disabled={control.isPending}
            onClick={() => control.mutate(paused ? "resume" : "activate")}
          >
            <Play size={16} />
            {paused ? "Resume JobRovo" : "Activate JobRovo"}
          </button>
        ) : null}
        <Link className="text-link" href="/agent">
          View agent activity <ArrowRight size={15} />
        </Link>
        {(active || paused) && (
          <button
            className="button danger"
            disabled={control.isPending}
            onClick={() => {
              if (confirmStop()) control.mutate("emergency-stop");
            }}
          >
            Emergency stop
          </button>
        )}
      </div>
    </section>
  );
}

function Decisions() {
  const inbox = useActionRequired();
  const items = inbox.isSuccess && !inbox.isPaused && !inbox.isStale ? inbox.data : undefined;
  return (
    <Panel
      title={"Decisions" + (items ? " · " + items.length : "")}
      action={
        <Link className="text-link" href="/actions">
          View all decisions <ArrowRight size={15} />
        </Link>
      }
    >
      {!items ? (
        inbox.error ? (
          <ErrorMessage error={inbox.error} />
        ) : inbox.isPending && !inbox.isPaused ? (
          <Loading />
        ) : (
          <p role="status">Decisions unavailable. Waiting for an update.</p>
        )
      ) : items.length === 0 ? (
        <div className="all-clear">
          <CheckCircle2 size={19} />
          You’re all caught up. JobRovo will let you know when your input is needed.
        </div>
      ) : (
        <ul className="decision-preview">
          {items
            .slice()
            .sort((a, b) => Number(b.state === "submission_uncertain") - Number(a.state === "submission_uncertain"))
            .slice(0, 3)
            .map((item) => (
              <li key={item.key ?? item.id}>
                <div>
                  <strong>
                    {item.title ?? "Application"}
                    {item.employer && " · " + item.employer}
                  </strong>
                  <p>{item.reason}</p>
                </div>
                <Link href={item.key ? "/actions?decision="+item.key : item.href} className="button" aria-label={"Review " + (item.title ?? "application")}>
                  Review <ArrowRight size={15} />
                </Link>
              </li>
            ))}
        </ul>
      )}
    </Panel>
  );
}

const metrics = {
  discovered: ["New vacancies", "Discovered a vacancy", Search],
  qualified: ["Qualified", "Met the match and eligibility requirements", Sparkles],
  prepared: ["Prepared", "Prepared an application", FileCheck2],
  submitted: ["Confirmed submissions", "Confirmed submission", Send],
  interviews: ["Interview invitations", "Received an interview invitation", CalendarDays],
} as const;
type Kind = keyof typeof metrics;
type Outcomes = {
  timezone: string;
  end: string;
  counts: Record<Kind, number>;
  activity: { kind: Kind; at: string; job: string; title: string; employer: string }[];
};

function Strategy({ data }: { data: Data }) {
  const countries = useQuery({
    queryKey: ["/geography/countries"],
    queryFn: () => api<{ code: string; name: string }[]>("/geography/countries"),
    staleTime: 3600000,
  });
  const { jobs, locations, effective } = data;
  const places = locations.targets.map((t) =>
    [
      countries.data?.find((c) => c.code === t.country)?.name ?? t.country,
      t.nationwide ? "Nationwide" : t.cities.map((c) => c.name + " (" + c.radius_km + " km)").join(", "),
    ].join(" · "),
  );
  const rules = jobs.rules.filter((r) => ["mandatory", "excluded"].includes(r.policy));
  return (
    <Panel
      title="Search strategy"
      action={
        <Link href={strategy} className="text-link">
          Edit search strategy <ArrowRight size={14} />
        </Link>
      }
    >
      <dl className="strategy">
        <dt>
          <BriefcaseBusiness size={15} /> Target roles
        </dt>
        <dd>{jobs.roles.join(", ") || "Unspecified"}</dd>
        <dt>
          <MapPin size={15} /> Search area
        </dt>
        <dd>{places.join(" / ") || "Unspecified"}</dd>
        <dt>Preferred</dt>
        <dd>
          {[
            ...jobs.arrangements,
            ...jobs.employment_types,
            ...jobs.language_preferences,
            ...jobs.locations,
            ...jobs.countries,
          ].join(" · ") || "Flexible"}
        </dd>
        <dt>Minimum match</dt>
        <dd>
          {data.minimum == null ? "Unspecified" : data.minimum + "%"} · Mandatory language and eligibility checks
          also apply.
        </dd>
        {jobs.minimum_salary != null && (
          <>
            <dt>Salary minimum</dt>
            <dd>
              {jobs.minimum_salary} {jobs.currency} {jobs.salary_basis} per {jobs.salary_period} ·{" "}
              {rules.some((r) => ["salary", "minimum_salary"].includes(r.field) && r.policy === "mandatory")
                ? "Required"
                : "Preferred"}
            </dd>
          </>
        )}
        <dt>Restrictions</dt>
        <dd>
          {[
            locations.work_arrangements.join(" or "),
            ...rules.map((r) => r.field + " · " + r.value + " (" + r.policy + ")"),
          ]
            .filter(Boolean)
            .join(", ") || "No additional filters selected"}
        </dd>
        <dt>Schedule</dt>
        <dd>
          {data.state === "unconfigured" ? "No plan saved" : modes[effective.mode][0] + " · " + schedule(effective)}
        </dd>
      </dl>
    </Panel>
  );
}

function Progress({ data }: { data: Data }) {
  const [days, setDays] = useState(7);
  const report = useQuery({
    queryKey: ["outcomes", days],
    queryFn: () => api<Outcomes>("/agent/outcomes?days=" + days),
    staleTime: 120000,
    refetchInterval: 90000,
  });
  const result = report.isSuccess && !report.isPaused ? report.data : undefined;
  return (
    <>
      <Panel
        title="Search progress"
        action={
          <select
            className="period"
            aria-label="Reporting period"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <option value={1}>Today</option>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
          </select>
        }
      >
        {result ? (
          <>
            <dl className="outcomes">
              {(Object.keys(metrics) as Kind[]).map((k) => {
                const [label, , Icon] = metrics[k];
                return (
                  <div key={k}>
                    <dt>
                      <Icon size={17} />
                      {label}
                    </dt>
                    <dd>{result.counts[k]}</dd>
                  </div>
                );
              })}
            </dl>
            <p className="muted">
              Through {time(result.end, result.timezone)} · {result.timezone}. Each outcome is counted separately
              when recorded.
            </p>
          </>
        ) : report.error ? (
          <ErrorMessage error={report.error} />
        ) : report.isPaused ? (
          <p>Progress unavailable offline.</p>
        ) : (
          <Loading />
        )}
      </Panel>
      <div className="home-columns">
        <Panel
          title="Recent outcomes"
          action={
            <Link className="text-link" href="/executions">
              Full history
            </Link>
          }
        >
          {!result ? (
            <p>Waiting for the selected period’s report.</p>
          ) : !result.activity.length ? (
            <p>No recorded outcomes for this period.</p>
          ) : (
            <ol className="timeline">
              {result.activity.map((item) => (
                <li key={item.job + item.at + item.kind}>
                  <time dateTime={item.at}>{time(item.at, result.timezone)}</time>
                  <strong>{metrics[item.kind][1]}</strong>
                  <Link className="text-link" href={"/jobs/" + item.job}>
                    {[item.title, item.employer].filter(Boolean).join(" · ") || "Open vacancy"}
                  </Link>
                </li>
              ))}
            </ol>
          )}
        </Panel>
        <Strategy data={data} />
      </div>
    </>
  );
}

export function Dashboard() {
  const { display_name } = useIdentity();
  const setup = useQuery({
    queryKey: ["/profile/setup", "home"],
    queryFn: () => api<Data>("/profile/setup/home"),
    staleTime: 30000,
    refetchInterval: 120000,
  });
  const agent = useAgent();
  const data = setup.isSuccess && !setup.isPaused ? setup.data : undefined;
  const live = agent.isSuccess && !agent.isStale && !agent.isPaused ? agent.data : undefined;
  const incomplete = data && !data.confirmed && live?.state !== "active";
  return (
    <div className="home-view">
      <Heading
        title="Home"
        description={
          "Welcome, " +
          display_name +
          ". " +
          (incomplete
            ? "Let’s get your search ready."
            : data?.jobs.roles.length
              ? "Your search · " + data.jobs.roles.slice(0, 3).join(", ")
              : "Here’s your job search at a glance.")
        }
      />
      <HomeMail />
      <ErrorMessage error={setup.error} />
      {setup.isLoading && <Loading />}
      {incomplete && (
        <section className="panel setup-next">
          <p className="eyebrow">STEP {data.step} OF 4</p>
          <h2>{steps[data.step - 1]}</h2>
          <p>
            Finish setting up JobRovo to find suitable vacancies and prepare materials for review. You decide when
            to activate.
          </p>
          <Link className="button primary" href="/setup">
            Continue setup <ArrowRight size={16} />
          </Link>
        </section>
      )}
      {incomplete && data.state === "unconfigured" && !agent.error ? null : live ? (
        <AgentStatus asOf={agent.dataUpdatedAt} agent={live} data={data} />
      ) : agent.isFetching && !agent.error ? (
        <Loading />
      ) : (
        <section className="panel">
          <h2>Agent status unavailable</h2>
          <ErrorMessage error={agent.error} />
          <p role="status">Waiting for a fresh update. Check your connection before making changes.</p>
          <button className="button" onClick={() => agent.refetch()}>
            Retry
          </button>
        </section>
      )}
      <Decisions />
      {data && (data.confirmed || live?.state === "active" || live?.state === "paused") && <Progress data={data} />}
    </div>
  );
}
