"use client";

import { useMutation, useQuery, useQueryClient, useIsMutating } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, ChevronDown, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Facts, MasterCv, RunFeedback, sections, useRun } from "./candidate";
import { DocumentLibrary } from "./document-library";
import { LocationPreferences, type Geography, type Registry } from "./integrations";
import { useIdentity } from "./shell";
import { ErrorMessage, Feedback, Heading, Loading, SectionPanel, StatusBadge } from "./ui";

const path = "/profile/setup";
const titles = ["Your profile", "Career goals", "Automation", "Review and activate"];
const descriptions = [
  "Start with a CV or enter your details yourself. You decide which facts to verify.",
  "Tell JobRovo what a good opportunity looks like, then review your search preferences.",
  "Choose how much to delegate. You stay in charge of every application.",
  "Check what you’ve saved. Completing setup and activating your agent are separate decisions.",
];
export const lists = {
  roles: "Target roles",
  alternative_roles: "Alternative roles",
  seniority: "Seniority",
  arrangements: "Preferred work arrangements",
  employment_types: "Employment types",
  language_preferences: "Preferred languages",
  industries: "Industries",
  employer_types: "Company types",
  employers: "Preferred employers",
  countries: "Preferred countries",
  locations: "Preferred cities",
};
type Jobs = Record<keyof typeof lists, string[]> & {
  rules: { field: string; value: string; policy: string }[];
  minimum_salary: number | null;
  currency: string | null;
  salary_period: string;
  salary_basis: string;
  unknown_salary: string;
  open_to_all_industries: boolean;
};
type Mode = "assessment" | "preparation";
type Policy = {
  mode: string;
  document_limit: number;
  new_vacancy_limit: number;
  assessment_limit: number;
  weekdays: number[];
  timezone: string;
  from_time: string;
  until_time: string;
  discovery_minutes: number;
};
export type Data = {
  revision: string;
  review: string;
  step: number;
  completed: number[];
  confirmed: boolean;
  instructions: string;
  jobs: Jobs;
  locations: Geography;
  minimum: number | null;
  policy: Policy;
  effective: Policy;
  consent: boolean;
  state: string;
  modes: Mode[];
  upload_mb: number;
  notifications: boolean;
  groups: Record<string, { pending: number; verified: Record<string, string | boolean | null>[] }>;
  profile: {
    checks: Record<string, boolean>;
    verified_count: number;
    pending_count: number;
    reconfirmation_count: number;
    active_cv: string | null;
    ready_for_assessment: boolean;
    cv_analysis?: {status:string} | null;
  };
  issues: { message: string; severity: string }[];
};
export type Draft = Partial<Pick<Data, "jobs" | "locations" | "instructions" | "minimum" | "consent">> & {
  weekdays?: number[];
  from_time?: string;
  until_time?: string;
  mode?: Mode;
  document_limit?: number;
};
type Change = (patch: Draft) => void;

function useRead<T>(url: string) {
  return useQuery({ queryKey: [url], queryFn: () => api<T>(url) });
}

function FactGroup({ section, data }: { section: keyof typeof sections; data: Data }) {
  const group = data.groups[section];
  const [opened, open] = useState(false);
  return (
    <details className="setup-group" onToggle={(event) => event.currentTarget.open && open(true)}>
      <summary>
        {sections[section]}{" "}
        <span>
          {group?.pending
            ? `${group.pending} to review`
            : group?.verified.length
              ? `${group.verified.length} verified`
              : "Add details"}
        </span>
        <ChevronDown size={16} />
      </summary>
      {opened && <Facts section={section} />}
    </details>
  );
}

