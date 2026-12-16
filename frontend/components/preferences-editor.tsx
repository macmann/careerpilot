"use client";
import { useState, useEffect } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { Automation, Goals, listKeys, selection, type Data, type Draft } from "./setup";
import { ErrorMessage, Loading, SectionPanel } from "./ui";

const path = "/profile/setup";
export function PreferencesEditor({ automation = false }: { automation?: boolean }) {
  const settings = useQuery({
    queryKey: [path],
    queryFn: () => api<Data>(path),
    staleTime: 0,
    refetchOnWindowFocus: false,
  });
  return settings.data ? (
    <Editor current={settings.data} automation={automation} />
  ) : settings.error ? (
    <ErrorMessage error={settings.error} />
  ) : (
    <Loading />
  );
}

function Editor({ current, automation }: { current: Data; automation: boolean }) {
  const { csrf } = useIdentity();
  const client = useQueryClient();
  const [base, setBase] = useState<Data>();
  const [draft, setDraft] = useState<Draft>({});
  const [reset, setReset] = useState(0);
  const data = base ?? current;
  const mode = selection(data, draft);
  function clear() {
    setDraft({});
    setBase(undefined);
    setReset((n) => n + 1);
  }
  const save = useMutation({
    mutationFn: async () => {
      const patch = { ...draft };
      if (patch.jobs) {
        const jobs = { ...patch.jobs };
        for (const k of listKeys) jobs[k] = jobs[k].map((s) => s.trim()).filter(Boolean);
        if (!jobs.roles.length) throw new Error("Enter a target role.");
        if (
          jobs.rules.some((r) => r.policy === "mandatory" && ["salary", "minimum_salary"].includes(r.field)) &&
          (jobs.minimum_salary == null || !jobs.currency)
        )
          throw new Error("Enter the required salary and currency or remove the minimum requirement.");
        patch.jobs = jobs;
      }
      if (patch.minimum === null) throw new Error("Enter a minimum match between 0 and 100.");
      if (automation) {
        if (!mode) throw new Error("Select an available plan.");
        patch.mode = mode;
        if (mode !== "preparation") delete patch.document_limit;
      }
      return api<Data>(path + "/preferences", {
        method: "PUT",
        headers: { "x-csrf-token": csrf },
        body: JSON.stringify({ revision: data.revision, ...patch }),
      });
    },
    onSuccess: (result) => {
      client.setQueryData([path], result);
      clear();
      void client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== path || q.queryKey.length > 1 });
    },
  });
  const change = (patch: Draft) => {
    setBase(data);
    setDraft((old) => ({ ...old, ...patch }));
    save.reset();
  };
  useEffect(() => {
    if (!base) return;
    const protect = (e: BeforeUnloadEvent) => e.preventDefault();
    const guard = (e: MouseEvent) => {
      if (
        e.target instanceof Element &&
        e.target.closest("a[href]") &&
        !e.target.closest(".section-tabs") &&
        !confirm("Leave without saving your changes?")
      ) {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    window.addEventListener("beforeunload", protect);
    document.addEventListener("click", guard, true);
    return () => {
      window.removeEventListener("beforeunload", protect);
      document.removeEventListener("click", guard, true);
    };
  }, [base]);
  const days = draft.weekdays ?? data.policy.weekdays;
  const locked = data.state === "active" || data.policy.mode === "authorized" || !data.modes.length;
  return (
    <div className="guided preferences">
      <fieldset className="setup-body" key={reset} disabled={save.isPending}>
        {automation ? (
          <>
            <div className="section-row">
              <strong>Agent · {data.state.replaceAll("_", " ")}</strong>
              <Link href="/agent" className="text-link">
                Agent activity
              </Link>
            </div>
            <Automation data={data} draft={draft} change={change} />
            {!locked && mode && (
              <SectionPanel title={"Operating hours · " + data.policy.timezone}>
                <div className="field-grid">
                  {(["from_time", "until_time"] as const).map((k) => (
                    <label key={k}>
                      {k === "from_time" ? "Start" : "End"}
                      <input
                        type="time"
                        required
                        value={(draft[k] ?? data.policy[k]).slice(0, 5)}
                        onChange={(e) => change({ [k]: e.target.value })}
                      />
                    </label>
                  ))}
                </div>
                <fieldset className="phase-actions">
                  <legend>Operating days</legend>
                  {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((day, i) => (
                    <label className="check" key={day}>
                      <input
                        type="checkbox"
                        checked={days.includes(i)}
                        onChange={(e) =>
                          change({ weekdays: e.target.checked ? [...days, i] : days.filter((d) => d !== i) })
                        }
                      />
                      {day}
                    </label>
                  ))}
                </fieldset>
              </SectionPanel>
            )}
            <Link className="text-link" href="/settings?tab=automation">
              Review and approval preferences
            </Link>
          </>
        ) : (
          <>
            <Goals adjustment data={data} draft={draft} change={change} />
            {draft.document_limit != null && (
              <label>
                Maximum daily document preparations
                <input
                  type="number"
                  min={1}
                  max={150}
                  value={draft.document_limit}
                  onChange={(e) => change({ document_limit: Number(e.target.value) })}
                />
              </label>
            )}
            <Link href="/settings?tab=assessment" className="text-link">
              Language requirements and scoring details
            </Link>
          </>
        )}
      </fieldset>
      {(!automation || !locked) && (
        <footer className="setup-footer">
          <ErrorMessage error={save.error} />
          <div className="phase-actions">
            <span role="status">
              {save.isPending
                ? "Saving…"
                : save.isSuccess
                  ? "Preferences saved."
                  : base
                    ? "Unsaved changes"
                    : "No changes"}
            </span>
            {base && (
              <button
                className="button"
                disabled={save.isPending}
                onClick={() => {
                  clear();
                  save.reset();
                }}
              >
                Discard changes
              </button>
            )}
            <button
              className="button primary"
              disabled={save.isPending || (!base && !(automation && data.state === "unconfigured"))}
              onClick={(e) => {
                const invalid = e.currentTarget
                  .closest(".guided")
                  ?.querySelector<HTMLInputElement>("input:invalid");
                if (invalid) {
                  invalid.closest("details")?.setAttribute("open", "");
                  invalid.reportValidity();
                  return;
                }
                save.mutate();
              }}
            >
              {automation ? "Save automation plan" : "Save search strategy"}
            </button>
          </div>
        </footer>
      )}
    </div>
  );
}
