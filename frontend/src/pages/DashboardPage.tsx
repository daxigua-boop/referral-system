/**
 * Referral dashboard: the inviter's home base.
 *
 * Combines the shareable link, the headline numbers, the referral history and
 * the credit ledger, because "did my invite work and did I get paid?" is the
 * only question this page needs to answer.
 *
 * The page is private, and now genuinely so: the check below decides what to
 * *render*, while the API independently returns 403 for another user's id. The
 * UI guard exists to show a sensible message instead of an error, not to be the
 * security boundary - removing it would make the page fail, not leak.
 */

import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';

import { api, ApiError } from '../api/client';
import { ReferralLinkBox } from '../components/ReferralLinkBox';
import { Alert, Badge, EmptyState, LoadingRows, StatCard } from '../components/ui';
import { useCurrentUser } from '../hooks/useCurrentUser';
import { formatCredits, formatDate } from '../lib/format';

const PAGE_SIZE = 5;

export function DashboardPage() {
  const { userId = '' } = useParams();
  const { userId: currentUserId, isLoading: isResolvingSession } = useCurrentUser();
  const [searchParams] = useSearchParams();
  const [referralPage, setReferralPage] = useState(1);
  const [creditPage, setCreditPage] = useState(1);

  // A dashboard shows an email address, a balance and a full credit ledger, so
  // it is only rendered for its owner.
  const isOwner = currentUserId !== null && currentUserId === userId;

  const profile = useQuery({
    queryKey: ['profile', userId],
    queryFn: () => api.getProfile(userId),
    retry: false,
    enabled: isOwner,
  });

  const referrals = useQuery({
    queryKey: ['referrals', userId, referralPage],
    queryFn: () => api.listReferrals(userId, referralPage, PAGE_SIZE),
    enabled: isOwner && profile.isSuccess,
  });

  const credits = useQuery({
    queryKey: ['credits', userId, creditPage],
    queryFn: () => api.listCredits(userId, creditPage, PAGE_SIZE),
    enabled: isOwner && profile.isSuccess,
  });

  // The session is resolved by a request, so on a cold load we do not yet know
  // who this is. Showing "private" during that window would flash a denial at
  // the legitimate owner on every refresh.
  if (isResolvingSession) {
    return (
      <div className="container">
        <div className="card">
          <LoadingRows rows={5} />
        </div>
      </div>
    );
  }

  if (!isOwner) {
    return (
      <div className="container container--narrow">
        <div className="card stack">
          <h2>This dashboard is private</h2>
          <p className="muted" style={{ margin: 0 }}>
            {currentUserId
              ? 'You can only view your own referral dashboard.'
              : 'Sign in to view your referral dashboard.'}
          </p>
          <div className="row">
            {currentUserId && (
              <Link className="btn" to={`/dashboard/${currentUserId}`}>
                Go to my dashboard
              </Link>
            )}
            <Link className={currentUserId ? 'btn btn--ghost' : 'btn'} to="/">
              {currentUserId ? 'Sign in as someone else' : 'Sign in'}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (profile.isLoading) {
    return (
      <div className="container">
        <div className="card">
          <LoadingRows rows={5} />
        </div>
      </div>
    );
  }

  if (profile.isError) {
    const error = profile.error as ApiError;
    return (
      <div className="container container--narrow">
        <div className="card stack">
          <h2>We couldn&apos;t load this dashboard</h2>
          <Alert variant="error">{error.message}</Alert>
          <Link className="btn btn--ghost" to="/">
            Back to the homepage
          </Link>
        </div>
      </div>
    );
  }

  const data = profile.data!;
  const isWelcome = searchParams.get('welcome') === '1';

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <p className="eyebrow">Referral dashboard</p>
          <h1>{data.user.name}</h1>
          <p className="muted" style={{ margin: '4px 0 0', fontSize: 14 }}>
            {data.user.email}
          </p>
        </div>
        <Link className="btn btn--ghost btn--sm" to="/leaderboard">
          View leaderboard
        </Link>
      </div>

      <div className="stack" style={{ gap: 20 }}>
        {isWelcome && (
          <Alert variant="success">
            Welcome aboard{data.invited_by ? `, invited by ${data.invited_by.name}` : ''}!
            Your own invite link is ready below.
          </Alert>
        )}

        <div className="grid grid--stats">
          <StatCard
            label="Credit balance"
            value={data.balance.toLocaleString()}
            hint="Derived from the ledger below"
            accent
          />
          <StatCard
            label="Successful referrals"
            value={data.successful_referrals.toLocaleString()}
          />
          <StatCard
            label="Lifetime earned"
            value={data.total_earned.toLocaleString()}
          />
        </div>

        <div className="card">
          <div className="card__title">Your invite link</div>
          <ReferralLinkBox link={data.referral_link} code={data.user.referral_code} />
          {data.invited_by && (
            <p className="muted" style={{ fontSize: 13, marginTop: 14, marginBottom: 0 }}>
              You joined via {data.invited_by.name}&apos;s invite.
            </p>
          )}
        </div>

        <div className="grid grid--two">
          <div className="card">
            <div className="card__title">Referral history</div>
            {referrals.isLoading ? (
              <LoadingRows />
            ) : !referrals.data?.items.length ? (
              <EmptyState>
                No referrals yet. Share your link to earn your first 100 credits.
              </EmptyState>
            ) : (
              <>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Friend</th>
                      <th>Joined</th>
                    </tr>
                  </thead>
                  <tbody>
                    {referrals.data.items.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <div style={{ fontWeight: 500 }}>{item.invitee.name}</div>
                          <div className="muted" style={{ fontSize: 12 }}>
                            {item.invitee.email}
                          </div>
                        </td>
                        <td className="muted">{formatDate(item.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <Pager
                  page={referralPage}
                  totalPages={referrals.data.meta.total_pages}
                  total={referrals.data.meta.total}
                  label="referrals"
                  onChange={setReferralPage}
                />
              </>
            )}
          </div>

          <div className="card">
            <div className="card__title">Credit activity</div>
            {credits.isLoading ? (
              <LoadingRows />
            ) : !credits.data?.items.length ? (
              <EmptyState>No credit activity yet.</EmptyState>
            ) : (
              <>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Event</th>
                      <th className="table__num">Amount</th>
                      <th className="table__num">Balance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {credits.data.items.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <Badge reason={item.reason} />
                          <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                            {item.description ?? formatDate(item.created_at)}
                          </div>
                        </td>
                        <td
                          className={`table__num ${
                            item.amount >= 0 ? 'amount--positive' : 'amount--negative'
                          }`}
                        >
                          {formatCredits(item.amount)}
                        </td>
                        <td className="table__num muted">
                          {item.balance_after.toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <Pager
                  page={creditPage}
                  totalPages={credits.data.meta.total_pages}
                  total={credits.data.meta.total}
                  label="entries"
                  onChange={setCreditPage}
                />
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function Pager({
  page,
  totalPages,
  total,
  label,
  onChange,
}: {
  page: number;
  totalPages: number;
  total: number;
  label: string;
  onChange: (page: number) => void;
}) {
  if (totalPages <= 1) {
    return (
      <div className="pagination">
        <span>
          {total} {label}
        </span>
      </div>
    );
  }

  return (
    <div className="pagination">
      <span>
        Page {page} of {totalPages} &middot; {total} {label}
      </span>
      <div className="row" style={{ gap: 6 }}>
        <button
          className="btn btn--ghost btn--sm"
          disabled={page <= 1}
          onClick={() => onChange(page - 1)}
        >
          Previous
        </button>
        <button
          className="btn btn--ghost btn--sm"
          disabled={page >= totalPages}
          onClick={() => onChange(page + 1)}
        >
          Next
        </button>
      </div>
    </div>
  );
}