function ProfileStep({ data }: { data: Data }) {
  const p = data.profile;
  const incompleteAnalysis = p.cv_analysis && p.cv_analysis.status !== "succeeded";
  const missing = [
    !p.checks.personal_details && "your name in Personal Details",
    !p.checks.professional_history && "a skill or professional entry",
    !p.checks.languages && "a language",
    incompleteAnalysis && "complete your CV analysis",
  ].filter(Boolean);
  return (
    <>
      <MasterCv limit={data.upload_mb} />
      <details className="panel setup-more">
        <summary>Certificates, references and other documents · Optional</summary>
        <p>Up to {data.upload_mb} MB per file. Open each document to process and review its evidence.</p>
        <DocumentLibrary onboarding />
      </details>
      <SectionPanel title="Review your information">
        <p role="status">
          {p.verified_count} verified · {p.pending_count} pending · {p.reconfirmation_count} to reconfirm
        </p>
        {!missing.length && !p.pending_count && !p.reconfirmation_count && <p>Confirmed profile</p>}
        {missing.length > 0 && !p.pending_count && <p>Still needed · {missing.join(", ")}.</p>}
        <p>
          Add your country of residence under Personal Details. Check suggestions and any changes to supporting
          evidence before continuing.
        </p>
        {(
          [
            "personal",
            "employment",
            "skills",
            "languages",
            "work-authorization",
            "education",
            "certifications",
            "projects",
            "achievements",
            "screening-answers",
          ] as const
        ).filter(section => ["personal","employment","skills","languages"].includes(section) || !!data.groups[section]).map((section) => (
          <FactGroup key={section} data={data} section={section} />
        ))}
        <details className="setup-more"><summary>Add information manually</summary>
          {(["work-authorization","education","certifications","projects","achievements","screening-answers"] as const)
            .filter(section => !data.groups[section]).map(section => <FactGroup key={section} data={data} section={section} />)}
        </details>
        <p className="muted">
          For work authorization, specify the employment country and whether you need sponsorship. An unknown status
          or language level cannot prove eligibility. Living in Germany does not establish either.
        </p>
        {!p.active_cv && (
          <p className="muted">A master CV is needed for document preparation. You can still search without one.</p>
        )}
      </SectionPanel>
    </>
  );
}

