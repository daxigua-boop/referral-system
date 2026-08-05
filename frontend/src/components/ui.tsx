/** Small presentational building blocks shared across pages. */

import type { ReactNode } from 'react';

export function StatCard({
  label,
  value,
  hint,
  accent = false,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  accent?: boolean;
}) {
  return (
    <div className={accent ? 'card card--accent' : 'card'}>
      <div className="stat__label">{label}</div>
      <div className="stat__value">{value}</div>
      {hint && <div className="stat__hint">{hint}</div>}
    </div>
  );
}

export function Alert({
  variant,
  children,
}: {
  variant: 'error' | 'success' | 'info';
  children: ReactNode;
}) {
  return <div className={`alert alert--${variant}`}>{children}</div>;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function LoadingRows({ rows = 3 }: { rows?: number }) {
  return (
    <div className="stack" style={{ gap: 10, padding: '8px 0' }}>
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="skeleton" style={{ width: `${100 - index * 12}%` }} />
      ))}
    </div>
  );
}

export function Badge({ reason }: { reason: string }) {
  const modifier =
    reason === 'REFERRAL_BONUS' ? 'badge--referral' : reason === 'SIGNUP_BONUS' ? 'badge--signup' : '';
  return <span className={`badge ${modifier}`}>{reason.replace(/_/g, ' ')}</span>;
}

/** Minimum length, mirroring `settings.password_min_length` on the backend. */
export const PASSWORD_MIN_LENGTH = 8;

export function PasswordField({
  id,
  value,
  onChange,
  label = 'Password',
  autoComplete,
  hint,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
  label?: string;
  /**
   * `new-password` on signup lets a password manager offer to generate one;
   * `current-password` on sign-in lets it autofill. Getting these wrong is the
   * most common reason managers misbehave, so they are required rather than
   * optional.
   */
  autoComplete: 'new-password' | 'current-password';
  hint?: string;
}) {
  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        {label}
      </label>
      <input
        id={id}
        type="password"
        className="input"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        autoComplete={autoComplete}
        required
        // Client-side minimum is a convenience only - the server enforces it.
        minLength={autoComplete === 'new-password' ? PASSWORD_MIN_LENGTH : undefined}
        placeholder="••••••••"
      />
      {hint && <div className="stat__hint">{hint}</div>}
    </div>
  );
}
