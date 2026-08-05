/**
 * Invite landing page (`/ref/:code`).
 *
 * Validates the code *before* showing the form so a broken link fails fast, and
 * greets the visitor with the inviter's name to make the invite feel personal.
 */

import { useMutation, useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';

import { api, ApiError } from '../api/client';
import { useCurrentUser } from '../hooks/useCurrentUser';
import {
  Alert,
  LoadingRows,
  PASSWORD_MIN_LENGTH,
  PasswordField,
} from '../components/ui';

export function InvitePage() {
  const { code = '' } = useParams();
  const navigate = useNavigate();
  const { signIn } = useCurrentUser();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');

  const codeInfo = useQuery({
    queryKey: ['referral-code', code],
    queryFn: () => api.getReferralCodeInfo(code),
    retry: false,
  });

  const accept = useMutation({
    mutationFn: () => api.acceptReferral(code, { name, email, password }),
    onSuccess: (result) => {
      // Accepting an invite also opens a session, so the invitee goes straight
      // to their own dashboard - and their own invite link - without logging in.
      signIn(result.invitee);
      navigate(`/dashboard/${result.invitee.id}?welcome=1`);
    },
  });

  if (codeInfo.isLoading) {
    return (
      <div className="container container--narrow">
        <div className="card">
          <LoadingRows rows={4} />
        </div>
      </div>
    );
  }

  if (codeInfo.isError) {
    const error = codeInfo.error as ApiError;
    return (
      <div className="container container--narrow">
        <div className="card stack">
          <h2>This invite link isn&apos;t valid</h2>
          <Alert variant="error">{error.message}</Alert>
          <Link className="btn btn--ghost" to="/">
            Go to the homepage
          </Link>
        </div>
      </div>
    );
  }

  const info = codeInfo.data!;
  const error = accept.error as ApiError | null;

  return (
    <div className="container container--narrow">
      <div className="hero">
        <p className="eyebrow">You&apos;ve been invited</p>
        <h1>{info.inviter_name} invited you to join</h1>
        <p>
          Sign up below and {info.inviter_name} earns {info.reward_credits} credits. You
          get your own invite link straight away.
        </p>
      </div>

      <div className="card stack" style={{ marginTop: 24 }}>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <span className="muted" style={{ fontSize: 13 }}>
            Invite code
          </span>
          <span className="code-chip">{info.code}</span>
        </div>

        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            accept.reset();
            accept.mutate();
          }}
        >
          <div className="field">
            <label className="field__label" htmlFor="invitee-name">
              Your name
            </label>
            <input
              id="invitee-name"
              className="input"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Bob"
              required
              maxLength={120}
            />
          </div>

          <div className="field">
            <label className="field__label" htmlFor="invitee-email">
              Your email
            </label>
            <input
              id="invitee-email"
              type="email"
              className="input"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="bob@example.com"
              autoComplete="email"
              required
            />
          </div>

          <PasswordField
            id="invitee-password"
            value={password}
            onChange={setPassword}
            autoComplete="new-password"
            hint={`At least ${PASSWORD_MIN_LENGTH} characters. You'll use this to sign back in.`}
          />

          {error && (
            <Alert variant="error">
              {error.message}
              {error.code === 'EMAIL_ALREADY_REGISTERED' && (
                <>
                  {' '}
                  <Link to="/">Sign in instead</Link>
                </>
              )}
            </Alert>
          )}

          <button className="btn btn--block" type="submit" disabled={accept.isPending}>
            {accept.isPending ? 'Creating your account...' : 'Accept invite & join'}
          </button>
        </form>
      </div>
    </div>
  );
}
