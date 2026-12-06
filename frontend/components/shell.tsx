"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Bell, ChevronDown, ChevronRight, Compass, LogOut, Menu, Monitor, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useState } from "react";
import { api, ApiError, type Identity } from "@/lib/api";
import { navigation } from "@/lib/navigation";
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
  const [mobile, setMobile] = useState(false);
  const [error, setError] = useState("");
  const path = usePathname();
  const current = navigation.find((item) => item.path === path);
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

  return <QueryClientProvider client={client}><IdentityContext.Provider value={identity}>
    {identity.must_change_password ? <main className="onboarding">
      <div className="brand"><span className="brand-icon"><Compass size={22} /></span> CareerPilot <small>AI</small></div>
      <div className="panel"><h1>Secure your account</h1>
        <p className="muted">Change your temporary password to open your workspace.</p>
        <PasswordChange onChange={setIdentity} /><button className="button" onClick={logout}>Sign out</button>
        {error && <p role="alert">{error}</p>}
      </div>
    </main> : <div className={`shell ${collapsed ? "collapsed" : ""}`}>
      {mobile && <button className="scrim" onClick={() => setMobile(false)} aria-label="Close navigation" />}
      <aside className={`sidebar ${mobile ? "mobile-open" : ""}`}>
        <Link className="brand" href="/" onClick={() => setMobile(false)}><span className="brand-icon"><Compass size={21} /></span>
          <span className="sidebar-text">CareerPilot <small>AI</small></span></Link>
        <div className="workspace-id"><span className="workspace-avatar">{identity.workspace_name[0]}</span>
          <div className="sidebar-text"><strong>{identity.workspace_name}</strong><span>Private workspace</span></div></div>
        <nav aria-label="Main navigation">
          {["Overview", "Workspace", "Planned"].map((group) => <div className="nav-group" key={group}>
            <p className="nav-label sidebar-text">{group}</p>
            {navigation.filter((item) => item.group === group && (!item.admin || identity.role === "admin"))
              .map(({ path: target, label, icon: Icon, planned }) =>
                <Link key={target} href={target} title={label} aria-current={path === target ? "page" : undefined}
                  className={`nav-link ${path === target ? "active" : ""} ${planned ? "planned" : ""}`}
                  onClick={() => setMobile(false)}>
                  <Icon size={17} /><span className="sidebar-text">{label}</span>
                </Link>)}
          </div>)}
        </nav>
        <div className="sidebar-bottom"><span className="sidebar-text">CareerPilot AI · v0.1.0</span>
          <button className="icon-button desktop-toggle" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</button>
          <button className="icon-button close-mobile" aria-label="Close navigation" onClick={() => setMobile(false)}><X size={18} /></button>
        </div>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <div className="breadcrumbs"><button className="icon-button mobile-toggle" aria-label="Open navigation"
            onClick={() => setMobile(true)}><Menu size={21} /></button><span>Workspace</span><ChevronRight size={14} />
            <strong>{current?.label ?? "Dashboard"}</strong></div>
          <div className="top-actions">
            <details className="popover"><summary className="icon-button" aria-label="Theme"><Monitor size={18} /></summary>
              <div className="menu">{["system", "light", "dark"].map((theme) =>
                <button key={theme} onClick={(event) => {
                  localStorage.setItem("cp-theme", theme);
                  document.documentElement.dataset.theme = theme;
                  event.currentTarget.closest("details")?.removeAttribute("open");
                }}>{theme[0].toUpperCase() + theme.slice(1)}</button>)}</div></details>
            <details className="popover"><summary className="icon-button" aria-label="Notifications"><Bell size={18} /></summary>
              <div className="menu notification-menu"><strong>Notifications</strong><p>Notification delivery is planned.</p>
                <Link href="/settings">Notification preferences</Link></div></details>
            <details className="popover"><summary className="account-button" aria-label="Account menu">
              <span className="avatar">{initials}</span><span className="account-name">{identity.display_name}</span><ChevronDown size={14} />
            </summary><div className="menu"><Link href="/account">Account security</Link>
              <button onClick={logout}><LogOut size={15} /> Sign out</button>{error && <p role="alert">{error}</p>}</div></details>
          </div>
        </header>
        <main className="content" id="workspace-main">{children}</main>
      </div>
    </div>}
  </IdentityContext.Provider></QueryClientProvider>;
}
