import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  _resetRefreshPromiseForTest,
  apiClient,
  getCsrfCookieValue,
} from '@/api/client';
import { useAuthStore } from '@/stores/authStore';
import { ApiError } from '@/utils/errorUtils';

const originalAdapter = apiClient.defaults.adapter;

function makeResponseError(
  config: InternalAxiosRequestConfig,
  status: number,
  data: unknown
): AxiosError {
  return new AxiosError('HTTP Error', 'ERR_BAD_REQUEST', config, undefined, {
    status,
    statusText: String(status),
    headers: new AxiosHeaders(),
    config,
    data,
  });
}

describe('apiClient & auth refresh interceptor', () => {
  beforeEach(() => {
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
    document.cookie = 'csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
  });

  it('extracts csrf_token cookie safely including URL encoding and equals signs', () => {
    expect(getCsrfCookieValue('')).toBeNull();
    expect(getCsrfCookieValue('other=1; session=abc')).toBeNull();
    expect(getCsrfCookieValue('other=1; csrf_token=abc%3D123%3D%3D; foo=bar')).toBe('abc=123==');
  });

  it('injects Authorization Bearer header when accessToken is in authStore', async () => {
    useAuthStore.getState().setAccessToken('token-abc');
    let capturedAuth: string | undefined;

    apiClient.defaults.adapter = async (config) => {
      capturedAuth = config.headers.get('Authorization') as string | undefined;
      return {
        status: 200,
        statusText: 'OK',
        headers: new AxiosHeaders(),
        config,
        data: { ok: true },
      };
    };

    const res = await apiClient.get('/facilities');
    expect(res.data).toEqual({ ok: true });
    expect(capturedAuth).toBe('Bearer token-abc');
  });

  it('deduplicates concurrent 401 refreshes into a single /auth/refresh request with X-CSRF-Token', async () => {
    useAuthStore.getState().setSession('expired-token', {
      id: 'u-1',
      email: 'u@example.com',
      full_name: 'User One',
      role: 'customer',
      is_active: true,
      created_at: '2026-11-27T00:00:00Z',
    });
    document.cookie = 'csrf_token=csrf-secret-xyz; path=/';

    let refreshCallCount = 0;
    const seenHeaders: Array<{ url?: string; auth?: unknown; csrf?: unknown }> = [];

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      const auth = config.headers.get('Authorization');
      const csrf = config.headers.get('X-CSRF-Token');
      seenHeaders.push({ url, auth, csrf });

      if (url.includes('/auth/refresh')) {
        refreshCallCount += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { access_token: 'fresh-token-999', token_type: 'bearer' },
        };
      }

      if (auth === 'Bearer expired-token') {
        throw makeResponseError(config, 401, { detail: 'Token expired' });
      }

      return {
        status: 200,
        statusText: 'OK',
        headers: new AxiosHeaders(),
        config,
        data: { route: url, authed: auth },
      };
    };

    const [r1, r2] = await Promise.all([
      apiClient.get('/bookings'),
      apiClient.get('/auth/me'),
    ]);

    expect(refreshCallCount).toBe(1);
    expect(useAuthStore.getState().accessToken).toBe('fresh-token-999');
    expect(r1.data).toEqual({ route: '/bookings', authed: 'Bearer fresh-token-999' });
    expect(r2.data).toEqual({ route: '/auth/me', authed: 'Bearer fresh-token-999' });

    const refreshReq = seenHeaders.find((h) => h.url?.includes('/auth/refresh'));
    expect(refreshReq?.csrf).toBe('csrf-secret-xyz');
    expect(refreshReq?.auth).toBeUndefined();
  });

  it('does not attempt refresh on 401 from /auth/login and rejects with ApiError', async () => {
    let refreshCallCount = 0;

    apiClient.defaults.adapter = async (config) => {
      if ((config.url ?? '').includes('/auth/refresh')) {
        refreshCallCount += 1;
      }
      throw makeResponseError(config, 401, { detail: 'Invalid credentials.' });
    };

    await expect(
      apiClient.post('/auth/login', { email: 'a@b.com', password: 'WrongPassword1!' })
    ).rejects.toSatisfy((err: unknown) => {
      expect(err).toBeInstanceOf(ApiError);
      expect((err as ApiError).status).toBe(401);
      expect((err as ApiError).message).toBe('Invalid credentials.');
      return true;
    });

    expect(refreshCallCount).toBe(0);
  });

  it('clears auth store when refresh fails or csrf_token cookie is missing', async () => {
    useAuthStore.getState().setSession('expired-token', {
      id: 'u-1',
      email: 'u@example.com',
      full_name: 'User One',
      role: 'customer',
      is_active: true,
      created_at: '2026-11-27T00:00:00Z',
    });

    apiClient.defaults.adapter = async (config) => {
      throw makeResponseError(config, 401, { detail: 'Expired token' });
    };

    await expect(apiClient.get('/bookings')).rejects.toBeInstanceOf(ApiError);
    expect(useAuthStore.getState().accessToken).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().isInitialized).toBe(true);
    expect(useAuthStore.getState().isRefreshing).toBe(false);
  });
});
