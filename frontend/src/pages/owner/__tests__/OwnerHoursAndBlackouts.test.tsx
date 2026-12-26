import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { availabilityKeys } from '@/hooks/useAvailability';
import { ownerFacilityKeys } from '@/hooks/useOwnerFacilities';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { UserResponse } from '@/types/auth.types';
import type { BlackoutDateResponse, FacilityResponse, OperatingHoursResponse } from '@/types/facility.types';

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
    name: 'Apex Arena',
    slug: 'apex-arena-111111',
    description: null,
    sport_categories: ['badminton'],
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

function makeAxiosError(config: InternalAxiosRequestConfig, status: number, detail: string) {
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, undefined, {
    status,
    statusText: String(status),
    headers: new AxiosHeaders(),
    config,
    data: { detail },
  });
}

function renderOwnerPath(path: string, customQc?: QueryClient) {
  const qc =
    customQc ??
    new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('Operating Hours & Blackout Dates Management (Step 7)', () => {
  beforeEach(() => {
    useAuthStore.getState().setSession('jwt-owner', OWNER_USER);
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
  });

  it('shows unsaved suggested defaults for unconfigured hours without auto-saving, validates zero-duration, and saves all 4 modes atomically', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    let putCalls = 0;
    let submittedHours: OperatingHoursResponse[] = [];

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
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: facility };
      }
      if (url === '/facilities/fac-1/hours/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: submittedHours,
        };
      }
      if (url === '/facilities/fac-1/hours' && config.method === 'put') {
        putCalls += 1;
        const body = JSON.parse(config.data as string) as {
          hours: Array<{
            day_of_week: number;
            is_closed: boolean;
            is_24_hours: boolean;
            open_time: string | null;
            close_time: string | null;
          }>;
        };
        submittedHours = body.hours.map((h, idx) => ({
          ...h,
          id: `hr-${idx}`,
          facility_id: 'fac-1',
          updated_at: '2026-12-01T00:00:00Z',
        }));
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: submittedHours,
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderOwnerPath('/owner/facilities/fac-1/hours');

    // Unconfigured facility displays unsaved defaults and never auto-saves
    expect(await screen.findByText(/no operating hours saved yet/i)).toBeInTheDocument();
    expect(screen.getByText(/unsaved suggested defaults/i)).toBeInTheDocument();
    expect(putCalls).toBe(0);

    // Zero-duration on Monday rejected client-side
    const mondayOpen = screen.getByLabelText('Monday open time');
    const mondayClose = screen.getByLabelText('Monday close time');
    fireEvent.change(mondayOpen, { target: { value: '09:00' } });
    fireEvent.change(mondayClose, { target: { value: '09:00' } });
    await user.click(screen.getByRole('button', { name: /save weekly schedule/i }));

    expect(
      await screen.findByText(/opening and closing times cannot be identical/i)
    ).toBeInTheDocument();
    expect(putCalls).toBe(0);

    // Fix Monday to daytime 07:00-21:00
    fireEvent.change(mondayOpen, { target: { value: '07:00' } });
    fireEvent.change(mondayClose, { target: { value: '21:00' } });

    // Set Friday to overnight 18:00-02:00
    fireEvent.change(screen.getByLabelText('Friday open time'), { target: { value: '18:00' } });
    fireEvent.change(screen.getByLabelText('Friday close time'), { target: { value: '02:00' } });
    expect(screen.getByText(/overnight window: closes on the following local day at 02:00/i)).toBeInTheDocument();

    // Set Saturday to 24 hours; Sunday remains Closed
    await user.selectOptions(screen.getByLabelText('Saturday schedule mode'), 'all_day_24h');

    await user.click(screen.getByRole('button', { name: /save weekly schedule/i }));

    await waitFor(() => {
      expect(putCalls).toBe(1);
    });
    expect(await screen.findByText(/^Saved$/)).toBeInTheDocument();
    expect(submittedHours).toHaveLength(7);
    expect(submittedHours[0]).toMatchObject({
      day_of_week: 0,
      is_closed: false,
      is_24_hours: false,
      open_time: '07:00:00',
      close_time: '21:00:00',
    });
    expect(submittedHours[4]).toMatchObject({
      day_of_week: 4,
      open_time: '18:00:00',
      close_time: '02:00:00',
    });
    expect(submittedHours[5]).toMatchObject({
      day_of_week: 5,
      is_closed: false,
      is_24_hours: true,
      open_time: null,
      close_time: null,
    });
    expect(submittedHours[6]).toMatchObject({
      day_of_week: 6,
      is_closed: true,
      is_24_hours: false,
      open_time: null,
      close_time: null,
    });
  });

  it('handles operating hours fetch error and retry cleanly', async () => {
    const user = userEvent.setup();
    const facility = makeFacility({ is_active: false });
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
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: facility };
      }
      if (url === '/facilities/fac-1/hours/manage') {
        if (shouldFail) {
          throw makeAxiosError(config, 500, 'Failed to load operating hours.');
        }
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [] };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderOwnerPath('/owner/facilities/fac-1/hours');

    expect(await screen.findByText(/facility is currently inactive/i)).toBeInTheDocument();
    expect(await screen.findByText(/failed to load operating hours/i)).toBeInTheDocument();

    shouldFail = false;
    await user.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByText(/weekly schedule \(monday – sunday\)/i)).toBeInTheDocument();
  });

  it('lists upcoming and past blackout dates, validates dates, handles 409 conflicts, deletes with confirmation, and invalidates availability caches', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');

    let blackouts: BlackoutDateResponse[] = [
      { id: 'bo-past', facility_id: 'fac-1', date: '2020-01-01', reason: 'Past Closure' },
      { id: 'bo-future', facility_id: 'fac-1', date: '2099-12-25', reason: 'Holiday Closure' },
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
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: facility };
      }
      if (url === '/facilities/fac-1/blackouts/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: blackouts };
      }
      if (url === '/facilities/fac-1/blackouts' && config.method === 'post') {
        const body = JSON.parse(config.data as string) as { date: string; reason: string | null };
        if (blackouts.some((b) => b.date === body.date)) {
          throw makeAxiosError(config, 409, `Blackout date '${body.date}' already exists for this facility.`);
        }
        const created: BlackoutDateResponse = {
          id: 'bo-new',
          facility_id: 'fac-1',
          date: body.date,
          reason: body.reason,
        };
        blackouts = [...blackouts, created];
        return { status: 201, statusText: 'Created', headers: new AxiosHeaders(), config, data: created };
      }
      if (url.startsWith('/facilities/fac-1/blackouts/') && config.method === 'delete') {
        const bid = url.split('/').pop();
        blackouts = blackouts.filter((b) => b.id !== bid);
        return { status: 204, statusText: 'No Content', headers: new AxiosHeaders(), config, data: null };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderOwnerPath('/owner/facilities/fac-1/blackouts', qc);

    expect(await screen.findByText('Holiday Closure')).toBeInTheDocument();
    expect(screen.getByText('Past Closure')).toBeInTheDocument();
    expect(screen.getByText(/delete the entry and create a new one/i)).toBeInTheDocument();

    // Blank date fails Zod validation
    await user.click(screen.getByRole('button', { name: /add date/i }));
    expect(await screen.findByText(/blackout date is required/i)).toBeInTheDocument();

    // Duplicate date triggers 409 Conflict alert
    const dateInput = screen.getByLabelText(/closure date/i);
    fireEvent.change(dateInput, { target: { value: '2099-12-25' } });
    await user.click(screen.getByRole('button', { name: /add date/i }));
    expect(await screen.findByText(/blackout date already exists/i)).toBeInTheDocument();

    // Valid new date succeeds & invalidates caches
    invalidateSpy.mockClear();
    fireEvent.change(dateInput, { target: { value: '2099-12-31' } });
    await user.type(screen.getByLabelText(/reason/i), 'New Year Eve');
    await user.click(screen.getByRole('button', { name: /add date/i }));

    expect(await screen.findByText('New Year Eve')).toBeInTheDocument();
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: ownerFacilityKeys.blackouts('fac-1'),
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: availabilityKeys.all,
    });

    // Delete blackout with confirmation modal
    const deleteButtons = screen.getAllByRole('button', { name: /^delete$/i });
    await user.click(deleteButtons[0]);
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /delete blackout/i }));

    await waitFor(() => {
      expect(screen.queryByText('Holiday Closure')).not.toBeInTheDocument();
    });
  });
});
