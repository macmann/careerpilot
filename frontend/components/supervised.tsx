"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { ErrorMessage } from "./ui";

type Review = {
  fields: { name: string; email: string };
  document: { filename: string; size: number; sha256: string; version: string; file_id: string };
  review: string;
  enabled: boolean;
};

export function LeverReview({ id, direct=false }: { id: string; direct?:boolean }) {
  const identity = useIdentity();
  const client = useQueryClient();
  const path = "/application-executions/" + id + (direct?"/applicant":"/lever");
  const availability = useQuery({
    queryKey: ["applications", "lever", path],
    queryFn: () => api<{ available: boolean;reason?:string;method?:string }>(path),
  });
  const [transfer, setTransfer] = useState(false);
  const [submit, setSubmit] = useState(false);
  const headers = { "x-csrf-token": identity.csrf };
  const inspect = useMutation({
    mutationFn: () => api<Review>(path + "/review", { method:"POST", headers }),
    onMutate: () => { setTransfer(false); setSubmit(false); },
  });
  const review = inspect.data;
  const approve = useMutation({
    mutationFn: () => api(path + "/submit", { method:"POST", headers,
      body: JSON.stringify({ review: review?.review, transfer, submit }) }),
    onSuccess: () => client.invalidateQueries({queryKey:["applications"]}),
    onError: () => { inspect.reset(); setTransfer(false); setSubmit(false); },
  });
  if (!availability.data?.available) return direct && availability.data?.reason ? <p role="status">{availability.data.method==="applicant-autopilot"?"Autopilot · ":""}{availability.data.reason}</p>:null;
  return <section className="form preparation">
    <h4>Supervised application · {direct?"Employer form":"Lever EU"}</h4>
    <p>Check this posting without sharing your details. You can also use the manual option below.</p>
    <button className="button" disabled={inspect.isPending || approve.isPending} onClick={() => { approve.reset(); inspect.mutate(); }}>
      {inspect.isPending ? "Checking posting…" : direct?"Review employer form":"Review Lever application"}</button>
    <ErrorMessage error={inspect.error ?? approve.error} />
    {review && <div className="form">
      <strong>Final review</strong>
      <p>{review.fields.name} · {review.fields.email}</p>
      <p>Only this CV will be included. No cover letter, other answers or optional consents will be sent.</p>
      <details><summary>{review.document.filename} · {review.document.size} bytes</summary>
        <small>Version {review.document.version} · SHA-256 {review.document.sha256}</small></details>
      {review.enabled ? <>
        <label className="document-selection"><input type="checkbox" checked={transfer} onChange={e => setTransfer(e.target.checked)} />
          I allow my displayed details and this CV to be transferred to this employer{direct?"":" through Lever"}.</label>
        <label className="document-selection"><input type="checkbox" checked={submit} onChange={e => setSubmit(e.target.checked)} />
          I authorize one final application to this vacancy.{!direct&&" Lever may email me a confirmation."}</label>
        <button className="button primary" disabled={!transfer || !submit || approve.isPending || approve.isSuccess}
          onClick={() => approve.mutate()}>{approve.isPending ? "Rechecking approval…" : "Approve and submit"}</button>
      </> : <p>Submission is disabled. You can still apply manually.</p>}
    </div>}
  </section>;
}

type Settings = { policy?: { enabled: boolean; employer: string; url: string }; candidate: string;
  job: string; credential: boolean; gates: Record<string,boolean> };

export function LeverSettings() {
  const identity = useIdentity();
  const query = useQuery({queryKey:["platform","lever"],queryFn:() => api<Settings>("/platform/lever")});
  const form = useRef<HTMLFormElement>(null);
  const save = useMutation({
    networkMode: "always",
    mutationFn: () => {
      if (!form.current) throw new Error("Open the pilot settings first.");
      const f = new FormData(form.current);
      form.current.reset();
      return api("/platform/lever", {method:"PUT", headers:{"x-csrf-token":identity.csrf},
        body: JSON.stringify({url:f.get("url"), employer:f.get("employer"), enabled:f.has("enable"),
          standard_form_confirmed:f.has("confirm"), api_key:f.get("key") || null})});
    },
    onSuccess: () => query.refetch(),
  });
  const data = query.data;
  const policy = data?.policy;
  return <details className="preparation"><summary>Lever EU · supervised pilot</summary>
    {data && <form ref={form} className="form" key={query.dataUpdatedAt} onSubmit={event => {
      event.preventDefault();
      save.mutate();
    }}>
      <p>Deployment gates · {Object.entries(data.gates).map(([k,v])=> k + (v ? " on" : " off")).join(" · ")}</p>
      <p>Allowed account {data.candidate || "none"} · Vacancy {data.job || "none"}</p>
      <p>Configured access does not establish production verification. Employer key {data.credential ? "stored" : "absent"}.
        No candidate login or credential persistence. Only the exact posting can be read and submitted.</p>
      <label>Employer name<input name="employer" defaultValue={policy?.employer} required /></label>
      <label>Exact Lever EU application URL<input name="url" type="url" defaultValue={policy?.url} required /></label>
      <label>Employer-issued API key<input name="key" type="password" autoComplete="new-password" /></label>
      <label className="document-selection"><input type="checkbox" name="confirm" />The employer authorizes this integration and requires only name, email and CV. No additional questions or declarations apply.</label>
      <label className="document-selection"><input type="checkbox" name="enable" defaultChecked={policy?.enabled} />Enable policy. Uncheck and save to revoke and clear the key.</label>
      <button className="button" disabled={save.isPending}>Save Lever policy</button>
      {save.isSuccess && <p role="status">Policy saved</p>}
    </form>}
    <ErrorMessage error={save.error ?? query.error} />
  </details>;
}
