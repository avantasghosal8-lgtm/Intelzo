import {
  AudioLines,
  BookOpen,
  Cable,
  ChartColumn,
  ClipboardList,
  FlaskConical,
  LayoutDashboard,
  Phone,
  Settings,
  Workflow,
  type LucideIcon,
} from "lucide-react";

import type { Role } from "@/types/api";

export interface NavItem {
  href: string;
  label: string;
  minRole: Role;
  icon: LucideIcon;
  /** Second key of the `g`-then-key keyboard shortcut. */
  shortcut?: string;
}

export interface NavGroup {
  label: string | null;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    label: null,
    items: [
      { href: "/dashboard", label: "Dashboard", minRole: "viewer", icon: LayoutDashboard, shortcut: "d" },
    ],
  },
  {
    label: "Analyze",
    items: [
      { href: "/calls", label: "Calls", minRole: "viewer", icon: Phone, shortcut: "c" },
      { href: "/usage", label: "Usage", minRole: "viewer", icon: ChartColumn, shortcut: "u" },
    ],
  },
  {
    label: "Build",
    items: [
      { href: "/flows", label: "Flows", minRole: "admin", icon: Workflow, shortcut: "f" },
      { href: "/knowledge", label: "Knowledge", minRole: "admin", icon: BookOpen, shortcut: "k" },
      { href: "/forms", label: "Forms", minRole: "admin", icon: ClipboardList, shortcut: "r" },
      { href: "/voice-settings", label: "Voice Settings", minRole: "admin", icon: AudioLines, shortcut: "v" },
    ],
  },
  {
    label: "Deploy",
    items: [
      { href: "/endpoints", label: "Endpoints", minRole: "admin", icon: Cable, shortcut: "e" },
      { href: "/test-agent", label: "Test Agent", minRole: "admin", icon: FlaskConical, shortcut: "t" },
    ],
  },
  {
    label: null,
    items: [{ href: "/settings", label: "Settings", minRole: "admin", icon: Settings, shortcut: "s" }],
  },
];

export const NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

/** Page titles for breadcrumbs, keyed by first path segment. */
export const SEGMENT_TITLES: Record<string, string> = {
  dashboard: "Dashboard",
  calls: "Calls",
  "voice-settings": "Voice Settings",
  flows: "Flows",
  knowledge: "Knowledge",
  forms: "Forms",
  endpoints: "Endpoints",
  "test-agent": "Test Agent",
  usage: "Usage",
  settings: "Settings",
};
