import { Compass } from 'lucide-react';
import { Link } from 'react-router';

export default function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 px-4 py-12 text-center">
      <span
        className="flex size-14 items-center justify-center rounded-full bg-primary-soft text-primary"
        aria-hidden="true"
      >
        <Compass className="size-7" />
      </span>
      {/* The page's only heading, so it is announced as the page title */}
      <h1 className="text-h2 font-semibold">Page not found</h1>
      <p className="max-w-md text-muted">The page you were looking for doesn't exist.</p>
      <Link
        to="/"
        className="mt-2 inline-flex h-10 items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-primary-fg transition-colors hover:bg-primary-hover"
      >
        Go to dashboard
      </Link>
    </div>
  );
}
