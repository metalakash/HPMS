import { useEffect, useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { useMutation } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, Droplets, ShieldCheck } from 'lucide-react';
import { Spinner } from '@/components/common/Spinner';
import { Button } from '@/components/common/Button';
import { Input } from '@/components/common/Field';
import { getErrorMessage } from '@/services/api';
import { authApi } from '@/services/endpoints';
import { wakeServer } from '@/services/serverWake';
import { isSessionValid, useAuthStore } from '@/store/useAuthStore';
import { isMfaChallenge, type TokenResponse } from '@/types/api';

/** How long the server may take before we say it is waking up: a warm server answers well within this. */
const SLOW_MS = 2500;

/** Starts the API as the page opens; 'waking' only once it is slow to answer, 'woke' when it answered after that. */
function useServerWake() {
  const [state, setState] = useState<'checking' | 'waking' | 'ready' | 'woke'>('checking');
  useEffect(() => {
    let live = true;
    let slow = false;
    const timer = window.setTimeout(() => {
      slow = true;
      if (live) setState('waking');
    }, SLOW_MS);
    void wakeServer().then((up) => {
      window.clearTimeout(timer);
      if (live) setState(up ? (slow ? 'woke' : 'ready') : 'checking');
    });
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, []);
  return state;
}

export default function LoginPage() {
  const valid = useAuthStore(isSessionValid);
  const setSession = useAuthStore((s) => s.setSession);
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? '/';

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  // Set once the password is accepted and the account has MFA on; cleared to start over
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState('');
  // Why we are back at the password step (an expired sign-in session), shown until the next attempt
  const [notice, setNotice] = useState('');
  const server = useServerWake();

  const finish = (response: TokenResponse) => {
    setSession(response);
    navigate(from, { replace: true });
  };

  const login = useMutation({
    // A sleeping server is woken first, so the sign-in request itself does not time out on a cold start
    mutationFn: async (credentials: Parameters<typeof authApi.login>[0]) => {
      await wakeServer();
      return authApi.login(credentials);
    },
    onSuccess: (response) => {
      if (isMfaChallenge(response)) {
        setChallenge(response.mfa_token);
        setPassword(''); // not needed any more, do not keep it in memory
      } else {
        finish(response);
      }
    },
  });

  const verify = useMutation({
    mutationFn: authApi.loginMfa,
    onSuccess: finish,
    onError: (error) => {
      // An expired sign-in session cannot be retried with another code: go back to the password step
      const message = getErrorMessage(error);
      if (/expired/i.test(message)) {
        setNotice(message);
        setChallenge(null);
      }
      setCode('');
    },
  });

  if (valid) return <Navigate to={from} replace />;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    setNotice('');
    login.mutate({ username: username.trim(), password });
  };

  const onVerify = (e: FormEvent) => {
    e.preventDefault();
    if (challenge) verify.mutate({ mfa_token: challenge, code: code.trim() });
  };

  const backToPassword = () => {
    setChallenge(null);
    setCode('');
    verify.reset();
    login.reset();
  };

  const activeError = challenge ? verify : login;
  const errorText = notice || (activeError.isError ? getErrorMessage(activeError.error) : '');

  return (
    <main className="flex min-h-full items-center justify-center bg-[radial-gradient(ellipse_80%_50%_at_50%_0%,var(--color-primary-soft),transparent)] px-4 py-12">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex flex-col items-center gap-2 text-center">
          <span
            className="mb-2 grid size-12 place-items-center rounded-xl bg-primary text-primary-fg shadow-pop"
            aria-hidden="true"
          >
            <Droplets className="size-6" />
          </span>
          <h1 className="text-h2 font-semibold">Sign in to HPMS</h1>
          <p className="text-sm text-muted">
            {challenge
              ? 'Enter the code from your authenticator app'
              : 'Use your bank directory (AD) credentials'}
          </p>
          <p role="status" className="min-h-5 text-xs text-muted">
            {server === 'waking' && (
              <span className="inline-flex items-center gap-1.5">
                <Spinner size="sm" label="" /> Waking the server: idle demo servers sleep, so this can take up to a minute.
              </span>
            )}
            {server === 'woke' && (
              <span className="inline-flex items-center gap-1.5 text-success">
                <CheckCircle2 className="size-3.5" aria-hidden="true" /> Server is ready.
              </span>
            )}
          </p>
        </div>
        <form
          onSubmit={challenge ? onVerify : onSubmit}
          className="flex flex-col gap-4 rounded-xl border border-line bg-surface p-6 shadow-pop sm:p-8"
          noValidate
        >
          {errorText && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md bg-danger-soft p-3 text-sm text-danger ring-1 ring-inset ring-current/15"
            >
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              {errorText}
            </div>
          )}

          {challenge ? (
            <>
              <div className="flex items-center gap-2 rounded-md bg-surface-2 px-3 py-2 text-sm text-muted">
                <ShieldCheck className="size-4 shrink-0" aria-hidden="true" />
                Signing in as {username.trim()}
              </div>
              <Input
                label="Authentication code"
                name="code"
                inputMode="text"
                autoComplete="one-time-code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="123456"
                required
                autoFocus
              />
              <p className="-mt-2 text-xs text-muted">
                Lost your device? Enter one of your backup codes (like ABCD-1234) instead. Each works once.
              </p>
              <Button
                type="submit"
                loading={verify.isPending}
                disabled={code.trim().length < 6}
                className="mt-2 w-full"
              >
                Verify
              </Button>
              <Button type="button" variant="ghost" onClick={backToPassword} className="w-full">
                Use a different account
              </Button>
            </>
          ) : (
            <>
              <Input
                label="Username"
                name="username"
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                autoFocus
              />
              <Input
                label="Password"
                name="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <Button
                type="submit"
                loading={login.isPending}
                disabled={!username.trim() || !password}
                className="mt-2 w-full"
              >
                Sign in
              </Button>
            </>
          )}
        </form>
      </div>
    </main>
  );
}
