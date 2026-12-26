import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest } from '@/hooks/useAuth';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type {
  BlackoutDateResponse,
  FacilityResponse,
  OperatingHoursResponse,
  ResourceResponse,
} from '@/types/facility.types';
import { getTodayInTimeZone, shiftCalendarDate } from '@/utils/dateUtils';

const originalAdapter = apiClient.defaults.adapter;

const FACILITY_ID = 'fac-kolkata-1';
const RES_1: ResourceResponse = {
  id: 'res-court-1',
  facility_id: FACILITY_ID,
  name: 'Center Court',
  sport_type: 'padel',
  description: 'Covered pro court',
  capacity: 4,
  slot_duration_minutes: 60,
  is_active: true,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
};

const RES_2: ResourceResponse = {
  id: 'res-court-2',
  facility_id: FACILITY_ID,
  name: 'Practice Bay',
  sport_type: 'tennis',
  description: null,
  capacity: 2,
  slot_duration_minutes: 30,
  is_active: true,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
};

const FACILITY: FacilityResponse = {
  id: FACILITY_ID,
  owner_id: 'own-1',
  name: 'Kolkata Racquet Club',
  slug: 'kolkata-racquet-club',
  description: 'Premier racquet club.',
  sport_categories: ['padel', 'tennis'],
  address_line: '12 Park Street',
  city: 'Kolkata',
  country: 'India',
  phone: '+91-33-5555-0100',
  email: 'desk@kolkataclub.in',
  timezone: 'Asia/Kolkata',
  hold_duration_minutes: 15,
  is_active: true,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
};

const HOURS: OperatingHoursResponse[] = [
  { id: 'h0', facility_id: FACILITY_ID, day_of_week: 0, is_closed: true, is_24_hours: false, open_time: null, close_time: null, updated_at: '2026-11-01T00:00:00Z' },
  { id: 'h1', facility_id: FACILITY_ID, day_of_week: 1, is_closed: false, is_24_hours: true, open_time: null, close_time: null, updated_at: '2026-11-01T00:00:00Z' },
  { id: 'h2', facility_id: FACILITY_ID, day_of_week: 2, is_closed: false, is_24_hours: false, open_time: '08:00:00', close_time: '20:00:00', updated_at: '2026-11-01T00:00:00Z' },
  { id: 'h3', facility_id: FACILITY_ID, day_of_week: 3, is_closed: false, is_24_hours: false, open_time: '18:00:00', close_time: '02:00:00', updated_at: '2026-11-01T00:00:00Z' },
  { id: 'h4', facility_id: FACILITY_ID, day_of_week: 4, is_closed: false, is_24_hours: false, open_time: '08:00:00', close_time: '22:00:00', updated_at: '2026-11-01T00:00:00Z' },
  { id: 'h5', facility_id: FACILITY_ID, day_of_week: 5, is_closed: false, is_24_hours: false, open_time: '07:00:00', close_time: '22:00:00', updated_at: '2026-11-01T00:00:00Z' },
  { id: 'h6', facility_id: FACILITY_ID, day_of_week: 6, is_closed: false, is_24_hours: false, open_time: '07:00:00', close_time: '21:00:00', updated_at: '2026-11-01T00:00:00Z' },
];

