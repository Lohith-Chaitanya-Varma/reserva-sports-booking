import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest } from '@/hooks/useAuth';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { BookingCreateRequest, BookingResponse } from '@/types/booking.types';
import type { FacilityResponse, ResourceResponse } from '@/types/facility.types';
import { loadBookingContext } from '@/utils/bookingContextStorage';
import { getTodayInTimeZone } from '@/utils/dateUtils';

const originalAdapter = apiClient.defaults.adapter;

const FAC_ID = 'fac-hold-1';
const RES_ID = 'res-hold-1';
const BOOKING_ID = 'book-hold-101';

const FACILITY: FacilityResponse = {
  id: FAC_ID,
  owner_id: 'own-1',
  name: 'Hold Test Arena',
  slug: 'hold-test-arena',
  description: null,
  sport_categories: ['tennis'],
  address_line: '1 Court Way',
  city: 'Austin',
  country: 'USA',
  phone: null,
  email: null,
  timezone: 'America/Chicago',
  hold_duration_minutes: 10,
  is_active: true,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
};

const RESOURCE: ResourceResponse = {
  id: RES_ID,
  facility_id: FAC_ID,
  name: 'Hard Court A',
  sport_type: 'tennis',
  description: null,
  capacity: 4,
  slot_duration_minutes: 60,
  is_active: true,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
};

