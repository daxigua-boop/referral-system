/** Leaderboard: a light growth-loop touch that makes referring competitive.
 *
 * Shows names and totals only. Rows are deliberately not links to other
 * members' dashboards - that page contains an email address, balance and full
 * credit history, which belong to that member alone.
 */

import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { api } from '../api/client';
import { useCurrentUser } from '../hooks/useCurrentUser';
import { EmptyState, LoadingRows, StatCard } from '../components/ui';

export function LeaderboardPage() {
  const { userId } = useCurrentUser();
  const stats = useQuery({ queryKey: ['platform-stats'], queryFn: api.getPlatformStats });
  const board = useQuery({
    queryKey: ['leaderboard'],
    queryFn: () => api.getLeaderboard(10),
  });

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <p className="eyebrow">Community</p>
          <h1>Top inviters</h1>
        </div>
      </div>

      <div className="stack" style={{ gap: 20 }}>
        {stats.data && (
          <div className="grid grid--stats">
            <StatCard label="Members" value={stats.data.total_users.toLocaleString()} />
            <StatCard
              label="Referrals"
              value={stats.data.total_referrals.toLocaleString()}
            />
            <StatCard
              label="Credits issued"
              value={stats.data.total_credits_issued.toLocaleString()}
            />
          </div>
        )}

        <div className="card">
          <div className="card__title">Ranking</div>
          {board.isLoading ? (
            <LoadingRows rows={4} />
          ) : !board.data?.length ? (
            <EmptyState>No referrals recorded yet. Be the first.</EmptyState>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th style={{ width: 48 }}>#</th>
                  <th>Member</th>
                  <th className="table__num">Referrals</th>
                  <th className="table__num">Credits earned</th>
                </tr>
              </thead>
              <tbody>
                {board.data.map((entry, index) => {
                  const isMe = entry.user_id === userId;
                  return (
                    <tr key={entry.user_id}>
                      <td className="muted">{index + 1}</td>
                      <td>
                        {/* Only your own row links anywhere: another member's
                            dashboard exposes their email, balance and ledger. */}
                        {isMe ? (
                          <Link to={`/dashboard/${entry.user_id}`}>
                            {entry.name} <span className="badge">you</span>
                          </Link>
                        ) : (
                          entry.name
                        )}
                      </td>
                      <td className="table__num">{entry.successful_referrals}</td>
                      <td className="table__num amount--positive">
                        {entry.total_earned.toLocaleString()}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