export const listKeys = Object.keys(lists) as (keyof typeof lists)[];
export function Goals({
  data,
  draft,
  change,
  adjustment = false,
}: {
  data: Data;
  draft: Draft;
  change: Change;
  adjustment?: boolean;
}) {
  const { csrf } = useIdentity();
  const jobs = draft.jobs ?? data.jobs;
  const [instruction, setInstruction] = useState("");
  const text = adjustment ? instruction : (draft.instructions ?? data.instructions);
  const interpret = useMutation({
    mutationFn: (instructions: string) =>
      api<{ id: string }>("/preferences/interpret", {
        method: "POST",
        headers: { "x-csrf-token": csrf },
        body: JSON.stringify({ consent: true, draft: instructions }),
      }),
  });
  const run = useRun(interpret.data?.id ?? null);
  const proposal = run.data?.result?.proposal as Jobs | undefined;
  const busy =
    interpret.isPending ||
    (!!interpret.data && !run.error && (!run.data || ["queued", "running"].includes(run.data.status)));
  const edit = (value: Partial<Jobs>) => change({ jobs: { ...jobs, ...value } });
  const field = (key: keyof typeof lists) => (
    <label key={key}>
      {lists[key]}
      <input
        required={key === "roles"}
        value={jobs[key].join(",")}
        onChange={(event) => edit({ [key]: event.target.value.split(",") })}
      />
    </label>
  );
  const salaryRule = (rule: Jobs["rules"][number]) =>
    ["salary", "minimum_salary"].includes(rule.field) && rule.policy === "mandatory";
  return (
    <>
      <SectionPanel title="What are you looking for?">
        <label>
          Describe your ideal role
          <textarea
            value={text}
            rows={4}
            maxLength={12000}
            placeholder="Business analyst in Berlin, preferably hybrid and English-speaking. I’m looking for €45,000 gross a year."
            onChange={(event) =>
              adjustment ? setInstruction(event.target.value) : change({ instructions: event.target.value })
            }
          />
        </label>
        <p className="muted">
          Optional. Send your instructions and saved job preferences to your selected AI service for a suggestion, or
          fill in the fields below yourself.
        </p>
        <button className="button" disabled={!text.trim() || busy} onClick={() => interpret.mutate(text)}>
          <Sparkles size={16} />
          {busy ? "Interpreting…" : "Send to AI for suggestions"}
        </button>
        <Feedback error={interpret.error ?? run.error} />
        <RunFeedback run={run.data} />
        {(interpret.error || run.error || run.data?.status === "failed") && (
          <p>Keep your instructions and continue manually, or try again.</p>
        )}
        {proposal && (
          <div className="setup-proposal">
            <h3>Suggested strategy</h3>
            {adjustment && (
              <p>
                Compare the current draft with each suggestion. Copy only changes you want, then save below.
                Unlisted requests need manual configuration.
              </p>
            )}
            {listKeys.map((key) =>
              proposal[key]?.length ? (
                <p key={key}>
                  {lists[key]} · {adjustment && <>{jobs[key].join(", ") || "Unspecified"} → </>}
                  {proposal[key].join(", ")}
                  {adjustment && (
                    <button
                      className="button"
                      disabled={text !== interpret.variables}
                      onClick={() => edit({ [key]: proposal[key] })}
                    >
                      Use {lists[key].toLowerCase()}
                    </button>
                  )}
                </p>
              ) : null,
            )}
            {proposal.minimum_salary != null && (
              <p>
                Salary ·{" "}
                {adjustment && (
                  <>
                    {jobs.minimum_salary != null
                      ? [jobs.minimum_salary, jobs.currency, jobs.salary_basis, jobs.salary_period].join(" ")
                      : "Unspecified"}{" "}
                    →{" "}
                  </>
                )}
                {proposal.minimum_salary} {proposal.currency} {proposal.salary_basis} per {proposal.salary_period}
                {adjustment &&
                  (jobs.rules.some(salaryRule) ? (
                    " · Mandatory minimum. Edit manually below."
                  ) : (
                    <button
                      className="button"
                      disabled={text !== interpret.variables}
                      onClick={() =>
                        edit({
                          minimum_salary: proposal.minimum_salary,
                          currency: proposal.currency,
                          salary_basis: proposal.salary_basis,
                          salary_period: proposal.salary_period,
                        })
                      }
                    >
                      Use salary
                    </button>
                  ))}
              </p>
            )}
            {run.data?.result?.ambiguities?.map((message, i) => (
              <p key={i}>Please clarify · {message}</p>
            ))}
            {run.data?.result?.changed_confirmed_fields?.length ? (
              <p>
                Check changes to{" "}
                {run.data.result.changed_confirmed_fields.map((k) => k.replaceAll("_", " ")).join(", ")}.
              </p>
            ) : null}
            {proposal.rules?.map((rule, i) => (
              <p key={i} className={["mandatory", "excluded"].includes(rule.policy) ? "notice" : ""}>
                Review manually · {rule.field.replaceAll("_", " ")} {rule.value} ({rule.policy})
                {adjustment &&
                  ["employment_type", "work_arrangement", "employer"].includes(rule.field) &&
                  ["mandatory", "excluded"].includes(rule.policy) &&
                  !jobs.rules.some((r) => r.field === rule.field && r.value === rule.value) && (
                    <button
                      className="button"
                      disabled={text !== interpret.variables}
                      onClick={() => edit({ rules: [...jobs.rules, rule] })}
                    >
                      Add restriction to draft
                    </button>
                  )}
              </p>
            ))}
            {adjustment ? (
              <>
                {run.data?.result?.professional_threshold != null && (
                  <p>
                    Minimum match · {draft.minimum ?? data.minimum ?? "Unset"} →{" "}
                    {run.data.result.professional_threshold}%
                    <button
                      className="button"
                      disabled={text !== interpret.variables}
                      onClick={() => change({ minimum: run.data?.result?.professional_threshold })}
                    >
                      Use threshold
                    </button>
                  </p>
                )}
                {run.data?.result?.daily_document_limit != null && (
                  <p>
                    Daily document preparations · {draft.document_limit ?? data.policy.document_limit} →{" "}
                    {run.data.result.daily_document_limit}
                    {data.state !== "active" &&
                    data.policy.mode === "preparation" &&
                    data.state !== "unconfigured" ? (
                      <button
                        className="button"
                        disabled={text !== interpret.variables}
                        onClick={() => change({ document_limit: run.data?.result?.daily_document_limit })}
                      >
                        Use document limit
                      </button>
                    ) : (
                      " · Requires a paused or stopped preparation plan. Manage in Automation plan."
                    )}
                  </p>
                )}
                <p>
                  Confirm geographic and mandatory filters separately. Your instruction cannot authorize submissions
                  or messages.
                </p>
                <button className="button" onClick={() => interpret.reset()}>
                  Dismiss suggestions
                </button>
              </>
            ) : (
              <>
                <p>
                  Only listed preferences and salary can be copied. Confirm locations and mandatory filters
                  separately. Other instructions need manual review.
                </p>
                <button
                  className="button"
                  disabled={text !== interpret.variables}
                  onClick={() =>
                    edit({
                      ...Object.fromEntries(
                        listKeys.filter((k) => proposal[k]?.length).map((k) => [k, proposal[k]]),
                      ),
                      ...(proposal.minimum_salary != null && !jobs.rules.some(salaryRule)
                        ? {
                            minimum_salary: proposal.minimum_salary,
                            currency: proposal.currency,
                            salary_basis: proposal.salary_basis,
                            salary_period: proposal.salary_period,
                          }
                        : {}),
                    })
                  }
                >
                  Copy preferences for review
                </button>
              </>
            )}
          </div>
        )}
      </SectionPanel>
      <SectionPanel title="Review your preferences">
        <p>Separate choices with commas. These guide your search. Only explicit filters restrict eligibility.</p>
        <div className="field-grid">
          {field("roles")}
          {field("arrangements")}
          {field("employment_types")}
          {field("language_preferences")}
        </div>
        {adjustment && jobs.rules.some((r) => ["mandatory", "excluded"].includes(r.policy)) && (
          <div className="setup-proposal">
            <h3>Mandatory restrictions</h3>
            <p>Exact values only. Unspecified vacancy details may require review.</p>
            {jobs.rules.map((r, i) =>
              ["mandatory", "excluded"].includes(r.policy) ? (
                <p key={i}>
                  {r.field.replaceAll("_", " ")} · {r.value} ({r.policy})
                  <button
                    className="button"
                    onClick={() => edit({ rules: jobs.rules.filter((_, index) => index !== i) })}
                  >
                    Remove restriction
                  </button>
                </p>
              ) : null,
            )}
          </div>
        )}
        <details className="setup-more">
          <summary>Additional preferences</summary>
          <div className="field-grid">
            {listKeys
              .filter((k) => !["roles", "arrangements", "employment_types", "language_preferences"].includes(k))
              .map(field)}
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={jobs.open_to_all_industries}
              onChange={(e) => edit({ open_to_all_industries: e.target.checked })}
            />
            Open to all industries
          </label>
        </details>
        <details className="setup-more" open={jobs.minimum_salary != null || undefined}>
          <summary>Salary expectations</summary>
          <div className="field-grid">
            <label>
              Minimum salary
              <input
                type="number"
                step="any"
                min={0}
                value={jobs.minimum_salary ?? ""}
                onChange={(e) => edit({ minimum_salary: e.target.value ? Number(e.target.value) : null })}
              />
            </label>
            <label>
              Currency
              <input
                placeholder="EUR"
                maxLength={3}
                pattern="[A-Z]{3}"
                value={jobs.currency ?? ""}
                onChange={(e) => edit({ currency: e.target.value.toUpperCase() || null })}
              />
            </label>
            <label>
              Period
              <select value={jobs.salary_period} onChange={(e) => edit({ salary_period: e.target.value })}>
                {["hour", "month", "year"].map((period) => (
                  <option key={period}>{period}</option>
                ))}
              </select>
            </label>
            <label>
              Basis
              <select value={jobs.salary_basis} onChange={(e) => edit({ salary_basis: e.target.value })}>
                <option>gross</option>
                <option>net</option>
              </select>
            </label>
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={jobs.rules.some(salaryRule)}
              onChange={(e) =>
                edit({
                  rules: e.target.checked
                    ? [...jobs.rules, { field: "salary", value: "minimum", policy: "mandatory" }]
                    : jobs.rules.filter((rule) => !salaryRule(rule)),
                })
              }
            />
            Require this minimum when assessing vacancies
          </label>
          {jobs.rules.some(salaryRule) && (
            <label>
              When salary is unknown
              <select value={jobs.unknown_salary} onChange={(e) => edit({ unknown_salary: e.target.value })}>
                <option value="review">Review</option>
                <option value="fail">Exclude</option>
                {jobs.unknown_salary === "pass" && (
                  <option value="pass">Existing setting (review if uncertain)</option>
                )}
              </select>
            </label>
          )}
        </details>
        <p>
          Unlisted instructions are context, not guaranteed filters. Manage detailed rules in{" "}
          <Link className="text-link" href="/settings?tab=job-preferences">
            Job preferences
          </Link>
          .
        </p>
      </SectionPanel>
      <LocationPreferences
        selected={draft.locations ?? data.locations}
        onChange={(locations) => change({ locations })}
      />
      <SectionPanel title="Professional match">
        <label>
          Minimum match (%)
          <input
            type="number"
            min={0}
            max={100}
            required
            value={draft.minimum === undefined ? (data.minimum ?? 75) : (draft.minimum ?? "")}
            onChange={(e) => change({ minimum: e.target.value ? Number(e.target.value) : null })}
          />
        </label>
        <p>
          A higher score narrows your options. A lower score broadens them. Mandatory language and eligibility
          requirements always apply separately.
        </p>
      </SectionPanel>
    </>
  );
}

