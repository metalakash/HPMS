import { useEffect } from 'react';
import { NavLink } from 'react-router';
import { Droplets, X } from 'lucide-react';
import { useAuthStore } from '@/store/useAuthStore';
import { useUIStore } from '@/store/useUIStore';
import { cn } from '@/utils/cn';
import { NAV_SECTIONS, visibleNavItems, type NavItem } from './navigation';

function NavItemLink({ item, onNavigate }: { item: NavItem; onNavigate: () => void }) {
  const { to, label, icon: Icon, available } = item;
  return (
    <li>
      <NavLink
        to={to}
        end={to === '/'}
        onClick={onNavigate}
        className={({ isActive }) =>
          cn(
            'group relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors duration-150',
            // A bar on the sidebar's edge marks the current page alongside the tint
            "before:absolute before:inset-y-1 before:-left-2 before:w-[3px] before:rounded-r-sm before:content-['']",
            isActive
              ? 'bg-chrome-active text-white before:bg-chrome-accent'
              : 'text-chrome-fg before:bg-transparent hover:bg-chrome-hover hover:text-white',
          )
        }
      >
        <Icon className="size-4 shrink-0 opacity-80" aria-hidden="true" />
        <span className="flex-1 truncate">{label}</span>
        {!available && <span className="text-2xs font-normal text-chrome-muted">Soon</span>}
      </NavLink>
    </li>
  );
}

export function Sidebar() {
  const roles = useAuthStore((s) => s.user?.roles);
  const open = useUIStore((s) => s.sidebarOpen);
  const setOpen = useUIStore((s) => s.setSidebarOpen);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, setOpen]);

  const items = visibleNavItems(roles);
  const close = () => setOpen(false);
  // Items keep their NAV_ITEMS order; any without a section lead the list ungrouped.
  const ungrouped = items.filter((item) => !item.section);
  const groups = NAV_SECTIONS.map((section) => ({
    ...section,
    items: items.filter((item) => item.section === section.id),
  })).filter((group) => group.items.length > 0);

  return (
    <>
      {/* Backdrop for the off-canvas drawer below lg */}
      <div
        aria-hidden="true"
        onClick={close}
        className={cn('fixed inset-0 z-30 bg-overlay motion-safe:animate-fade-in lg:hidden', !open && 'hidden')}
      />
      <aside
        id="app-sidebar"
        className={cn(
          'fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-chrome-line bg-chrome transition-transform duration-200',
          'lg:static lg:translate-x-0',
          open ? 'translate-x-0 shadow-dialog lg:shadow-none' : '-translate-x-full',
        )}
      >
        <div className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-chrome-line px-4">
          <span className="flex items-center gap-2.5">
            <span
              className="grid size-7 place-items-center rounded-md bg-chrome-accent/15 text-chrome-accent ring-1 ring-inset ring-chrome-accent/30"
              aria-hidden="true"
            >
              <Droplets className="size-4" />
            </span>
            <span className="flex flex-col leading-none">
              <span className="text-sm font-semibold tracking-wide text-white">HPMS</span>
              <span className="mt-1 text-2xs text-chrome-muted">Hydropower portfolio</span>
            </span>
          </span>
          <button
            type="button"
            onClick={close}
            className="rounded-md p-1.5 text-chrome-muted transition-colors hover:bg-chrome-hover hover:text-white lg:hidden"
            aria-label="Close navigation"
          >
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>
        <nav aria-label="Main" className="flex-1 overflow-y-auto px-2 py-3 [scrollbar-color:var(--c-chrome-line)_transparent]">
          {ungrouped.length > 0 && (
            <ul className="mb-4 flex flex-col gap-0.5">
              {ungrouped.map((item) => (
                <NavItemLink key={item.to} item={item} onNavigate={close} />
              ))}
            </ul>
          )}
          {groups.map((group, index) => (
            <div key={group.id} className={cn(index > 0 && 'mt-4')}>
              <p
                id={`nav-section-${group.id}`}
                className="mb-1 px-2.5 text-2xs font-semibold uppercase tracking-widest text-chrome-muted"
              >
                {group.label}
              </p>
              <ul aria-labelledby={`nav-section-${group.id}`} className="flex flex-col gap-0.5">
                {group.items.map((item) => (
                  <NavItemLink key={item.to} item={item} onNavigate={close} />
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </aside>
    </>
  );
}
