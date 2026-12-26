import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest } from '@/hooks/useAuth';
import { availabilityKeys } from '@/hooks/useAvailability';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { BookingResponse } from '@/types/booking.types';
import { saveBookingContext } from '@/utils/bookingContextStorage';

const originalAdapter = apiClient.defaults.adapter;

function makeBooking(overrides: Partial<BookingResponse> = {}): BookingResponse {
  return {
    id: 'book-1111-aaaa',
    customer_id: 'cust-1',
    resource_id: 'res-1',
    start_time: '2026-12-10T10:00:00Z',
    end_time: '2026-12-10T11:00:00Z',
    status: 'confirmed',
    total_price: '60.00',
    idempotency_key: 'idem-1',
    notes: 'Bring practice balls',
    expires_at: null,
    created_at: '2026-11-27T08:00:00Z',
    confirmed_at: '2026-11-27T08:02:00Z',
    cancelled_at: null,
    cancellation_reason: null,
    ...overrides,
  };
}

function renderBookingsPage(qc?: QueryClient) {
  const client =
    qc ??
    new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={['/my-bookings']}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('BookingHistoryPage (/my-bookings)', () => {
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

  it('categorizes upcoming, active holds, past, and cancelled/expired bookings and paginates', async () => {
    const user = userEvent.setup();
    const futureHold = makeBooking({
      id: 'hold-active-1',
      status: 'pending_hold',
      start_time: '2026-12-15T10:00:00Z',
      end_time: '2026-12-15T11:00:00Z',
      expires_at: new Date(Date.now() + 9 * 60_000).toISOString(),
      confirmed_at: null,
    });
    const upcomingConfirmed = makeBooking({
      id: 'conf-up-1',
      status: 'confirmed',
      start_time: '2026-12-20T10:00:00Z',
      end_time: '2026-12-20T11:00:00Z',
    });
    const pastConfirmed = makeBooking({
      id: 'conf-past-1',
      status: 'confirmed',
      start_time: '2025-01-10T10:00:00Z',
      end_time: '2025-01-10T11:00:00Z',
    });
    const cancelledOne = makeBooking({
      id: 'canc-1',
      status: 'cancelled',
      cancelled_at: '2026-11-26T10:00:00Z',
      cancellation_reason: 'Weather rainout',
      confirmed_at: null,
    });

    saveBookingContext(upcomingConfirmed.id, {
      facilityId: 'fac-1',
      facilityName: 'Center Padel Club',
      facilityTimezone: 'UTC',
      resourceName: 'Court 1',
      sportType: 'padel',
    });
    // Intentionally leave pastConfirmed & futureHold without context -> tests graceful fallback!

    const seenQueries: Array<Record<string, unknown>> = [];

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === '/bookings' && config.method === 'get') {
        const params = (config.params ?? {}) as Record<string, unknown>;
        seenQueries.push(params);

        if (params.limit === 100) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: {
              items: [futureHold, upcomingConfirmed, pastConfirmed, cancelledOne],
              total: 4,
              skip: 0,
              limit: 100,
            },
          };
        }

        if (params.status === 'confirmed') {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: {
              items: [upcomingConfirmed, pastConfirmed],
              total: 2,
              skip: 0,
              limit: 10,
            },
          };
        }

        if (params.skip === 10) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: {
              items: [cancelledOne],
              total: 11,
              skip: 10,
              limit: 10,
            },
          };
        }

        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [futureHold, upcomingConfirmed],
            total: 11,
            skip: 0,
            limit: 10,
          },
        };
      }
      if (url === `/bookings/${upcomingConfirmed.id}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: upcomingConfirmed };
      }
      if (url.startsWith('/payments/')) {
        if (url.endsWith(upcomingConfirmed.id)) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: {
              id: 'pay-up-1',
              booking_id: upcomingConfirmed.id,
              amount: '60.00',
              currency: 'USD',
              status: 'succeeded',
              idempotency_key: 'ik',
              mock_provider_ref: 'mock_ref_1',
              processed_at: '2026-11-27T08:02:00Z',
              created_at: '2026-11-27T08:01:00Z',
              updated_at: '2026-11-27T08:02:00Z',
            },
          };
        }
        throw new AxiosError('Not Found', 'ERR_BAD_REQUEST', config, undefined, {
          status: 404,
          statusText: 'Not Found',
          headers: new AxiosHeaders(),
          config,
          data: { detail: 'Payment not found' },
        });
      }
      if (url === '/facilities') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [], total: 0, page: 1, limit: 50, pages: 1 },
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderBookingsPage();

    expect(await screen.findByText('Center Padel Club')).toBeInTheDocument();
    expect(screen.getByText('Sports Facility Reservation')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /complete checkout/i })).toHaveAttribute(
      'href',
      '/bookings/hold-active-1/checkout'
    );
    expect(screen.getByRole('link', { name: /view receipt/i })).toHaveAttribute(
      'href',
      '/bookings/conf-up-1/confirmation'
    );

    // Details modal works with graceful missing-context or hydrated backend data
    await user.click(screen.getAllByRole('button', { name: /^details$/i })[1]);
    expect(await screen.findByRole('dialog', { name: /booking details/i })).toBeInTheDocument();
    expect(screen.getByText('Bring practice balls')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^close$/i }));

    // Paginate to page 2 (skip=10)
    await user.click(screen.getByRole('button', { name: /^next$/i }));
    expect(await screen.findByText(/weather rainout/i)).toBeInTheDocument();
    expect(seenQueries.some((q) => q.skip === 10 && q.limit === 10)).toBe(true);

    // Filter Upcoming Confirmed -> excludes past confirmed
    await user.click(screen.getByRole('tab', { name: /upcoming confirmed/i }));
    await waitFor(() => {
      expect(screen.getByText('Center Padel Club')).toBeInTheDocument();
      expect(screen.queryByText(/#conf-pas/i)).not.toBeInTheDocument();
    });
  });

  it('cancels a booking with optional reason, prevents duplicate submits, and invalidates booking & availability queries', async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    qc.setQueryData(availabilityKeys.slot('res-1', '2026-12-20'), {
      facility_timezone: 'UTC',
      date: '2026-12-20',
      slots: [],
    });

    let serverBooking = makeBooking({ id: 'book-cancel-me', status: 'confirmed' });
    let cancelCallCount = 0;

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === '/bookings' && config.method === 'get') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [serverBooking], total: 1, skip: 0, limit: 10 },
        };
      }
      if (url === `/bookings/${serverBooking.id}/cancel` && config.method === 'post') {
        cancelCallCount += 1;
        const body = JSON.parse(config.data as string) as { cancellation_reason?: string };
        expect(body.cancellation_reason).toBe('Travel delay');
        await new Promise((r) => setTimeout(r, 40));
        serverBooking = makeBooking({
          id: serverBooking.id,
          status: 'cancelled',
          cancelled_at: '2026-11-27T12:00:00Z',
          cancellation_reason: 'Travel delay',
        });
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: serverBooking };
      }
      if (url.startsWith('/payments/')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            id: 'pay-c',
            booking_id: serverBooking.id,
            amount: '60.00',
            currency: 'USD',
            status: 'succeeded',
            idempotency_key: 'ik',
            mock_provider_ref: 'ref',
            processed_at: null,
            created_at: '2026-11-27T08:01:00Z',
            updated_at: '2026-11-27T08:01:00Z',
          },
        };
      }
      if (url === '/facilities') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [], total: 0, page: 1, limit: 50, pages: 1 },
        };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderBookingsPage(qc);

    await user.click(await screen.findByRole('button', { name: /^cancel$/i }));
    const reasonBox = await screen.findByLabelText(/reason for cancellation/i);
    await user.type(reasonBox, 'Travel delay');

    const confirmBtn = screen.getByRole('button', { name: /confirm cancellation/i });
    await user.dblClick(confirmBtn);

    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /cancel reservation/i })).not.toBeInTheDocument();
    });

    expect(cancelCallCount).toBe(1);
    expect(await screen.findByText('Travel delay')).toBeInTheDocument();
    expect(qc.getQueryState(availabilityKeys.slot('res-1', '2026-12-20'))?.isInvalidated).toBe(true);
  });

  it('displays 409 state transition conflict on cancellation and recovers empty/error states', async () => {
    const user = userEvent.setup();
    let failInitial = true;
    let emptyMode = false;
    const holdBooking = makeBooking({
      id: 'book-409',
      status: 'pending_hold',
      expires_at: new Date(Date.now() + 60_000).toISOString(),
    });

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === '/bookings' && config.method === 'get') {
        if (failInitial) {
          throw new AxiosError('Server Err', 'ERR_BAD_RESPONSE', config, undefined, {
            status: 500,
            statusText: 'Internal Server Error',
            headers: new AxiosHeaders(),
            config,
            data: { detail: 'Bookings service unavailable' },
          });
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: emptyMode ? [] : [holdBooking], total: emptyMode ? 0 : 1, skip: 0, limit: 10 },
        };
      }
      if (url.endsWith('/cancel')) {
        throw new AxiosError('Conflict', 'ERR_BAD_REQUEST', config, undefined, {
          status: 409,
          statusText: 'Conflict',
          headers: new AxiosHeaders(),
          config,
          data: {
            title: 'Invalid State Transition',
            status: 409,
            detail: "Cannot transition booking from 'expired' to 'cancelled'.",
          },
        });
      }
      if (url === '/facilities') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [], total: 0, page: 1, limit: 50, pages: 1 },
        };
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderBookingsPage();

    // Error -> Retry
    expect(await screen.findByText('Bookings service unavailable')).toBeInTheDocument();
    failInitial = false;
    await user.click(screen.getByRole('button', { name: /try again/i }));

    // Attempt cancel -> 409 Invalid State Transition inside modal
    await user.click(await screen.findByRole('button', { name: /^cancel$/i }));
    await user.click(screen.getByRole('button', { name: /confirm cancellation/i }));
    expect(await screen.findByText(/cannot cancel reservation/i)).toBeInTheDocument();
    expect(screen.getByText(/cannot transition booking from 'expired' to 'cancelled'/i)).toBeInTheDocument();

    // Close modal -> switch to empty state check
    emptyMode = true;
    await user.click(screen.getByRole('button', { name: /keep booking/i }));
    await user.click(screen.getByRole('tab', { name: /expired/i }));
    expect(await screen.findByText(/no expired bookings/i)).toBeInTheDocument();
    const browseLinks = screen.getAllByRole('link', { name: /browse facilities/i });
    expect(browseLinks.length).toBeGreaterThanOrEqual(2);
    for (const link of browseLinks) {
      expect(link).toHaveAttribute('href', '/facilities');
    }
  });
});