export const choices = {
  assessment: ["Find jobs for me", "Discover and assess vacancies. I’ll prepare and send applications myself."],
  preparation: [
    "Prepare applications for me",
    "Discover and assess vacancies, then prepare documents for eligible jobs. I’ll review them and handle submission.",
  ],
};
export function selection(data: Data, draft: Draft) {
  return (
    draft.mode ??
    (data.state === "unconfigured" ? data.modes.at(-1) : data.modes.find((mode) => mode === data.policy.mode))
  );
}
export function schedule(p: Policy) {
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  return `${p.weekdays.length === 7 ? "Every day" : p.weekdays.map((day) => days[day]).join(", ")} · ${p.from_time.slice(0, 5)}–${p.until_time.slice(0, 5)} · ${p.timezone}`;
}
export function Automation({ data, draft, change }: { data: Data; draft: Draft; change: Change }) {
  const mode = selection(data, draft);
  const locked = data.state === "active" || data.policy.mode === "authorized";
  return (
    <>
      <SectionPanel title="How can JobRovo help?">
        {locked || !data.modes.length ? (
          <p>
            {locked
              ? data.state === "active"
                ? "Pause JobRovo in Agent activity before changing the plan. This keeps future work from starting during the change."
                : "Manage your existing mode in detailed Agent policy settings."
              : "These automation options are unavailable under your platform policy. You can still finish setup."}
          </p>
        ) : (
          <>
            {!mode && <p>Your current settings will be kept unless you choose a new option.</p>}
            <fieldset className="setup-options">
              <legend className="sr-only">Automation choice</legend>
              {data.modes.map((key) => (
                <label key={key}>
                  <input type="radio" name="mode" checked={key === mode} onChange={() => change({ mode: key })} />
                  <span>
                    <strong>{choices[key][0]}</strong>
                    {key === "preparation" && data.state === "unconfigured" && (
                      <StatusBadge tone="info">Suggested</StatusBadge>
                    )}
                    <small>{choices[key][1]}</small>
                  </span>
                </label>
              ))}
            </fieldset>
            {mode === "preparation" && (
              <label>
                Maximum daily document preparations
                <input
                  type="number"
                  min={1}
                  max={150}
                  required
                  value={draft.document_limit ?? data.policy.document_limit}
                  onChange={(e) => change({ document_limit: Number(e.target.value) })}
                />
              </label>
            )}
            <label className="check">
              <input
                type="checkbox"
                checked={draft.consent ?? data.consent}
                onChange={(e) => change({ consent: e.target.checked })}
              />
              I allow JobRovo to send job descriptions and relevant verified profile details to your selected AI
              service for matching.
            </label>
            <p className="muted">
              Required for activation. You may decide later. Turning consent off also disables automatic AI
              assessment.
            </p>
          </>
        )}
        <p>Autopilot is unavailable. JobRovo cannot automatically apply or contact recruiters through setup.</p>
      </SectionPanel>
      <SectionPanel title="Search schedule">
        <p>{schedule(data.policy)}</p>
        <p>
          Search every {data.policy.discovery_minutes} minutes during operating hours. Up to{" "}
          {data.effective.new_vacancy_limit} new jobs and {data.effective.assessment_limit} assessments a day.
        </p>
        <Link href="/settings?tab=agent-policy" className="text-link">
          Adjust schedule and advanced limits
        </Link>
      </SectionPanel>
    </>
  );
}

