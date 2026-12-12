import React, { useMemo, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Circle,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  Terminal,
  User,
} from 'lucide-react';
import { ApiError, api, setAuthToken } from '../api/client';
import { useIdeStore } from '../store/useIdeStore';

function formatAuthError(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.body && typeof err.body === 'object') {
      const b = err.body as Record<string, unknown>;
      if (typeof b.detail === 'string') return b.detail;
      if (Array.isArray(b.detail) && b.detail.length > 0) {
        const first = b.detail[0] as Record<string, unknown>;
        if (typeof first?.msg === 'string') return first.msg;
      }
    }
    return err.message;
  }
  return err instanceof Error ? err.message : fallback;
}

interface PasswordRule {
  id: string;
  label: string;
  met: boolean;
}

function evaluatePasswordRules(password: string): {
  rules: PasswordRule[];
  allMet: boolean;
  strengthLabel: 'Empty' | 'Weak' | 'Fair' | 'Strong';
  strengthPct: number;
  strengthColor: string;
} {
  const rules: PasswordRule[] = [
    { id: 'len', label: 'At least 8 characters', met: password.length >= 8 },
    { id: 'upper', label: 'At least one uppercase letter (A–Z)', met: /[A-Z]/.test(password) },
    { id: 'lower', label: 'At least one lowercase letter (a–z)', met: /[a-z]/.test(password) },
    { id: 'digit', label: 'At least one digit (0–9)', met: /\d/.test(password) },
    { id: 'special', label: 'At least one special character (e.g. @, #, $, !, *)', met: /[^A-Za-z0-9]/.test(password) },
  ];
  const score = rules.filter((r) => r.met).length;
  const allMet = score === rules.length;
  let strengthLabel: 'Empty' | 'Weak' | 'Fair' | 'Strong' = 'Empty';
  let strengthColor = 'bg-[#262A33]';
  if (password.length > 0) {
    if (score <= 2) {
      strengthLabel = 'Weak';
      strengthColor = 'bg-[#EF4444]';
    } else if (score <= 4) {
      strengthLabel = 'Fair';
      strengthColor = 'bg-[#F59E0B]';
    } else {
      strengthLabel = 'Strong';
      strengthColor = 'bg-[#10B981]';
    }
  }
  return {
    rules,
    allMet,
    strengthLabel,
    strengthPct: Math.round((score / rules.length) * 100),
    strengthColor,
  };
}

const AuthShell: React.FC<{
  title: string;
  subtitle: string;
  children: React.ReactNode;
}> = ({ title, subtitle, children }) => {
  const setView = useIdeStore((s) => s.setView);

  return (
    <div className="ide-fluted-bg min-h-screen text-[#F2F2F2] flex flex-col justify-between px-4 py-8">
      <div className="mx-auto w-full max-w-md flex items-center justify-between">
        <button
          type="button"
          onClick={() => setView('liquid-glass')}
          className="inline-flex items-center gap-1.5 text-xs text-[#A0A0A0] hover:text-[#F2F2F2] transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Back to Home</span>
        </button>
        <span className="text-[11px] font-mono text-[#707070]">ISOLATED ENGINEERING IDE</span>
      </div>

      <div className="mx-auto my-6 w-full max-w-md rounded-2xl border border-white/[0.11] bg-[#101010]/85 backdrop-blur-xl shadow-2xl overflow-hidden">
        <div className="border-b border-white/[0.09] bg-white/[0.025] px-6 py-5">
          <div className="flex items-center gap-2.5 mb-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-white/[0.15] bg-white/[0.04] text-[#F2F2F2]">
              <Terminal className="h-4 w-4" />
            </div>
            <div>
              <div className="text-xs font-semibold tracking-[0.16em] text-[#F2F2F2]">POLYGLOT</div>
              <div className="text-[10px] text-[#707070]">Multi-Language AI Engineering Workspace</div>
            </div>
          </div>
          <h1 className="text-lg font-medium tracking-tight text-[#F2F2F2]">{title}</h1>
          <p className="mt-1 text-xs text-[#A0A0A0]">{subtitle}</p>
        </div>

        <div className="p-6">{children}</div>
      </div>

      <div className="text-center text-[11px] text-[#707070]">
        PBKDF2-SHA256 Password Hashing · SHA-256 Session Tokens · Isolated Sandbox Execution
      </div>
    </div>
  );
};

