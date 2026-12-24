"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { ErrorMessage, Loading, Panel } from "./ui";

type Failure = {
  id: string;
  correlation_id: string;
  run_type: string;
  category: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  model: string | null;
  completed: number | null;
};
export function ProcessingDiagnostics() {
  const [operation, setOperation] = useState("");
  const [category, setCategory] = useState("");
  const [copied, setCopied] = useState("");
  const params = new URLSearchParams();
  if (operation.trim()) params.set("operation", operation.trim());
  if (category.trim()) params.set("category", category.trim());
  const path = "/admin/processing-failures?" + params;
  const reports = useQuery({
    queryKey: [path],
    queryFn: () => api<Failure[]>(path),
    refetchInterval: 20000,
  });
  return (
    <Panel
      title="Recent processing failures"
      description="Use the support reference to find the operation in Coolify logs."
    >
      <div className="decision-tools">
        <label>
          Operation
          <input
            placeholder="cv-parsing"
            value={operation}
            onChange={(event) => setOperation(event.target.value)}
          />
        </label>
        <label>
          Failure category
          <input
            placeholder="response_timeout"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
          />
        </label>
      </div>
      <ErrorMessage error={reports.error} />
      {reports.isPending && <Loading />}
      {reports.data?.length === 0 && <p>No matching failures.</p>}
      <ul className="record-list">
        {reports.data?.map((row) => {
          const duration =
            row.started_at && row.completed_at
              ? Date.parse(row.completed_at) - Date.parse(row.started_at)
              : null;
          const report = { ...row, duration_ms: duration };
          return (
            <li className="phase-record diagnostic-details" key={row.id}>
              <details>
                <summary>
                  {row.run_type} · {row.category.replaceAll("_", " ")} ·{" "}
                  {new Date(row.created_at).toLocaleString()}
                </summary>
                <pre>{JSON.stringify(report, null, 2)}</pre>
                <button
                  className="button"
                  onClick={() =>
                    void navigator.clipboard
                      .writeText(JSON.stringify(report, null, 2))
                      .then(
                        () => setCopied(row.id),
                        () => setCopied("unavailable"),
                      )
                  }
                >
                  {copied === row.id ? "Copied" : "Copy report"}
                </button>
              </details>
            </li>
          );
        })}
      </ul>
      {copied === "unavailable" && (
        <p role="status">
          Clipboard unavailable. Select the report text to copy it.
        </p>
      )}
    </Panel>
  );
}

export function CVModelSettings() {
  const path = "/profile/cv-analysis-model";
  const { csrf } = useIdentity();
  const client = useQueryClient();
  const data = useQuery({
    queryKey: [path],
    queryFn: () => api<{ models: string[]; model: string | null }>(path),
  });
  const save = useMutation({
    mutationFn: (model: string) =>
      api(path, {
        method: "PUT",
        headers: { "x-csrf-token": csrf },
        body: JSON.stringify({ model: model || null }),
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: [path] }),
  });
  return (
    <Panel
      title="CV analysis model"
      description="Choose a different model for future CV analysis. Your normal AI model selection applies by default."
    >
      <ErrorMessage error={data.error ?? save.error} />
      {data.isPending ? (
        <Loading />
      ) : data.data?.models.length ? (
        <form
          className="form"
          key={data.data.model ?? "default"}
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate(
              String(new FormData(event.currentTarget).get("model") ?? ""),
            );
          }}
        >
          <label>
            Model
            <select name="model" defaultValue={data.data.model ?? ""}>
              <option value="">Use my selected OpenAI model</option>
              {data.data.models.map((model) => (
                <option key={model} value={model}>
                  {model}
                </option>
              ))}
            </select>
          </label>
          <button className="button primary" disabled={save.isPending}>
            Save CV model
          </button>
        </form>
      ) : (
        <p>
          Connect a personal OpenAI project to select a CV model. Shared model
          routing is managed in Platform administration.
        </p>
      )}
      {save.isSuccess && <p role="status">CV model preference saved.</p>}
    </Panel>
  );
}