function Connections() {
  const registry = useRead<Registry>("/integrations");
  const gmail = useRead<{ mailboxes: unknown[] }>("/integrations/gmail");
  const telegram = useRead<{ paired: boolean; bot_name: string | null; preferences: { enabled: boolean } }>(
    "/recruitment/telegram",
  );
  const sources = registry.data?.items.filter((item) => !["mcp", "gmail"].includes(item.provider)) ?? [];
  const available = registry.data?.available
    .filter((item) => !["mcp", "gmail"].includes(item.provider))
    .map((item) => item.name);
  return (
    <SectionPanel title="Connections">
      <p>Gmail and Telegram can wait. An authorized job source is needed for discovery.</p>
      <ul className="record-list">
        <li className="phase-record">
          <Link className="text-link" href="/integrations?tab=email">
            Gmail · Read-only access
          </Link>
          <p>
            Monitor job alerts and recruitment messages.{" "}
            {gmail.isError
              ? "Status unavailable"
              : gmail.data
                ? `${gmail.data.mailboxes.length} linked mailboxes`
                : "Checking…"}
          </p>
        </li>
        <li className="phase-record">
          <Link className="text-link" href="/integrations?tab=notifications">
            Telegram · Decision alerts
          </Link>
          <p>
            {telegram.isError
              ? "Status unavailable"
              : !telegram.data
                ? "Checking…"
                : !telegram.data.bot_name
                  ? "Unavailable on this platform"
                  : telegram.data.paired
                    ? `Paired · Notifications ${telegram.data.preferences.enabled ? "on" : "off"}`
                    : "Not paired"}
          </p>
        </li>
        <li className="phase-record">
          <Link className="text-link" href="/integrations?tab=job-sources">
            Manage job sources
          </Link>
          <p>
            {registry.isError
              ? "Status unavailable"
              : !registry.data
                ? "Checking…"
                : `Available services · ${available?.join(", ") || "None listed"}`}
          </p>
          {sources.map((item) => (
            <p key={item.id}>
              {item.name} · {item.enabled ? (item.health.status?.replaceAll("_", " ") ?? "Unverified") : "Disabled"}
            </p>
          ))}
          <Link className="text-link" href="/jobs?tab=sources">
            Employer feeds and searches
          </Link>
        </li>
      </ul>
    </SectionPanel>
  );
}

