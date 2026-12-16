import Link from "next/link";
import { ApiError } from "@/lib/api";
import { useId, type ReactNode } from "react";

type Tone = "good" | "warn" | "bad" | "info" | "neutral";

export function StatusBadge({ children, tone = "neutral" }: { children: ReactNode; tone?: Tone }) {
  return <span className={`badge ${tone}`}><i aria-hidden="true" />{children}</span>;
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><strong>{title}</strong>{children && <p>{children}</p>}</div>;
}

export function MetricCard({ label, value, icon }: { label: string; value: ReactNode; icon?: ReactNode }) {
  return <div className="stat-card">
    <dt>{icon && <span className="stat-icon" aria-hidden="true">{icon}</span>}{label}</dt>
    <dd>{typeof value === "number" ? value.toLocaleString("en") : value}</dd>
  </div>;
}

export function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  if (error instanceof ApiError && error.status === 401) {
    return <p className="notice error" role="alert">Your session expired. <Link href="/login">Sign in again</Link>.</p>;
  }
  return <p className="notice error" role="alert">{error instanceof Error ? error.message : "The request failed."}
    {error instanceof ApiError && error.correlation && <small>Reference {error.correlation}</small>}</p>;
}

export function Loading() {
  return <p className="loading" role="status"><span aria-hidden="true" />Loading…</p>;
}

export function Heading({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="page-heading"><div><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}

export function Panel({ title, description, action, children }: { title: string; description?: string; action?: ReactNode; children: ReactNode }) {
  return <section className="panel"><div className="panel-heading"><div><h2>{title}</h2>
    {description && <p>{description}</p>}</div>{action}</div>{children}</section>;
}

export function SectionPanel({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return <section className="panel phase-panel" aria-labelledby={id}><h2 id={id}>{title}</h2>{children}</section>;
}

export function Feedback({ error, waiting, saved }: { error?: Error | null; waiting?: boolean; saved?: boolean }) {
  if (error) return <ErrorMessage error={error} />;
  if (waiting) return <Loading />;
  return saved ? <p className="notice success" role="status">Saved.</p> : null;
}
