"use client";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { ErrorMessage, Loading } from "./ui";

const numbers = [
  ["daily", "Searches per day", 1, 30],
  ["daily_usd", "Daily search budget (USD)", 0.01, 10],
  ["attempts", "Attempts per vacancy", 1, 3],
  ["batch", "Vacancies per recovery batch", 1, 5],
  ["results", "Results to review", 1, 10],
  ["pages", "Pages per vacancy", 1, 5],
  ["cache_hours", "Reuse search results (hours)", 1, 24],
] as const;
const sources = [
  ["employer_sites", "Approved employer sites"],
  ["ats", "Approved recruiting platforms"],
  ["browser", "Allow private, read-only rendering for approved pages"],
] as const;
type Preferences = { model: string; enabled: boolean } & Record<
  (typeof numbers)[number][0],
  number
> &
  Record<(typeof sources)[number][0], boolean>;
type Status = {
  preferences: Preferences;
  message: string;
  models: string[];
  verified: boolean;
  requests: number;
  estimated_usd: number;
  reservation: number | null;
  since: string | null;
};
const path = "/vacancy-search";
export function VacancySearch({ advanced = false }: { advanced?: boolean }) {
  const result = useQuery({
    queryKey: [path],
    queryFn: () => api<Status>(path),
  });
  if (!result.data)
    return result.error ? <ErrorMessage error={result.error} /> : <Loading />;
  return (
    <Controls
      key={result.data.since + ":" + result.data.models.join()}
      status={result.data}
      advanced={advanced}
    />
  );
}

function Controls({ status, advanced }: { status: Status; advanced: boolean }) {
  const { csrf } = useIdentity();
  const cache = useQueryClient();
  const [prefs, setPrefs] = useState(status.preferences);
  const save = useMutation({
    mutationFn: (enabled: boolean) =>
      api<Status>(path, {
        method: "POST",
        headers: { "x-csrf-token": csrf },
        body: JSON.stringify({
          ...(enabled ? prefs : status.preferences),
          enabled,
        }),
      }),
    onSuccess: (result) => {
      cache.setQueryData([path], result);
      void cache.invalidateQueries();
    },
  });
  const active = status.preferences.enabled;
  return (
    <section className="panel vacancy-search">
      <h2>
        <Search size={19} aria-hidden />
        Automatically find missing job descriptions{" "}
        <span className="badge neutral">
          {active ? (status.verified ? "On" : "Needs attention") : "Off"}
        </span>
      </h2>
      <p>
        Let JobRovo search approved employer sites with your OpenAI key. Only
        public job details are used. Your CV and mailbox stay out of searches.
      </p>
      <p role="status" className="muted">
        {status.message} {active && "You can turn this off at any time."}
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(true);
        }}
      >
        {advanced && (
          <>
            <div className="field-grid">
              <label>
                OpenAI search model
                <select
                  value={prefs.model}
                  onChange={(e) =>
                    setPrefs({ ...prefs, model: e.target.value })
                  }
                  required
                >
                  <option value="">Select a model</option>
                  {status.models.map((m) => (
                    <option value={m} key={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </label>
              {numbers.map(([key, label, min, max]) => (
                <label key={key}>
                  {label}
                  <input
                    type="number"
                    min={min}
                    max={max}
                    step={min === 0.01 ? min : 1}
                    value={prefs[key] || ""}
                    required
                    onChange={(e) =>
                      setPrefs({ ...prefs, [key]: Number(e.target.value) })
                    }
                  />
                </label>
              ))}
            </div>
            {sources.map(([key, label]) => (
              <label className="check" key={key}>
                <input
                  type="checkbox"
                  checked={prefs[key]}
                  onChange={(e) =>
                    setPrefs({ ...prefs, [key]: e.target.checked })
                  }
                />
                {label}
              </label>
            ))}
            <p>
              Today · {status.requests} requests · USD{" "}
              {status.estimated_usd.toFixed(4)} estimated, including
              reservations. Shared AI limits also apply.
            </p>
          </>
        )}
        {(!active || advanced || !status.verified) && (
          <p>
            Enabling runs a paid search test
            {prefs.model ? " with " + prefs.model : ""}. Tool and token charges
            apply. Up to {prefs.daily} searches per day with a USD{" "}
            {prefs.daily_usd.toFixed(2)} estimated budget.
          </p>
        )}
        <div className="phase-actions">
          {(!active || advanced || !status.verified) && (
            <button
              type="submit"
              className="button primary"
              disabled={!status.models.includes(prefs.model) || save.isPending}
            >
              {save.isPending
                ? "Saving…"
                : active
                  ? "Test and save changes"
                  : "Test and enable search"}
            </button>
          )}
          {active && (
            <button
              type="button"
              className="button"
              disabled={save.isPending}
              onClick={() => save.mutate(false)}
            >
              Turn off search
            </button>
          )}
          {!advanced && (
            <Link className="text-link" href="/settings?tab=vacancy-search">
              Search settings
            </Link>
          )}
          {active && (
            <Link className="text-link" href="/jobs">
              Retry older vacancies
            </Link>
          )}
        </div>
        <ErrorMessage error={save.error} />
      </form>
    </section>
  );
}
