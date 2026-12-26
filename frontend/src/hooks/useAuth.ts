import { useEffect } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { authApi } from '@/api/auth';
import { getCsrfCookieValue } from '@/api/client';
import { useAuthStore } from '@/stores/authStore';
import type {
  UserLoginRequest,
  UserRegisterRequest,
  UserResponse,
  UserRole,
} from '@/types/auth.types';

let bootPromise: Promise<void> | null = null;

export function getDefaultRouteForRole(role?: UserRole): string {
  switch (role) {
    case 'owner':
      return '/owner';
    case 'admin':
      return '/admin';
    case 'customer':
    default:
      return '/facilities';
  }
}

export function sanitizeRedirectPath(candidate: string | null | undefined): string | null {
  if (!candidate) return null;
  if (!candidate.startsWith('/') || candidate.startsWith('//')) return null;
  if (candidate.startsWith('/login') || candidate.startsWith('/register')) return null;
  return candidate;
}

export function initializeAuthSession(): Promise<void> {
  if (useAuthStore.getState().isInitialized) {
    return Promise.resolve();
  }
  if (bootPromise) {
    return bootPromise;
  }

  bootPromise = (async () => {
    try {
      const csrfToken = getCsrfCookieValue();
      if (!csrfToken) {
        useAuthStore.getState().setInitialized(true);
        return;
      }

      const tokenRes = await authApi.refresh();
      const user = await authApi.getMe();
      useAuthStore.getState().setSession(tokenRes.access_token, user);
    } catch {
      useAuthStore.getState().clearAuth();
    } finally {
      bootPromise = null;
    }
  })();

  return bootPromise;
}

export function _resetBootPromiseForTest(): void {
  bootPromise = null;
}

export function useAuthInit(): { isInitialized: boolean } {
  const isInitialized = useAuthStore((s) => s.isInitialized);

  useEffect(() => {
    void initializeAuthSession();
  }, []);

  return { isInitialized };
}

export function useAuth() {
  const user = useAuthStore((s) => s.user);
  const accessToken = useAuthStore((s) => s.accessToken);
  const isInitialized = useAuthStore((s) => s.isInitialized);
  const isRefreshing = useAuthStore((s) => s.isRefreshing);

  return {
    user,
    accessToken,
    isAuthenticated: Boolean(user && accessToken),
    isInitialized,
    isRefreshing,
  };
}

export function useLogin() {
  const queryClient = useQueryClient();

  return useMutation<UserResponse, Error, UserLoginRequest>({
    mutationFn: async (credentials) => {
      const tokenRes = await authApi.login(credentials);
      useAuthStore.getState().setAccessToken(tokenRes.access_token);
      try {
        const user = await authApi.getMe();
        useAuthStore.getState().setSession(tokenRes.access_token, user);
        queryClient.clear();
        return user;
      } catch (err) {
        useAuthStore.getState().clearAuth();
        throw err;
      }
    },
  });
}

export function useRegister() {
  return useMutation<UserResponse, Error, UserRegisterRequest>({
    mutationFn: (payload) => authApi.register(payload),
  });
}

export function useLogout() {
  const queryClient = useQueryClient();

  return useMutation<void, Error, void>({
    mutationFn: async () => {
      try {
        await authApi.logout();
      } finally {
        useAuthStore.getState().clearAuth();
        queryClient.clear();
      }
    },
  });
}
