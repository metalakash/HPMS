import {
  Banknote,
  CalendarClock,
  ClipboardCheck,
  Database,
  FileSpreadsheet,
  FolderKanban,
  Gauge,
  KeyRound,
  LayoutDashboard,
  LineChart,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  TrendingUp,
  Wrench,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** False until the backend exposes REST routes for this area. */
  available: boolean;
  roles?: string[];
  /** Sidebar group the item is listed under (presentation only; order is NAV_ITEMS order). */
  section?: NavSection;
}

export type NavSection = 'portfolio' | 'oversight' | 'admin';

/** Sidebar group headings, in display order. */
export const NAV_SECTIONS: { id: NavSection; label: string }[] = [
  { id: 'portfolio', label: 'Portfolio' },
  { id: 'oversight', label: 'Oversight' },
  { id: 'admin', label: 'Administration' },
];

export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, available: true, section: 'portfolio' },
  { to: '/projects', label: 'Projects', icon: FolderKanban, available: true, section: 'portfolio' },
  { to: '/loans', label: 'Loan accounts', icon: Banknote, available: true, section: 'portfolio' },
  { to: '/projection', label: 'Loan projection', icon: TrendingUp, available: true, section: 'portfolio' },
  {
    to: '/energy-financing',
    label: 'Energy financing',
    icon: Gauge,
    available: true,
    section: 'portfolio',
  },
  {
    to: '/approvals',
    label: 'Approvals',
    icon: ClipboardCheck,
    available: true,
    // Everyone the approval queue shows anything to
    roles: ['maker', 'approver', 'auditor', 'admin'],
    section: 'oversight',
  },
  { to: '/compliance', label: 'Compliance', icon: ShieldCheck, available: true, section: 'oversight' },
  { to: '/analytics', label: 'Analytics', icon: LineChart, available: true, section: 'oversight' },
  { to: '/maintenance', label: 'Maintenance', icon: Wrench, available: true, section: 'oversight' },
  // The report builder is open to the roles that see the whole portfolio
  {
    to: '/reports',
    label: 'Reports',
    icon: FileSpreadsheet,
    available: true,
    roles: ['admin', 'auditor'],
    section: 'oversight',
  },
  { to: '/regulatory', label: 'Regulatory', icon: CalendarClock, available: true, section: 'oversight' },
  {
    to: '/data-sources',
    label: 'Data sources',
    icon: Database,
    available: true,
    roles: ['maker', 'approver', 'auditor', 'admin'],
    section: 'oversight',
  },
  { to: '/security', label: 'Security', icon: KeyRound, available: true, section: 'admin' },
  { to: '/admin', label: 'Admin', icon: Settings, available: true, roles: ['admin'], section: 'admin' },
  {
    to: '/settings',
    label: 'Settings',
    icon: SlidersHorizontal,
    available: true,
    roles: ['admin'],
    section: 'admin',
  },
];

export function visibleNavItems(roles: string[] | undefined): NavItem[] {
  return NAV_ITEMS.filter((item) => !item.roles || item.roles.some((r) => roles?.includes(r)));
}