function Review({ data, go }: { data: Data; go: (n: number) => void }) {
  const countries = useRead<{ code: string; name: string }[]>("/geography/countries");
  const mode = selection(data, {});
  const p = data.effective;
  const jobs = data.jobs;
  const edit = (step: number) => (
    <button className="text-link" onClick={() => go(step)}>
      Edit {titles[step - 1].toLowerCase()}
    </button>
  );
  return (
    <>
      <SectionPanel title="Your setup">
        <div className="section-row">
          <h3>{data.profile.verified_count} verified facts</h3>
          {edit(1)}
        </div>
        {Object.entries(data.groups).map(([section, group]) => (
          <p key={section}>
            <strong>{sections[section as keyof typeof sections]}</strong> ·{" "}
            {group.verified
              .map((v) =>
                [
                  v.full_name,
                  v.title,
                  v.company,
                  v.qualification,
                  v.institution,
                  v.name,
                  v.level,
                  v.country,
                  v.status,
                  v.sponsorship_required === true
                    ? "Sponsorship needed"
                    : v.sponsorship_required === false
                      ? "No sponsorship needed"
                      : null,
                ]
                  .filter(Boolean)
                  .join(" "),
              )
              .join(", ") || "Needs review"}
          </p>
        ))}
        {!data.groups["work-authorization"]?.verified.length && (
          <p>Work authorization unknown. Vacancies requiring evidence may need review.</p>
        )}
        <div className="section-row">
          <h3>Match threshold · {data.minimum ?? "Unset"}%</h3>
          {edit(2)}
        </div>
        {listKeys.map((k) =>
          jobs[k].length ? (
            <p key={k}>
              {lists[k]} · {jobs[k].join(", ")}
            </p>
          ) : null,
        )}
        <p>
          Search areas ·{" "}
          {data.locations.targets
            .map((t) =>
              [
                countries.data?.find((c) => c.code === t.country)?.name ?? t.country,
                t.nationwide ? "Nationwide" : t.cities.map((c) => `${c.name} (${c.radius_km} km)`).join(", "),
              ].join(" · "),
            )
            .join(" / ") || "No geographic filter"}
        </p>
        <p>Relocation · {data.locations.willing_to_relocate ? "Open to relocation" : "Not selected"}</p>
        <p>Required arrangements · {data.locations.work_arrangements.join(", ") || "Flexible"}</p>
        {jobs.minimum_salary != null && (
          <p>
            Minimum salary · {jobs.minimum_salary} {jobs.currency} {jobs.salary_basis} per {jobs.salary_period}
          </p>
        )}
        {jobs.rules.map((r, i) => (
          <p key={i}>
            {r.field} · {r.value} ({r.policy})
          </p>
        ))}
        <p>Mandatory employer language requirements are checked independently.</p>
        <div className="section-row">
          <h3>{mode ? choices[mode][0] : "Existing automation settings"}</h3>
          {edit(3)}
        </div>
        <p>{mode ? choices[mode][1] : "Use Settings to review your current policy."}</p>
        <p>
          {schedule(p)} · Every {p.discovery_minutes} minutes
        </p>
        <p>
          Daily limits · {p.new_vacancy_limit} new vacancies · {p.assessment_limit} assessments
          {mode === "preparation" && ` · ${p.document_limit} document preparations`}
        </p>
        <p>
          Matching consent {data.consent ? "granted" : "not granted"} · Workspace notifications{" "}
          {data.notifications ? "on" : "off"}
        </p>
      </SectionPanel>
      <SectionPanel title="Activation readiness">
        <StatusBadge tone={data.profile.ready_for_assessment ? "good" : "warn"}>
          {data.profile.ready_for_assessment ? "Profile ready" : "Review required"}
        </StatusBadge>
        {!data.issues.length && mode && <p>All activation checks passed.</p>}
        {!mode && data.modes.length > 0 && (
          <p>
            Review your existing agent in{" "}
            <Link className="text-link" href="/settings?tab=agent-policy">
              Agent policy
            </Link>
            . Setup cannot activate this mode.
          </p>
        )}
        {data.issues.map((issue) => {
          const platform = /platform|workspace|scheduled|isolated/i.test(issue.message);
          const source = issue.message.includes("discovery source");
          const step = issue.message.includes("consent") ? 3 : issue.message.includes("geographic") ? 2 : 1;
          return (
            <div key={issue.message} className="section-row">
              <p>
                <strong>
                  {issue.severity !== "blocking"
                    ? "Optional"
                    : platform
                      ? "Contact your administrator"
                      : "Required"}
                </strong>{" "}
                · {issue.message}
              </p>
              {!platform &&
                (source ? (
                  <Link className="text-link" href="/integrations?tab=job-sources">
                    Choose a source
                  </Link>
                ) : (
                  edit(step)
                ))}
            </div>
          );
        })}
        {!data.modes.length && <p>Automation is unavailable on this platform.</p>}
        {!data.confirmed && (
          <p>You may finish setup while services are unavailable. This will not start the agent.</p>
        )}
        {data.confirmed && (
          <p role="status">
            Setup complete. {data.state === "active" ? "Your agent is active." : "Your agent is not active."}
          </p>
        )}
      </SectionPanel>
      <Connections />
    </>
  );
}

