# Referral System

A referral (invite-and-earn) system: existing users share a personal invite link, new users
sign up through it, and the inviter is credited **100 credits** per successful referral.

Built as a take-home exercise. The emphasis is on system design, data modelling and
engineering practice rather than feature count.

```
Alice signs up            -> gets code R87HXFTC, balance 0
Bob joins via /ref/R87... -> Alice balance 0 -> 100
Charlie joins via /ref/R87... -> Alice balance 100 -> 200
```

Accounts are protected by an email + password sign-in, so a balance and a credit history
are only ever readable by their owner. Email verification is deliberately out of scope —
see [Authentication](#authentication).

---

## Table of contents

- [Quick start](#quick-start)
- [Architecture](#architecture)
- [Data model](#data-model)
- [Core flow: accepting an invite](#core-flow-accepting-an-invite)
- [Authentication](#authentication)
- [Design decisions](#design-decisions)
- [API reference](#api-reference)
- [Testing](#testing)
- [Trade-offs made for time](#trade-offs-made-for-time)
- [With more time](#with-more-time)
- [AI tools used](#ai-tools-used)

---

## Quick start

### Option A — Docker (whole stack, one command)

```bash
docker compose up --build
```

| Service  | URL                            |
| -------- | ------------------------------ |
| Frontend | http://localhost:3000          |
| API      | http://localhost:8000          |
| API docs | http://localhost:8000/docs     |
| Postgres | localhost:5432 (referral/referral) |

### Option B — Local (SQLite, no external services)

Backend — requires Python 3.12+ and [uv](https://docs.astral.sh/uv/):

```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
```

Frontend — requires Node 20+:

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
```

The database file is created automatically on first boot; no migration step is needed to
try it out.

### Try it from the terminal

```bash
# 1. Create an inviter. The response sets a session cookie, so -c stores it.
curl -c alice.txt -X POST localhost:8000/api/v1/users \
  -H 'Content-Type: application/json' \
  -d '{"name":"Alice","email":"alice@example.com","password":"correct-horse-battery"}'
# -> {"id":"...","referral_code":"R87HXFTC", ...}

# 2. Accept the invite as a new user (also signs Bob in)
curl -c bob.txt -X POST localhost:8000/api/v1/referrals/code/R87HXFTC/accept \
  -H 'Content-Type: application/json' \
  -d '{"name":"Bob","email":"bob@example.com","password":"bobs-password"}'
# -> {"credits_awarded_to_inviter":100,"inviter_balance":100, ...}

# 3. Inspect Alice's ledger, as Alice
curl -b alice.txt localhost:8000/api/v1/users/<alice-id>/credits

# 4. Bob cannot read it -> 403
curl -b bob.txt localhost:8000/api/v1/users/<alice-id>/credits

# 5. Sign in again later
curl -c alice.txt -X POST localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"alice@example.com","password":"correct-horse-battery"}'
```

### Useful commands

```bash
make test        # backend test suite
make check       # lint + typecheck + tests (what CI runs)
make docker-up   # full stack
```

---

## Architecture

Two deployable units, kept separate so each can scale and be reasoned about on its own.

```
┌─────────────────────────┐        ┌──────────────────────────────────────┐
│ React SPA (Vite + TS)   │  HTTP  │ FastAPI (async)                      │
│                         │ ─────► │                                      │
│ /                 home  │        │  api/     routers: HTTP only         │
│ /ref/:code    landing   │        │  services/ business rules + tx       │
│ /dashboard/:id  stats   │        │  repositories/ all SQL lives here    │
│ /leaderboard            │        │  models/  SQLAlchemy ORM             │
└─────────────────────────┘        └──────────────┬───────────────────────┘
                                                  │ async SQLAlchemy 2.0
                                            ┌─────▼─────┐
                                            │ SQLite /  │
                                            │ Postgres  │
                                            └───────────┘
```

### Backend layering

| Layer            | Responsibility                                    | Knows about        |
| ---------------- | ------------------------------------------------- | ------------------ |
| `api/routers`    | HTTP shape: status codes, serialisation           | FastAPI, schemas   |
| `services`       | Business rules, **transaction boundaries**        | repositories       |
| `repositories`   | Queries — the only place with SQL                 | SQLAlchemy, models |
| `models`         | Tables, constraints, invariants                   | database           |

The rule that makes this worth doing: **services never import FastAPI**. Business logic is
therefore testable without HTTP, and the HTTP layer stays a thin adapter. Domain errors are
raised as plain exceptions (`SelfReferralError`) and a single handler maps them to responses.

```
backend/app/
├── api/           deps.py (DI wiring), cookies.py, v1/routers/
├── core/          config, security (hashing/tokens), domain exceptions, error handlers
├── db/            engine, session, declarative base
├── models/        user, referral, credit_transaction, session
├── repositories/  user, referral, credit, session
├── services/      user, referral, credit, auth, stats, reward_policy
├── schemas/       pydantic request/response models
└── utils/         referral codes, email normalisation
```

---

## Data model

```
┌──────────────────────────┐
│ users                    │
│ ─────────────────────────│
│ id               PK      │
│ name                     │
│ email                    │  ← as typed, for display
│ email_normalized  UNIQUE │  ← identity key
│ password_hash            │  ← argon2id, never the password
│ failed_login_attempts    │  ← login throttling state
│ locked_until             │
│ referral_code     UNIQUE │  ← public, random, non-enumerable
│ created_at               │
└────┬──────────────┬──────┘
     │ 1            │ 1                ┌──────────────────────────────┐
     │              │                  │ credit_transactions          │
     │ N            │ N                │ ─────────────────────────────│
┌────▼──────────────│──────┐           │ id                    PK     │
│ referrals         │      │           │ user_id               FK     │
│ ──────────────────│──────│           │ amount        (signed int)   │
│ id               PK      │◄── source─│ balance_after                │
│ inviter_id       FK      │           │ reason        (enum)         │
│ invitee_id  FK + UNIQUE  │           │ source_type + source_id      │
│ referral_code            │           │ UNIQUE(user, reason, source) │
│ CHECK(inviter != invitee)│           │ created_at                   │
└──────────────────────────┘           └──────────────────────────────┘
                   │
              ┌────▼─────────────────────┐
              │ sessions                 │
              │ ─────────────────────────│
              │ id               PK      │
              │ user_id          FK      │
              │ token_hash  UNIQUE       │  ← SHA-256, never the token
              │ expires_at               │
              │ revoked_at               │  ← set on logout, row is kept
              └──────────────────────────┘
```

Four invariants are enforced by the **database**, not only by application code:

| Constraint                              | Prevents                                   |
| --------------------------------------- | ------------------------------------------- |
| `users.email_normalized` UNIQUE         | duplicate accounts / alias farming          |
| `referrals.invitee_id` UNIQUE           | one user being referred twice               |
| `CHECK(inviter_id != invitee_id)`        | self-referral at the storage layer          |
| `credit_transactions` UNIQUE(user, reason, source) | paying the same bonus twice       |
| `sessions.token_hash` UNIQUE            | two sessions sharing one token              |

---

## Core flow: accepting an invite

`POST /api/v1/referrals/code/{code}/accept` — implemented in
[`ReferralService.accept_referral`](backend/app/services/referral_service.py).

```
1. resolve code            -> 404 REFERRAL_CODE_NOT_FOUND
2. self-referral check     -> 400 SELF_REFERRAL_NOT_ALLOWED   (normalised email)
3. email availability      -> 409 EMAIL_ALREADY_REGISTERED

4. ┌─ BEGIN TRANSACTION ─────────────────────────────────┐
   │  INSERT user      (invitee, hashed pw, own code)    │
   │  INSERT referral  (inviter -> invitee)              │
   │  policy.evaluate() -> how many credits              │
   │  INSERT credit_transaction (inviter, +100)          │
   │  INSERT session   (invitee is signed in)            │
   └─ COMMIT  ── all four land, or none do ──────────────┘

5. IntegrityError -> rollback -> mapped to 409 / 400
```

Why one transaction matters: a partial failure would otherwise leave a user with no
referral record, or a referral with no payout — states that cannot be safely repaired
afterwards because you can no longer tell "never paid" from "paid and refunded". The
session is created inside the same boundary for the same reason: a cookie must never
authenticate a user whose row was rolled back.

Step 3 also closes an account-takeover path that appears once passwords exist. Without it,
submitting a known address with a password of your choosing would overwrite the credential —
an unauthenticated password reset that pays a referral bonus on the way. It is asserted by
`test_a_referral_cannot_hijack_an_existing_account`.

---

## Authentication

Email + password, with the session in an httpOnly cookie. Six decisions worth stating:

**1. argon2id, not bcrypt.** bcrypt silently truncates input at 72 bytes, so a long
passphrase is quietly weaker than the user believes — the same class of silent degradation
this codebase refuses elsewhere. Asserted by `test_long_password_is_not_truncated`.

**2. Hashing runs off the event loop.** argon2 is CPU-bound by design (~100 ms). In a fully
async app, hashing inline would block the *entire* event loop for that duration, so a burst
of logins would stall every unrelated request. `anyio.to_thread.run_sync` keeps the loop
free. This is the one bug in this feature that a synchronous framework would not have.

**3. Server-side sessions, not JWTs.** A JWT cannot be revoked, and logout is the whole
point. Since a database is already on the request path, "stateless" buys nothing and costs
the ability to sign out. `test_logout_revokes_the_session_server_side` replays the captured
token after logout and requires a 401 — a JWT would still be accepted there.

**4. Only digests are stored.** Passwords are argon2 hashes; session tokens are 256-bit
random values stored as SHA-256. A leaked database therefore yields neither passwords nor
usable sessions. Tokens do not need argon2 — they are already high-entropy, and paying
~100 ms to verify a cookie on every request would be a bug, not caution.

**5. Login cannot be used to enumerate accounts.** A wrong password and an unknown email
return the byte-identical 401, *and* take the same time: the unknown-email path still runs
a full verification against a dummy hash. Honest limitation: signup must still return 409
for a duplicate email, so that endpoint remains a membership oracle. Rate limiting is the
mitigation, not a claim that this is fully closed.

**6. Throttling is per-account in the database.** An in-process counter resets on deploy
and is not shared between workers, so it would stop throttling exactly when the service is
busiest. Named trade-off: per-account locking means someone who knows your address can
deliberately lock you out; a production system pairs this with per-IP limits and a CAPTCHA.

### Authorisation

`/users/{id}*` now requires the caller to *be* that user, via a `require_self` dependency —
so a profile, referral list, ledger and balance are owner-only, and any other id returns
403. This is what turns the previous UI-level privacy guard into a real one; before, the
dashboard hid other users' data in the UI while `curl /api/v1/users/{id}` served it to
anyone. `GET /users/lookup?email=` was **removed** rather than protected: it existed only to
resume a session without auth, and it converted an email address into a user id.

Deliberately still public: `GET /referrals/code/{code}` (a visitor holding an invite link
has no account yet, and it returns only the inviter's display name) and `/stats/*`
(aggregates and a names-plus-counts leaderboard, no emails or balances).

### Not built, and why

**No email verification** — out of scope, and it would need a mail provider plus an async
worker. The direct consequence is that **there is no password reset**: forgetting a password
means losing the account. That is acceptable for an exercise but would be the first thing to
add, since it is also what makes "credits are pending until the address is confirmed"
possible as an anti-abuse measure.

---

## Design decisions

### 1. Credits are a ledger, not a counter

The obvious implementation is `users.credits += 100`. This project instead appends to an
immutable `credit_transactions` table and **derives** the balance.

|                       | Mutable counter        | Append-only ledger            |
| --------------------- | ---------------------- | ----------------------------- |
| "Why is my balance X?"| unanswerable           | full explanation per entry     |
| Concurrent updates    | lost-update race       | inserts never conflict         |
| Bug recovery          | value is already wrong | replay/repair from history     |
| Audit & disputes      | no trail               | complete trail                 |

`balance_after` is stored as a denormalised snapshot so reading a balance is O(1), while
still reconciling against `SUM(amount)` — a property asserted in the tests. This is the
same reason double-entry bookkeeping exists: anything involving money-like value needs to
be explainable after the fact.

### 2. Idempotency in two layers

A double-clicked form or a retried request must never pay twice.

- **Application**: `CreditService.award` looks up `(user, reason, source_type, source_id)`
  and returns the existing entry instead of writing a new one.
- **Database**: a UNIQUE constraint over the same tuple, because a read-then-write check is
  not atomic — two concurrent requests can both pass it.

The concurrency test fires five identical requests at once and asserts exactly one wins and
the balance is 100, not 500. It runs against a file-backed database so the requests get
separate connections and genuinely race.

### 3. Referral codes are random, not derived

`/ref/ABC123` codes come from `secrets.choice` over a 31-character alphabet that excludes
`0/O` and `1/I/L`.

- **Not sequential** — a sequential or id-derived code lets anyone enumerate users and
  estimate how big the platform is.
- **No ambiguous glyphs** — these codes get read aloud and retyped.
- 8 characters ≈ 8.5 × 10¹¹ combinations: collisions are negligible, guessing is impractical.

Lookup is forgiving (case-insensitive, tolerates spaces and dashes) because users paste
links imperfectly.

### 4. Email normalisation closes the obvious abuse

`alice@gmail.com`, `Alice@Gmail.com` and `al.ice+ref@gmail.com` are one mailbox but three
different strings — the simplest way to farm your own referral link. The system stores the
address as typed (for display) plus a normalised form used as the uniqueness key, stripping
`+tags` for known providers and dots for Google domains. Unknown domains keep their local
part intact, since dot-insensitivity is provider behaviour, not an RFC rule.

### 5. The reward rule is a policy object

`RewardPolicy` is a small protocol returning a `RewardDecision`. The default is a flat 100
credits from config; `TieredRewardPolicy` shows a milestone-bonus variant, and tests inject
a two-sided policy that also credits the invitee.

This keeps "how much is a referral worth" — the thing product will change every quarter —
out of the transactional flow, which should not change at all.

### 6. One error envelope everywhere

```json
{ "error": { "code": "SELF_REFERRAL_NOT_ALLOWED",
             "message": "You cannot accept your own invite link.",
             "details": {} } }
```

Clients switch on a stable `code` rather than pattern-matching prose; validation failures,
domain errors and unexpected exceptions all share the shape, and internal details are
logged rather than returned.

### 7. Rewards are single-level, deliberately

`Alice → Bob → Charlie` pays Alice and Bob 100 each; Alice gets nothing for Charlie.
Multi-level payouts turn a referral programme into a pyramid scheme and make abuse
detection much harder. The data model can express chains (each referral records both
sides), so multi-level rewards remain a policy change rather than a migration.

---

## API reference

Interactive docs: **http://localhost:8000/docs** (OpenAPI generated from the code).

| Method | Endpoint                                | Auth | Purpose                            |
| ------ | --------------------------------------- | ---- | ---------------------------------- |
| POST   | `/api/v1/users`                         | –    | Sign up + allocate code + sign in   |
| POST   | `/api/v1/auth/login`                    | –    | Sign in, sets session cookie        |
| POST   | `/api/v1/auth/logout`                   | –    | Revoke this session, clear cookie   |
| GET    | `/api/v1/auth/me`                       | session | The signed-in user              |
| GET    | `/api/v1/users`                         | session | Paginated user directory        |
| GET    | `/api/v1/users/{id}`                    | **owner** | Profile: balance, referrals   |
| GET    | `/api/v1/users/{id}/referrals`          | **owner** | Referral history (paginated)  |
| GET    | `/api/v1/users/{id}/credits`            | **owner** | Credit ledger (paginated)     |
| GET    | `/api/v1/users/{id}/credits/balance`    | **owner** | Balance + lifetime earned     |
| GET    | `/api/v1/referrals/code/{code}`         | –    | Validate a link, reveal inviter name |
| POST   | `/api/v1/referrals/code/{code}/accept`  | –    | **Core flow** — register, link, reward, sign in |
| GET    | `/api/v1/stats/platform`                | –    | Totals for the landing page         |
| GET    | `/api/v1/stats/leaderboard`             | –    | Top inviters (names + counts only)  |
| GET    | `/health`                               | –    | Liveness probe                      |

Error codes: `REFERRAL_CODE_NOT_FOUND`, `EMAIL_ALREADY_REGISTERED`,
`SELF_REFERRAL_NOT_ALLOWED`, `ALREADY_REFERRED`, `USER_NOT_FOUND`, `VALIDATION_ERROR`,
`INVALID_CREDENTIALS` (401), `NOT_AUTHENTICATED` (401), `FORBIDDEN` (403),
`ACCOUNT_LOCKED` (429).

Collections return `{ items, meta }` rather than a bare array, so pagination metadata can
grow without a breaking change.

---

## Frontend

| Route             | Purpose                                                        |
| ----------------- | -------------------------------------------------------------- |
| `/`               | Create an account or sign in; platform stats                   |
| `/ref/:code`      | Invite landing page — validates the code, then registers        |
| `/dashboard/:id`  | Invite link, balance, referral history, credit activity          |
| `/leaderboard`    | Top inviters                                                    |

Notable details: the landing page validates the code *before* rendering the form and greets
the visitor by the inviter's name; new users immediately receive their own invite link
(closing the growth loop); errors surface as typed `ApiError` codes, so
`EMAIL_ALREADY_REGISTERED` offers a "sign in instead" switch. TanStack Query handles
caching and loading states.

Identity comes from `GET /auth/me`, isolated in the `useCurrentUser` hook. That isolation
was the bet made when identity was a `localStorage` user id — and it paid off: moving to
cookie-backed sessions changed that one hook plus one line in the API client
(`credentials: 'include'`), not the pages.

### Privacy: owner-only, and now enforced

`/dashboard/:id` still renders only for its owner, but this is now the *second* line of
defence rather than the only one: the API independently returns 403 for another user's id
(`require_self`). The UI check exists to show "this dashboard is private" instead of an
error — deleting it would make the page fail, not leak. The leaderboard shows names and
totals and links only your own row.

Sessions live in an httpOnly cookie, so unlike the previous `localStorage` user id, an XSS
bug cannot read or forge identity. `SameSite=Lax` blocks cross-site sub-resource requests
while still allowing top-level navigation — which matters because following an invite link
is exactly that. (Useful detail for local dev: SameSite compares scheme and registrable
domain but not *port*, so `localhost:5173 → localhost:8000` is same-site.)

---

## Testing

```bash
cd backend && uv run pytest -q     # 132 tests
```

| File                        | Covers                                                     |
| --------------------------- | ---------------------------------------------------------- |
| `test_referrals_api.py`     | Core flow, accumulation, guard rails, **idempotency & concurrency** |
| `test_auth_api.py`          | Hashing properties, login, lockout, session revocation, **403 boundary** |
| `test_credits_api.py`       | Ledger entries, `balance_after` snapshots, reconciliation    |
| `test_users_api.py`         | Signup, duplicate/alias emails, validation, pagination       |
| `test_integrity.py`         | Constraint names still exist, and each maps to the right domain error |
| `test_ledger_locking.py`    | The row lock is taken before the balance is read              |
| `test_stats_and_policy.py`  | Stats, leaderboard, pluggable reward policies                |
| `test_utils.py`             | Code generation properties, email normalisation              |

The tests target behaviour and invariants rather than implementation details, for example:

- `test_credits_accumulate_across_referrals` — the 0 → 100 → 200 scenario from the brief
- `test_concurrent_duplicate_submissions_pay_once` — five simultaneous requests, one payout
- `test_derived_balance_matches_the_ledger_sum` — the balance always reconciles
- `test_no_credits_are_paid_when_referral_fails` — rollback leaves no partial state
- `test_self_referral_via_email_alias_is_rejected` — normalisation actually blocks abuse
- `test_unknown_email_is_indistinguishable_from_a_wrong_password` — no membership oracle
- `test_logout_revokes_the_session_server_side` — the old token stops working, unlike a JWT
- `test_a_referral_cannot_hijack_an_existing_account` — accept is not a password reset
- `test_every_private_endpoint_rejects_another_user` — parametrised over all four, so a new
  owner-only endpoint added without the guard fails here

Note on the suite's ergonomics: `httpx.AsyncClient` keeps cookies, so creating a second user
silently switches who the client *is*. Tests call `sign_in_as` / `sign_out` explicitly where
identity matters, which is also a small demonstration that the boundary is real.

CI (GitHub Actions) runs ruff, mypy and pytest, boots the app against a real PostgreSQL
service to verify the schema applies there too, builds the frontend, and builds both Docker
images.

---

## Trade-offs made for time

| Decision | Rationale | Cost |
| -------- | --------- | ---- |
| **Emails are not verified** | Would need a mail provider and an async worker. | **No password reset** — a forgotten password means a lost account. Also means a referral counts before the address is proven real. |
| **Session lifetime is fixed at 14 days, no refresh/sliding expiry** | Simple and adequate; revocation already works. | A long-lived stolen cookie stays valid until it expires or the user signs out. |
| **Throttling is per-account, not per-IP** | Survives restarts and works across workers without Redis. | Someone who knows your email can deliberately lock you out; distributed guessing across many accounts is not slowed. |
| **`create_all` instead of Alembic migrations** | "Clone and run" stays one command. | No migration history. Adding `password_hash` as NOT NULL is exactly the change that needs a migration, so an existing dev database must be deleted. |
| **SQLite default, Postgres in Docker** | Zero-dependency local dev while still proving the Postgres path in CI. | Two engines to keep in mind (FK pragma, `FOR UPDATE`, naive datetimes — hence `db.base.as_utc`). |
| **Hand-written CSS, no UI framework** | Full control, no build complexity, small bundle (89 kB gzipped). | Fewer polished components than a design system. |
| **No frontend unit tests** | Backend correctness carries the business rules; UI is thin. | Component regressions are caught only by `tsc` + build. |
| **Balance derived per request** | Correct and simple at this scale. | Aggregates would need caching at high volume. |
| **No CSRF tokens** | `SameSite=Lax` blocks the cross-site form-POST vector, and every mutating endpoint is a POST with `Content-Type: application/json`. | Defence rests on one mechanism; a strict-origin check or double-submit token would be belt-and-braces. |

---

## With more time

**Closing the authentication gaps** — in priority order
- Email verification, which unlocks password reset (magic link or token + expiry) and lets
  bonuses stay *pending* until the address is confirmed.
- Per-IP rate limiting in front of the per-account lockout, so distributed guessing is
  slowed too, plus a CAPTCHA after repeated failures.
- Password change / "sign out everywhere" — `revoke_all_for_user` already exists and is
  unused, which is exactly the operation a stateless JWT could not offer.
- Sliding session expiry, and `Secure` cookies enforced by config in production.

**Correctness and operations**
- Alembic migrations with a tested rollback path.
- `Idempotency-Key` header support for POST endpoints, so clients can retry safely.
- Structured JSON logging with a request id, plus Prometheus metrics
  (`referrals_accepted_total`, `credits_issued_total`, `login_failures_total`).
- A reconciliation job asserting `SUM(amount) == balance_after` of the latest entry per
  user, alerting on drift.
- A periodic job deleting long-expired session rows.

**Abuse prevention** — the biggest real-world gap
- Email verification before a bonus becomes withdrawable (pending → confirmed credits).
- Disposable-domain blocklist and a velocity check ("20 signups from one inviter in an
  hour" should flag, not silently pay).
- Fraud review queue with the ability to reverse credits — trivial with a ledger, since a
  reversal is just a negative entry.

**Product**
- Multiple named invite links per user (`?campaign=twitter`) with click tracking, so
  inviters can see which channel converts.
- Credit redemption, which is what makes credits worth earning; the `SPEND` reason already
  exists in the enum.
- Email notifications ("Bob joined, you earned 100 credits").
- Referral funnel analytics: link clicks → signups started → completed.

**Engineering**
- Generate the frontend API types from the OpenAPI schema instead of hand-writing them.
- Playwright end-to-end test of the signup → invite → dashboard journey.
- Load test of both the accept endpoint and login, since argon2 makes the latter the most
  expensive request in the system by an order of magnitude.

---

## AI tools used

Built with **Claude (Anthropic)** via an agentic CLI, used deliberately rather than as a
code generator:

- **Design discussion first.** Before any code, I compared stack options and settled the
  data model, choosing the ledger over a counter, single-level rewards, and where
  transaction boundaries belong. Those decisions are mine; the AI helped me pressure-test
  them.
- **Scaffolding and boilerplate.** Layered project structure, Pydantic schemas, DI wiring,
  Dockerfiles and the CI workflow — mechanical work where speed matters and mistakes are
  cheap to spot.
- **Test brainstorming.** Particularly valuable for enumerating abuse vectors: the
  Gmail-alias self-referral case and the concurrent double-submit test both came out of
  asking "how would someone cheat this?".
- **Reviewing my own reasoning.** Used to challenge choices such as whether `balance_after`
  is worth denormalising (kept, with reconciliation asserted in tests).

Where I overrode it: the initial suggestion mutated a balance column (replaced with the
ledger); the first async model used `lazy="selectin"` relationships that silently work in
sync SQLAlchemy but raise `MissingGreenlet` in async, so all relationships are now
`lazy="noload"` with eager loading stated explicitly per query; and the first cut of
authentication used bcrypt with inline hashing — both replaced, because bcrypt truncates at
72 bytes and a 100 ms hash on the event loop stalls every concurrent request.

The judgement calls — ledger over counter, DB constraints as the real idempotency
guarantee, single-level rewards, what to leave out — are the parts I'd defend in review, and
they were made by me.
