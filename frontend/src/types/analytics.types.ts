/**
 * Analytics request parameters and response contracts matching backend app/schemas/analytics.py.
 */

export const ANALYTICS_MIN_PERIOD_DAYS = 1;
export const ANALYTICS_MAX_PERIOD_DAYS = 365;
export const ANALYTICS_DEFAULT_PERIOD_DAYS = 30;

export interface AnalyticsPeriodParams {
  period_days?: number;
}

export type AnalyticsTotalsScope = 'all_time';
export type AnalyticsTrailingScope = 'trailing_period_days';

export interface FacilityOverviewResponse {
  facility_id: string;
  facility_name: string;
  facility_timezone: string;
  total_bookings: number;
  confirmed_bookings: number;
  cancelled_bookings: number;
  total_revenue: string | number;
  total_booking_hours: string | number;
  utilisation_rate: string | number;
  period_days: number;
  totals_scope: AnalyticsTotalsScope;
  utilisation_scope: AnalyticsTrailingScope;
  utilisation_window_start_date: string | null;
  utilisation_window_end_date: string | null;
}

export interface DailyTrendPoint {
  date: string;
  booking_count: number;
  confirmed_bookings: number;
  daily_revenue: string | number;
}

export interface FacilityTrendsResponse {
  facility_id: string;
  facility_timezone: string;
  period_days: number;
  trends: DailyTrendPoint[];
}

export interface PeakHourBucket {
  hour: number;
  confirmed_bookings: number;
}

export interface FacilityPeakHoursResponse {
  facility_id: string;
  facility_timezone: string;
  period_days: number;
  period_start_date: string;
  period_end_date: string;
  counted_status: 'confirmed';
  total_confirmed_bookings: number;
  peak_hours: number[];
  hourly_distribution: PeakHourBucket[];
}

export interface PlatformOverviewResponse {
  total_users: number;
  active_users: number;
  total_customers: number;
  active_customers: number;
  total_owners: number;
  active_owners: number;
  total_facilities: number;
  active_facilities: number;
  total_bookings: number;
  confirmed_bookings: number;
  platform_gmv: string | number;
  period_days: number;
  period_timezone: 'UTC';
  totals_scope: AnalyticsTotalsScope;
  growth_scope: AnalyticsTrailingScope;
  period_start_date: string | null;
  period_end_date: string | null;
  previous_period_start_date: string | null;
  previous_period_end_date: string | null;
  new_tenants_current_period: number;
  new_tenants_previous_period: number;
  tenant_growth_delta: number;
  tenant_growth_pct: string | number | null;
  new_facilities_current_period: number;
  new_facilities_previous_period: number;
}
