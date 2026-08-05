/** Root layout, navigation and routes. */

import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';

import { useCurrentUser } from './hooks/useCurrentUser';
import { DashboardPage } from './pages/DashboardPage';
import { HomePage } from './pages/HomePage';
import { InvitePage } from './pages/InvitePage';
import { LeaderboardPage } from './pages/LeaderboardPage';

function Nav() {
  const { userId, isLoading, signOut } = useCurrentUser();
  const { pathname } = useLocation();

  return (
    <nav className="nav">
      <div className="nav__inner">
        <Link className="nav__brand" to="/">
          Referral
        </Link>
        <div className="nav__links">
          <Link
            className={`nav__link ${pathname === '/leaderboard' ? 'nav__link--active' : ''}`}
            to="/leaderboard"
          >
            Leaderboard
          </Link>
          {/* While the session is being resolved, render neither state: flashing
              "Get started" at a signed-in user on every page load looks broken. */}
          {isLoading ? null : userId ? (
            <>
              <Link
                className={`nav__link ${
                  pathname.startsWith('/dashboard') ? 'nav__link--active' : ''
                }`}
                to={`/dashboard/${userId}`}
              >
                My dashboard
              </Link>
              <button className="btn btn--ghost btn--sm" onClick={signOut}>
                Sign out
              </button>
            </>
          ) : (
            <Link className="nav__link" to="/">
              Get started
            </Link>
          )}
        </div>
      </div>
    </nav>
  );
}

function NotFound() {
  return (
    <div className="container container--narrow">
      <div className="card stack">
        <h2>Page not found</h2>
        <Link className="btn btn--ghost" to="/">
          Back to the homepage
        </Link>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <>
      <Nav />
      <Routes>
        <Route path="/" element={<HomePage />} />
        {/* Matches the public link format from the brief: /ref/ABC123 */}
        <Route path="/ref/:code" element={<InvitePage />} />
        <Route path="/dashboard/:userId" element={<DashboardPage />} />
        <Route path="/leaderboard" element={<LeaderboardPage />} />
        <Route path="/dashboard" element={<Navigate to="/" replace />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  );
}
