import { Activity, BadgeCheck, BellRing, Bot, BriefcaseBusiness, ChartNoAxesCombined, FileText, Inbox,
  LayoutDashboard, ListChecks, Plug, ScanSearch, Settings2, Shield, SquareTerminal, UserRound } from "lucide-react";

export const navigation = [
  { path: "/", label: "Dashboard", icon: LayoutDashboard, group: "Workspace" },
  { path: "/jobs", label: "Discovered Jobs", icon: ScanSearch, group: "Workspace" },
  { path: "/applications", label: "Applications", icon: BriefcaseBusiness, group: "Workspace" },
  { path: "/documents", label: "Documents", icon: FileText, group: "Workspace" },
  { path: "/assessments", label: "Assessments", icon: ListChecks, group: "Workspace" },
  { path: "/mailbox", label: "Recruitment Inbox", icon: Inbox, group: "Recruitment" },
  { path: "/interviews", label: "Interviews", icon: ListChecks, group: "Recruitment" },
  { path: "/agent", label: "Agent", icon: Bot, group: "Automation" },
  { path: "/browser", label: "Live Browser", icon: SquareTerminal, group: "Automation" },
  { path: "/actions", label: "Action Required", icon: BellRing, group: "Automation" },
  { path: "/executions", label: "Execution History", icon: Activity, group: "Automation" },
  { path: "/analytics", label: "Analytics", icon: ChartNoAxesCombined, group: "Insights" },
  { path: "/profile", label: "Candidate Profile", icon: UserRound, group: "Configuration" },
  { path: "/settings", label: "Agent Settings", icon: Settings2, group: "Configuration" },
  { path: "/integrations", label: "Connected Accounts", icon: Plug, group: "Configuration" },
  { path: "/administration", label: "Platform Administration", icon: Shield, group: "Administration", admin: true },
  { path: "/account", label: "Account Security", icon: BadgeCheck, group: "Account" },
  { path: "/approvals", label: "Approval Queue", icon: ListChecks, group: "Account", planned: true },
];

export const navigationGroups = ["Workspace", "Recruitment", "Automation", "Insights", "Configuration", "Administration"];
