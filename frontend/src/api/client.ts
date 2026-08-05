/**
 * Thin API client.
 *
 * Its one real job is translating the backend's error envelope into a typed
 * `ApiError`, so components can branch on a stable `code` instead of parsing
 * human-readable strings.
 */

import type {
  AcceptReferralResult,
  CreditTransaction,
  LeaderboardEntry,
  Page,
  PlatformStats,
  ReferralCodeInfo,
  ReferralItem,
  User,
  UserProfile,
} from './types';

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000';
const API = `${BASE_URL}/api/v1`;

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status: number,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      // Send the session cookie. Required because the API is on a different
      // origin in every deployment of this project (5173/3000 -> 8000), and
      // fetch omits credentials cross-origin unless asked. The backend allows it
      // via an explicit CORS origin list - `*` is not permitted with credentials.
      credentials: 'include',
      ...init,
    });
  } catch {
    throw new ApiError(
      'NETWORK_ERROR',
      'Cannot reach the API. Is the backend running on port 8000?',
      0,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const body = await response.json().catch(() => null);

  if (!response.ok) {
    const error = body?.error;
    throw new ApiError(
      error?.code ?? 'UNKNOWN_ERROR',
      error?.message ?? `Request failed with status ${response.status}`,
      response.status,
      error?.details ?? {},
    );
  }

  return body as T;
}

export const api = {
  createUser: (payload: { name: string; email: string; password: string }) =>
    request<User>('/users', { method: 'POST', body: JSON.stringify(payload) }),

  login: (payload: { email: string; password: string }) =>
    request<User>('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),

  logout: () => request<void>('/auth/logout', { method: 'POST' }),

  /** The signed-in user, or a 401 `ApiError` when there is no session. */
  me: () => request<User>('/auth/me'),

  getProfile: (userId: string) => request<UserProfile>(`/users/${userId}`),

  listUsers: (page = 1, pageSize = 20) =>
    request<Page<User>>(`/users?page=${page}&page_size=${pageSize}`),

  listReferrals: (userId: string, page = 1, pageSize = 10) =>
    request<Page<ReferralItem>>(
      `/users/${userId}/referrals?page=${page}&page_size=${pageSize}`,
    ),

  listCredits: (userId: string, page = 1, pageSize = 10) =>
    request<Page<CreditTransaction>>(
      `/users/${userId}/credits?page=${page}&page_size=${pageSize}`,
    ),

  getReferralCodeInfo: (code: string) =>
    request<ReferralCodeInfo>(`/referrals/code/${encodeURIComponent(code)}`),

  acceptReferral: (
    code: string,
    payload: { name: string; email: string; password: string },
  ) =>
    request<AcceptReferralResult>(
      `/referrals/code/${encodeURIComponent(code)}/accept`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),

  getPlatformStats: () => request<PlatformStats>('/stats/platform'),

  getLeaderboard: (limit = 10) =>
    request<LeaderboardEntry[]>(`/stats/leaderboard?limit=${limit}`),
};
