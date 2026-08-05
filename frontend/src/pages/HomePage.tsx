/** Landing / onboarding page: create an account or sign in to an existing one. */

import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

import { api, ApiError } from '../api/client';
import { useCurrentUser } from '../hooks/useCurrentUser';
import { Alert, PASSWORD_MIN_LENGTH, PasswordField, StatCard } from '../components/ui';

export function HomePage() {
  const navigate = useNavigate();
  const { signIn } = useCurrentUser();
  const [mode, setMode] = useState<'signup' | 'login'>('signup');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  const { data: stats } = useQuery({
    queryKey: ['platform-stats'],
    queryFn: api.getPlatformStats,
  });

  const signup = useMutation({
    mutationFn: () => api.createUser({ name, email, password }),
    onSuccess: (user) => {
      // Signing up already returns a session cookie, so there is no second
      // login step - seed the cache with the user we just got back.
      signIn(user);
      navigate(`/dashboard/${user.id}`);
    },
  });

  const login = useMutation({
    mutationFn: () => api.login({ email, password }),
    onSuccess: (user) => {
      signIn(user);
      navigate(`/dashboard/${user.id}`);
    },
  });

  const active = mode === 'signup' ? signup : login;
  const error = active.error as ApiError | null;

  function switchMode(next: 'signup' | 'login') {
    setMode(next);
    // Drop the stale error so switching tabs does not carry the other form's
    // failure across.
    signup.reset();
    login.reset();
  }

  function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    active.reset();
    active.mutate();
  }

  return (
    <div className="container container--narrow">
      <div className="hero">
        <h1>Invite friends, earn credits</h1>
        <p>
          Share your personal invite link. Every friend who signs up through it earns
          you {stats?.reward_per_referral ?? 100} credits, tracked in a full audit trail.
        </p>
      </div>

      {stats && (
        <div className="grid grid--stats" style={{ margin: '28px 0' }}>
          <StatCard label="Members" value={stats.total_users.toLocaleString()} />
          <StatCard label="Referrals" value={stats.total_referrals.toLocaleString()} />
          <StatCard
            label="Credits issued"
            value={stats.total_credits_issued.toLocaleString()}
          />
        </div>
      )}

      <div className="card">
        <div className="tabs">
          <div
            className={`tab ${mode === 'signup' ? 'tab--active' : ''}`}
            onClick={() => switchMode('signup')}
          >
            Create account
          </div>
          <div
            className={`tab ${mode === 'login' ? 'tab--active' : ''}`}
            onClick={() => switchMode('login')}
          >
            Sign in
          </div>
        </div>

        <form className="stack" onSubmit={onSubmit}>
          {mode === 'signup' && (
            <div className="field">
              <label className="field__label" htmlFor="name">
                Name
              </label>
              <input
                id="name"
                className="input"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Alice"
                required
                maxLength={120}
              />
            </div>
          )}

          <div className="field">
            <label className="field__label" htmlFor="email">
              Email
            </label>
            <input
              id="email"
              type="email"
              className="input"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="alice@example.com"
              autoComplete="email"
              required
            />
          </div>

          <PasswordField
            id="password"
            value={password}
            onChange={setPassword}
            autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
            hint={
              mode === 'signup'
                ? `At least ${PASSWORD_MIN_LENGTH} characters.`
                : undefined
            }
          />

          {error && (
            <Alert variant="error">
              {error.message}
              {/* A duplicate email on signup almost always means "I already have
                  an account", so offer the way forward instead of a dead end. */}
              {error.code === 'EMAIL_ALREADY_REGISTERED' && (
                <>
                  {' '}
                  <a
                    href="#"
                    onClick={(event) => {
                      event.preventDefault();
                      switchMode('login');
                    }}
                  >
                    Sign in instead
                  </a>
                </>
              )}
            </Alert>
          )}

          <button className="btn btn--block" type="submit" disabled={active.isPending}>
            {active.isPending
              ? 'Working...'
              : mode === 'signup'
                ? 'Create account'
                : 'Sign in'}
          </button>
        </form>
      </div>

      <p className="muted" style={{ fontSize: 13, marginTop: 16, textAlign: 'center' }}>
        Your session lives in an httpOnly cookie, so it can&apos;t be read by
        JavaScript. Email verification and password reset are out of scope.
      </p>
    </div>
  );
}
