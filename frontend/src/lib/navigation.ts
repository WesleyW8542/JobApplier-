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
  Settings,
  Settings2,
  UserRound,
  type LucideIcon,
} from "lucide-react";

type NavItem = { href: string; label: string; icon: LucideIcon };
type SettingsItem = NavItem & { description: string };

export const mainNav: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/jobs", label: "Jobs", icon: Search },
  { href: "/applications", label: "Applications", icon: BriefcaseBusiness },
  { href: "/clarifications", label: "Questions", icon: MessageCircleQuestion },
  { href: "/inbox", label: "Inbox", icon: Inbox },
  { href: "/profile", label: "Profile", icon: UserRound },
  { href: "/settings", label: "Settings", icon: Settings },
];

export const settingsGroups: { label: string; items: SettingsItem[] }[] = [
  {
    label: "Connections",
    items: [
      { href: "/email", label: "Email", icon: Mail, description: "Connect Gmail for recruitment updates." },
      { href: "/providers", label: "AI providers", icon: Bot, description: "Connect Claude or ChatGPT and set usage limits." },
      { href: "/accounts", label: "Portal accounts", icon: KeyRound, description: "Manage employer logins in your credential vault." },
    ],
  },
  {
    label: "Automation and reports",
    items: [
      { href: "/automation", label: "Automation", icon: Settings2, description: "Set schedules, operating mode, and application limits." },
      { href: "/reports", label: "Reports", icon: Activity, description: "Manage daily reports and review alerts." },
    ],
  },
  {
    label: "Application materials",
    items: [
      { href: "/documents", label: "Documents", icon: FileText, description: "Upload and review your résumé and other files." },
      { href: "/knowledge", label: "Knowledge base", icon: BookOpen, description: "Add optional notes for application answers." },
    ],
  },
];

export function navCurrent(pathname: string, href: string): "page" | "location" | undefined {
  const matches = (route: string) => pathname === route || (route !== "/" && pathname.startsWith(route + "/"));
  if (matches(href)) return "page";
  if (href === "/settings" && settingsGroups.some(({ items }) => items.some((item) => matches(item.href)))) {
    return "location";
  }
}
