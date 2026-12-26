import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook, waitFor } from '@testing-library/react';
import { AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/client';
import {
  analyticsKeys,
  useAdminOverview,
  useFacilityOverview,
  useFacilityPeakHours,
  useFacilityTrends,
} from '@/hooks/useAnalytics';
import type {
  FacilityOverviewResponse,
  FacilityPeakHoursResponse,
  FacilityTrendsResponse,
  PlatformOverviewResponse,
} from '@/types/analytics.types';

const originalAdapter = apiClient.defaults.adapter;

function createWrapper(queryClient: QueryClient) {
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

function createTestClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

function makeOkResponse<T>(config: InternalAxiosRequestConfig, data: T) {
  return {
    data,
    status: 200,
    statusText: 'OK',
    headers: {},
    config,
  };
}

describe('M8 Analytics TanStack Query hooks', () => {
  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
    vi.restoreAllMocks();
  });

  it('builds isolated and prefix-compatible query keys', () => {
    expect(analyticsKeys.overview('fac-1')).toEqual(['analytics', 'facility', 'fac-1', 'overview']);
    expect(analyticsKeys.overview('fac-1', { period_days: 7 })).toEqual([
      'analytics',
      'facility',
      'fac-1',
      'overview',
      { period_days: 7 },
    ]);
    expect(analyticsKeys.overview('fac-1', { period_days: 7 })).not.toEqual(
      analyticsKeys.overview('fac-1', { period_days: 30 })
    );
    expect(analyticsKeys.overview('fac-1', { period_days: 7 })).not.toEqual(
      analyticsKeys.overview('fac-2', { period_days: 7 })
    );

    expect(analyticsKeys.trends('fac-1')).not.toEqual(
      analyticsKeys.trends('fac-1', { period_days: 14 })
    );
    expect(analyticsKeys.peakHours('fac-1')).not.toEqual(
      analyticsKeys.peakHours('fac-1', { period_days: 90 })
    );
    expect(analyticsKeys.adminOverview()).toEqual(['analytics', 'admin', 'overview']);
    expect(analyticsKeys.adminOverview({ period_days: 7 })).not.toEqual(
      analyticsKeys.adminOverview({ period_days: 30 })
    );
  });

  it('does not fetch facility hooks when facilityId is missing or enabled is false', () => {
    const adapter = vi.fn();
    apiClient.defaults.adapter = adapter;

    const queryClient = createTestClient();
    const wrapper = createWrapper(queryClient);

    const overviewMissing = renderHook(() => useFacilityOverview(undefined, { period_days: 7 }), {
      wrapper,
    });
    const trendsMissing = renderHook(() => useFacilityTrends(undefined), { wrapper });
    const peakDisabled = renderHook(
      () => useFacilityPeakHours('fac-1', { period_days: 30 }, { enabled: false }),
      { wrapper }
    );
    const adminDisabled = renderHook(
      () => useAdminOverview({ period_days: 30 }, { enabled: false }),
      { wrapper }
    );

    expect(overviewMissing.result.current.fetchStatus).toBe('idle');
    expect(trendsMissing.result.current.fetchStatus).toBe('idle');
    expect(peakDisabled.result.current.fetchStatus).toBe('idle');
    expect(adminDisabled.result.current.fetchStatus).toBe('idle');
    expect(adapter).not.toHaveBeenCalled();
  });

  it('fetches facility overview, trends, peak-hours, and admin overview with optional period_days', async () => {
    const requests: Array<{ url?: string; params?: unknown }> = [];

    const overviewPayload: FacilityOverviewResponse = {
      facility_id: 'fac-1',
      facility_name: 'Arena One',
      facility_timezone: 'Asia/Kolkata',
      total_bookings: 12,
      confirmed_bookings: 9,
      cancelled_bookings: 3,
      total_revenue: '18000.00',
      total_booking_hours: '15.0',
      utilisation_rate: '21.43',
      period_days: 14,
      totals_scope: 'all_time',
      utilisation_scope: 'trailing_period_days',
      utilisation_window_start_date: '2026-11-20',
      utilisation_window_end_date: '2026-12-03',
    };

    const trendsPayload: FacilityTrendsResponse = {
      facility_id: 'fac-1',
      facility_timezone: 'Asia/Kolkata',
      period_days: 7,
      trends: [
        {
          date: '2026-12-02',
          booking_count: 3,
          confirmed_bookings: 2,
          daily_revenue: '2500.00',
        },
      ],
    };

    const peakHoursPayload: FacilityPeakHoursResponse = {
      facility_id: 'fac-1',
      facility_timezone: 'Asia/Kolkata',
      period_days: 30,
      period_start_date: '2026-11-04',
      period_end_date: '2026-12-03',
      counted_status: 'confirmed',
      total_confirmed_bookings: 4,
      peak_hours: [18, 19],
      hourly_distribution: Array.from({ length: 24 }, (_, hour) => ({
        hour,
        confirmed_bookings: hour === 18 || hour === 19 ? 2 : 0,
      })),
    };

    const adminPayload: PlatformOverviewResponse = {
      total_users: 25,
      active_users: 22,
      total_customers: 18,
      active_customers: 16,
      total_owners: 6,
      active_owners: 5,
      total_facilities: 8,
      active_facilities: 7,
      total_bookings: 120,
      confirmed_bookings: 95,
      platform_gmv: '95000.00',
      period_days: 30,
      period_timezone: 'UTC',
      totals_scope: 'all_time',
      growth_scope: 'trailing_period_days',
      period_start_date: '2026-11-04',
      period_end_date: '2026-12-03',
      previous_period_start_date: '2026-10-05',
      previous_period_end_date: '2026-11-03',
      new_tenants_current_period: 3,
      new_tenants_previous_period: 2,
      tenant_growth_delta: 1,
      tenant_growth_pct: '50.00',
      new_facilities_current_period: 2,
      new_facilities_previous_period: 1,
    };

    apiClient.defaults.adapter = async (config) => {
      requests.push({ url: config.url, params: config.params });
      if (config.url === '/analytics/facility/fac-1/overview') {
        return makeOkResponse(config, overviewPayload);
      }
      if (config.url === '/analytics/facility/fac-1/trends') {
        return makeOkResponse(config, trendsPayload);
      }
      if (config.url === '/analytics/facility/fac-1/peak-hours') {
        return makeOkResponse(config, peakHoursPayload);
      }
      if (config.url === '/analytics/admin/overview') {
        return makeOkResponse(config, adminPayload);
      }
      throw new Error(`Unexpected request URL: ${config.url}`);
    };

    const queryClient = createTestClient();
    const wrapper = createWrapper(queryClient);

    const overview = renderHook(() => useFacilityOverview('fac-1', { period_days: 14 }), {
      wrapper,
    });
    const trends = renderHook(() => useFacilityTrends('fac-1', { period_days: 7 }), { wrapper });
    const peakHours = renderHook(() => useFacilityPeakHours('fac-1'), { wrapper });
    const adminOverview = renderHook(() => useAdminOverview(), { wrapper });

    await waitFor(() => expect(overview.result.current.isSuccess).toBe(true));
    await waitFor(() => expect(trends.result.current.isSuccess).toBe(true));
    await waitFor(() => expect(peakHours.result.current.isSuccess).toBe(true));
    await waitFor(() => expect(adminOverview.result.current.isSuccess).toBe(true));

    expect(overview.result.current.data).toEqual(overviewPayload);
    expect(trends.result.current.data).toEqual(trendsPayload);
    expect(peakHours.result.current.data?.hourly_distribution).toHaveLength(24);
    expect(peakHours.result.current.data?.peak_hours).toEqual([18, 19]);
    expect(adminOverview.result.current.data?.active_users).toBe(22);
    expect(adminOverview.result.current.data?.tenant_growth_pct).toBe('50.00');

    expect(requests).toEqual([
      { url: '/analytics/facility/fac-1/overview', params: { period_days: 14 } },
      { url: '/analytics/facility/fac-1/trends', params: { period_days: 7 } },
      { url: '/analytics/facility/fac-1/peak-hours', params: undefined },
      { url: '/analytics/admin/overview', params: undefined },
    ]);
  });

  it('invalidates both default and parameterized overview queries for a facility via prefix key', async () => {
    let fac1Calls = 0;
    let fac2Calls = 0;

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/analytics/facility/fac-1/overview') {
        fac1Calls += 1;
      }
      if (config.url === '/analytics/facility/fac-2/overview') {
        fac2Calls += 1;
      }
      return makeOkResponse(config, {
        facility_id: config.url?.includes('fac-2') ? 'fac-2' : 'fac-1',
        facility_name: 'Arena',
        facility_timezone: 'UTC',
        total_bookings: 0,
        confirmed_bookings: 0,
        cancelled_bookings: 0,
        total_revenue: '0.00',
        total_booking_hours: '0.0',
        utilisation_rate: '0.0',
        period_days: 30,
        totals_scope: 'all_time',
        utilisation_scope: 'trailing_period_days',
        utilisation_window_start_date: null,
        utilisation_window_end_date: null,
      } satisfies FacilityOverviewResponse);
    };

    const queryClient = createTestClient();
    const wrapper = createWrapper(queryClient);

    const fac1Default = renderHook(() => useFacilityOverview('fac-1'), { wrapper });
    const fac1Week = renderHook(() => useFacilityOverview('fac-1', { period_days: 7 }), {
      wrapper,
    });
    const fac2Default = renderHook(() => useFacilityOverview('fac-2'), { wrapper });

    await waitFor(() => expect(fac1Default.result.current.isSuccess).toBe(true));
    await waitFor(() => expect(fac1Week.result.current.isSuccess).toBe(true));
    await waitFor(() => expect(fac2Default.result.current.isSuccess).toBe(true));

    expect(fac1Calls).toBe(2);
    expect(fac2Calls).toBe(1);

    await queryClient.invalidateQueries({ queryKey: analyticsKeys.overview('fac-1') });

    await waitFor(() => expect(fac1Calls).toBe(4));
    expect(fac2Calls).toBe(1);
  });

  it('propagates API errors from admin overview hook', async () => {
    apiClient.defaults.adapter = async (config) => {
      const error = Object.assign(new Error('Forbidden'), {
        isAxiosError: true,
        config,
        response: {
          status: 403,
          statusText: 'Forbidden',
          headers: new AxiosHeaders(),
          config,
          data: {
            type: 'about:blank',
            title: 'Forbidden',
            status: 403,
            detail: 'Admin access required.',
            instance: '/api/v1/analytics/admin/overview',
          },
        },
      });
      throw error;
    };

    const queryClient = createTestClient();
    const wrapper = createWrapper(queryClient);
    const adminHook = renderHook(() => useAdminOverview({ period_days: 30 }), { wrapper });

    await waitFor(() => expect(adminHook.result.current.isError).toBe(true));
    expect(adminHook.result.current.error).toBeTruthy();
  });
});
