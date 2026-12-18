"use client";

import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ArrowLeft, Bell, Bot, ChevronDown, ChevronRight, KeyRound, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Shield, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api, ApiError, type Identity } from "@/lib/api";
import { primary, secondary, workspaceArea } from "@/lib/navigation";
import { Brand } from "./brand";
import { useActionRequired, useAgent } from "./agent";
import { PasswordChange } from "./workspace";

const IdentityContext = createContext<Identity | null>(null);
export function useIdentity() {
  const identity = useContext(IdentityContext);
  if (!identity) throw new Error("Workspace identity unavailable");
  return identity;
}

export function Shell({ initialIdentity, children }: { initialIdentity: Identity; children: React.ReactNode }) {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: {
    retry: false, staleTime: 5000,
  } } }));
  return <QueryClientProvider client={client}>
    <WorkspaceFrame initialIdentity={initialIdentity}>{children}</WorkspaceFrame>
  </QueryClientProvider>;
}

function WorkspaceFrame({ initialIdentity, children }: { initialIdentity: Identity; children: React.ReactNode }) {
  const [identity, setIdentity] = useState(initialIdentity);
  const [collapsed, setCollapsed] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState("");
  const path = usePathname();
  const decision = useSearchParams().get("decision");
  const router = useRouter();
  const focused = path === "/setup";
  const admin = path === "/administration" && identity.platform_admin;
  const { root, route, title, links } = workspaceArea(path);
  const enabled = !focused && !admin && !identity.must_change_password;
  const online = useSyncExternalStore(onlineManager.subscribe, () => onlineManager.isOnline(), () => true);
  const agent = useAgent(enabled, true);
  const inbox = useActionRequired(enabled, true);
  const count = online && inbox.isSuccess && !inbox.isStale && !inbox.isPaused ? inbox.data.length : undefined;
  const state = online && agent.isSuccess && !agent.isStale && !agent.isPaused ? agent.data.state : "";
  const status = agentStates[state] ?? (online && agent.isLoading ? "Checking…" : "Status unavailable");
  const account = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    function dismiss(event: Event) {
      if (event.target instanceof Node && !account.current?.contains(event.target)) account.current?.removeAttribute("open");
    }
    const desktop = window.matchMedia("(min-width: 769px)");
    const closeDrawer = () => drawer.current?.close();
    desktop.addEventListener("change", closeDrawer);
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    return () => {
      desktop.removeEventListener("change", closeDrawer);
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
    };
  }, []);
  const initials = identity.display_name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
  async function logout() {
    try {
      await api("/auth/logout", { method: "POST", headers: { "x-csrf-token": identity.csrf } });
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- Reset client state at the session boundary.
      window.location.assign("/login");
    } catch (problem) {
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- Reset client state at the session boundary.
      if (problem instanceof ApiError && problem.status === 401) window.location.assign("/login");
      else setError("Sign-out failed. Try again.");
    }
  }

  const toggle = collapsed ? "Expand sidebar" : "Collapse sidebar";
  const sidebar = (mobile: boolean) => <>
    <div className="rail-header">
    <Link className="sidebar-brand" href="/" aria-label="JobRovo home" onClick={() => drawer.current?.close()}><Brand /></Link>
    {mobile && <button className="icon-button close-mobile" aria-label="Close navigation" onClick={() => drawer.current?.close()}><X size={20} /></button>}
    {!mobile && (<button className="icon-button desktop-toggle" aria-label={toggle} title={toggle}
        aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</button>)}
    </div>
    <CandidateLinks count={count} state={state} status={status} root={root} close={() => drawer.current?.close()} />
    {identity.platform_admin && <Link className="nav-link platform-link" href="/administration" title="Platform administration"
      aria-label="Platform administration" onClick={() => drawer.current?.close()}>
      <Shield size={18} /><span className="sidebar-text">Platform administration</span>
    </Link>}
  </>;

  return <IdentityContext.Provider value={identity}>
    {identity.must_change_password ? <main className="onboarding">
      <Brand variant="full" />
      <div className="panel"><h1>Secure your account</h1>
        <p className="muted">Change your temporary password to open your workspace.</p>
        <PasswordChange onChange={async next => {
          if (!next.platform_admin) {
            try {
              const progress = await api<{ onboarding: { confirmed: boolean } }>("/profile/completeness");
              if (!progress.onboarding.confirmed && await api("/profile") === null) router.replace("/setup");
            } catch {
              // Home retains a setup link when the first profile check is unavailable.
            }
          }
          setIdentity(next);
        }} /><button className="button" onClick={logout}>Sign out</button>
        {error && <p role="alert">{error}</p>}
      </div>
    </main> : <div className={`shell ${focused ? "focused" : admin ? "platform" : collapsed ? "collapsed" : ""}`}>
      <a href="#workspace-main" className="skip-link">Skip to content</a>
      {!admin && !focused && <><aside className="sidebar">{sidebar(false)}</aside>
      <dialog ref={drawer} id="mobile-navigation" className="navigation-drawer" aria-label="Workspace navigation"
        onClick={(event) => { if (event.target === event.currentTarget) drawer.current?.close(); }}>
        <div className="drawer-content">{sidebar(true)}</div>
      </dialog></>}
      <div className="main-area">
        <header className="topbar">
          {focused ? <Link href="/" aria-label="JobRovo home"><Brand /></Link> : admin ? <Link className="text-link" href="/"><ArrowLeft size={18} />Candidate workspace</Link> :
          <div className="breadcrumbs"><button className="icon-button mobile-toggle" aria-label="Open navigation"
            aria-haspopup="dialog" aria-controls="mobile-navigation" onClick={() => drawer.current?.showModal()}><Menu size={21} /></button>
            <span>Workspace</span><ChevronRight size={14} /><strong>{title}</strong></div>}
          <div className="top-actions">
            {!admin && !focused && <ActionLink count={count} />}
            <details className="popover" ref={account} onKeyDown={event => {
              if (event.key === "Escape") {
                event.currentTarget.open = false;
                event.currentTarget.querySelector("summary")?.focus();
              }
            }}><summary className="account-button" aria-label="Account menu">
              <span className="avatar">{initials}</span><span className="account-name">{identity.display_name}</span><ChevronDown size={14} />
            </summary><div className="menu">
              <strong>{identity.workspace_name}</strong>
              <Link href="/account" onClick={() => account.current?.removeAttribute("open")}><KeyRound size={16}/> Account security</Link>
              <fieldset><legend>Appearance</legend>
                {["system", "light", "dark"].map(theme =>
                  <button key={theme} data-choice={theme} onClick={() => {
                    localStorage.setItem("cp-theme", theme);
                    document.documentElement.dataset.theme = theme;
                    account.current?.removeAttribute("open");
                    account.current?.querySelector("summary")?.focus();
                  }}>{theme[0].toUpperCase() + theme.slice(1)}</button>)}
              </fieldset>
              <button onClick={logout}><LogOut size={16} /> Sign out</button>{error && <p role="alert">{error}</p>}</div></details>
          </div>
        </header>
        {links && <nav className="area-links" aria-label={`${title} pages`}>
          {links.map(item => <Link key={item.path} href={item.path} aria-current={route === item.path ? "page" : undefined}>{item.label}</Link>)}
        </nav>}
        <main className="content" id="workspace-main" tabIndex={-1}>
          {route === "/executions" && <nav className="advanced-links" aria-label="Advanced">
            <Link href="/executions" aria-current={path === "/executions" ? "page" : undefined}>Activity</Link>
            <Link href="/browser" aria-current={path === "/browser" ? "page" : undefined}>Live Browser</Link>
          </nav>}
          {!online && <p role="status" className="notice error">You’re offline. Reconnect to check for updates.</p>}
          {path !== "/actions" && decision && /^[a-f0-9]{64}$/.test(decision) && <Link className="text-link" href={"/actions?decision="+decision}><ArrowLeft size={16}/> Return to decision</Link>}
          {children}
        </main>
      </div>
    </div>}
  </IdentityContext.Provider>;
}

