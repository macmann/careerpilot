"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Bell, ChevronDown, ChevronRight, LogOut, Menu, Monitor, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useRef, useState } from "react";
import { api, ApiError, type Identity } from "@/lib/api";
import { navigation, navigationGroups } from "@/lib/navigation";
import { Brand } from "./brand";
import { useActionRequired } from "./agent";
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
  const [identity, setIdentity] = useState(initialIdentity);
  const [collapsed, setCollapsed] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState("");
  const path = usePathname();
  const current = navigation.find((item) => item.path === path) ?? (path.startsWith("/jobs/") ? navigation.find(item => item.path === "/jobs") : undefined);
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

  const sidebar = (mobile: boolean) => <>
    <Link className="sidebar-brand" href="/" aria-label="JobRovo dashboard" onClick={() => drawer.current?.close()}><Brand /></Link>
    {mobile && <button className="icon-button close-mobile" aria-label="Close navigation" onClick={() => drawer.current?.close()}><X size={20} /></button>}
    <div className="workspace-id"><span aria-hidden="true" className="workspace-avatar">{identity.workspace_name[0]}</span>
      <div className="sidebar-text"><strong>{identity.workspace_name}</strong><span>Private workspace</span></div></div>
    <nav aria-label="Main navigation">
      {navigationGroups.map(group => {
        const links = navigation.filter(item => item.group === group && (!item.admin || identity.role === "admin"));
        if (!links.length) return null;
        return <div className="nav-group" key={group}>
          <p className="nav-label sidebar-text">{group}</p>
          {links.map(({ path: target, label, icon: Icon }) =>
            <Link key={target} href={target} title={label} aria-label={label} aria-current={path === target ? "page" : undefined}
              className={`nav-link ${current?.path === target ? "active" : ""}`} onClick={() => drawer.current?.close()}>
              <Icon size={18} aria-hidden="true" /><span className="sidebar-text">{label}</span>
            </Link>)}
        </div>;
      })}
    </nav>
    {!mobile && <div className="sidebar-bottom">
      <button className="icon-button desktop-toggle" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</button>
    </div>}
  </>;

  return <QueryClientProvider client={client}><IdentityContext.Provider value={identity}>
    {identity.must_change_password ? <main className="onboarding">
      <Brand variant="full" />
      <div className="panel"><h1>Secure your account</h1>
        <p className="muted">Change your temporary password to open your workspace.</p>
        <PasswordChange onChange={setIdentity} /><button className="button" onClick={logout}>Sign out</button>
        {error && <p role="alert">{error}</p>}
      </div>
    </main> : <div className={`shell ${collapsed ? "collapsed" : ""}`}>
      <a href="#workspace-main" className="skip-link">Skip to content</a>
      <aside className="sidebar">{sidebar(false)}</aside>
      <dialog ref={drawer} id="mobile-navigation" className="navigation-drawer" aria-label="Workspace navigation"
        onClick={(event) => { if (event.target === event.currentTarget) drawer.current?.close(); }}>
        <div className="drawer-content">{sidebar(true)}</div>
      </dialog>
      <div className="main-area">
        <header className="topbar">
          <div className="breadcrumbs"><button className="icon-button mobile-toggle" aria-label="Open navigation"
            aria-haspopup="dialog" aria-controls="mobile-navigation" onClick={() => drawer.current?.showModal()}><Menu size={21} /></button><span>Workspace</span><ChevronRight size={14} />
            <strong>{current?.label ?? "Dashboard"}</strong></div>
          <div className="top-actions">
            <details className="popover"><summary className="icon-button" aria-label="Theme"><Monitor size={18} /></summary>
              <div className="menu">{["system", "light", "dark"].map((theme) =>
                <button key={theme} onClick={(event) => {
                  localStorage.setItem("cp-theme", theme);
                  document.documentElement.dataset.theme = theme;
                  event.currentTarget.closest("details")?.removeAttribute("open");
                }}>{theme[0].toUpperCase() + theme.slice(1)}</button>)}</div></details>
            <ActionLink />
            <details className="popover"><summary className="account-button" aria-label="Account menu">
              <span className="avatar">{initials}</span><span className="account-name">{identity.display_name}</span><ChevronDown size={14} />
            </summary><div className="menu"><Link href="/account">Account security</Link>
              <button onClick={logout}><LogOut size={15} /> Sign out</button>{error && <p role="alert">{error}</p>}</div></details>
          </div>
        </header>
        <main className="content" id="workspace-main" tabIndex={-1}>{children}</main>
      </div>
    </div>}
  </IdentityContext.Provider></QueryClientProvider>;
}

function ActionLink() {
  const count = useActionRequired().data?.length;
  return <Link href="/actions" className="icon-button action-link"
    aria-label={count ? `Action Required, ${count} pending` : "Action Required"}>
    <Bell size={18} aria-hidden="true" />
    {Boolean(count) && <span className="action-count" aria-hidden="true">{count! > 9 ? "9+" : count}</span>}
  </Link>;
}
