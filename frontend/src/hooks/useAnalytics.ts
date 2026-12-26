import { useQuery } from '@tanstack/react-query';
import { analyticsApi } from '@/api/analytics';
import type {
  AnalyticsPeriodParams,
  FacilityOverviewResponse,
  FacilityPeakHoursResponse,
  FacilityTrendsResponse,
  PlatformOverviewResponse,
} from '@/types/analytics.types';

export interface AnalyticsQueryOptions {
  enabled?: boolean;
}

function withOptionalPeriod<T extends readonly unknown[]>(
  baseKey: T,
  params?: AnalyticsPeriodParams
) {
  return params?.period_days !== undefined
    ? ([...baseKey, { period_days: params.period_days }] as const)
    : baseKey;
}

export const analyticsKeys = {
  all: ['analytics'] as const,
  facilities: () => [...analyticsKeys.all, 'facility'] as const,
  facility: (facilityId: string) => [...analyticsKeys.facilities(), facilityId] as const,
  overview: (facilityId: string, params?: AnalyticsPeriodParams) =>
    withOptionalPeriod(
      [...analyticsKeys.facility(facilityId), 'overview'] as const,
      params
    ),
  trends: (facilityId: string, params?: AnalyticsPeriodParams) =>
    withOptionalPeriod(
      [...analyticsKeys.facility(facilityId), 'trends'] as const,
      params
    ),
  peakHours: (facilityId: string, params?: AnalyticsPeriodParams) =>
    withOptionalPeriod(
      [...analyticsKeys.facility(facilityId), 'peak-hours'] as const,
      params
    ),
  admin: () => [...analyticsKeys.all, 'admin'] as const,
  adminOverview: (params?: AnalyticsPeriodParams) =>
    withOptionalPeriod([...analyticsKeys.admin(), 'overview'] as const, params),
};

export function useFacilityOverview(
  facilityId?: string,
  params?: AnalyticsPeriodParams,
  options?: AnalyticsQueryOptions
) {
  return useQuery<FacilityOverviewResponse>({
    queryKey: analyticsKeys.overview(facilityId ?? '', params),
    queryFn: () => analyticsApi.getFacilityOverview(facilityId!, params),
    enabled: Boolean(facilityId) && (options?.enabled ?? true),
  });
}

export function useFacilityTrends(
  facilityId?: string,
  params?: AnalyticsPeriodParams,
  options?: AnalyticsQueryOptions
) {
  return useQuery<FacilityTrendsResponse>({
    queryKey: analyticsKeys.trends(facilityId ?? '', params),
    queryFn: () => analyticsApi.getFacilityTrends(facilityId!, params),
    enabled: Boolean(facilityId) && (options?.enabled ?? true),
  });
}

export function useFacilityPeakHours(
  facilityId?: string,
  params?: AnalyticsPeriodParams,
  options?: AnalyticsQueryOptions
) {
  return useQuery<FacilityPeakHoursResponse>({
    queryKey: analyticsKeys.peakHours(facilityId ?? '', params),
    queryFn: () => analyticsApi.getFacilityPeakHours(facilityId!, params),
    enabled: Boolean(facilityId) && (options?.enabled ?? true),
  });
}

export function useAdminOverview(
  params?: AnalyticsPeriodParams,
  options?: AnalyticsQueryOptions
) {
  return useQuery<PlatformOverviewResponse>({
    queryKey: analyticsKeys.adminOverview(params),
    queryFn: () => analyticsApi.getAdminOverview(params),
    enabled: options?.enabled ?? true,
  });
}
