/**
 * The signed-in user, resolved from the session cookie.
 *
 * Identity used to be a user id in `localStorage`, which any script on the page
 * - including one injected by an XSS bug - could read and tamper with. It is now
 * an httpOnly cookie the browser attaches automatically and JavaScript cannot
 * see, so the only way to learn who you are is to ask the server.
 *
 * Isolating this in one hook is what kept that migration cheap: the pages below
 * still just read `user`, `isLoading` and `signOut`.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';

import { ApiError, api } from '../api/client';
import type { User } from '../api/types';

export const CURRENT_USER_KEY = ['auth', 'me'];

export function useCurrentUser() {
  const queryClient = useQueryClient();

  const query = useQuery<User | null>({
    queryKey: CURRENT_USER_KEY,
    queryFn: async () => {
      try {
        return await api.me();
      } catch (error) {
        // 401 is the expected answer for a visitor, not a failure worth
        // retrying or surfacing as an error state.
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    // Without a session there is nothing to re-check on every window focus.
    staleTime: 30_000,
    retry: false,
  });

  const logout = useMutation({
    mutationFn: api.logout,
    // Clear the cache regardless of outcome: the cookie is gone either way, so
    // leaving a cached profile behind would render a signed-in UI that 401s.
    onSettled: () => queryClient.clear(),
  });

  /** Adopt a user returned by signup or login without a further round trip. */
  const signIn = useCallback(
    (user: User) => {
      queryClient.setQueryData(CURRENT_USER_KEY, user);
    },
    [queryClient],
  );

  const signOut = useCallback(() => logout.mutate(), [logout]);

  return {
    user: query.data ?? null,
    userId: query.data?.id ?? null,
    isLoading: query.isLoading,
    signIn,
    signOut,
  };
}
