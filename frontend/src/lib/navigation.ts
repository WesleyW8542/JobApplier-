import {
  Activity,
  BookOpen,
  Bot,
  BriefcaseBusiness,
  FileText,
  Inbox,
  KeyRound,
  LayoutDashboard,
  Mail,
  MessageCircleQuestion,
  Search,
  Settings2,
  UserRound,
  type LucideIcon,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  description: string;
  /** Roadmap milestone that makes this page functional (see docs/ROADMAP.md). */
  milestone: number;
};

export type NavGroup = { label: string; items: NavItem[] };

export const navGroups: NavGroup[] = [
  {
    label: "Workspace",
    items: [
      { href: "/", label: "Overview", icon: LayoutDashboard, milestone: 1, description: "Automation status, activity and what needs your attention." },
      { href: "/jobs", label: "Job Discovery", icon: Search, milestone: 6, description: "Recently posted jobs from the boards you follow, with explained match scores." },
      { href: "/applications", label: "Applications", icon: BriefcaseBusiness, milestone: 8, description: "Track every application from discovery to offer." },
      { href: "/clarifications", label: "Clarifications", icon: MessageCircleQuestion, milestone: 9, description: "Questions the agent could not answer reliably on its own." },
      { href: "/inbox", label: "Recruitment Inbox", icon: Inbox, milestone: 16, description: "Confirmations, assessments, interviews and deadlines from your email." },
    ],
  },
  {
    label: "You",
    items: [
      { href: "/profile", label: "Candidate Profile", icon: UserRound, milestone: 2, description: "Your confirmed profile, the source of truth for every application." },
      { href: "/documents", label: "Documents", icon: FileText, milestone: 3, description: "Resumes, transcripts, cover letters and supporting files." },
      { href: "/knowledge", label: "Knowledge Base", icon: BookOpen, milestone: 4, description: "Markdown notes about your experience that ground generated answers." },
    ],
  },
  {
    label: "Connections",
    items: [
      { href: "/accounts", label: "Accounts & Credentials", icon: KeyRound, milestone: 10, description: "Career portal accounts in your encrypted credential vault." },
      { href: "/email", label: "Email Connections", icon: Mail, milestone: 11, description: "Connect Gmail or Outlook through official OAuth." },
      { href: "/providers", label: "AI Providers", icon: Bot, milestone: 5, description: "Choose Claude Code, Codex or an API provider, with fallbacks and limits." },
    ],
  },
  {
    label: "System",
    items: [
      { href: "/automation", label: "Automation", icon: Settings2, milestone: 14, description: "Schedules, operating mode, submission permissions and daily limits." },
      { href: "/reports", label: "Reports & Activity", icon: Activity, milestone: 15, description: "Daily reports, statistics, errors and AI usage." },
    ],
  },
];

export const allNavItems = navGroups.flatMap((g) => g.items);

export function findNavItem(href: string): NavItem {
  const item = allNavItems.find((i) => i.href === href);
  if (!item) throw new Error(`Unknown nav item: ${href}`);
  return item;
}
