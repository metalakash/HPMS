import { useEffect, useRef } from 'react';
import { X } from 'lucide-react';
import { Spinner } from '@/components/common/Spinner';
import { cn } from '@/utils/cn';
import type { DetailDrawerProps } from '@/types/modal';

/**
 * DetailDrawer: Right-aligned slide-over drawer for displaying drill-down details.
 * Used for viewing detailed information without navigating away from current page.
 */
export function DetailDrawer({
  isOpen,
  onClose,
  title,
  children,
  loading = false,
  footer,
}: DetailDrawerProps) {
  const contentRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isOpen) return;

    // Prevent body scroll when drawer is open
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    // Handle click outside (backdrop click)
    const handleBackdropClick = (e: MouseEvent) => {
      if (contentRef.current && !contentRef.current.contains(e.target as Node)) {
        onClose();
      }
    };

    // Handle escape key
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };

    // Add event listeners
    document.addEventListener('mousedown', handleBackdropClick);
    document.addEventListener('keydown', handleEscape);

    return () => {
      document.removeEventListener('mousedown', handleBackdropClick);
      document.removeEventListener('keydown', handleEscape);
      document.body.style.overflow = originalOverflow;
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex" role="presentation">
      {/* Backdrop overlay */}
      <div
        className="absolute inset-0 bg-overlay backdrop-blur-[2px] motion-safe:animate-fade-in"
        aria-hidden="true"
      />

      {/* Drawer content - slides in from right */}
      <div
        ref={contentRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="drawer-title"
        className={cn(
          'relative z-10 ml-auto flex h-full w-full flex-col border-l border-line bg-surface',
          'max-w-md shadow-dialog',
          'motion-safe:animate-drawer-in',
          'sm:max-w-lg',
        )}
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-4 border-b border-line px-6 py-4">
          <h2
            id="drawer-title"
            className="min-w-0 text-lg font-semibold text-fg"
          >
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="-mr-1.5 inline-flex shrink-0 rounded-md p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-fg"
            aria-label="Close drawer"
          >
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>

        {/* Body - scrollable */}
        <div className="flex-1 overflow-y-auto px-6 py-4">
          {loading ? (
            <div className="flex items-center justify-center py-8 text-primary">
              <Spinner />
            </div>
          ) : (
            children
          )}
        </div>

        {/* Footer */}
        {footer && (
          <div className="border-t border-line bg-surface-2/50 px-6 py-4">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