export function GuidedSetup() {
  const setup = useQuery({
    queryKey: [path],
    queryFn: () => api<Data>(path),
    staleTime: 0,
    refetchOnWindowFocus: false,
  });
  return setup.data ? (
    <Wizard data={setup.data} />
  ) : setup.error ? (
    <ErrorMessage error={setup.error} />
  ) : (
    <Loading />
  );
}

function Wizard({ data }: { data: Data }) {
  const router = useRouter();
  const client = useQueryClient();
  const { csrf } = useIdentity();
  const [draft, setDraft] = useState<Draft>({});
  const [revision, setRevision] = useState<string>();
  const [warning, warn] = useState("");
  const heading = useRef<HTMLDivElement>(null);
  const busy = useIsMutating() > 0;
  // A background fact refresh can change the inferred legacy position. Only a
  // successful step save may advance the open wizard.
  const [step, setStep] = useState(data.step);
  const dirty = Object.keys(draft).length > 0;
  useEffect(() => {
    if (!dirty) return;
    function protect(e: BeforeUnloadEvent) {
      e.preventDefault();
    }
    function guard(e: MouseEvent) {
      if (
        e.target instanceof Element &&
        e.target.closest("a[href]") &&
        !confirm("Leave without saving these changes?")
      ) {
        e.preventDefault();
        e.stopPropagation();
      }
    }
    window.addEventListener("beforeunload", protect);
    document.addEventListener("click", guard, true);
    return () => {
      window.removeEventListener("beforeunload", protect);
      document.removeEventListener("click", guard, true);
    };
  }, [dirty]);
  const save = useMutation({
    mutationFn: (body: object) =>
      api<Data>(path, { method: "PUT", headers: { "x-csrf-token": csrf }, body: JSON.stringify(body) }),
    onSuccess: async (result) => {
      setStep(result.step);
      client.setQueryData([path], result);
      setDraft({});
      setRevision(undefined);
      await client.invalidateQueries({
        predicate: (q) => q.queryKey[0] !== path || q.queryKey.length > 1,
        refetchType: "none",
      });
      heading.current?.focus();
      window.scrollTo(0, 0);
    },
  });
  const activate = useMutation({
    mutationFn: async () => {
      const result = await api<{ state: string }>(path + "/activate", {
        method: "POST",
        headers: { "x-csrf-token": csrf },
        body: JSON.stringify({ review: data.review }),
      });
      if (result.state !== "active")
        throw new Error("Activation was not confirmed. Check your agent before retrying.");
      client.setQueryData(["agent"], result);
      await client.invalidateQueries({ queryKey: [path] });
      router.push("/");
    },
  });
  function change(patch: Draft) {
    warn("");
    setRevision(revision ?? data.revision);
    setDraft((old) => ({ ...old, ...patch }));
  }
  function move(next: number, complete = false, exit = false) {
    if (busy) return;
    warn("");
    if (document.querySelector(".guided form[data-unsaved]")) {
      warn("Save or discard your edited facts and upload selected files before leaving.");
      return;
    }
    if (complete && step === 1 && data.profile.cv_analysis && data.profile.cv_analysis.status !== "succeeded") {
      warn("Finish your CV analysis and review your information before continuing.");
      return;
    }
    if (complete && step === 1 && (data.profile.pending_count || data.profile.reconfirmation_count)) {
      warn("Review pending suggestions and reconfirm changed evidence before continuing.");
      return;
    }
    if (!complete && !exit && dirty && !confirm("Discard your unsaved changes?")) return;
    const body: Draft = complete || exit ? { ...draft } : {};
    if (step === 2 && (complete || (exit && dirty))) {
      if (body.jobs) {
        const jobs = { ...body.jobs };
        for (const key of listKeys) jobs[key] = jobs[key].map((item) => item.trim()).filter(Boolean);
        if (
          jobs.rules.some((r) => r.policy === "mandatory" && ["salary", "minimum_salary"].includes(r.field)) &&
          (jobs.minimum_salary === null || !jobs.currency)
        ) {
          warn("Enter a minimum salary and currency or turn off the mandatory minimum.");
          return;
        }
        body.jobs = jobs;
      }
      if (complete && !(body.jobs ?? data.jobs).roles.length) {
        warn("Enter at least one target role.");
        return;
      }
      if (complete && body.minimum === undefined) body.minimum = data.minimum ?? 75;
      if (body.minimum === null) {
        warn("Enter a professional match threshold.");
        return;
      }
    }
    if (complete && (step === 2 || step === 3)) {
      const invalid = document.querySelector<HTMLInputElement>(".setup-body input:invalid");
      if (invalid) {
        invalid.closest("details")?.setAttribute("open", "");
        invalid.reportValidity();
        return;
      }
    }
    if (step === 3 && complete && data.state === "unconfigured") body.mode = selection(data, draft);
    if (step === 3 && body.document_limit !== undefined) {
      body.mode = selection(data, draft);
      if (body.mode !== "preparation") delete body.document_limit;
    }
    save.mutate(
      {
        revision: revision ?? data.revision,
        step: next,
        ...body,
        ...(complete ? { complete: step } : {}),
        ...(step === 4 && complete ? { review: data.review } : {}),
      },
      {
        onSuccess: () => {
          if (exit) router.push("/");
        },
      },
    );
  }
  const canFinish = [1, 2, 3].every((n) => data.completed.includes(n)) && data.profile.ready_for_assessment;
  const canActivate =
    data.confirmed &&
    ["stopped", "paused"].includes(data.state) &&
    selection(data, {}) &&
    !data.issues.some((i) => i.severity === "blocking");
  return (
    <div className="guided">
      <div tabIndex={-1} ref={heading}>
        <nav className="setup-progress" aria-label="Setup progress">
          {titles.map((title, i) => (
            <button
              key={title}
              aria-current={step === i + 1 ? "step" : undefined}
              disabled={busy || step === i + 1 || (i + 1 > step && !data.completed.includes(i))}
              onClick={() => move(i + 1)}
            >
              <span>{data.completed.includes(i + 1) ? <Check size={16} /> : i + 1}</span>
              {title}
            </button>
          ))}
        </nav>
        <p className="eyebrow">STEP {step} OF 4</p>
        <Heading title={titles[step - 1]} description={descriptions[step - 1]} />
      </div>
      <fieldset className="setup-body" disabled={save.isPending || activate.isPending}>
        {step === 1 && <ProfileStep data={data} />}
        {step === 2 && <Goals data={data} draft={draft} change={change} />}
        {step === 3 && <Automation data={data} draft={draft} change={change} />}
        {step === 4 && <Review data={data} go={move} />}
      </fieldset>
      <footer className="setup-footer">
        <ErrorMessage error={save.error ?? activate.error} />
        {warning && (
          <p role="alert" className="notice error">
            {warning}
          </p>
        )}
        <div className="phase-actions">
          {step > 1 && (
            <button className="button" disabled={busy} onClick={() => move(step - 1)}>
              <ArrowLeft size={16} /> Back
            </button>
          )}
          <button className="button" disabled={busy} onClick={() => move(step, false, true)}>
            Save and exit
          </button>
          <span role="status">
            {save.isPending
              ? "Saving…"
              : save.error
                ? "Save failed"
                : dirty
                  ? "Unsaved changes"
                  : save.isSuccess
                    ? "Saved"
                    : ""}
          </span>
          {step < 4 && (
            <button className="button primary" disabled={busy} onClick={() => move(step + 1, true)}>
              Continue <ArrowRight size={16} />
            </button>
          )}
          {step === 4 && !data.confirmed && (
            <button className="button primary" disabled={busy || !canFinish} onClick={() => move(4, true)}>
              Complete setup
            </button>
          )}
          {step === 4 && canActivate && (
            <button className="button primary" disabled={busy} onClick={() => activate.mutate()}>
              Activate JobRovo
            </button>
          )}
          {step === 4 && data.confirmed && !canActivate && (
            <Link className="button primary" href="/">
              Return home
            </Link>
          )}
        </div>
      </footer>
    </div>
  );
}
