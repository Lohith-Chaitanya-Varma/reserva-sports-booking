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
import type { AdminFacilityResponse } from '@/types/admin.types';
import type { UserResponse } from '@/types/auth.types';
import type { ResourceResponse } from '@/types/facility.types';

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

const FAC_1: AdminFacilityResponse = {
  id: 'fac-1',
  owner_id: 'own-1',
  owner_email: 'owner1@example.com',
  name: 'North Courts',
  slug: 'north-courts-111111',
  description: 'Indoor hardwood courts',
  sport_categories: ['badminton', 'tennis'],
  address_line: '100 Arena Blvd',
  city: 'Bengaluru',
  country: 'India',
  phone: '+91 98765 00001',
  email: 'north@example.com',
  timezone: 'Asia/Kolkata',
  hold_duration_minutes: 10,
  is_active: true,
  created_at: '2026-12-01T08:00:00Z',
  updated_at: '2026-12-02T08:00:00Z',
};

const FAC_2: AdminFacilityResponse = {
  id: 'fac-2',
  owner_id: 'own-2',
  owner_email: 'owner2@example.com',
  name: 'South Turf',
  slug: 'south-turf-222222',
  description: null,
  sport_categories: ['football'],
  address_line: null,
  city: 'Mumbai',
  country: 'India',
  phone: null,
  email: null,
  timezone: 'Asia/Kolkata',
  hold_duration_minutes: 15,
  is_active: false,
  created_at: '2026-12-02T09:00:00Z',
  updated_at: '2026-12-02T09:00:00Z',
};

const FAC_1_RESOURCES: ResourceResponse[] = [
  {
    id: 'res-1',
    facility_id: 'fac-1',
    name: 'Court 1',
    sport_type: 'badminton',
    description: null,
    capacity: 4,
    slot_duration_minutes: 60,
    is_active: true,
    created_at: '2026-12-01T09:00:00Z',
    updated_at: '2026-12-01T09:00:00Z',
  },
];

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

describe('M8 Task 6 Admin Facility Governance (/admin/facilities)', () => {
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

  it('restricts /admin/facilities to authenticated admins', async () => {
    let calledAdminFacilities = false;
    apiClient.defaults.adapter = async (config) => {
      if ((config.url ?? '').includes('/admin/facilities')) {
        calledAdminFacilities = true;
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    useAuthStore.getState().resetStore();
    render(<TestShell initialEntries={['/admin/facilities']} />);
    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    expect(calledAdminFacilities).toBe(false);

    cleanup();
    useAuthStore.getState().setSession('jwt-own', OWNER_USER);
    render(<TestShell initialEntries={['/admin/facilities']} />);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(calledAdminFacilities).toBe(false);
  });

  it('handles loading, populated list, status filtering, inspection modal, empty state, and error retry', async () => {
    const user = userEvent.setup();
    let mode: 'pending' | 'error' | 'empty' | 'populated' = 'error';
    let releasePending!: () => void;
    const recordedParams: Array<Record<string, unknown>> = [];

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/admin/facilities') {
        recordedParams.push((config.params as Record<string, unknown>) ?? {});
        if (mode === 'pending') {
          await new Promise<void>((resolve) => {
            releasePending = resolve;
          });
        }
        if (mode === 'error') {
          throw makeAxiosError(config, 500, 'Governance index unavailable.');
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
            items: [FAC_1, FAC_2],
            total: 2,
            page: 1,
            limit: 20,
            pages: 1,
          },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: FAC_1,
        };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: FAC_1_RESOURCES,
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    render(<TestShell initialEntries={['/admin/facilities']} />);

    // Error & Retry
    expect(await screen.findByText(/could not load facilities/i)).toBeInTheDocument();
    expect(screen.getByText(/governance index unavailable/i)).toBeInTheDocument();

    mode = 'populated';
    await user.click(screen.getByRole('button', { name: /try again/i }));

    expect(await screen.findAllByText('North Courts')).not.toHaveLength(0);
    expect(screen.getAllByText('owner1@example.com').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('South Turf').length).toBeGreaterThanOrEqual(1);

    // Inspect modal opens and loads /facilities/fac-1/manage and /resources/manage
    await user.click(screen.getByRole('button', { name: 'Inspect North Courts' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/inspect venue: north courts/i)).toBeInTheDocument();
    expect(await within(dialog).findByText('Court 1')).toBeInTheDocument();
    expect(within(dialog).getByText('north@example.com')).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: /^close$/i }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    // Filter by inactive -> backend is_active=false param
    mode = 'empty';
    await user.selectOptions(screen.getByLabelText(/status filter/i), 'inactive');
    await waitFor(() => {
      expect(recordedParams[recordedParams.length - 1]).toMatchObject({ is_active: false, page: 1 });
    });
    expect(await screen.findByText(/no facilities found/i)).toBeInTheDocument();

    // Pending loading skeleton check
    cleanup();
    mode = 'pending';
    render(<TestShell initialEntries={['/admin/facilities']} />);
    expect(screen.getByLabelText(/loading facilities list/i)).toBeInTheDocument();
    mode = 'populated';
    releasePending?.();
    expect(await screen.findAllByText('North Courts')).not.toHaveLength(0);
  });

  it('deactivates and activates facilities with confirmation, error handling, and query invalidation', async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    qc.setQueryData(analyticsKeys.adminOverview({ period_days: 30 }), { stale: true });

    let fac1Active = true;
    let fac2Active = false;
    let failNextToggle = true;
    let deactivateCalls = 0;
    let activateCalls = 0;

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/admin/facilities') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [
              { ...FAC_1, is_active: fac1Active },
              { ...FAC_2, is_active: fac2Active },
            ],
            total: 2,
            page: 1,
            limit: 20,
            pages: 1,
          },
        };
      }
      if (url === '/facilities/fac-1' && config.method === 'delete') {
        if (failNextToggle) {
          throw makeAxiosError(config, 500, 'Facility deactivation blocked.');
        }
        deactivateCalls += 1;
        fac1Active = false;
        return {
          status: 204,
          statusText: 'No Content',
          headers: new AxiosHeaders(),
          config,
          data: undefined,
        };
      }
      if (url === '/facilities/fac-2/activate' && config.method === 'post') {
        activateCalls += 1;
        fac2Active = true;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { ...FAC_2, is_active: true },
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    render(<TestShell initialEntries={['/admin/facilities']} queryClient={qc} />);
    expect(await screen.findAllByText('North Courts')).not.toHaveLength(0);

    // Failed deactivation keeps modal open and shows error without faking success
    await user.click(screen.getByRole('button', { name: 'Deactivate North Courts' }));
    let dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/cascades deactivation to all of its child courts/i)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: /confirm deactivation/i }));

    expect(await within(dialog).findByText(/action failed/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/facility deactivation blocked/i)).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    // Retry deactivation succeeds & invalidates caches
    failNextToggle = false;
    await user.click(within(dialog).getByRole('button', { name: /confirm deactivation/i }));
    await waitFor(() => expect(deactivateCalls).toBe(1));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(
      await screen.findByText(/deactivated "north courts" and its child resources/i)
    ).toBeInTheDocument();
    expect(
      qc.getQueryState(analyticsKeys.adminOverview({ period_days: 30 }))?.isInvalidated
    ).toBe(true);

    // Activate inactive facility (South Turf)
    await user.click(screen.getByRole('button', { name: 'Activate South Turf' }));
    dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/child courts\/resources remain inactive/i)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: /confirm activation/i }));

    await waitFor(() => expect(activateCalls).toBe(1));
    expect(await screen.findByText(/reactivated "south turf"/i)).toBeInTheDocument();
  });
});
