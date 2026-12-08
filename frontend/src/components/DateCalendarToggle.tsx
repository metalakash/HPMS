/**
 * DateCalendarToggle: Switch between BS (Bikram Sambat) and AD (Anno Domini) dates
 */

import { useEffect, useState } from 'react';

export interface CalendarPreference {
  format: 'ad' | 'bs';
}

/** The saved preference, read once when a component mounts. */
function savedFormat(): 'ad' | 'bs' {
  try {
    const saved = localStorage.getItem('calendar-format');
    return saved === 'bs' ? 'bs' : 'ad';
  } catch {
    // Ignore localStorage errors
    return 'ad';
  }
}

/**
 * Global calendar toggle component - displays in header or sidebar
 */
export function DateCalendarToggle() {
  const [calendarFormat, setCalendarFormat] = useState<'ad' | 'bs'>(savedFormat);

  const handleToggle = (format: 'ad' | 'bs') => {
    setCalendarFormat(format);
    try {
      localStorage.setItem('calendar-format', format);
    } catch {
      // Ignore localStorage errors
    }
  };

  return (
    <div className="flex items-center gap-1 rounded-lg border border-line bg-surface-2 p-1">
      <button
        type="button"
        aria-pressed={calendarFormat === 'ad'}
        onClick={() => handleToggle('ad')}
        className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
          calendarFormat === 'ad'
            ? 'bg-primary text-primary-fg'
            : 'text-muted hover:text-fg'
        }`}
      >
        AD
      </button>
      <button
        type="button"
        aria-pressed={calendarFormat === 'bs'}
        onClick={() => handleToggle('bs')}
        className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
          calendarFormat === 'bs'
            ? 'bg-primary text-primary-fg'
            : 'text-muted hover:text-fg'
        }`}
      >
        BS
      </button>
    </div>
  );
}

/**
 * Hook to get current calendar format preference
 */
export function useCalendarFormat() {
  const [format, setFormat] = useState<'ad' | 'bs'>(savedFormat);

  useEffect(() => {
    // Listen for changes
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === 'calendar-format' && (e.newValue === 'ad' || e.newValue === 'bs')) {
        setFormat(e.newValue);
      }
    };

    window.addEventListener('storage', handleStorageChange);
    return () => window.removeEventListener('storage', handleStorageChange);
  }, []);

  return format;
}
