import axios, { AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { useAuthStore } from '@/stores/authStore';
import type { TokenResponse } from '@/types/auth.types';
import { ApiError, parseApiError } from '@/utils/errorUtils';

const API_BASE_URL = import.meta.env.VITE_API_URL || '/api/v1';

const NO_REFRESH_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/refresh',
  '/auth/logout',
];

interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
  _skipAuthRefresh?: boolean;
}

export function getCsrfCookieValue(cookieHeader?: string): string | null {
  const source =
    cookieHeader !== undefined
      ? cookieHeader
      : typeof document !== 'undefined'
        ? document.cookie
        : '';

  if (!source) return null;

  const prefix = 'csrf_token=';
  const rows = source.split('; ');
  for (const row of rows) {
    if (row.startsWith(prefix)) {
      const rawValue = row.slice(prefix.length);
      if (!rawValue) return null;
      try {
        return decodeURIComponent(rawValue);
      } catch {
        return rawValue;
      }
    }
  }
  return null;
}

function isExcludedAuthPath(url?: string): boolean {
  if (!url) return false;
  return NO_REFRESH_PATHS.some((path) => url.includes(path));
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

let refreshPromise: Promise<string> | null = null;

/**
 * Executes a single-flight POST /auth/refresh using the HttpOnly refresh cookie
 * and X-CSRF-Token double-submit header.
 */
export function refreshAccessToken(): Promise<string> {
  if (refreshPromise) {
    return refreshPromise;
  }

  const store = useAuthStore.getState();
  store.setRefreshing(true);

  refreshPromise = (async () => {
    try {
      const csrfToken = getCsrfCookieValue();
      if (!csrfToken) {
        throw new ApiError({
          status: 401,
          title: 'Unauthorized',
          message: 'Missing CSRF token for session refresh.',
        });
      }

      const config: RetryableRequestConfig = {
        headers: AxiosHeaders.from({
          'X-CSRF-Token': csrfToken,
        }),
        _skipAuthRefresh: true,
      } as RetryableRequestConfig;

      const response = await apiClient.post<TokenResponse>('/auth/refresh', {}, config);
      const newAccessToken = response.data.access_token;
      useAuthStore.getState().setAccessToken(newAccessToken);
      return newAccessToken;
    } catch (err) {
      useAuthStore.getState().clearAuth();
      throw parseApiError(err);
    } finally {
      refreshPromise = null;
      useAuthStore.getState().setRefreshing(false);
    }
  })();

  return refreshPromise;
}

/**
 * Test helper to reset any in-flight refresh mutex between isolated specs.
 */
export function _resetRefreshPromiseForTest(): void {
  refreshPromise = null;
}

apiClient.interceptors.request.use((config) => {
  const reqConfig = config as RetryableRequestConfig;
  if (!reqConfig._skipAuthRefresh) {
    const token = useAuthStore.getState().accessToken;
    if (token) {
      reqConfig.headers.set('Authorization', `Bearer ${token}`);
    }
  }
  return reqConfig;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error: unknown) => {
    if (!axios.isAxiosError(error) || !error.config) {
      return Promise.reject(parseApiError(error));
    }

    const originalRequest = error.config as RetryableRequestConfig;
    const status = error.response?.status;

    if (
      status === 401 &&
      !originalRequest._retry &&
      !originalRequest._skipAuthRefresh &&
      !isExcludedAuthPath(originalRequest.url)
    ) {
      originalRequest._retry = true;
      try {
        const newAccessToken = await refreshAccessToken();
        originalRequest.headers.set('Authorization', `Bearer ${newAccessToken}`);
        return await apiClient(originalRequest);
      } catch (refreshError) {
        return Promise.reject(parseApiError(refreshError));
      }
    }

    return Promise.reject(parseApiError(error));
  }
);
