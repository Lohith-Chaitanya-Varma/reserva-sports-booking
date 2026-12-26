import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { UserResponse } from '@/types/auth.types';
import type { FacilityResponse, ResourceResponse } from '@/types/facility.types';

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
    name: 'North Sports Club',
    slug: 'north-sports-club-111111',
    description: null,
    sport_categories: ['badminton', 'tennis'],
    address_line: null,
    city: 'Bengaluru',
    country: 'India',
    phone: null,
    email: null,
    timezone: 'Asia/Kolkata',
    hold_duration_minutes: 10,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  };
}

function makeResource(overrides: Partial<ResourceResponse> = {}): ResourceResponse {
  return {
    id: 'res-1',
    facility_id: 'fac-1',
    name: 'Court Alpha',
    sport_type: 'badminton',
    description: 'Cushioned indoor mat',
    capacity: 4,
    slot_duration_minutes: 60,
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

function renderResourcesRoute(facilityId: string = 'fac-1') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[`/owner/facilities/${facilityId}/resources`]}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('Owner Resource / Court Management (Step 6)', () => {
  beforeEach(() => {
    useAuthStore.getState().setSession('jwt-owner', OWNER_USER);
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
  });

  it('lists active and inactive resources, filters by status, and warns when parent facility is inactive', async () => {
    const user = userEvent.setup();
    const facility = makeFacility({ is_active: false });
    const allResources = [
      makeResource({ id: 'res-1', name: 'Court Alpha', is_active: true, capacity: 4, slot_duration_minutes: 60 }),
      makeResource({ id: 'res-2', name: 'Court Beta', sport_type: 'tennis', is_active: false, capacity: null, slot_duration_minutes: 90 }),
    ];

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: facility,
        };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        const params = (config.params ?? {}) as { is_active?: boolean };
        const filtered =
          params.is_active === undefined
            ? allResources
            : allResources.filter((r) => r.is_active === params.is_active);
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: filtered,
        };
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderResourcesRoute();

    expect(await screen.findByText(/parent facility is inactive/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Court Alpha' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Court Beta' })).toBeInTheDocument();
    expect(screen.getByText('60 min slots')).toBeInTheDocument();
    expect(screen.getByText('Capacity: 4 players')).toBeInTheDocument();
    expect(screen.getByText('90 min slots')).toBeInTheDocument();
    expect(screen.getByText('Capacity: Not specified')).toBeInTheDocument();

    // Filter to Inactive only
    await user.click(screen.getByRole('tab', { name: /^inactive$/i }));
    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'Court Alpha' })).not.toBeInTheDocument();
      expect(screen.getByRole('heading', { name: 'Court Beta' })).toBeInTheDocument();
    });
  });

  it('handles resource API errors, retry, and empty state', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    let shouldFail = true;

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: facility,
        };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        if (shouldFail) {
          throw makeAxiosError(config, 500, 'Failed to fetch resources.');
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [],
        };
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderResourcesRoute();

    expect(await screen.findByText(/failed to fetch resources/i)).toBeInTheDocument();

    shouldFail = false;
    await user.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByText(/no resources configured yet/i)).toBeInTheDocument();
  });

  it('validates and creates a resource, and displays server-side errors', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    let resources: ResourceResponse[] = [];
    let rejectServer = true;

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: facility,
        };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: resources,
        };
      }
      if (url === '/facilities/fac-1/resources' && config.method === 'post') {
        if (rejectServer) {
          throw makeAxiosError(config, 422, 'Resource capacity exceeds venue limit.');
        }
        const body = JSON.parse(config.data as string);
        const created = makeResource({
          id: 'res-new',
          name: body.name,
          sport_type: body.sport_type,
          capacity: body.capacity,
          slot_duration_minutes: body.slot_duration_minutes,
        });
        resources = [created];
        return {
          status: 201,
          statusText: 'Created',
          headers: new AxiosHeaders(),
          config,
          data: created,
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderResourcesRoute();

    const addButtons = await screen.findAllByRole('button', { name: /add resource/i });
    await user.click(addButtons[0]);
    const dialog = screen.getByRole('dialog');

    // Client Zod validation (blank name & invalid capacity)
    await user.type(within(dialog).getByLabelText(/capacity/i), '0');
    await user.click(within(dialog).getByRole('button', { name: /create resource/i }));
    expect(await within(dialog).findByText(/resource name is required/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/capacity must be a positive whole number/i)).toBeInTheDocument();

    // Fill valid values -> server 422 error displayed cleanly
    await user.type(within(dialog).getByLabelText(/resource \/ court name/i), 'Court Center');
    const capInput = within(dialog).getByLabelText(/capacity/i);
    await user.clear(capInput);
    await user.type(capInput, '4');
    await user.click(within(dialog).getByRole('button', { name: '90m' }));

    await user.click(within(dialog).getByRole('button', { name: /create resource/i }));
    expect(await within(dialog).findByText(/resource capacity exceeds venue limit/i)).toBeInTheDocument();

    // Retry succeeds -> list updates
    rejectServer = false;
    await user.click(within(dialog).getByRole('button', { name: /create resource/i }));

    expect(await screen.findByRole('heading', { name: 'Court Center' })).toBeInTheDocument();
    expect(screen.getByText('90 min slots')).toBeInTheDocument();
  });

  it('edits, deactivates, and reactivates a resource with lifecycle confirmations', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    let resource = makeResource({ id: 'res-1', name: 'Court Alpha', is_active: true });

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: facility,
        };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [resource],
        };
      }
      if (url === '/facilities/fac-1/resources/res-1' && config.method === 'patch') {
        const body = JSON.parse(config.data as string);
        resource = { ...resource, ...body };
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: resource,
        };
      }
      if (url === '/facilities/fac-1/resources/res-1' && config.method === 'delete') {
        resource = { ...resource, is_active: false };
        return {
          status: 204,
          statusText: 'No Content',
          headers: new AxiosHeaders(),
          config,
          data: null,
        };
      }
      if (url === '/facilities/fac-1/resources/res-1/activate' && config.method === 'post') {
        resource = { ...resource, is_active: true };
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: resource,
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderResourcesRoute();

    expect(await screen.findByRole('heading', { name: 'Court Alpha' })).toBeInTheDocument();

    // Edit resource
    await user.click(screen.getByRole('button', { name: /^edit$/i }));
    const editDialog = screen.getByRole('dialog');
    const nameInput = within(editDialog).getByLabelText(/resource \/ court name/i);
    await user.clear(nameInput);
    await user.type(nameInput, 'Court Alpha Pro');
    await user.click(within(editDialog).getByRole('button', { name: /save resource/i }));

    expect(await screen.findByRole('heading', { name: 'Court Alpha Pro' })).toBeInTheDocument();

    // Deactivate resource -> check warning text
    await user.click(screen.getByRole('button', { name: /^deactivate$/i }));
    const deactDialog = await screen.findByRole('dialog');
    expect(
      within(deactDialog).getByText(/unavailable for public booking/i)
    ).toBeInTheDocument();
    await user.click(within(deactDialog).getByRole('button', { name: /deactivate resource/i }));

    expect(await screen.findByRole('button', { name: /^reactivate$/i })).toBeInTheDocument();

    // Reactivate resource
    await user.click(screen.getByRole('button', { name: /^reactivate$/i }));
    const reactDialog = await screen.findByRole('dialog');
    await user.click(within(reactDialog).getByRole('button', { name: /reactivate resource/i }));

    expect(await screen.findByRole('button', { name: /^deactivate$/i })).toBeInTheDocument();
  });
});
