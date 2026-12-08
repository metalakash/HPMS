import { Monitor, Moon, Sun } from 'lucide-react';
import { useUIStore, type ThemePreference } from '@/store/useUIStore';

const NEXT_THEME: Record<ThemePreference, ThemePreference> = {
  light: 'dark',
  dark: 'system',
  system: 'light',
};
const THEME_ICON = { light: Sun, dark: Moon, system: Monitor };

// Matches the header's other icon buttons.
const quietButton = 'rounded-md text-muted transition-colors duration-150 hover:bg-surface-2 hover:text-fg';

export function ThemeToggle() {
  const theme = useUIStore((s) => s.theme);
  const setTheme = useUIStore((s) => s.setTheme);
  const Icon = THEME_ICON[theme];
  const label = `Theme: ${theme}. Switch to ${NEXT_THEME[theme]}`;

  return (
    <button
      type="button"
      onClick={() => setTheme(NEXT_THEME[theme])}
      className={`${quietButton} inline-flex size-8 items-center justify-center`}
      aria-label={label}
      title={label}
    >
      <Icon className="size-5" aria-hidden="true" />
    </button>
  );
}

export function LanguageToggle() {
  const language = useUIStore((s) => s.language);
  const setLanguage = useUIStore((s) => s.setLanguage);
  const next = language === 'en' ? 'ne' : 'en';

  return (
    <button
      type="button"
      onClick={() => setLanguage(next)}
      className={`${quietButton} inline-flex h-8 items-center px-2.5 text-sm font-medium`}
      aria-label={next === 'ne' ? 'Switch to Nepali' : 'Switch to English'}
      lang={next}
    >
      {next === 'ne' ? 'नेपाली' : 'English'}
    </button>
  );
}
