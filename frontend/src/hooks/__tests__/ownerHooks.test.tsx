import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { AxiosHeaders } from 'axios';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/client';
import { analyticsKeys, useFacilityOverview } from '@/hooks/useAnalytics';
import { availabilityKeys } from '@/hooks/useAvailability';
import { facilityKeys } from '@/hooks/useFacilities';
import {
  ownerFacilityKeys,
  useActivateFacility,
  useActivateResource,
  useCreateBlackoutDate,
  useCreateFacility,
  useCreateResource,
  useDeactivateFacility,
  useDeactivateResource,
  useDeleteBlackoutDate,
  useOwnerFacilities,
  useOwnerFacility,
  useOwnerFacilityBlackouts,
  useOwnerFacilityHours,
  useOwnerFacilityResources,
  useSetFacilityHours,
  useUpdateFacility,
  useUpdateResource,
} from '@/hooks/useOwnerFacilities';
import {
  pricingRuleKeys,
  useCreatePricingRule,
  useDeletePricingRule,
  usePricingRules,
  useUpdatePricingRule,
} from '@/hooks/usePricingRules';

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

describe('Owner M7 TanStack Query hooks', () => {
  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  it('builds isolated query keys per facility and resource', () => {
    expect(ownerFacilityKeys.detail('fac-1')).not.toEqual(ownerFacilityKeys.detail('fac-2'));
    expect(ownerFacilityKeys.resources('fac-1', { is_active: true })).not.toEqual(
      ownerFacilityKeys.resources('fac-2', { is_active: true })
    );
    expect(ownerFacilityKeys.hours('fac-1')).not.toEqual(ownerFacilityKeys.hours('fac-2'));
    expect(ownerFacilityKeys.blackouts('fac-1')).not.toEqual(ownerFacilityKeys.blackouts('fac-2'));
    expect(pricingRuleKeys.list('fac-1', 'res-1')).not.toEqual(
      pricingRuleKeys.list('fac-1', 'res-2')
    );
    expect(analyticsKeys.overview('fac-1')).not.toEqual(analyticsKeys.overview('fac-2'));
  });

  it('fetches owner facilities, details, resources, hours, blackouts, pricing rules, and overview analytics', async () => {
    const qc = createTestClient();

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [{ id: 'fac-1', name: 'Arena 1', is_active: true }], total: 1, page: 1, limit: 20, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { id: 'fac-1', name: 'Arena 1', is_active: false },
        };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [{ id: 'res-1', facility_id: 'fac-1', name: 'Court 1', is_active: false }],
        };
      }
      if (url === '/facilities/fac-1/hours/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [],
        };
      }
      if (url === '/facilities/fac-1/blackouts/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [{ id: 'bo-1', facility_id: 'fac-1', date: '2026-12-25', reason: 'Holiday' }],
        };
      }
      if (url === '/facilities/fac-1/resources/res-1/pricing-rules') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [{ id: 'pr-1', resource_id: 'res-1', price_per_hour: '50.00', priority: 0 }],
        };
      }
      if (url === '/analytics/facility/fac-1/overview') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { facility_id: 'fac-1', total_bookings: 4, total_revenue: '200.00' },
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    const wrapper = createWrapper(qc);
    const facList = renderHook(() => useOwnerFacilities({ page: 1, limit: 20 }), { wrapper });
    const facDetail = renderHook(() => useOwnerFacility('fac-1'), { wrapper });
    const resList = renderHook(() => useOwnerFacilityResources('fac-1'), { wrapper });
    const hoursList = renderHook(() => useOwnerFacilityHours('fac-1'), { wrapper });
    const blackoutsList = renderHook(() => useOwnerFacilityBlackouts('fac-1'), { wrapper });
    const pricingList = renderHook(() => usePricingRules('fac-1', 'res-1'), { wrapper });
    const overview = renderHook(() => useFacilityOverview('fac-1'), { wrapper });

    await waitFor(() => {
      expect(facList.result.current.isSuccess).toBe(true);
      expect(facDetail.result.current.isSuccess).toBe(true);
      expect(resList.result.current.isSuccess).toBe(true);
      expect(hoursList.result.current.isSuccess).toBe(true);
      expect(blackoutsList.result.current.isSuccess).toBe(true);
      expect(pricingList.result.current.isSuccess).toBe(true);
      expect(overview.result.current.isSuccess).toBe(true);
    });

    expect(facList.result.current.data?.items[0].name).toBe('Arena 1');
    expect(facDetail.result.current.data?.is_active).toBe(false);
    expect(resList.result.current.data?.[0].id).toBe('res-1');
    expect(hoursList.result.current.data).toEqual([]);
    expect(blackoutsList.result.current.data?.[0].date).toBe('2026-12-25');
    expect(pricingList.result.current.data?.[0].price_per_hour).toBe('50.00');
    expect(overview.result.current.data?.total_bookings).toBe(4);
  });

  it('disables dependent queries when IDs are missing and propagates errors', async () => {
    const qc = createTestClient();
    apiClient.defaults.adapter = async (config) => {
      return Promise.reject({
        isAxiosError: true,
        config,
        response: { status: 403, data: { detail: 'Forbidden facility access' } },
      });
    };

    const wrapper = createWrapper(qc);
    const disabled = renderHook(() => useOwnerFacility(undefined), { wrapper });
    expect(disabled.result.current.fetchStatus).toBe('idle');

    const disabledPricing = renderHook(() => usePricingRules('fac-1', undefined), { wrapper });
    expect(disabledPricing.result.current.fetchStatus).toBe('idle');

    const failing = renderHook(() => useOwnerFacility('fac-forbidden'), { wrapper });
    await waitFor(() => expect(failing.result.current.isError).toBe(true));
  });

  it('invalidates only relevant facility/resource caches on mutations', async () => {
    const qc = createTestClient();
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');

    apiClient.defaults.adapter = async (config) => {
      return {
        status: 200,
        statusText: 'OK',
        headers: new AxiosHeaders(),
        config,
        data: { id: 'fac-1', name: 'Arena 1', is_active: true },
      };
    };

    const wrapper = createWrapper(qc);
    const createFac = renderHook(() => useCreateFacility(), { wrapper });
    const updateFac = renderHook(() => useUpdateFacility(), { wrapper });
    const activateFac = renderHook(() => useActivateFacility(), { wrapper });
    const deactivateFac = renderHook(() => useDeactivateFacility(), { wrapper });
    const createRes = renderHook(() => useCreateResource(), { wrapper });
    const updateRes = renderHook(() => useUpdateResource(), { wrapper });
    const activateRes = renderHook(() => useActivateResource(), { wrapper });
    const deactivateRes = renderHook(() => useDeactivateResource(), { wrapper });
    const setHours = renderHook(() => useSetFacilityHours(), { wrapper });
    const createBlackout = renderHook(() => useCreateBlackoutDate(), { wrapper });
    const deleteBlackout = renderHook(() => useDeleteBlackoutDate(), { wrapper });
    const createRule = renderHook(() => useCreatePricingRule(), { wrapper });
    const updateRule = renderHook(() => useUpdatePricingRule(), { wrapper });
    const deleteRule = renderHook(() => useDeletePricingRule(), { wrapper });

    await act(async () => {
      await createFac.result.current.mutateAsync({
        name: 'Arena 1',
        sport_categories: ['tennis'],
        timezone: 'UTC',
        hold_duration_minutes: 10,
      });
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ownerFacilityKeys.lists() });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: facilityKeys.lists() });
    expect(invalidateSpy).not.toHaveBeenCalledWith({ queryKey: ownerFacilityKeys.detail('fac-2') });

    invalidateSpy.mockClear();
    await act(async () => {
      await updateFac.result.current.mutateAsync({
        facilityId: 'fac-1',
        payload: { name: 'Arena 1 Updated' },
      });
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: facilityKeys.detail('fac-1') });
    expect(invalidateSpy).not.toHaveBeenCalledWith({ queryKey: ownerFacilityKeys.resources('fac-2') });

    invalidateSpy.mockClear();
    await act(async () => {
      await activateFac.result.current.mutateAsync('fac-1');
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ownerFacilityKeys.lists() });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: facilityKeys.detail('fac-1') });

    invalidateSpy.mockClear();
    await act(async () => {
      await deactivateFac.result.current.mutateAsync('fac-1');
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ownerFacilityKeys.detail('fac-1') });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: availabilityKeys.all });

    invalidateSpy.mockClear();
    await act(async () => {
      await createRes.result.current.mutateAsync({
        facilityId: 'fac-1',
        payload: { name: 'Court 1', sport_type: 'tennis', slot_duration_minutes: 60 },
      });
      await updateRes.result.current.mutateAsync({
        facilityId: 'fac-1',
        resourceId: 'res-1',
        payload: { capacity: 4 },
      });
      await activateRes.result.current.mutateAsync({ facilityId: 'fac-1', resourceId: 'res-1' });
      await deactivateRes.result.current.mutateAsync({ facilityId: 'fac-1', resourceId: 'res-1' });
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ownerFacilityKeys.resources('fac-1') });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: [...availabilityKeys.all, 'res-1'] });
    expect(invalidateSpy).not.toHaveBeenCalledWith({
      queryKey: [...availabilityKeys.all, 'res-other'],
    });

    invalidateSpy.mockClear();
    await act(async () => {
      await setHours.result.current.mutateAsync({
        facilityId: 'fac-1',
        payload: {
          hours: Array.from({ length: 7 }, (_, d) => ({
            day_of_week: d,
            is_closed: d === 6,
            is_24_hours: false,
            open_time: d === 6 ? null : '08:00:00',
            close_time: d === 6 ? null : '22:00:00',
          })),
        },
      });
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: facilityKeys.hours('fac-1') });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: analyticsKeys.overview('fac-1') });

    invalidateSpy.mockClear();
    await act(async () => {
      await createBlackout.result.current.mutateAsync({
        facilityId: 'fac-1',
        payload: { date: '2026-12-25', reason: 'Holiday' },
      });
      await deleteBlackout.result.current.mutateAsync({
        facilityId: 'fac-1',
        blackoutId: 'bo-1',
      });
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ownerFacilityKeys.blackouts('fac-1') });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: facilityKeys.blackouts('fac-1') });

    invalidateSpy.mockClear();
    await act(async () => {
      await createRule.result.current.mutateAsync({
        facilityId: 'fac-1',
        resourceId: 'res-1',
        payload: { price_per_hour: 50, priority: 0 },
      });
      await updateRule.result.current.mutateAsync({
        facilityId: 'fac-1',
        resourceId: 'res-1',
        ruleId: 'pr-1',
        payload: { price_per_hour: 55 },
      });
      await deleteRule.result.current.mutateAsync({
        facilityId: 'fac-1',
        resourceId: 'res-1',
        ruleId: 'pr-1',
      });
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: pricingRuleKeys.list('fac-1', 'res-1'),
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: [...availabilityKeys.all, 'res-1'],
    });
    expect(invalidateSpy).not.toHaveBeenCalledWith({
      queryKey: pricingRuleKeys.list('fac-1', 'res-2'),
    });
  });
});
