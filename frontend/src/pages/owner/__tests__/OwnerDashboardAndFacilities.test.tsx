import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { UserResponse } from '@/types/auth.types';
import type { FacilityResponse } from '@/types/facility.types';

const originalAdapter = apiClient.defaults.adapter;

const OWNER_USER: UserResponse = {
  id: 'own-1',
  email: 'owner@example.com',
  full_name: 'Olivia Owner',
  role: 'owner',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

function makeFacility(overrides: Partial<FacilityResponse> = {}): FacilityResponse {
  return {
    id: 'fac-1',
    owner_id: 'own-1',
    name: 'Smash Badminton Arena',
    slug: 'smash-badminton-arena-a1b2c3',
    description: 'Indoor cushioned courts',
    sport_categories: ['badminton'],
    address_line: '100 Court Way',
    city: 'Bengaluru',
    country: 'India',
    phone: '+91 98765 00000',
    email: 'smash@example.com',
    timezone: 'Asia/Kolkata',
    hold_duration_minutes: 10,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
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

function renderOwnerRoute(initialEntries: string[]) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={initialEntries}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('Owner Dashboard & Facility Management (Step 5)', () => {
  beforeEach(() => {
    useAuthStore.getState().setSession('jwt-owner', OWNER_USER);
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
  });

  it('displays total, active, and inactive counts on OwnerDashboardPage and handles empty & error retry states', async () => {
    const user = userEvent.setup();
    let mode: 'error' | 'empty' | 'populated' = 'error';

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/facilities/mine') {
        if (mode === 'error') {
          throw makeAxiosError(config, 500, 'Database temporarily unavailable.');
        }
        if (mode === 'empty') {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: { items: [], total: 0, page: 1, limit: 100, pages: 1 },
          };
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [
              makeFacility({ id: 'fac-1', name: 'Active Court', is_active: true }),
              makeFacility({ id: 'fac-2', name: 'Paused Court', is_active: false }),
            ],
            total: 2,
            page: 1,
            limit: 100,
            pages: 1,
          },
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    renderOwnerRoute(['/owner']);

    expect(await screen.findByText(/database temporarily unavailable/i)).toBeInTheDocument();

    mode = 'empty';
    await user.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByText(/no facilities registered yet/i)).toBeInTheDocument();

    cleanup();
    mode = 'populated';
    renderOwnerRoute(['/owner']);

    expect(await screen.findByRole('heading', { name: 'Active Court' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Paused Court' })).toBeInTheDocument();
    expect(screen.getByText('Total Facilities').closest('div')?.parentElement).toHaveTextContent('2');
    expect(screen.getByText('Active Facilities').closest('div')?.parentElement).toHaveTextContent('1');
    expect(screen.getByText('Inactive Facilities').closest('div')?.parentElement).toHaveTextContent('1');
  });

  it('creates a facility with Zod validation and navigates to its management page', async () => {
    const user = userEvent.setup();
    let createdPayload: Record<string, unknown> | null = null;
    const createdFacility = makeFacility({
      id: 'fac-new',
      name: 'Velocity Padel Club',
      sport_categories: ['padel'],
      city: 'Mumbai',
      timezone: 'Asia/Kolkata',
      hold_duration_minutes: 15,
    });

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [], total: 0, page: 1, limit: 100, pages: 1 },
        };
      }
      if (config.url === '/facilities' && config.method === 'post') {
        createdPayload = JSON.parse(config.data as string);
        return {
          status: 201,
          statusText: 'Created',
          headers: new AxiosHeaders(),
          config,
          data: createdFacility,
        };
      }
      if (config.url === '/facilities/fac-new/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: createdFacility,
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${config.url}`);
    };

    renderOwnerRoute(['/owner/facilities/new']);

    // Submitting blank triggers Zod validation
    await user.click(screen.getByRole('button', { name: /create facility/i }));
    expect(await screen.findByText(/facility name is required/i)).toBeInTheDocument();
    expect(screen.getByText(/at least one sport category is required/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/facility name/i), 'Velocity Padel Club');
    await user.click(screen.getByRole('button', { name: /^padel$/i }));
    await user.type(screen.getByLabelText(/^city$/i), 'Mumbai');
    await user.selectOptions(screen.getByLabelText(/facility timezone/i), 'Asia/Kolkata');
    const holdInput = screen.getByLabelText(/hold duration/i);
    await user.clear(holdInput);
    await user.type(holdInput, '15');

    await user.click(screen.getByRole('button', { name: /create facility/i }));

    expect(
      await screen.findByRole('heading', { name: 'Velocity Padel Club' })
    ).toBeInTheDocument();
    expect(createdPayload).toMatchObject({
      name: 'Velocity Padel Club',
      sport_categories: ['padel'],
      city: 'Mumbai',
      timezone: 'Asia/Kolkata',
      hold_duration_minutes: 15,
    });
  });

  it('edits facility details and handles deactivation and reactivation with cascade notices', async () => {
    const user = userEvent.setup();
    let facilityState = makeFacility({ id: 'fac-1', name: 'Smash Badminton Arena', is_active: true });

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facilityState], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: facilityState,
        };
      }
      if (url === '/facilities/fac-1' && config.method === 'patch') {
        const body = JSON.parse(config.data as string);
        facilityState = { ...facilityState, ...body };
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: facilityState,
        };
      }
      if (url === '/facilities/fac-1' && config.method === 'delete') {
        facilityState = { ...facilityState, is_active: false };
        return {
          status: 204,
          statusText: 'No Content',
          headers: new AxiosHeaders(),
          config,
          data: null,
        };
      }
      if (url === '/facilities/fac-1/activate' && config.method === 'post') {
        facilityState = { ...facilityState, is_active: true };
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: facilityState,
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderOwnerRoute(['/owner/facilities/fac-1']);

    expect(
      await screen.findByRole('heading', { name: 'Smash Badminton Arena' })
    ).toBeInTheDocument();

    // Edit facility name
    const nameInput = screen.getByLabelText(/facility name/i);
    await user.clear(nameInput);
    await user.type(nameInput, 'Smash Arena Pro');
    await user.click(screen.getByRole('button', { name: /save changes/i }));
    expect(await screen.findByRole('heading', { name: 'Smash Arena Pro' })).toBeInTheDocument();

    // Deactivate -> confirms cascade warning
    await user.click(screen.getByRole('button', { name: /deactivate facility/i }));
    expect(
      await screen.findByText(/also deactivates all of its courts\/resources/i)
    ).toBeInTheDocument();
    const confirmBtns = screen.getAllByRole('button', { name: /deactivate facility/i });
    await user.click(confirmBtns[confirmBtns.length - 1]);

    await waitFor(() => {
      expect(screen.getByText(/this facility is currently inactive/i)).toBeInTheDocument();
    });

    // Reactivate -> confirms non-cascade warning
    await user.click(screen.getByRole('button', { name: /reactivate facility/i }));
    expect(
      await screen.findByText(/does not automatically reactivate its child courts\/resources/i)
    ).toBeInTheDocument();
    const reactivateBtns = screen.getAllByRole('button', { name: /reactivate facility/i });
    await user.click(reactivateBtns[reactivateBtns.length - 1]);

    await waitFor(() => {
      expect(screen.queryByText(/this facility is currently inactive/i)).not.toBeInTheDocument();
    });
  });

  it('filters active/inactive facilities and paginates on ManageFacilitiesPage', async () => {
    const user = userEvent.setup();
    const recordedRequests: Array<Record<string, unknown>> = [];

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/facilities/mine') {
        const params = (config.params ?? {}) as Record<string, unknown>;
        recordedRequests.push(params);

        if (params.limit === 100) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: { items: [], total: 0, page: 1, limit: 100, pages: 1 },
          };
        }

        if (params.is_active === false) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: {
              items: [makeFacility({ id: 'fac-in', name: 'Inactive Venue', is_active: false })],
              total: 1,
              page: 1,
              limit: 8,
              pages: 1,
            },
          };
        }

        if (params.page === 2) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: {
              items: [makeFacility({ id: 'fac-p2', name: 'Page Two Venue', is_active: true })],
              total: 9,
              page: 2,
              limit: 8,
              pages: 2,
            },
          };
        }

        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [makeFacility({ id: 'fac-p1', name: 'Page One Venue', is_active: true })],
            total: 9,
            page: 1,
            limit: 8,
            pages: 2,
          },
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    renderOwnerRoute(['/owner/facilities']);

    expect(await screen.findByText('Page One Venue')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /next/i }));
    expect(await screen.findByText('Page Two Venue')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /^inactive$/i }));
    expect(await screen.findByText('Inactive Venue')).toBeInTheDocument();
    expect(recordedRequests.some((p) => p.is_active === false)).toBe(true);
  });
});
