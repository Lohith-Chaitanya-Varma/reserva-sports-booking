import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest, useAuthInit } from '@/hooks/useAuth';
import { analyticsKeys } from '@/hooks/useAnalytics';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { AdminUserEraseResponse } from '@/types/admin.types';
import type { UserResponse } from '@/types/auth.types';

const originalAdapter = apiClient.defaults.adapter;

const ADMIN_USER: UserResponse = {
  id: 'adm-1',
  email: 'admin@example.com',
  full_name: 'Adam Admin',
  role: 'admin',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

const CUSTOMER_TARGET: UserResponse = {
  id: 'cust-1',
  email: 'customer1@example.com',
  full_name: 'Casey Customer',
  role: 'customer',
  is_active: true,
  created_at: '2026-12-01T09:00:00Z',
};

const OWNER_INACTIVE: UserResponse = {
  id: 'own-2',
  email: 'owner2@example.com',
  full_name: 'Olivia Inactive',
  role: 'owner',
  is_active: false,
  created_at: '2026-12-02T11:00:00Z',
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

describe('M8 Task 6 Admin User Management (/admin/users)', () => {
  beforeEach(() => {
    useAuthStore.getState().setSession('jwt-admin', ADMIN_USER);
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

  it('restricts /admin/users to authenticated admins', async () => {
    let calledAdminUsers = false;
    apiClient.defaults.adapter = async (config) => {
      if ((config.url ?? '').includes('/admin/users')) {
        calledAdminUsers = true;
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    useAuthStore.getState().resetStore();
    render(<TestShell initialEntries={['/admin/users']} />);
    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    expect(calledAdminUsers).toBe(false);

    cleanup();
    useAuthStore.getState().setSession('jwt-cust', CUSTOMER_TARGET);
    render(<TestShell initialEntries={['/admin/users']} />);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(calledAdminUsers).toBe(false);
  });

  it('handles loading skeletons, populated table, filters, empty state, and error retry', async () => {
    const user = userEvent.setup();
    let mode: 'pending' | 'error' | 'empty' | 'populated' = 'error';
    let releasePending!: () => void;
    const recordedParams: Array<Record<string, unknown>> = [];

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/admin/users') {
        recordedParams.push((config.params as Record<string, unknown>) ?? {});
        if (mode === 'pending') {
          await new Promise<void>((resolve) => {
            releasePending = resolve;
          });
        }
        if (mode === 'error') {
          throw makeAxiosError(config, 500, 'Failed to query users directory.');
        }
        if (mode === 'empty') {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: { items: [], total: 0, page: 1, limit: 20, pages: 1 },
          };
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [ADMIN_USER, CUSTOMER_TARGET, OWNER_INACTIVE],
            total: 3,
            page: 1,
            limit: 20,
            pages: 1,
          },
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    render(<TestShell initialEntries={['/admin/users']} />);

    // Error & Retry
    expect(await screen.findByText(/could not load users/i)).toBeInTheDocument();
    expect(screen.getByText(/failed to query users directory/i)).toBeInTheDocument();

    mode = 'populated';
    await user.click(screen.getByRole('button', { name: /try again/i }));

    expect(await screen.findAllByText('customer1@example.com')).not.toHaveLength(0);
    expect(screen.getAllByText('owner2@example.com').length).toBeGreaterThanOrEqual(1);

    // Self-deactivation & self-erasure disabled for currently authenticated admin
    expect(
      screen.getByRole('button', { name: `Deactivate ${ADMIN_USER.email}` })
    ).toBeDisabled();
    expect(
      screen.getByRole('button', { name: `Erase PII for ${ADMIN_USER.email}` })
    ).toBeDisabled();

    // Filters forward supported role / is_active / search params
    await user.selectOptions(screen.getByLabelText(/^role$/i), 'owner');
    await waitFor(() => {
      expect(recordedParams[recordedParams.length - 1]).toMatchObject({ role: 'owner', page: 1 });
    });

    await user.selectOptions(screen.getByLabelText(/account status/i), 'inactive');
    await waitFor(() => {
      expect(recordedParams[recordedParams.length - 1]).toMatchObject({
        role: 'owner',
        is_active: false,
        page: 1,
      });
    });

    await user.type(screen.getByLabelText(/search name or email/i), 'olivia');
    await user.click(screen.getByRole('button', { name: /^search$/i }));
    await waitFor(() => {
      expect(recordedParams[recordedParams.length - 1]).toMatchObject({
        role: 'owner',
        is_active: false,
        search: 'olivia',
        page: 1,
      });
    });

    // Empty filtered state & reset filters
    mode = 'empty';
    const searchInput = screen.getByLabelText(/search name or email/i);
    await user.clear(searchInput);
    await user.type(searchInput, 'nomatch');
    await user.click(screen.getByRole('button', { name: /^search$/i }));
    expect(await screen.findByText(/no matching users found/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /reset filters/i }));

    // Pending loading skeleton check
    cleanup();
    mode = 'pending';
    render(<TestShell initialEntries={['/admin/users']} />);
    expect(screen.getByLabelText(/loading users list/i)).toBeInTheDocument();
    mode = 'populated';
    releasePending?.();
    expect(await screen.findAllByText('customer1@example.com')).not.toHaveLength(0);
  });

  it('updates user status via PATCH /admin/users/{id} with confirmation and invalidates analytics cache', async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    qc.setQueryData(analyticsKeys.adminOverview({ period_days: 30 }), { stale: true });

    let customerActive = true;
    let patchCalls = 0;

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/admin/users') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [ADMIN_USER, { ...CUSTOMER_TARGET, is_active: customerActive }],
            total: 2,
            page: 1,
            limit: 20,
            pages: 1,
          },
        };
      }
      if (config.url === `/admin/users/${CUSTOMER_TARGET.id}` && config.method === 'patch') {
        patchCalls += 1;
        const body =
          typeof config.data === 'string'
            ? (JSON.parse(config.data) as { is_active: boolean })
            : (config.data as { is_active: boolean });
        customerActive = body.is_active;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { ...CUSTOMER_TARGET, is_active: customerActive },
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${config.url}`);
    };

    render(<TestShell initialEntries={['/admin/users']} queryClient={qc} />);

    expect(await screen.findAllByText('customer1@example.com')).not.toHaveLength(0);

    await user.click(screen.getByRole('button', { name: `Deactivate ${CUSTOMER_TARGET.email}` }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/deactivate user account/i)).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: /deactivate account/i }));

    await waitFor(() => expect(patchCalls).toBe(1));
    expect(await screen.findByText(/revoked active sessions/i)).toBeInTheDocument();
    expect(
      qc.getQueryState(analyticsKeys.adminOverview({ period_days: 30 }))?.isInvalidated
    ).toBe(true);
  });

  it('enforces erasure confirmation, prevents duplicate submits, handles errors safely, and invalidates queries on success', async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    qc.setQueryData(analyticsKeys.adminOverview({ period_days: 30 }), { stale: true });

    let eraseCalls = 0;
    let shouldFailErase = true;
    let releaseErase: (() => void) | null = null;
    let currentTarget: UserResponse = { ...CUSTOMER_TARGET };

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/admin/users') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [ADMIN_USER, currentTarget],
            total: 2,
            page: 1,
            limit: 20,
            pages: 1,
          },
        };
      }
      if (config.url === `/admin/users/${CUSTOMER_TARGET.id}/erase` && config.method === 'post') {
        eraseCalls += 1;
        if (releaseErase) {
          await new Promise<void>((resolve) => {
            releaseErase = resolve;
          });
        }
        if (shouldFailErase) {
          throw makeAxiosError(config, 500, 'Pseudonymization transaction failed.');
        }

        currentTarget = {
          ...currentTarget,
          email: `deleted_${currentTarget.id}@anonymized.reserva.internal`,
          full_name: '[Deleted User]',
          is_active: false,
        };

        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            user_id: currentTarget.id,
            email: currentTarget.email,
            full_name: '[Deleted User]',
            is_active: false,
            tokens_revoked_count: 2,
            notes_scrubbed_count: 1,
            cancellation_reasons_scrubbed_count: 1,
            pseudonymized_at: '2026-12-03T13:10:00Z',
          } satisfies AdminUserEraseResponse,
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${config.url}`);
    };

    render(<TestShell initialEntries={['/admin/users']} queryClient={qc} />);
    expect(await screen.findAllByText('customer1@example.com')).not.toHaveLength(0);

    // Open erasure modal & verify clear identification + pseudonymization explanation, then cancel
    await user.click(screen.getByRole('button', { name: `Erase PII for ${CUSTOMER_TARGET.email}` }));
    let dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/irreversible in-place pii pseudonymization/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/preserves the immutable user uuid/i)).toBeInTheDocument();
    expect(within(dialog).getByText(CUSTOMER_TARGET.email)).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: /cancel/i }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(eraseCalls).toBe(0);

    // Failed erasure stays open and shows error without faking success
    await user.click(screen.getByRole('button', { name: `Erase PII for ${CUSTOMER_TARGET.email}` }));
    dialog = await screen.findByRole('dialog');
    await user.click(
      within(dialog).getByRole('button', { name: /confirm pseudonymization & erasure/i })
    );

    expect(await within(dialog).findByText(/erasure failed/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/pseudonymization transaction failed/i)).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    // Retry while pending -> double-click does NOT issue duplicate POST requests
    shouldFailErase = false;
    let resolveGate!: () => void;
    releaseErase = () => {};
    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/admin/users') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [ADMIN_USER, currentTarget],
            total: 2,
            page: 1,
            limit: 20,
            pages: 1,
          },
        };
      }
      if (config.url === `/admin/users/${CUSTOMER_TARGET.id}/erase` && config.method === 'post') {
        eraseCalls += 1;
        await new Promise<void>((resolve) => {
          resolveGate = resolve;
        });
        currentTarget = {
          ...currentTarget,
          email: `deleted_${currentTarget.id}@anonymized.reserva.internal`,
          full_name: '[Deleted User]',
          is_active: false,
        };
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            user_id: currentTarget.id,
            email: currentTarget.email,
            full_name: '[Deleted User]',
            is_active: false,
            tokens_revoked_count: 2,
            notes_scrubbed_count: 1,
            cancellation_reasons_scrubbed_count: 1,
            pseudonymized_at: '2026-12-03T13:10:00Z',
          } satisfies AdminUserEraseResponse,
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${config.url}`);
    };

    const callsBeforeSuccessAttempt = eraseCalls;
    const confirmBtn = within(dialog).getByRole('button', {
      name: /confirm pseudonymization & erasure/i,
    });
    await user.click(confirmBtn);
    await user.click(confirmBtn);
    expect(eraseCalls - callsBeforeSuccessAttempt).toBe(1);

    resolveGate();

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(await screen.findAllByText('[Deleted User]')).not.toHaveLength(0);
    expect(await screen.findByText(/revoked 2 tokens/i)).toBeInTheDocument();
    expect(
      qc.getQueryState(analyticsKeys.adminOverview({ period_days: 30 }))?.isInvalidated
    ).toBe(true);
  });
});