const agentStates: Record<string, string> = {
  incomplete: "Setup required", ready: "Ready to activate", active: "Active", paused: "Paused", stopped: "Stopped",
};

function CandidateLinks({ root, count, state, status, close }: {
  root: string; count?: number; state: string; status: string; close: () => void;
}) {
  return <>
    {[primary, secondary].map(group => <nav key={group[0].path} className="nav-group"
      aria-label={group === primary ? "Main navigation" : "Manage"}>
      {group.map(({ path, label, icon: Icon }) =>
        <Link key={path} href={path} title={label} aria-label={label} aria-current={root === path ? "page" : undefined}
          className={`nav-link ${root === path ? "active" : ""}`} onClick={close}>
          <Icon size={19} aria-hidden="true" /><span className="sidebar-text">{label}</span>
          {path === "/actions" && count !== undefined && <span className="sidebar-text decision-count">{count}</span>}
        </Link>)}
    </nav>)}
    <Link href="/agent" className="nav-link agent-link" onClick={close} title={`Agent · ${status}`} aria-label={`Agent · ${status}`}>
      <Bot size={20} /><span className="sidebar-text">JobRovo agent<small role="status" className={state}>{status}</small></span>
    </Link>
  </>;
}

function ActionLink({ count }: { count?: number }) {
  return <Link href="/actions" className="icon-button action-link"
    aria-label={count !== undefined ? `Decisions, ${count} pending` : "Open decisions"}>
    <Bell size={18} aria-hidden="true" />
    {Boolean(count) && <span className="action-count" aria-hidden="true">{count! > 9 ? "9+" : count}</span>}
  </Link>;
}
