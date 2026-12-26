import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest } from '@/hooks/useAuth';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { BookingResponse } from '@/types/booking.types';
import type { PaymentResponse } from '@/types/payment.types';
import { saveBookingContext } from '@/utils/bookingContextStorage';

const originalAdapter = apiClient.defaults.adapter;

const BOOKING_ID = 'book-chk-202';
const PAYMENT_ID = 'pay-chk-909';

function makeBooking(overrides: Partial<BookingResponse> = {}): BookingResponse {
  return {
    id: BOOKING_ID,
    customer_id: 'cust-1',
    resource_id: 'res-court-9',
    start_time: '2026-12-01T09:00:00Z',
    end_time: '2026-12-01T10:00:00Z',
    status: 'pending_hold',
    total_price: '75.00',
    idempotency_key: 'idem-chk-1',
    notes: 'Court near entrance',
    expires_at: '2026-11-27T12:10:00Z',
    created_at: '2026-11-27T12:00:00Z',
    confirmed_at: null,
    cancelled_at: null,
    cancellation_reason: null,
    ...overrides,
  };
}

function renderCustomerRoute(initialPath: string) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('CheckoutPage & ConfirmationPage lifecycle', () => {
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

    saveBookingContext(BOOKING_ID, {
      facilityId: 'fac-padel-1',
      facilityName: 'Metro Padel Hub',
      facilityTimezone: 'Asia/Kolkata',
      resourceName: 'Show Court 1',
      sportType: 'padel',
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
    window.sessionStorage.clear();
  });

  it('recovers active pending_payment checkout on reload, completes mock payment, and verifies authoritative confirmation receipt', async () => {
    const user = userEvent.setup();
    vi.setSystemTime(new Date('2026-11-27T12:02:00Z'));

    // Simulate reload while booking is already in pending_payment
    let serverBooking = makeBooking({ status: 'pending_payment' });
    const serverPayment: PaymentResponse = {
      id: PAYMENT_ID,
      booking_id: BOOKING_ID,
      amount: '75.00',
      currency: 'USD',
      status: 'succeeded',
      idempotency_key: 'pay-idem-hash',
      mock_provider_ref: 'mock_ch_123456',
      processed_at: '2026-11-27T12:03:00Z',
      created_at: '2026-11-27T12:01:00Z',
      updated_at: '2026-11-27T12:03:00Z',
    };

    const paymentInquiryUrls: string[] = [];

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';

      if (url === `/bookings/${BOOKING_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: serverBooking };
      }
      if (url === '/payments/initiate') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            payment_id: PAYMENT_ID,
            booking_id: BOOKING_ID,
            amount: '75.00',
            currency: 'USD',
            status: 'pending',
            idempotency_key: 'pay-idem-hash',
          },
        };
      }
      if (url === '/payments/simulate') {
        const body = JSON.parse(config.data as string) as { action: string };
        expect(body.action).toBe('succeeded');
        serverBooking = makeBooking({
          status: 'confirmed',
          expires_at: null,
          confirmed_at: '2026-11-27T12:03:00Z',
        });
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            event_id: 'evt_sim_1',
            event_type: 'payment.succeeded',
            action: 'succeeded',
            signature_header: 't=123,v1=sig',
            ingestion_result: {
              status: 'processed',
              event_id: 'evt_sim_1',
              payment_status: 'succeeded',
              booking_status: 'confirmed',
            },
          },
        };
      }
      if (url.startsWith('/payments/')) {
        paymentInquiryUrls.push(url);
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: serverPayment };
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderCustomerRoute(`/bookings/${BOOKING_ID}/checkout`);

    // Verify checkout summary, simulation disclaimer, countdown from backend expires_at (8m remaining -> 08:00), and initiated session
    expect(await screen.findByText('Metro Padel Hub')).toBeInTheDocument();
    expect(screen.getByText('Show Court 1')).toBeInTheDocument();
    expect(screen.getByText(/development-only simulated payment gateway/i)).toBeInTheDocument();
    expect(screen.getByText('08:00')).toBeInTheDocument();

    const succeedBtn = await screen.findByRole('button', { name: /simulate payment succeeded/i });
    await user.click(succeedBtn);

    // Confirmation page verifies backend state + fetches GET /payments/{booking_id}
    expect(await screen.findByRole('heading', { name: /booking confirmed/i })).toBeInTheDocument();
    expect(screen.getByText('mock_ch_123456')).toBeInTheDocument();
    expect(screen.getByText('$75.00')).toBeInTheDocument();
    expect(paymentInquiryUrls).toEqual([`/payments/${BOOKING_ID}`]);
    expect(paymentInquiryUrls).not.toContain(`/payments/${PAYMENT_ID}`);
  });

  it('prevents payment after hold expires dynamically on countdown', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] });
    vi.setSystemTime(new Date('2026-11-27T12:09:53Z'));

    let simulateCalled = false;
    const serverBooking = makeBooking({ status: 'pending_hold', expires_at: '2026-11-27T12:10:00Z' });

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === `/bookings/${BOOKING_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: serverBooking };
      }
      if (url === '/payments/initiate') {
        return {
          status: 201,
          statusText: 'Created',
          headers: new AxiosHeaders(),
          config,
          data: {
            payment_id: PAYMENT_ID,
            booking_id: BOOKING_ID,
            amount: '75.00',
            currency: 'USD',
            status: 'pending',
            idempotency_key: 'pay-idem-hash',
          },
        };
      }
      if (url === '/payments/simulate') {
        simulateCalled = true;
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderCustomerRoute(`/bookings/${BOOKING_ID}/checkout`);

    expect(await screen.findByText('00:07')).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(8000);
    });

    expect(screen.getByText('Reservation Hold Expired')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /simulate payment succeeded/i })).not.toBeInTheDocument();
    expect(simulateCalled).toBe(false);
  });

  it('handles terminal payment_failed simulation with zero retry and path back to availability', async () => {
    const user = userEvent.setup();
    vi.setSystemTime(new Date('2026-11-27T12:02:00Z'));

    let serverBooking = makeBooking({ status: 'pending_hold' });

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      const url = config.url ?? '';
      if (url === `/bookings/${BOOKING_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: serverBooking };
      }
      if (url === '/payments/initiate') {
        return {
          status: 201,
          statusText: 'Created',
          headers: new AxiosHeaders(),
          config,
          data: {
            payment_id: PAYMENT_ID,
            booking_id: BOOKING_ID,
            amount: '75.00',
            currency: 'USD',
            status: 'pending',
            idempotency_key: 'pay-idem-hash',
          },
        };
      }
      if (url === '/payments/simulate') {
        const body = JSON.parse(config.data as string) as { action: string; failure_reason?: string };
        expect(body.action).toBe('failed');
        expect(body.failure_reason).toBe('Card declined');
        serverBooking = makeBooking({ status: 'payment_failed', expires_at: null });
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            event_id: 'evt_fail_1',
            event_type: 'payment.failed',
            action: 'failed',
            signature_header: 't=123,v1=sig',
            ingestion_result: {
              status: 'processed',
              event_id: 'evt_fail_1',
              payment_status: 'failed',
              booking_status: 'payment_failed',
            },
          },
        };
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderCustomerRoute(`/bookings/${BOOKING_ID}/checkout`);

    const reasonInput = await screen.findByLabelText(/simulated failure reason/i);
    await user.type(reasonInput, 'Card declined');
    await user.click(screen.getByRole('button', { name: /simulate payment failed/i }));

    expect(await screen.findByText(/payment failed — new booking required/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /simulate payment succeeded/i })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: /book a new time slot/i })).toHaveAttribute(
      'href',
      `/facilities/fac-padel-1?resource=res-court-9`
    );
  });

  it('refuses to render Booking Confirmed if backend status is not confirmed', async () => {
    const serverBooking = makeBooking({ status: 'pending_hold' });

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      if (config.url === `/bookings/${BOOKING_ID}`) {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: serverBooking };
      }
      throw new Error(`Unexpected request: ${config.url}`);
    };

    renderCustomerRoute(`/bookings/${BOOKING_ID}/confirmation`);

    expect(await screen.findByRole('heading', { name: /booking not confirmed/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /continue to checkout/i })).toHaveAttribute(
      'href',
      `/bookings/${BOOKING_ID}/checkout`
    );
  });
});