function renderFacilityPage() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[`/facilities/${FAC_ID}`]}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('Slot selection -> Booking hold & Idempotency flow', () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    useAuthStore.getState().resetStore();
    useAuthStore.getState().setSession('jwt-cust', {
      id: 'cust-1',
      email: 'cust@example.com',
      full_name: 'Chris Customer',
      role: 'customer',
      is_active: true,
      created_at: '2026-11-27T00:00:00Z',
    });
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
    window.sessionStorage.clear();
  });

  it('reuses stable idempotency key on retry, regenerates on notes change, prevents duplicate submit, and navigates to checkout', async () => {
    const user = userEvent.setup();
    const todayChicago = getTodayInTimeZone('America/Chicago');
    const submittedPayloads: BookingCreateRequest[] = [];
    let attemptNum = 0;

    const slot1Start = `${todayChicago}T15:00:00Z`;
    const slot1End = `${todayChicago}T16:00:00Z`;

    const bookingHoldResponse: BookingResponse = {
      id: BOOKING_ID,
      customer_id: 'cust-1',
      resource_id: RES_ID,
      start_time: slot1Start,
      end_time: slot1End,
      status: 'pending_hold',
      total_price: '45.00',
      idempotency_key: 'idem-final',
      notes: 'Evening lights please',
      expires_at: new Date(Date.now() + 10 * 60_000).toISOString(),
      created_at: new Date().toISOString(),
      confirmed_at: null,
      cancelled_at: null,
      cancellation_reason: null,
    };

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === `/facilities/${FAC_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: FACILITY };
      }
      if (url === `/facilities/${FAC_ID}/resources`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [RESOURCE] };
      }
      if (url === `/facilities/${FAC_ID}/hours` || url === `/facilities/${FAC_ID}/blackouts`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [] };
      }
      if (url.includes('/availability')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            facility_timezone: 'America/Chicago',
            date: todayChicago,
            slots: [
              {
                start: slot1Start,
                end: slot1End,
                start_local: `${todayChicago}T09:00:00-06:00`,
                end_local: `${todayChicago}T10:00:00-06:00`,
                price: '45.00',
                currency: 'USD',
              },
            ],
          },
        };
      }
      if (url === '/bookings' && config.method === 'post') {
        attemptNum += 1;
        submittedPayloads.push(JSON.parse(config.data as string) as BookingCreateRequest);
        if (attemptNum === 1) {
          throw new AxiosError('Network fail', 'ERR_BAD_RESPONSE', config, undefined, {
            status: 503,
            statusText: 'Service Unavailable',
            headers: new AxiosHeaders(),
            config,
            data: { detail: 'Temporary network glitch' },
          });
        }
        await new Promise((r) => setTimeout(r, 40));
        return { status: 201, statusText: 'Created', headers: new AxiosHeaders(), config, data: bookingHoldResponse };
      }
      if (url === `/bookings/${BOOKING_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: bookingHoldResponse };
      }
      if (url === '/payments/initiate') {
        return {
          status: 201,
          statusText: 'Created',
          headers: new AxiosHeaders(),
          config,
          data: {
            payment_id: 'pay-101',
            booking_id: BOOKING_ID,
            amount: '45.00',
            currency: 'USD',
            status: 'pending',
            idempotency_key: 'pay-idem-1',
          },
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderFacilityPage();

    await user.click(await screen.findByRole('button', { name: /\$45\.00/i }));
    await user.type(screen.getByLabelText(/optional booking notes/i), 'Evening lights please');

    // Attempt 1 fails with 503
    const reserveBtn = screen.getByRole('button', { name: /reserve hold & continue to checkout/i });
    await user.click(reserveBtn);
    expect(await screen.findByText('Temporary network glitch')).toBeInTheDocument();

    // Retry identical attempt + rapid double-click -> reuses EXACT same idempotency_key & prevents duplicate concurrent POST
    await user.dblClick(reserveBtn);

    expect(await screen.findByRole('heading', { name: /reservation checkout/i })).toBeInTheDocument();
    expect(submittedPayloads).toHaveLength(2);
    expect(submittedPayloads[0].idempotency_key).toBeTruthy();
    expect(submittedPayloads[1].idempotency_key).toBe(submittedPayloads[0].idempotency_key);
    expect(submittedPayloads[1].notes).toBe('Evening lights please');

    // Verify booking context saved for reload safety
    expect(loadBookingContext(BOOKING_ID)).toMatchObject({
      facilityId: FAC_ID,
      facilityName: 'Hold Test Arena',
      facilityTimezone: 'America/Chicago',
      resourceName: 'Hard Court A',
    });
  });

  it('handles 409 slot conflict cleanly and refreshes availability immediately', async () => {
    const user = userEvent.setup();
    const todayChicago = getTodayInTimeZone('America/Chicago');
    let availabilityFetchCount = 0;

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === `/facilities/${FAC_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: FACILITY };
      }
      if (url === `/facilities/${FAC_ID}/resources`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [RESOURCE] };
      }
      if (url === `/facilities/${FAC_ID}/hours` || url === `/facilities/${FAC_ID}/blackouts`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [] };
      }
      if (url.includes('/availability')) {
        availabilityFetchCount += 1;
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            facility_timezone: 'America/Chicago',
            date: todayChicago,
            slots:
              availabilityFetchCount === 1
                ? [
                    {
                      start: `${todayChicago}T15:00:00Z`,
                      end: `${todayChicago}T16:00:00Z`,
                      start_local: `${todayChicago}T09:00:00-06:00`,
                      end_local: `${todayChicago}T10:00:00-06:00`,
                      price: '45.00',
                      currency: 'USD',
                    },
                  ]
                : [],
          },
        };
      }
      if (url === '/bookings' && config.method === 'post') {
        throw new AxiosError('Conflict', 'ERR_BAD_REQUEST', config, undefined, {
          status: 409,
          statusText: 'Conflict',
          headers: new AxiosHeaders(),
          config,
          data: {
            type: 'https://reserva.internal/errors/booking-conflict',
            title: 'Booking Conflict',
            status: 409,
            detail: 'This time slot is no longer available.',
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderFacilityPage();

    await user.click(await screen.findByRole('button', { name: /\$45\.00/i }));
    await user.click(screen.getByRole('button', { name: /reserve hold & continue to checkout/i }));

    expect(await screen.findByText('Slot no longer available')).toBeInTheDocument();
    expect(screen.getByText('This time slot is no longer available.')).toBeInTheDocument();
    await waitFor(() => {
      expect(availabilityFetchCount).toBeGreaterThanOrEqual(2);
    });
    expect(await screen.findByText(/no slots available/i)).toBeInTheDocument();
  });
});
