import { apiClient } from './client';
import {
  ANALYTICS_MAX_PERIOD_DAYS,
  ANALYTICS_MIN_PERIOD_DAYS,
  type AnalyticsPeriodParams,
  type FacilityOverviewResponse,
  type FacilityPeakHoursResponse,
  type FacilityTrendsResponse,
  type PlatformOverviewResponse,
} from '@/types/analytics.types';

/**
 * Validates and builds clean analytics query parameters, omitting undefined values
 * so omitted period_days preserves backend default behavior (30 days).
 */
export function buildAnalyticsPeriodParams(
  params?: AnalyticsPeriodParams
): AnalyticsPeriodParams | undefined {
  if (params?.period_days === undefined) {
    return undefined;
  }

  const { period_days } = params;
  if (
    !Number.isInteger(period_days) ||
    period_days < ANALYTICS_MIN_PERIOD_DAYS ||
    period_days > ANALYTICS_MAX_PERIOD_DAYS
  ) {
    throw new RangeError(
      `period_days must be an integer between ${ANALYTICS_MIN_PERIOD_DAYS} and ${ANALYTICS_MAX_PERIOD_DAYS}`
    );
  }

  return { period_days };
}

function getAnalyticsEndpoint<T>(url: string, params?: AnalyticsPeriodParams): Promise<T> {
  const cleanParams = buildAnalyticsPeriodParams(params);
  return apiClient
    .get<T>(url, cleanParams ? { params: cleanParams } : undefined)
    .then((response) => response.data);
}

export const analyticsApi = {
  getFacilityOverview(
    facilityId: string,
    params?: AnalyticsPeriodParams
  ): Promise<FacilityOverviewResponse> {
    return getAnalyticsEndpoint<FacilityOverviewResponse>(
      `/analytics/facility/${facilityId}/overview`,
      params
    );
  },

  getFacilityTrends(
    facilityId: string,
    params?: AnalyticsPeriodParams
  ): Promise<FacilityTrendsResponse> {
    return getAnalyticsEndpoint<FacilityTrendsResponse>(
      `/analytics/facility/${facilityId}/trends`,
      params
    );
  },

  getFacilityPeakHours(
    facilityId: string,
    params?: AnalyticsPeriodParams
  ): Promise<FacilityPeakHoursResponse> {
    return getAnalyticsEndpoint<FacilityPeakHoursResponse>(
      `/analytics/facility/${facilityId}/peak-hours`,
      params
    );
  },

  getAdminOverview(params?: AnalyticsPeriodParams): Promise<PlatformOverviewResponse> {
    return getAnalyticsEndpoint<PlatformOverviewResponse>('/analytics/admin/overview', params);
  },
};
