"use client";
import { VacancySearch } from "./vacancy-search";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Mail, KeyRound, Pause, Play } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { useIdentity } from "./shell";
import { ErrorMessage, Loading } from "./ui";

type Mailbox = {
  available: boolean;
  connected: boolean;
  authorized?: boolean;
  id?: string;
  email?: string;
  monitor?: boolean;
  recruitment?: boolean;
  last?: string;
  next?: string;
  health?: string;
};
type Data = {
  default_easy: boolean;
  source: string;
  message?: string;
  connected: boolean;
  platform: boolean;
  model?: string;
  mail: Mailbox;
  state: string;
  mode: string;
  missing: { label: string; href: string }[];
  warnings: string[];
  needs_consent: boolean;
  custom: boolean;
};
type Models = { models: Record<string, string>; recommended: string | null };
function useEasy() {
  return useQuery({
    queryKey: ["/easy"],
    queryFn: () => api<Data>("/easy"),
    refetchInterval: 60000,
  });
}
function Sync({ mail }: { mail: Mailbox }) {
  const when = (value?: string) =>
    value
      ? new Date(value).toLocaleString(undefined, {
          dateStyle: "medium",
          timeStyle: "short",
        })
      : "Pending";
  return (
    <span>
      Gmail ·{" "}
      {mail.connected
        ? mail.monitor
          ? "Connected"
          : "Monitoring off"
        : "Reconnect"}
      {mail.connected && mail.monitor && (
        <>
          {" "}
          · Last sync {when(mail.last)} · Next scheduled {when(mail.next)}{" "}
          {mail.health &&
            !["connected", "healthy", "success"].includes(mail.health) &&
            " · " + mail.health.replaceAll("_", " ")}
        </>
      )}
    </span>
  );
}
export function HomeMail() {
  const { data } = useQuery({
    queryKey: ["/easy/mailbox"],
    queryFn: () => api<Mailbox>("/easy/mailbox"),
    refetchInterval: 60000,
  });
  return data?.id ? (
    <Link className="button" href="/settings?mode=easy">
      <Sync mail={data} />
    </Link>
  ) : null;
}
export function Configuration({ children }: { children: ReactNode }) {
  const query = useSearchParams();
  const status = useEasy();
  const advanced =
    query.has("tab") ||
    query.get("mode") === "advanced" ||
    (typeof window !== "undefined" && !!window.location.hash);
  const easy =
    !advanced && (query.get("mode") === "easy" || status.data?.default_easy);
  return (
    <>
      <nav aria-label="Configuration mode" className="config-mode">
        <Link
          href="/settings?mode=easy"
          aria-current={easy ? "page" : undefined}
        >
          Easy Configuration
        </Link>
        <Link
          href="/settings?mode=advanced"
          aria-current={advanced || easy === false ? "page" : undefined}
        >
          Advanced Configuration
        </Link>
      </nav>
      {!advanced && status.isPending ? (
        <Loading />
      ) : !advanced && status.error ? (
        <ErrorMessage error={status.error} />
      ) : easy && status.data ? (
        <Easy data={status.data} />
      ) : (
        children
      )}
    </>
  );
}
const plans: Record<string, string> = {
  discovery: "Search for jobs only",
  assessment: "Find and assess jobs",
  preparation: "Find jobs and prepare documents",
  supervised: "Find jobs and prepare applications for review",
  authorized: "Controlled fixture plan",
};
function Easy({ data: d }: { data: Data }) {
  const { csrf } = useIdentity();
  const cache = useQueryClient();
  const router = useRouter();
  const query = useSearchParams();
  const key = useRef<HTMLInputElement>(null);
  const [options, setOptions] = useState<Models>();
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<unknown>();
  const [notice, setNotice] = useState("");
  const [consent, setConsent] = useState(false);
  const m = d.mail;
  const personal = d.source === "personal";
  const active = d.state === "active";
  const needsAI = d.mode !== "discovery";
  const ready =
    m.connected &&
    m.monitor &&
    (!needsAI || d.connected) &&
    !d.missing.length &&
    !d.warnings.length &&
    d.mode !== "authorized";
  async function run(path: string, body: object = {}) {
    if (busy) return;
    setBusy(path);
    setError(undefined);
    setNotice("");
    try {
      const result = await api<Models & { url?: string; error?: string }>(
        path,
        {
          method: "POST",
          headers: { "x-csrf-token": csrf },
          body: JSON.stringify(body),
        },
      );
      if (result?.error) {
        await cache.invalidateQueries();
        throw new Error(result.error);
      }
      if (result?.url) {
        window.location.assign(result.url);
        return;
      }
      if (path === "/easy/models") {
        setOptions(result);
        setModel(result.recommended ?? "");
        await cache.invalidateQueries({ queryKey: ["/easy"] });
        return;
      }
      if (key.current) key.current.value = "";
      setOptions(undefined);
      await cache.invalidateQueries();
      if (path === "/easy/start") router.push("/");
      else
        setNotice(
          path === "/easy/save" ? "Configuration saved." : "Settings updated.",
        );
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  }
  const keyBody = () => ({ api_key: key.current?.value || undefined });
  function disconnect(path: string, message: string) {
    if (window.confirm(message)) void run(path);
  }
  function feedback(prefix: string) {
    return busy.startsWith(prefix) ? <Loading /> : null;
  }
  return (
    <div className="easy-settings">
      <ErrorMessage error={error} />
      {query.get("gmail") === "error" && !m.connected && (
        <p className="notice error" role="alert">
          Google did not confirm the requested mailbox. Check the email and
          grant read-only access.
        </p>
      )}
      <div className="easy-pair">
        <section className="panel">
          <h2>
            <KeyRound aria-hidden size={19} /> OpenAI
          </h2>
          <p className="muted">
            {d.connected
              ? (personal ? "Personal key" : "Platform AI") +
                " · " +
                (d.model || "Connected")
              : d.message ||
                "Connect your key to assess jobs and tailor documents."}
          </p>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              void run("/easy/models", keyBody());
            }}
          >
            <label>
              {personal ? "Replace OpenAI API key" : "OpenAI API key"}
              <input
                ref={key}
                type="password"
                autoComplete="off"
                placeholder={
                  personal ? "Leave blank to use saved key" : "Enter your key"
                }
                required={!personal}
                onChange={() => setOptions(undefined)}
                disabled={!!busy}
              />
            </label>
            {!options && (
              <button className="button" disabled={!!busy}>
                {personal
                  ? "Check key and change model"
                  : "Check available models"}
              </button>
            )}
          </form>
          {options && (
            <div className="form">
              {!options.recommended && (
                <p role="status">
                  GPT-6 Luna is unavailable for this key. Choose an alternative
                  after checking its price.
                </p>
              )}
              <label>
                Model
                <select
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                >
                  <option value="">Choose a model</option>
                  {Object.entries(options.models).map(([id, name]) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <p className="muted">
                Saving runs one short, billable test without personal data.{" "}
                {personal
                  ? "This replaces your saved selection."
                  : d.platform
                    ? "Your key will replace platform AI for your work."
                    : ""}{" "}
                No automatic fallback.
              </p>
              <button
                className="button primary"
                disabled={!model || !!busy}
                onClick={() =>
                  run("/easy/openai", {
                    ...keyBody(),
                    model,
                    approve_test: true,
                  })
                }
              >
                Test and save key
              </button>
            </div>
          )}
          <div className="easy-actions">
            {personal && (
              <button
                className="button"
                disabled={!!busy}
                onClick={() =>
                  disconnect(
                    "/easy/source/disabled",
                    "Delete this key and stop AI processing?",
                  )
                }
              >
                Disconnect key
              </button>
            )}
            {d.platform && d.source !== "platform" && (
              <button
                className="button"
                disabled={!!busy}
                onClick={() =>
                  disconnect(
                    "/easy/source/platform",
                    "Delete any personal key and use the platform provider for future AI work?",
                  )
                }
              >
                Use platform AI
              </button>
            )}
          </div>
          {feedback("/easy/models")}
          {feedback("/easy/openai")}
        </section>
        <section className="panel">
          <h2>
            <Mail aria-hidden size={19} /> Gmail
          </h2>
          <p className="muted">
            {m.id ? (
              <Sync mail={m} />
            ) : (
              "Read job alerts from your inbox. JobRovo cannot send or delete email."
            )}
          </p>
          {!m.available && (
            <p className="notice warn">
              {m.id
                ? "Review mailbox settings in Connected accounts."
                : "Your administrator needs to enable Google sign-in."}
            </p>
          )}
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              void run("/easy/gmail", {
                email: f.get("email"),
                recruitment: f.has("recruitment"),
              });
            }}
          >
            <label>
              Gmail address
              <input
                type="email"
                name="email"
                defaultValue={m.email}
                required
                readOnly={!!m.id}
                placeholder="you@example.com"
              />
            </label>
            {!m.id ? (
              <label className="check">
                <input type="checkbox" name="recruitment" />
                Also read recruitment replies to track interviews and
                application updates.
              </label>
            ) : (
              <p>Recruitment monitoring {m.recruitment ? "on" : "off"}</p>
            )}
            <div className="easy-actions">
              <button className="button" disabled={!m.available || !!busy}>
                {m.id ? "Reconnect Gmail" : "Connect Gmail"}
              </button>
              {m.authorized && (
                <button
                  type="button"
                  className="button"
                  disabled={!!busy}
                  onClick={() =>
                    disconnect(
                      "/integrations/gmail/" + m.id + "/disconnect",
                      "Disconnect this mailbox and stop monitoring it?",
                    )
                  }
                >
                  Disconnect Gmail
                </button>
              )}
              {m.id && (
                <Link href="/integrations?tab=email">Connected accounts</Link>
              )}
            </div>
          </form>
          {feedback("/easy/gmail")}
        </section>
      </div>
      <VacancySearch />
      <section className="panel">
        <h2>
          <Bot aria-hidden size={21} /> Your agent{" "}
          <span className="badge neutral">
            {active
              ? "Active"
              : d.state === "paused"
                ? "Paused"
                : ready
                  ? "Ready"
                  : "Setup needed"}
          </span>
        </h2>
        <p>
          {plans[d.mode]}.{" "}
          {d.custom ? "Your existing plan and limits stay in place. " : ""}
          Starting grants no new permission to share data with employers or
          submit. Existing approvals and{" "}
          <Link href="/settings?tab=agent-policy">
            Autopilot permissions
          </Link>{" "}
          still apply.
        </p>
        {!!d.warnings.length && (
          <p className="notice warn">{d.warnings.join(" ")}</p>
        )}
        {!active && !ready && (
          <div className="easy-actions">
            {needsAI && !d.connected && <span>Connect AI</span>}
            {(!m.connected || !m.monitor) && (
              <span>Enable Gmail job alerts</span>
            )}
            {d.missing.map((item) => (
              <Link key={item.label} href={item.href}>
                {item.label}
              </Link>
            ))}
          </div>
        )}
        {!active && d.needs_consent && (
          <label className="check">
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />
            Allow AI to use verified profile and vacancy details for assessment
            and document preparation. Fill only unset preferences with
            recommended settings.
          </label>
        )}
        <div className="easy-actions">
          {active ? (
            <button
              className="button"
              disabled={!!busy}
              onClick={() => run("/agent/control/pause")}
            >
              <Pause size={16} />
              Pause agent
            </button>
          ) : (
            <>
              <button
                className="button primary"
                disabled={!!busy || !ready || (d.needs_consent && !consent)}
                onClick={() => run("/easy/start", { consent })}
              >
                <Play size={16} />
                Start agent
              </button>
              <button
                className="button"
                disabled={!!busy || (d.needs_consent && !consent)}
                onClick={() => run("/easy/save", { consent })}
              >
                Save configuration
              </button>
            </>
          )}
        </div>
      </section>
      {notice && (
        <p className="notice success" role="status">
          {notice}
        </p>
      )}
    </div>
  );
}
