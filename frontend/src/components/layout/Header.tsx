import { useNavigate } from 'react-router';
import { LogOut, Menu } from 'lucide-react';
import { authApi } from '@/services/endpoints';
import { useAuthStore } from '@/store/useAuthStore';
import { useUIStore } from '@/store/useUIStore';
import { NotificationBell } from './NotificationBell';
import { LanguageToggle, ThemeToggle } from './Toggles';

/** Shared look for the header's icon-only buttons: one size, quiet until hovered. */
const headerIconButton =
  'inline-flex size-8 items-center justify-center rounded-md text-muted transition-colors duration-150 hover:bg-surface-2 hover:text-fg';

function initials(name: string | undefined): string {
  if (!name) return '';
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const letters = parts.length > 1 ? [parts[0], parts[parts.length - 1]] : parts;
  return letters.map((part) => Array.from(part)[0] ?? '').join('').toUpperCase();
}

export function Header() {
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const sidebarOpen = useUIStore((s) => s.sidebarOpen);
  const setSidebarOpen = useUIStore((s) => s.setSidebarOpen);
  const navigate = useNavigate();

  const handleLogout = async () => {
    // The server revokes the token (it needs the token to do so), then the session is cleared. Waiting for it
    // means a sign-out is final before the screen changes; an unreachable server only delays it a few seconds.
    await authApi.logout().catch(() => undefined);
    logout();
    navigate('/login', { replace: true });
  };

  const displayName = user?.full_name ?? user?.username;

  return (
    <header className="flex h-14 shrink-0 items-center gap-1 border-b border-line bg-surface px-4 sm:px-6">
      <button
        type="button"
        onClick={() => setSidebarOpen(true)}
        className={`${headerIconButton} -ml-1.5 lg:hidden`}
        aria-label="Open navigation"
        aria-controls="app-sidebar"
        aria-expanded={sidebarOpen}
      >
        <Menu className="size-5" aria-hidden="true" />
      </button>
      <div className="flex-1" />
      <LanguageToggle />
      <ThemeToggle />
      <NotificationBell />
      <span className="mx-2 hidden h-6 w-px bg-line sm:block" aria-hidden="true" />
      <div className="hidden items-center gap-2.5 sm:flex">
        <span
          className="grid size-7 shrink-0 place-items-center rounded-full bg-primary-soft text-2xs font-semibold text-primary"
          aria-hidden="true"
        >
          {initials(displayName)}
        </span>
        <div className="text-left">
          <p className="text-[13px] font-medium leading-tight">{displayName}</p>
          <p className="text-2xs text-muted">{user?.roles.join(', ')}</p>
        </div>
      </div>
      <button
        type="button"
        onClick={() => void handleLogout()}
        className={`${headerIconButton} ml-1`}
        aria-label="Sign out"
        title="Sign out"
      >
        <LogOut className="size-5" aria-hidden="true" />
      </button>
    </header>
  );
}
