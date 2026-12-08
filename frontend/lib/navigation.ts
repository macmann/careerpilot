import { Activity, BadgeCheck, BriefcaseBusiness, ChartNoAxesCombined, FileText, Inbox,
  LayoutDashboard, ListChecks, Plug, ScanSearch, Settings2, Shield, SquareTerminal, UserRound } from "lucide-react";

export const navigation = [
  { path: "/", label: "Dashboard", icon: LayoutDashboard, group: "Overview" },
  { path: "/executions", label: "Execution History", icon: Activity, group: "Overview" },
  { path: "/profile", label: "Candidate Profile", icon: UserRound, group: "Workspace" },
  { path: "/documents", label: "Documents", icon: FileText, group: "Workspace" },
  { path: "/settings", label: "Agent Settings", icon: Settings2, group: "Workspace" },
  { path: "/integrations", label: "Integrations", icon: Plug, group: "Workspace" },
  { path: "/administration", label: "Administration", icon: Shield, group: "Workspace", admin: true },
  { path: "/assessments", label: "Assessments", icon: ListChecks, group: "Workspace" },
  { path: "/jobs", label: "Discovered Jobs", icon: ScanSearch, group: "Workspace" },
  { path: "/applications", label: "Applications", icon: BriefcaseBusiness, group: "Workspace" },
  { path: "/approvals", label: "Approval Queue", icon: ListChecks, group: "Planned", planned: true },
  { path: "/browser", label: "Live Browser", icon: SquareTerminal, group: "Workspace" },
  { path: "/mailbox", label: "Recruitment Inbox", icon: Inbox, group: "Workspace" },
  { path: "/interviews", label: "Interviews", icon: ListChecks, group: "Workspace" },
  { path: "/analytics", label: "Analytics", icon: ChartNoAxesCombined, group: "Workspace" },
  { path: "/account", label: "Account Security", icon: BadgeCheck, group: "Account" },
];
