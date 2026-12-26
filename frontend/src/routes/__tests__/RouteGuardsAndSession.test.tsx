import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest, useAuthInit } from '@/hooks/useAuth';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { UserResponse } from '@/types/auth.types';

const originalAdapter = apiClient.defaults.adapter;

const TestShell: React.FC<{ initialEntries: string[]; queryClient?: QueryClient }> = ({
  initialEntries,
  queryClient,
}) => {
  useAuthInit();
  const qc =
    queryClient ??
    new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });

  return (
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={initialEntries}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
};

function makeAxiosError(config: InternalAxiosRequestConfig, status: number, detail: string) {
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, undefined, {
    status,
    statusText: String(status),
    headers: new AxiosHeaders(),
    config,
    data: { detail },
  });
}

describe('Protected routes, Role guards, Session recovery & Logout', () => {
  beforeEach(() => {
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
    document.cookie = 'csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
  });

  it('redirects unauthenticated visitors on /my-bookings to /login after initialization', async () => {
    let networkCalled = false;
    apiClient.defaults.adapter = async () => {
      networkCalled = true;
      throw new Error('Should not refresh without csrf_token cookie');
    };

    render(<TestShell initialEntries={['/my-bookings']} />);

    // Without csrf_token cookie, boot immediately finishes and redirects to login
    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    expect(networkCalled).toBe(false);
    expect(useAuthStore.getState().isInitialized).toBe(true);
  });

  it('recovers session on reload when csrf_token cookie is present and unlocks protected route', async () => {
    document.cookie = 'csrf_token=boot-csrf-123; path=/';
    const customer: UserResponse = {
      id: 'cust-reload',
      email: 'reload@example.com',
      full_name: 'Reload User',
      role: 'customer',
      is_active: true,
      created_at: '2026-11-27T00:00:00Z',
    };

    let refreshCount = 0;
    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url.includes('/auth/refresh')) {
        refreshCount += 1;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { access_token: 'restored-jwt', token_type: 'bearer' },
        };
      }
      if (url.includes('/auth/me')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: customer,
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    render(<TestShell initialEntries={['/my-bookings']} />);

    expect(await screen.findByRole('heading', { name: /my bookings/i })).toBeInTheDocument();
    expect(refreshCount).toBe(1);
    expect(useAuthStore.getState().accessToken).toBe('restored-jwt');
    expect(useAuthStore.getState().user?.id).toBe('cust-reload');
  });

  it('falls back to /login when reload session recovery fails with 401', async () => {
    document.cookie = 'csrf_token=stale-csrf; path=/';
    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(config, 401, 'Refresh token revoked');
    };

    render(<TestShell initialEntries={['/my-bookings']} />);

    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    expect(useAuthStore.getState().accessToken).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().isInitialized).toBe(true);
  });

  it('enforces role boundaries between customer, owner, and admin routes', async () => {
    useAuthStore.getState().setSession('jwt-owner', {
      id: 'own-2',
      email: 'owner2@example.com',
      full_name: 'Owner Two',
      role: 'owner',
      is_active: true,
      created_at: '2026-11-27T00:00:00Z',
    });

    render(<TestShell initialEntries={['/my-bookings']} />);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /go to your dashboard/i })).toHaveAttribute(
      'href',
      '/owner'
    );

    cleanup();
    useAuthStore.getState().setSession('jwt-cust', {
      id: 'cust-2',
      email: 'cust2@example.com',
      full_name: 'Cust Two',
      role: 'customer',
      is_active: true,
      created_at: '2026-11-27T00:00:00Z',
    });

    render(<TestShell initialEntries={['/admin']} />);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /go to your dashboard/i })).toHaveAttribute(
      'href',
      '/facilities'
    );
  });

  it('logs out cleanly: calls /auth/logout, clears auth store & query cache, and redirects to login', async () => {
    const user = userEvent.setup();
    const qc = new QueryClient();
    qc.setQueryData(['bookings', 'list'], [{ id: 'stale-booking' }]);

    useAuthStore.getState().setSession('jwt-active', {
      id: 'cust-3',
      email: 'cust3@example.com',
      full_name: 'Logout Tester',
      role: 'customer',
      is_active: true,
      created_at: '2026-11-27T00:00:00Z',
    });

    let logoutCalled = false;
    apiClient.defaults.adapter = async (config) => {
      if ((config.url ?? '').includes('/auth/logout')) {
        logoutCalled = true;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { message: 'Successfully logged out.' },
        };
      }
      throw new Error(`Unexpected request: ${config.url}`);
    };

    render(<TestShell initialEntries={['/my-bookings']} queryClient={qc} />);

    expect(await screen.findByRole('heading', { name: /my bookings/i })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /sign out/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    });
    expect(logoutCalled).toBe(true);
    expect(useAuthStore.getState().accessToken).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(qc.getQueryData(['bookings', 'list'])).toBeUndefined();
  });
});
