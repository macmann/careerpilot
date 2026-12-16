"use client";

import {
  Activity,
  useEffect,
  useId,
  useState,
  useSyncExternalStore,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { usePathname, useSearchParams } from "next/navigation";

type Tab = {
  id: string;
  label: string;
  icon?: ReactNode;
  description?: string;
  content: ReactNode;
};
type Props = {
  label: string;
  tabs: Tab[];
  vertical?: boolean;
  legacy?: Record<string, string>;
  fallback?: string;
  advancedFrom?: string;
};

function subscribeToHash(update: () => void) {
  window.addEventListener("hashchange", update);
  window.addEventListener("popstate", update);
  return () => {
    window.removeEventListener("hashchange", update);
    window.removeEventListener("popstate", update);
  };
}

function moveFocus(event: KeyboardEvent<HTMLAnchorElement>, vertical: boolean) {
  const container = event.currentTarget.closest("nav");
  if (!container) return;
  const links = Array.from(container.querySelectorAll<HTMLAnchorElement>("a")).filter(
    (link) => link.getClientRects().length,
  );
  const index = links.indexOf(event.currentTarget);
  const direction =
    vertical && window.matchMedia("(min-width: 769px)").matches
      ? ["ArrowUp", "ArrowDown"]
      : ["ArrowLeft", "ArrowRight"];
  let next = index;
  if (event.key === "Home") next = 0;
  else if (event.key === "End") next = links.length - 1;
  else if (event.key === direction[0]) next = (index - 1 + links.length) % links.length;
  else if (event.key === direction[1]) next = (index + 1) % links.length;
  else return;
  event.preventDefault();
  links[next]?.focus();
}

export function TabSections({ label, tabs, vertical = false, legacy, fallback, advancedFrom }: Props) {
  const id = useId();
  const pathname = usePathname();
  const query = useSearchParams();
  const hash = useSyncExternalStore(
    subscribeToHash,
    () => window.location.hash.slice(1),
    () => null,
  );
  // Fragments are client-only. Resolve a legacy link before subscribing to panel data.
  const pendingLegacy = legacy && !query.has("tab") && hash === null;
  const requested = query.get("tab") ?? (hash ? legacy?.[hash] : undefined) ?? fallback;
  const selected = tabs.find((tab) => tab.id === requested)?.id ?? tabs[0].id;
  const [visited, setVisited] = useState<string[]>(pendingLegacy ? [] : [selected]);
  if (!pendingLegacy && !visited.includes(selected)) setVisited([...visited, selected]);

  useEffect(() => {
    const link = document.getElementById(`${id}-${selected}`);
    const strip = link?.closest("nav");
    if (!link || !strip || strip.scrollWidth <= strip.clientWidth) return;
    const active = link.getBoundingClientRect();
    const bounds = strip.getBoundingClientRect();
    if (active.left < bounds.left || active.right > bounds.right) {
      strip.scrollLeft += active.left - bounds.left - 4;
    }
  }, [id, selected]);

  const split = tabs.findIndex((tab) => tab.id === advancedFrom);
  const links = tabs.map((tab) => {
    const params = new URLSearchParams(query.toString());
    params.set("tab", tab.id);
    const href = `${pathname}?${params}`;
    return (
      <a
        key={tab.id}
        id={`${id}-${tab.id}`}
        href={href}
        aria-current={tab.id === selected ? "page" : undefined}
        onKeyDown={(event) => moveFocus(event, vertical)}
        onClick={(event) => {
          if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          if (tab.id !== selected || hash || !query.has("tab")) window.history.pushState(null, "", href);
        }}
      >
        {tab.icon && (
          <span className="section-tab-icon" aria-hidden="true">
            {tab.icon}
          </span>
        )}
        {tab.label}
      </a>
    );
  });
  return (
    <div className={vertical ? "tab-layout tab-layout-vertical" : "tab-layout"}>
      <nav className="section-tabs" aria-label={label}>
        {split < 0 ? (
          links
        ) : (
          <>
            {links.slice(0, split)}
            <details
              className="more-settings"
              open={tabs.slice(split).some((tab) => tab.id === selected) || undefined}
            >
              <summary>Detailed settings</summary>
              {links.slice(split)}
            </details>
          </>
        )}
      </nav>
      {/* Keep visited form drafts while Activity disconnects their effects and query subscriptions. */}
      <div className="tab-content">
        {!pendingLegacy &&
          tabs
            .filter((tab) => visited.includes(tab.id))
            .map((tab) => (
              <Activity key={tab.id} mode={tab.id === selected ? "visible" : "hidden"}>
                <section className="tab-panel" aria-labelledby={`${id}-${tab.id}`}>
                  {tab.description && <p className="muted">{tab.description}</p>}
                  {tab.content}
                </section>
              </Activity>
            ))}
      </div>
    </div>
  );
}
