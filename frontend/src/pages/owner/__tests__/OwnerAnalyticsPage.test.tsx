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
import type {
  FacilityOverviewResponse,
  FacilityPeakHoursResponse,
  FacilityTrendsResponse,
} from '@/types/analytics.types';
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

const CUSTOMER_USER: UserResponse = {
  id: 'cust-1',
  email: 'cust@example.com',
  full_name: 'Casey Customer',
  role: 'customer',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

const MOCK_FACILITIES: FacilityResponse[] = [
  {
    id: 'fac-1',
    owner_id: 'own-1',
    name: 'North Courts',
    slug: 'north-courts-111111',
    description: 'Premier indoor tennis courts',
    sport_categories: ['tennis'],
    address_line: '100 Main Rd',
    city: 'Bengaluru',
    country: 'India',
    phone: null,
    email: null,
    timezone: 'Asia/Kolkata',
    hold_duration_minutes: 10,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  {
    id: 'fac-2',
    owner_id: 'own-1',
    name: 'South Arena',
    slug: 'south-arena-222222',
    description: 'Outdoor floodlit turf',
    sport_categories: ['football'],
    address_line: '200 South Ave',
    city: 'New York',
    country: 'USA',
    phone: null,
    email: null,
    timezone: 'America/New_York',
    hold_duration_minutes: 10,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
];

function makeOverview(
  facilityId: string,
  periodDays: number,
  overrides: Partial<FacilityOverviewResponse> = {}
): FacilityOverviewResponse {
  const isFac2 = facilityId === 'fac-2';
  return {
    facility_id: facilityId,
    facility_name: isFac2 ? 'South Arena' : 'North Courts',
    facility_timezone: isFac2 ? 'America/New_York' : 'Asia/Kolkata',
    total_bookings: isFac2 ? 18 : 42,
    confirmed_bookings: isFac2 ? 15 : 35,
    cancelled_bookings: isFac2 ? 3 : 7,
    total_revenue: isFac2 ? '9250.00' : '24500.00',
    total_booking_hours: isFac2 ? '20.0' : '52.5',
    utilisation_rate: isFac2 ? '18.50' : periodDays === 7 ? '41.25' : '32.75',
    period_days: periodDays,
    totals_scope: 'all_time',
    utilisation_scope: 'trailing_period_days',
    utilisation_window_start_date: '2026-11-04',
    utilisation_window_end_date: '2026-12-03',
    ...overrides,
  };
}

function makeTrends(
  facilityId: string,
  periodDays: number,
  overrides: Partial<FacilityTrendsResponse> = {}
): FacilityTrendsResponse {
  const isFac2 = facilityId === 'fac-2';
  return {
    facility_id: facilityId,
    facility_timezone: isFac2 ? 'America/New_York' : 'Asia/Kolkata',
    period_days: periodDays,
    trends: isFac2
      ? [
          {
            date: '2026-12-01',
            booking_count: 3,
            confirmed_bookings: 3,
            daily_revenue: '1200.00',
          },
          {
            date: '2026-12-03',
            booking_count: 2,
            confirmed_bookings: 2,
            daily_revenue: '850.00',
          },
        ]
      : [
          {
            date: '2026-11-29',
            booking_count: 4,
            confirmed_bookings: 3,
            daily_revenue: '1500.00',
          },
          {
            date: '2026-12-01',
            booking_count: 5,
            confirmed_bookings: 4,
            daily_revenue: '2200.00',
          },
          {
            date: '2026-12-03',
            booking_count: 6,
            confirmed_bookings: 5,
            daily_revenue: '3100.00',
          },
        ],
    ...overrides,
  };
}

function makePeakHours(
  facilityId: string,
  periodDays: number,
  overrides: Partial<FacilityPeakHoursResponse> = {}
): FacilityPeakHoursResponse {
  const isFac2 = facilityId === 'fac-2';
  const peakHour = isFac2 ? 20 : 18;
  return {
    facility_id: facilityId,
    facility_timezone: isFac2 ? 'America/New_York' : 'Asia/Kolkata',
    period_days: periodDays,
    period_start_date: '2026-11-04',
    period_end_date: '2026-12-03',
    counted_status: 'confirmed',
    total_confirmed_bookings: isFac2 ? 4 : 9,
    peak_hours: [peakHour],
    hourly_distribution: Array.from({ length: 24 }, (_, hour) => ({
      hour,
      confirmed_bookings: hour === peakHour ? (isFac2 ? 4 : 6) : hour === 9 ? 3 : 0,
    })),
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

const TestShell: React.FC<{ initialEntries: string[] }> = ({ initialEntries }) => {
  useAuthInit();
  const qc = new QueryClient({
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

function renderAppRoute(initialEntries: string[]) {
  return render(<TestShell initialEntries={initialEntries} />);
}

describe('M8 Task 4 Owner Analytics Dashboard', () => {
  beforeEach(() => {
    useAuthStore.getState().setSession('jwt-owner', OWNER_USER);
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
  });

  it('renders populated overview, custom SVG revenue trends, utilisation scope, and 24h peak booking-start distribution', async () => {
    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      const period = Number((config.params as { period_days?: number } | undefined)?.period_days ?? 30);

      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: MOCK_FACILITIES, total: 2, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/analytics/facility/fac-1/overview') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makeOverview('fac-1', period),
        };
      }
      if (url === '/analytics/facility/fac-1/trends') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makeTrends('fac-1', period),
        };
      }
      if (url === '/analytics/facility/fac-1/peak-hours') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makePeakHours('fac-1', period),
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderAppRoute(['/owner/facilities/fac-1/analytics']);

    expect(await screen.findByRole('heading', { name: /facility analytics/i })).toBeInTheDocument();

    // Lifetime metrics vs trailing utilisation clearly labeled
    expect(await screen.findByText('$24,500.00')).toBeInTheDocument();
    expect(screen.getByText('52.5 hrs')).toBeInTheDocument();
    expect(screen.getByText('42')).toBeInTheDocument();
    expect(screen.getByText('35')).toBeInTheDocument();
    expect(screen.getAllByText('32.75%').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('All-time').length).toBe(4);
    expect(screen.getByText('Trailing 30d')).toBeInTheDocument();
    expect(screen.getByText(/period vs\. lifetime scope:/i)).toBeInTheDocument();

    // Revenue Trends custom SVG chart
    expect(
      screen.getByRole('img', { name: /daily revenue trend chart over the trailing 30 days/i })
    ).toBeInTheDocument();
    expect(screen.getByText('$6,800.00')).toBeInTheDocument();

    // Peak Booking Hours 24h SVG chart + local timezone + start-hour semantics
    const peakSvg = screen.getByRole('img', {
      name: /24-hour booking-start distribution chart in Asia\/Kolkata over 30 days/i,
    });
    expect(peakSvg).toBeInTheDocument();
    expect(within(peakSvg).getAllByRole('button')).toHaveLength(24);
    expect(screen.getByText(/local tz: asia\/kolkata/i)).toBeInTheDocument();
    expect(screen.getByText('18:00 (6 PM–7 PM)')).toBeInTheDocument();
    expect(
      screen.getByText(/each confirmed booking is attributed once to the facility-local hour/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/this chart does not represent every occupied hour/i)
    ).toBeInTheDocument();
  });

  it('supports switching facilities via OwnerLayout sidebar and synchronized period changes', async () => {
    const user = userEvent.setup();
    const analyticsCalls: Array<{ url: string; periodDays: number | undefined }> = [];

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      const periodDays = (config.params as { period_days?: number } | undefined)?.period_days;

      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: MOCK_FACILITIES, total: 2, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url.startsWith('/analytics/facility/')) {
        analyticsCalls.push({ url, periodDays });
        const facId = url.includes('fac-2') ? 'fac-2' : 'fac-1';
        const effectivePeriod = periodDays ?? 30;
        if (url.endsWith('/overview')) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: makeOverview(facId, effectivePeriod),
          };
        }
        if (url.endsWith('/trends')) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: makeTrends(facId, effectivePeriod),
          };
        }
        if (url.endsWith('/peak-hours')) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: makePeakHours(facId, effectivePeriod),
          };
        }
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderAppRoute(['/owner/facilities/fac-1/analytics']);

    expect(await screen.findByText('$24,500.00')).toBeInTheDocument();

    // Period changes update overview, trends, and peak-hours in sync
    for (const [label, expectedPeriod] of [
      ['7d', 7],
      ['14d', 14],
      ['90d', 90],
      ['365d', 365],
    ] as const) {
      await user.click(screen.getByRole('button', { name: label }));
      await waitFor(() => {
        expect(
          analyticsCalls.filter((c) => c.periodDays === expectedPeriod && c.url.includes('fac-1'))
        ).toHaveLength(3);
      });
    }

    // Switching selected facility preserves analytics section and fetches fac-2
    const switcher = screen.getByLabelText(/selected facility/i);
    await user.selectOptions(switcher, 'fac-2');

    expect(await screen.findByText('$9,250.00')).toBeInTheDocument();
    expect(screen.getByText(/local tz: america\/new_york/i)).toBeInTheDocument();
    expect(analyticsCalls.some((c) => c.url === '/analytics/facility/fac-2/overview')).toBe(true);
    expect(analyticsCalls.some((c) => c.url === '/analytics/facility/fac-2/trends')).toBe(true);
    expect(analyticsCalls.some((c) => c.url === '/analytics/facility/fac-2/peak-hours')).toBe(true);
  });

  it('prevents invalid or unsupported period query params and shows loading skeletons then zero/empty states cleanly', async () => {
    const requestedPeriods: Array<number | undefined> = [];
    let releasePromises!: () => void;
    let resolveGate = new Promise<void>((resolve) => {
      releasePromises = resolve;
    });

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: MOCK_FACILITIES, total: 2, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url.startsWith('/analytics/facility/')) {
        const periodDays = (config.params as { period_days?: number } | undefined)?.period_days;
        requestedPeriods.push(periodDays);
        await resolveGate;
        const effectivePeriod = periodDays ?? 30;
        if (url.endsWith('/overview')) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: makeOverview('fac-1', effectivePeriod, {
              total_bookings: 0,
              confirmed_bookings: 0,
              cancelled_bookings: 0,
              total_revenue: '0.00',
              total_booking_hours: '0.0',
              utilisation_rate: '0.00',
              utilisation_window_start_date: null,
              utilisation_window_end_date: null,
            }),
          };
        }
        if (url.endsWith('/trends')) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: makeTrends('fac-1', effectivePeriod, { trends: [] }),
          };
        }
        if (url.endsWith('/peak-hours')) {
          return {
            status: 200,
            statusText: 'OK',
            headers: new AxiosHeaders(),
            config,
            data: makePeakHours('fac-1', effectivePeriod, {
              total_confirmed_bookings: 0,
              peak_hours: [],
              hourly_distribution: Array.from({ length: 24 }, (_, hour) => ({
                hour,
                confirmed_bookings: 0,
              })),
            }),
          };
        }
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderAppRoute(['/owner/facilities/fac-1/analytics?period_days=999']);

    // Unsupported period 999 was sanitized to 30 and warning notice displayed
    expect(await screen.findByText(/unsupported period adjusted/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/loading facility overview metrics/i)).toBeInTheDocument();
    expect(requestedPeriods.every((p) => p === 30)).toBe(true);

    releasePromises();

    expect(await screen.findByText(/no analytics activity recorded yet/i)).toBeInTheDocument();
    expect(screen.getByText(/no revenue trend data for the last 30 days/i)).toBeInTheDocument();
    expect(
      screen.getByText(/no confirmed bookings in the last 30 days to identify peak start hours/i)
    ).toBeInTheDocument();

    // Still renders all 24 zero-count bars cleanly
    const peakSvg = screen.getByRole('img', {
      name: /24-hour booking-start distribution chart/i,
    });
    expect(within(peakSvg).getAllByRole('button')).toHaveLength(24);
  });

  it('handles zero-revenue trends without NaN SVG geometry and supports error retry', async () => {
    const user = userEvent.setup();
    let failOverview = true;

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: MOCK_FACILITIES, total: 2, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/analytics/facility/fac-1/overview') {
        if (failOverview) {
          throw makeAxiosError(config, 500, 'Analytics service temporarily unavailable.');
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makeOverview('fac-1', 30),
        };
      }
      if (url === '/analytics/facility/fac-1/trends') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makeTrends('fac-1', 30, {
            trends: [
              { date: '2026-12-01', booking_count: 1, confirmed_bookings: 0, daily_revenue: '0.00' },
              { date: '2026-12-02', booking_count: 2, confirmed_bookings: 0, daily_revenue: '0.00' },
            ],
          }),
        };
      }
      if (url === '/analytics/facility/fac-1/peak-hours') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: makePeakHours('fac-1', 30),
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderAppRoute(['/owner/facilities/fac-1/analytics']);

    // Partial failure renders overview error + retry while zero-revenue trends renders safely
    expect(
      await screen.findByText(/could not load facility overview metrics/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/all recorded dates in this 30-day period have \$0\.00 confirmed revenue/i)
    ).toBeInTheDocument();

    const trendsSvg = screen.getByRole('img', { name: /daily revenue trend chart/i });
    expect(trendsSvg.innerHTML).not.toContain('NaN');

    // Retry recovers overview section
    failOverview = false;
    const retryButtons = screen.getAllByRole('button', { name: /try again/i });
    await user.click(retryButtons[0]);

    expect(await screen.findByText('$24,500.00')).toBeInTheDocument();
  });

  it('redirects /owner/analytics to first facility and enforces owner RBAC route guards', async () => {
    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: MOCK_FACILITIES, total: 2, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/analytics/facility/fac-1/overview') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: makeOverview('fac-1', 30) };
      }
      if (url === '/analytics/facility/fac-1/trends') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: makeTrends('fac-1', 30) };
      }
      if (url === '/analytics/facility/fac-1/peak-hours') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: makePeakHours('fac-1', 30) };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderAppRoute(['/owner/analytics']);
    expect(await screen.findByText('$24,500.00')).toBeInTheDocument();

    // Non-owner blocked from owner analytics
    cleanup();
    useAuthStore.getState().setSession('jwt-cust', CUSTOMER_USER);
    renderAppRoute(['/owner/facilities/fac-1/analytics']);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();

    // Unauthenticated visitor redirected to login
    cleanup();
    useAuthStore.getState().resetStore();
    renderAppRoute(['/owner/facilities/fac-1/analytics']);
    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
  });
});
