import { BellRing, BriefcaseBusiness, House, Inbox, ScanSearch, Settings2, UserRound } from "lucide-react";

export const primary = [
  { path: "/", label: "Home", icon: House },
  { path: "/actions", label: "Decisions", icon: BellRing },
  { path: "/jobs", label: "Jobs", icon: ScanSearch },
  { path: "/applications", label: "Applications", icon: BriefcaseBusiness },
  { path: "/mailbox", label: "Recruitment", icon: Inbox },
];
export const secondary = [
  { path: "/profile", label: "My profile", icon: UserRound },
  { path: "/settings", label: "Settings", icon: Settings2 },
];

// Route links sit above local ?tab= controls so each page retains its own history and drafts.
export const sections: Record<string, { path: string; label: string }[]> = {
  "/": [{ path: "/", label: "Overview" }, { path: "/agent", label: "Agent activity" }],
  "/jobs": [{ path: "/jobs", label: "Discovery" }, { path: "/assessments", label: "Assessments" }],
  "/applications": [
    { path: "/applications", label: "Overview" }, { path: "/documents", label: "Documents" },
    { path: "/analytics", label: "Insights" },
  ],
  "/mailbox": [{ path: "/mailbox", label: "Inbox" }, { path: "/interviews", label: "Interviews" }],
  "/settings": [
    { path: "/settings", label: "Preferences" }, { path: "/integrations", label: "Connections" },
    { path: "/executions", label: "Advanced" },
  ],
};

export const navigation: { path: string; label: string; admin?: boolean; planned?: boolean }[] = [
  ...primary, ...secondary,
  ...Object.values(sections).flatMap(group => group.slice(1)),
  { path: "/browser", label: "Live Browser" },
  { path: "/administration", label: "Platform administration", admin: true },
  { path: "/account", label: "Account security" },
  { path: "/approvals", label: "Approval Queue", planned: true },
];

export function workspaceArea(path: string) {
  const route = path.startsWith("/jobs/") ? "/jobs" : path === "/browser" ? "/executions" : path;
  const root = Object.keys(sections).find(key => sections[key].some(item => item.path === route)) ?? route;
  return { route, root, title: navigation.find(item => item.path === root)?.label, links: sections[root] };
}
