import type { ReactNode } from "react";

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