function renderDetail(path: string = `/facilities/${FACILITY_ID}`) {
  const qc = new QueryClient({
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

describe('FacilityDetailPage & AvailabilityGrid', () => {
  beforeEach(() => {
    useAuthStore.getState().resetStore();
    useAuthStore.getState().setInitialized(true);
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
  });

  it('loads facility details, hours, blackouts, switches resources/dates, and selects a slot without hold calls', async () => {
    const user = userEvent.setup();
    const todayKolkata = getTodayInTimeZone('Asia/Kolkata');
    const tomorrowKolkata = shiftCalendarDate(todayKolkata, 1);

    const blackouts: BlackoutDateResponse[] = [
      { id: 'bo-1', facility_id: FACILITY_ID, date: tomorrowKolkata, reason: 'Annual Maintenance' },
    ];

    const calls: string[] = [];

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      calls.push(url);

      if (url === `/facilities/${FACILITY_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: FACILITY };
      }
      if (url === `/facilities/${FACILITY_ID}/resources`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [RES_1, RES_2] };
      }
      if (url === `/facilities/${FACILITY_ID}/hours`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: HOURS };
      }
      if (url === `/facilities/${FACILITY_ID}/blackouts`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: blackouts };
      }
      if (url === `/resources/${RES_1.id}/availability`) {
        const reqDate = (config.params as Record<string, string>).date;
        if (reqDate === tomorrowKolkata) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: { facility_timezone: 'Asia/Kolkata', date: tomorrowKolkata, slots: [] },
          };
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            facility_timezone: 'Asia/Kolkata',
            date: todayKolkata,
            slots: [
              {
                start: `${todayKolkata}T03:30:00Z`,
                end: `${todayKolkata}T04:30:00Z`,
                start_local: `${todayKolkata}T09:00:00+05:30`,
                end_local: `${todayKolkata}T10:00:00+05:30`,
                price: '65.00',
                currency: 'USD',
              },
            ],
          },
        };
      }
      if (url === `/resources/${RES_2.id}/availability`) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            facility_timezone: 'Asia/Kolkata',
            date: todayKolkata,
            slots: [
              {
                start: `${todayKolkata}T05:30:00Z`,
                end: `${todayKolkata}T06:00:00Z`,
                start_local: `${todayKolkata}T11:00:00+05:30`,
                end_local: `${todayKolkata}T11:30:00+05:30`,
                price: '35.00',
                currency: 'USD',
              },
            ],
          },
        };
      }
      throw new Error(`Unexpected API call: ${url}`);
    };

    renderDetail();

    // 1. Facility header, operating modes (Closed, 24h, overnight), and blackout rendered
    expect(await screen.findByRole('heading', { name: 'Kolkata Racquet Club' })).toBeInTheDocument();
    expect(screen.getByText('Closed')).toBeInTheDocument();
    expect(screen.getByText('Open 24 hours')).toBeInTheDocument();
    expect(screen.getByText(/6:00 PM – 2:00 AM \(next day\)/i)).toBeInTheDocument();
    expect(screen.getByText('Annual Maintenance')).toBeInTheDocument();

    // 2. First resource auto-selected and slots loaded
    expect(await screen.findByText('$65.00')).toBeInTheDocument();

    // 3. Switch to second resource -> fetches Practice Bay availability
    await user.click(screen.getByRole('button', { name: /practice bay/i }));
    expect(await screen.findByText('$35.00')).toBeInTheDocument();

    // 4. Select a slot -> renders Selected Time Slot summary and Sign in to reserve CTA
    await user.click(screen.getByRole('button', { name: /\$35\.00/i }));
    expect(await screen.findByText(/selected time slot/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /sign in to reserve/i })).toBeInTheDocument();

    // 5. Switch back to Center Court and navigate to blackout date (tomorrow)
    await user.click(screen.getByRole('button', { name: /center court/i }));
    await user.click(screen.getByRole('button', { name: /next day/i }));
    expect(await screen.findByText(/facility blackout date/i)).toBeInTheDocument();
    expect(await screen.findByText(/no slots available/i)).toBeInTheDocument();

    // Assert zero premature booking/payment API calls in Step 4
    expect(calls.some((u) => u.includes('/bookings') || u.includes('/payments'))).toBe(false);
  });

  it('displays error state and retries when availability endpoint fails', async () => {
    const user = userEvent.setup();
    let failAvailability = true;

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === `/facilities/${FACILITY_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: FACILITY };
      }
      if (url === `/facilities/${FACILITY_ID}/resources`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [RES_1] };
      }
      if (url === `/facilities/${FACILITY_ID}/hours`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: HOURS };
      }
      if (url === `/facilities/${FACILITY_ID}/blackouts`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [] };
      }
      if (url.includes('/availability')) {
        if (failAvailability) {
          throw new AxiosError('Error', 'ERR_BAD_RESPONSE', config, undefined, {
            status: 500,
            statusText: 'Internal Server Error',
            headers: new AxiosHeaders(),
            config,
            data: { detail: 'Availability engine error' },
          });
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { facility_timezone: 'Asia/Kolkata', date: '2026-11-27', slots: [] },
        };
      }
      throw new Error(`Unexpected call: ${url}`);
    };

    renderDetail();
    expect(await screen.findByText('Availability engine error')).toBeInTheDocument();

    failAvailability = false;
    await user.click(screen.getByRole('button', { name: /^retry$/i }));
    expect(await screen.findByText(/no slots available/i)).toBeInTheDocument();
  });
});
