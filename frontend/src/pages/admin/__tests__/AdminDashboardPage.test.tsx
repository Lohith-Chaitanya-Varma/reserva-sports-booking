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
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { PlatformOverviewResponse } from '@/types/analytics.types';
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

const OWNER_USER: UserResponse = {
  id: 'own-1',
  email: 'owner@example.com',
  full_name: 'Olivia Owner',
  role: 'owner',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

const CUSTOMER_USER: UserResponse = {
  id: 'cust-1',
  email: 'cust@example.com',
  full_name: 'Casey Customer',
  role: 'customer',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

function makePlatformOverview(
  periodDays: number,
  overrides: Partial<PlatformOverviewResponse> = {}
): PlatformOverviewResponse {
  return {
    total_users: 48,
    active_users: 41,
    total_customers: 38,
    active_customers: 33,
    total_owners: 9,
    active_owners: 7,
    total_facilities: 14,
    active_facilities: 12,
    total_bookings: 215,
    confirmed_bookings: 180,
    platform_gmv: '125000.00',
    period_days: periodDays,
    period_timezone: 'UTC',
    totals_scope: 'all_time',
    growth_scope: 'trailing_period_days',
    period_start_date: periodDays === 7 ? '2026-11-27' : '2026-11-04',
    period_end_date: '2026-12-03',
    previous_period_start_date: periodDays === 7 ? '2026-11-20' : '2026-10-05',
    previous_period_end_date: periodDays === 7 ? '2026-11-26' : '2026-11-03',
    new_tenants_current_period: 6,
    new_tenants_previous_period: 4,
    tenant_growth_delta: 2,
    tenant_growth_pct: '50.00',
    new_facilities_current_period: 4,
    new_facilities_previous_period: 2,
    ...overrides,
  };
}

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

function renderAdminRoute(initialEntries: string[], queryClient?: QueryClient) {
  return render(<TestShell initialEntries={initialEntries} queryClient={queryClient} />);
}

describe('M8 Task 5 Admin Layout & Platform Overview Dashboard', () => {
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

  it('enforces admin RBAC and protects /admin routes from unauthenticated, customer, and owner users', async () => {
    let adminApiCalled = false;
    apiClient.defaults.adapter = async (config) => {
      if ((config.url ?? '').includes('/analytics/admin/overview')) {
        adminApiCalled = true;
      }
      throw new Error(`Unexpected request: ${config.url}`);
    };

    // Unauthenticated
    useAuthStore.getState().resetStore();
    renderAdminRoute(['/admin']);
    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    expect(adminApiCalled).toBe(false);

    // Customer
    cleanup();
    useAuthStore.getState().setSession('jwt-cust', CUSTOMER_USER);
    renderAdminRoute(['/admin']);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(adminApiCalled).toBe(false);

    // Owner on /admin and nested /admin/users
    cleanup();
    useAuthStore.getState().setSession('jwt-own', OWNER_USER);
    renderAdminRoute(['/admin/users']);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(adminApiCalled).toBe(false);
  });

  it('renders populated Platform Overview metrics, UTC boundaries, and growth visuals', async () => {
    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/analytics/admin/overview') {
        const period = (config.params as { period_days?: number } | undefined)?.period_days ?? 30;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makePlatformOverview(period),
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    renderAdminRoute(['/admin']);

    expect(await screen.findByRole('heading', { name: /platform overview/i })).toBeInTheDocument();
    expect(screen.getByText(/timezone: utc/i)).toBeInTheDocument();
    expect(
      await screen.findByText(/utc window: nov 4, 2026 – dec 3, 2026/i)
    ).toBeInTheDocument();

    // Platform Activity
    expect(screen.getByText('215')).toBeInTheDocument();
    expect(screen.getByText('180')).toBeInTheDocument();
    expect(screen.getByText('$125,000.00')).toBeInTheDocument();

    // User Metrics
    expect(screen.getByText('48')).toBeInTheDocument();
    expect(screen.getByText('41 active')).toBeInTheDocument();
    expect(screen.getByText('38')).toBeInTheDocument();
    expect(screen.getByText('33 active')).toBeInTheDocument();
    expect(screen.getByText('9')).toBeInTheDocument();
    expect(screen.getByText('7 active')).toBeInTheDocument();

    // Facility Totals & Period Growth
    expect(screen.getByText('14')).toBeInTheDocument();
    expect(screen.getByText('12')).toBeInTheDocument();
    expect(screen.getByText('+50.00%')).toBeInTheDocument();
    expect(screen.getByText('+100.00%')).toBeInTheDocument();
    expect(screen.getAllByText('+2').length).toBeGreaterThanOrEqual(2);

    // Custom SVG comparisons rendered without charting library
    expect(
      screen.getByRole('img', { name: /tenant growth period comparison/i })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: /facility growth period comparison/i })
    ).toBeInTheDocument();
  });

  it('handles negative growth, zero growth, nullable growth percentages (not 0%), and empty platform state', async () => {
    let scenario: 'mixed' | 'empty' = 'mixed';

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/analytics/admin/overview') {
        if (scenario === 'empty') {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: makePlatformOverview(30, {
              total_users: 0,
              active_users: 0,
              total_customers: 0,
              active_customers: 0,
              total_owners: 0,
              active_owners: 0,
              total_facilities: 0,
              active_facilities: 0,
              total_bookings: 0,
              confirmed_bookings: 0,
              platform_gmv: '0.00',
              new_tenants_current_period: 0,
              new_tenants_previous_period: 0,
              tenant_growth_delta: 0,
              tenant_growth_pct: null,
              new_facilities_current_period: 0,
              new_facilities_previous_period: 0,
            }),
          };
        }

        // Negative tenant growth + zero-baseline nullable facility growth percentage
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makePlatformOverview(30, {
            new_tenants_current_period: 1,
            new_tenants_previous_period: 4,
            tenant_growth_delta: -3,
            tenant_growth_pct: '-75.00',
            new_facilities_current_period: 3,
            new_facilities_previous_period: 0,
          }),
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    renderAdminRoute(['/admin']);

    expect(await screen.findByText('-3')).toBeInTheDocument();
    expect(screen.getByText('-75.00%')).toBeInTheDocument();

    // Nullable facility growth pct shows N/A + explanation instead of 0%
    expect(screen.getByText('N/A')).toBeInTheDocument();
    expect(screen.getByText(/no prior-period baseline/i)).toBeInTheDocument();
    expect(screen.queryByText('0%')).not.toBeInTheDocument();
    expect(screen.queryByText('0.00%')).not.toBeInTheDocument();

    // Switch to empty/zero-data state (both pct null -> 2x N/A, zero GMV, info notice)
    cleanup();
    scenario = 'empty';
    renderAdminRoute(['/admin']);

    expect(await screen.findByText(/no platform activity recorded yet/i)).toBeInTheDocument();
    expect(screen.getByText('$0.00')).toBeInTheDocument();
    expect(screen.getAllByText('N/A')).toHaveLength(2);
    expect(screen.queryByText('0.00%')).not.toBeInTheDocument();
  });

  it('supports period selection (7/14/30/90/365), sanitizes unsupported query params, and handles loading + error retry', async () => {
    const user = userEvent.setup();
    const requestedPeriods: Array<number | undefined> = [];
    let shouldFail = false;

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/analytics/admin/overview') {
        const periodDays = (config.params as { period_days?: number } | undefined)?.period_days;
        requestedPeriods.push(periodDays);

        if (shouldFail) {
          throw makeAxiosError(config, 500, 'Platform analytics unavailable.');
        }

        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makePlatformOverview(periodDays ?? 30),
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    // Unsupported period 999 is sanitized to 30
    renderAdminRoute(['/admin?period_days=999']);

    expect(await screen.findByText(/unsupported period adjusted/i)).toBeInTheDocument();
    expect(await screen.findByText('$125,000.00')).toBeInTheDocument();
    expect(requestedPeriods).toEqual([30]);
    expect(screen.getByRole('button', { name: '30d' })).toHaveAttribute('aria-pressed', 'true');

    // Cycle through remaining supported period options
    for (const [label, expected] of [
      ['7d', 7],
      ['14d', 14],
      ['90d', 90],
      ['365d', 365],
    ] as const) {
      await user.click(screen.getByRole('button', { name: label }));
      await waitFor(() => {
        expect(requestedPeriods).toContain(expected);
      });
    }

    // Error & retry recovery
    cleanup();
    shouldFail = true;
    renderAdminRoute(['/admin']);
    expect(await screen.findByText(/could not load platform overview/i)).toBeInTheDocument();
    expect(screen.getByText(/platform analytics unavailable/i)).toBeInTheDocument();

    shouldFail = false;
    await user.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByText('$125,000.00')).toBeInTheDocument();

    // Loading skeleton visibility while request is in flight
    cleanup();
    let releasePending!: () => void;
    const pendingGate = new Promise<void>((resolve) => {
      releasePending = resolve;
    });
    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/analytics/admin/overview') {
        await pendingGate;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makePlatformOverview(30),
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    renderAdminRoute(['/admin']);
    expect(screen.getByLabelText(/loading platform overview/i)).toBeInTheDocument();
    releasePending?.();
    expect(await screen.findByText('$125,000.00')).toBeInTheDocument();
  });

  it('renders AdminLayout navigation, future-route placeholders, responsive mobile toggle, and logout', async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    let logoutCalled = false;

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/analytics/admin/overview') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makePlatformOverview(30),
        };
      }
      if (config.url === '/admin/users' || config.url === '/admin/facilities') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [], total: 0, page: 1, limit: 20, pages: 1 },
        };
      }
      if ((config.url ?? '').includes('/auth/logout')) {
        logoutCalled = true;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { message: 'Logged out' },
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    renderAdminRoute(['/admin'], qc);

    expect(await screen.findByRole('heading', { name: /platform overview/i })).toBeInTheDocument();

    const adminNav = screen.getByRole('navigation', { name: /admin portal navigation/i });
    expect(within(adminNav).getByRole('link', { name: /dashboard/i })).toHaveAttribute(
      'href',
      '/admin'
    );
    expect(within(adminNav).getByRole('link', { name: /users/i })).toHaveAttribute(
      'href',
      '/admin/users'
    );
    expect(within(adminNav).getByRole('link', { name: /facilities/i })).toHaveAttribute(
      'href',
      '/admin/facilities'
    );

    // Navigate to future Users and Facilities placeholder routes without errors
    await user.click(within(adminNav).getByRole('link', { name: /^users$/i }));
    expect(await screen.findByRole('heading', { name: /user management/i })).toBeInTheDocument();

    await user.click(within(adminNav).getByRole('link', { name: /^facilities$/i }));
    expect(
      await screen.findByRole('heading', { name: /facility governance/i })
    ).toBeInTheDocument();

    // Toggle responsive mobile admin sidebar
    const mobileToggle = screen.getByRole('button', { name: /toggle admin sidebar/i });
    expect(mobileToggle).toHaveAttribute('aria-expanded', 'false');
    await user.click(mobileToggle);
    expect(mobileToggle).toHaveAttribute('aria-expanded', 'true');

    // Logout from AdminSidebar
    const logoutButtons = screen.getAllByRole('button', { name: /log out/i });
    await user.click(logoutButtons[0]);

    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    expect(logoutCalled).toBe(true);
    expect(useAuthStore.getState().accessToken).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
  });
});
