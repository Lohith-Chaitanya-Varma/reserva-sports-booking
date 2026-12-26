import React from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Globe, Info } from 'lucide-react';
import { FacilityOverviewStats } from '@/components/owner/analytics/FacilityOverviewStats';
import { PeakHoursChart } from '@/components/owner/analytics/PeakHoursChart';
import { PeriodSelector } from '@/components/owner/analytics/PeriodSelector';
import { RevenueTrendsChart } from '@/components/owner/analytics/RevenueTrendsChart';
import { UtilisationSummaryCard } from '@/components/owner/analytics/UtilisationSummaryCard';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import {
  useFacilityOverview,
  useFacilityPeakHours,
  useFacilityTrends,
} from '@/hooks/useAnalytics';
import {
  type AllowedAnalyticsPeriod,
  parseAllowedPeriodDays,
} from '@/utils/analyticsFormatters';
import { parseApiError } from '@/utils/errorUtils';

export const OwnerAnalyticsPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();

  const rawPeriodParam = searchParams.get('period_days');
  const periodDays = parseAllowedPeriodDays(rawPeriodParam);
  const hadUnsupportedPeriodParam =
    rawPeriodParam !== null && rawPeriodParam !== '' && String(periodDays) !== rawPeriodParam;

  const queryParams = { period_days: periodDays };

  const overviewQuery = useFacilityOverview(id, queryParams);
  const trendsQuery = useFacilityTrends(id, queryParams);
  const peakHoursQuery = useFacilityPeakHours(id, queryParams);

  const handlePeriodChange = (nextPeriod: AllowedAnalyticsPeriod) => {
    const next = new URLSearchParams(searchParams);
    next.set('period_days', String(nextPeriod));
    setSearchParams(next, { replace: true });
  };

  const retryAll = () => {
    void overviewQuery.refetch();
    void trendsQuery.refetch();
    void peakHoursQuery.refetch();
  };

  const facilityName = overviewQuery.data?.facility_name;
  const facilityTimezone =
    overviewQuery.data?.facility_timezone ??
    trendsQuery.data?.facility_timezone ??
    peakHoursQuery.data?.facility_timezone;

  const allRequestsFailed =
    Boolean(overviewQuery.error) &&
    Boolean(trendsQuery.error) &&
    Boolean(peakHoursQuery.error) &&
    !overviewQuery.isLoading &&
    !trendsQuery.isLoading &&
    !peakHoursQuery.isLoading;

  const hasZeroBookingsOverall =
    Boolean(overviewQuery.data) &&
    overviewQuery.data?.total_bookings === 0 &&
    Boolean(trendsQuery.data) &&
    trendsQuery.data?.trends.length === 0 &&
    Boolean(peakHoursQuery.data) &&
    peakHoursQuery.data?.total_confirmed_bookings === 0;

  if (!id) {
    return (
      <Alert variant="warning" title="No facility selected">
        Select one of your facilities from the sidebar to view its analytics.
      </Alert>
    );
  }

  return (
    <div className="space-y-6">
      {/* Breadcrumb & Header */}
      <div className="space-y-3">
        <Link
          to={`/owner/facilities/${id}`}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to {facilityName ?? 'Facility Management'}
        </Link>

        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
                Facility Analytics
              </h1>
              {facilityName && <Badge variant="success">{facilityName}</Badge>}
              {facilityTimezone && (
                <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                  <Globe className="h-3 w-3 text-slate-400" aria-hidden="true" />
                  {facilityTimezone}
                </span>
              )}
            </div>
            <p className="text-sm text-slate-600">
              Monitor lifetime booking performance alongside trailing {periodDays}-day revenue,
              utilisation, and booking-start demand.
            </p>
          </div>

          <PeriodSelector value={periodDays} onChange={handlePeriodChange} />
        </div>
      </div>

      {hadUnsupportedPeriodParam && (
        <Alert variant="warning" title="Unsupported period adjusted">
          Only 7, 14, 30, 90, and 365 day trailing windows are supported. Showing the default 30-day
          analytics window.
        </Alert>
      )}

      {allRequestsFailed ? (
        <Alert variant="error" title="Could not load facility analytics">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(overviewQuery.error).message}</span>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" onClick={retryAll}>
                Try again
              </Button>
              <Link
                to="/owner/facilities"
                className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                My Facilities
              </Link>
            </div>
          </div>
        </Alert>
      ) : (
        <>
          {hasZeroBookingsOverall && (
            <Alert variant="info" title="No analytics activity recorded yet">
              This facility has no recorded bookings yet. Lifetime totals and trailing{' '}
              {periodDays}-day metrics will populate automatically once customers begin booking.
            </Alert>
          )}

          {/* Metric Scope Explainer */}
          <div className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
            <p>
              <span className="font-semibold text-slate-800">Metric scopes:</span> Total Bookings,
              Confirmed Bookings, Total Revenue, and Total Booked Hours reflect{' '}
              <span className="font-semibold text-slate-800">all-time</span> facility totals.
              Utilisation Rate, Revenue Trends, and Peak Booking Start Hours reflect the selected{' '}
              <span className="font-semibold text-slate-800">trailing {periodDays}-day</span>{' '}
              window.
            </p>
          </div>

          {/* Section A: Facility Overview KPIs */}
          <FacilityOverviewStats
            data={overviewQuery.data}
            isLoading={overviewQuery.isLoading}
            error={overviewQuery.error}
            periodDays={periodDays}
            onRetry={() => void overviewQuery.refetch()}
          />

          {/* Section B & C: Revenue Trends + Capacity Utilisation */}
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            <div className="xl:col-span-2">
              <RevenueTrendsChart
                data={trendsQuery.data}
                isLoading={trendsQuery.isLoading}
                error={trendsQuery.error}
                periodDays={periodDays}
                onRetry={() => void trendsQuery.refetch()}
              />
            </div>

            <div className="xl:col-span-1">
              <UtilisationSummaryCard
                data={overviewQuery.data}
                isLoading={overviewQuery.isLoading}
                error={overviewQuery.error}
                periodDays={periodDays}
                onRetry={() => void overviewQuery.refetch()}
              />
            </div>
          </div>

          {/* Section D: Peak Booking Start Hours */}
          <PeakHoursChart
            data={peakHoursQuery.data}
            isLoading={peakHoursQuery.isLoading}
            error={peakHoursQuery.error}
            periodDays={periodDays}
            onRetry={() => void peakHoursQuery.refetch()}
          />
        </>
      )}
    </div>
  );
};