export const SignInPage: React.FC = () => {
  const { setView, setAuthUser, setAuthErrorBanner } = useIdeStore();
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    const identTrim = identifier.trim();
    if (identTrim.length < 2) {
      setErrorMsg('Please enter your username or email address.');
      return;
    }
    if (!password) {
      setErrorMsg('Please enter your password.');
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await api.login({ username_or_email: identTrim, password });
      setAuthToken(res.token);
      let verifiedUser = res.user;
      try {
        verifiedUser = await api.me();
      } catch {
        /* fallback to login user payload if /me is transiently unavailable right after login */
      }
      setAuthUser(verifiedUser);
      setAuthErrorBanner(null);
      setView('ide');
    } catch (err) {
      setErrorMsg(formatAuthError(err, 'Unable to sign in. Please verify your credentials.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in with your username or email to access the IDE, debugger, and projects."
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
        {errorMsg && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded border border-[#EF4444]/50 bg-[#EF4444]/10 px-3 py-2 text-xs text-[#EF4444]"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="space-y-1.5">
          <label htmlFor="signin-identifier" className="block text-xs font-medium text-[#F3F4F6]">
            Username or Email
          </label>
          <div className="relative">
            <User className="h-4 w-4 text-[#9CA3AF] absolute left-3 top-2.5" />
            <input
              id="signin-identifier"
              type="text"
              autoComplete="username"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="alex_dev or alex@example.com"
              className="w-full rounded border border-[#262A33] bg-[#121212] pl-9 pr-3 py-2 text-xs text-[#F3F4F6] placeholder-[#9CA3AF]/50 focus:border-[#10B981] focus:outline-none"
              disabled={submitting}
              required
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <label htmlFor="signin-password" className="block text-xs font-medium text-[#F3F4F6]">
            Password
          </label>
          <div className="relative">
            <Lock className="h-4 w-4 text-[#9CA3AF] absolute left-3 top-2.5" />
            <input
              id="signin-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              className="w-full rounded border border-[#262A33] bg-[#121212] pl-9 pr-9 py-2 text-xs text-[#F3F4F6] placeholder-[#9CA3AF]/50 focus:border-[#10B981] focus:outline-none"
              disabled={submitting}
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              className="absolute right-2.5 top-2 text-[#9CA3AF] hover:text-[#F3F4F6]"
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="flex w-full items-center justify-center gap-2 rounded border border-[#10B981] bg-[#10B981] px-4 py-2 text-xs font-semibold text-[#0F1115] hover:bg-[#0EA472] disabled:opacity-60 transition-colors"
        >
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Signing In...</span>
            </>
          ) : (
            <>
              <span>Sign In</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </>
          )}
        </button>

        <div className="border-t border-[#262A33] pt-4 text-center text-xs text-[#9CA3AF]">
          Don&apos;t have an account?{' '}
          <button
            type="button"
            onClick={() => setView('register')}
            className="font-semibold text-[#10B981] hover:underline"
          >
            Create Account
          </button>
        </div>
      </form>
    </AuthShell>
  );
};

export const SignUpPage: React.FC = () => {
  const { setView, setAuthUser, setAuthErrorBanner } = useIdeStore();
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const pwEval = useMemo(() => evaluatePasswordRules(password), [password]);
  const usernameValid = /^[A-Za-z0-9_.\-]{2,40}$/.test(username.trim());
  const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()) && email.trim().length >= 5;
  const passwordsMatch = confirmPassword.length > 0 && password === confirmPassword;
  const canSubmit = usernameValid && emailValid && pwEval.allMet && passwordsMatch && !submitting;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    if (!usernameValid) {
      setErrorMsg('Username must be 2–40 characters using letters, digits, dots, underscores, or hyphens.');
      return;
    }
    if (!emailValid) {
      setErrorMsg('Please enter a valid email address.');
      return;
    }
    if (!pwEval.allMet) {
      setErrorMsg('Please satisfy all password complexity requirements.');
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg('Confirm Password must match Password exactly.');
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await api.register({
        username: username.trim(),
        email: email.trim(),
        password,
      });
      setAuthToken(res.token);
      let verifiedUser = res.user;
      try {
        verifiedUser = await api.me();
      } catch {
        /* fallback to register user payload if /me is transiently unavailable */
      }
      setAuthUser(verifiedUser);
      setAuthErrorBanner(null);
      setView('ide');
    } catch (err) {
      setErrorMsg(formatAuthError(err, 'Unable to create account.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      title="Create Account"
      subtitle="Register an account to run code, debug with AI, and save persistent projects."
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5" noValidate>
        {errorMsg && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded border border-[#EF4444]/50 bg-[#EF4444]/10 px-3 py-2 text-xs text-[#EF4444]"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="space-y-1">
          <label htmlFor="signup-username" className="block text-xs font-medium text-[#F3F4F6]">
            Username
          </label>
          <div className="relative">
            <User className="h-4 w-4 text-[#9CA3AF] absolute left-3 top-2.5" />
            <input
              id="signup-username"
              type="text"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="alex_dev"
              className="w-full rounded border border-[#262A33] bg-[#121212] pl-9 pr-3 py-2 text-xs text-[#F3F4F6] placeholder-[#9CA3AF]/50 focus:border-[#10B981] focus:outline-none"
              disabled={submitting}
              required
            />
          </div>
          {username.length > 0 && !usernameValid && (
            <p className="text-[11px] text-[#F59E0B]">
              2–40 chars: letters, digits, dots, underscores, or hyphens only.
            </p>
          )}
        </div>

        <div className="space-y-1">
          <label htmlFor="signup-email" className="block text-xs font-medium text-[#F3F4F6]">
            Email
          </label>
          <div className="relative">
            <Mail className="h-4 w-4 text-[#9CA3AF] absolute left-3 top-2.5" />
            <input
              id="signup-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="alex@example.com"
              className="w-full rounded border border-[#262A33] bg-[#121212] pl-9 pr-3 py-2 text-xs text-[#F3F4F6] placeholder-[#9CA3AF]/50 focus:border-[#10B981] focus:outline-none"
              disabled={submitting}
              required
            />
          </div>
          {email.length > 0 && !emailValid && (
            <p className="text-[11px] text-[#F59E0B]">Enter a valid email address.</p>
          )}
        </div>

        <div className="space-y-1.5">
          <label htmlFor="signup-password" className="block text-xs font-medium text-[#F3F4F6]">
            Password
          </label>
          <div className="relative">
            <Lock className="h-4 w-4 text-[#9CA3AF] absolute left-3 top-2.5" />
            <input
              id="signup-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 8 chars with A-z, 0-9 & symbol"
              className="w-full rounded border border-[#262A33] bg-[#121212] pl-9 pr-9 py-2 text-xs text-[#F3F4F6] placeholder-[#9CA3AF]/50 focus:border-[#10B981] focus:outline-none"
              disabled={submitting}
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              className="absolute right-2.5 top-2 text-[#9CA3AF] hover:text-[#F3F4F6]"
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>

          {/* Live Password Strength Meter & Checklist */}
          <div className="rounded border border-[#262A33] bg-[#0F1115] p-2.5 space-y-2">
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-[#9CA3AF]">Password strength</span>
              <span
                className={`font-semibold ${
                  pwEval.strengthLabel === 'Strong'
                    ? 'text-[#10B981]'
                    : pwEval.strengthLabel === 'Fair'
                    ? 'text-[#F59E0B]'
                    : pwEval.strengthLabel === 'Weak'
                    ? 'text-[#EF4444]'
                    : 'text-[#9CA3AF]'
                }`}
              >
                {pwEval.strengthLabel === 'Empty' ? 'Not entered' : pwEval.strengthLabel}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded bg-[#181B20] border border-[#262A33]">
              <div
                className={`h-full transition-all duration-200 ${pwEval.strengthColor}`}
                style={{ width: `${pwEval.strengthPct}%` }}
              />
            </div>
            <ul className="space-y-1">
              {pwEval.rules.map((r) => (
                <li
                  key={r.id}
                  className={`flex items-center gap-1.5 text-[11px] ${
                    r.met ? 'text-[#10B981]' : 'text-[#9CA3AF]'
                  }`}
                >
                  {r.met ? <CheckCircle2 className="h-3 w-3 shrink-0" /> : <Circle className="h-3 w-3 shrink-0" />}
                  <span>{r.label}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="space-y-1">
          <label htmlFor="signup-confirm-password" className="block text-xs font-medium text-[#F3F4F6]">
            Confirm Password
          </label>
          <div className="relative">
            <Lock className="h-4 w-4 text-[#9CA3AF] absolute left-3 top-2.5" />
            <input
              id="signup-confirm-password"
              type={showConfirm ? 'text' : 'password'}
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Re-enter your password"
              className="w-full rounded border border-[#262A33] bg-[#121212] pl-9 pr-9 py-2 text-xs text-[#F3F4F6] placeholder-[#9CA3AF]/50 focus:border-[#10B981] focus:outline-none"
              disabled={submitting}
              required
            />
            <button
              type="button"
              onClick={() => setShowConfirm((v) => !v)}
              aria-label={showConfirm ? 'Hide confirm password' : 'Show confirm password'}
              className="absolute right-2.5 top-2 text-[#9CA3AF] hover:text-[#F3F4F6]"
            >
              {showConfirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          {confirmPassword.length > 0 && (
            <p className={`text-[11px] ${passwordsMatch ? 'text-[#10B981]' : 'text-[#EF4444]'}`}>
              {passwordsMatch ? 'Passwords match' : 'Passwords do not match'}
            </p>
          )}
        </div>

        <button
          type="submit"
          disabled={!canSubmit}
          className="flex w-full items-center justify-center gap-2 rounded border border-[#10B981] bg-[#10B981] px-4 py-2 text-xs font-semibold text-[#0F1115] hover:bg-[#0EA472] disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Creating Account...</span>
            </>
          ) : (
            <>
              <span>Create Account</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </>
          )}
        </button>

        <div className="border-t border-[#262A33] pt-3.5 text-center text-xs text-[#9CA3AF]">
          Already have an account?{' '}
          <button
            type="button"
            onClick={() => setView('login')}
            className="font-semibold text-[#10B981] hover:underline"
          >
            Sign In
          </button>
        </div>
      </form>
    </AuthShell>
  );
};
