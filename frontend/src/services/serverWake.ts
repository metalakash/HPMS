/**
 * Free hosting puts an idle API to sleep, and the first request after that can take most of a minute: longer than
 * a normal request may wait. The sign-in page calls wakeServer() as it opens, so the server is starting while the
 * user types, and sign-in waits for it rather than timing out.
 */
import { api } from './api';

/** Long enough for a cold start on the free plan. */
const WAKE_TIMEOUT_MS = 120_000;

let waking: Promise<boolean> | null = null;

/** Resolves true once the API answers, false if it never does. Started once per page load. */
export function wakeServer(): Promise<boolean> {
  waking ??= api
    .get('/api/v1/health', { timeout: WAKE_TIMEOUT_MS })
    .then(() => true)
    .catch(() => {
      waking = null; // let a later attempt try again
      return false;
    });
  return waking;
}

/** For tests: forget the last wake-up. */
export function resetServerWake() {
  waking = null;
}
