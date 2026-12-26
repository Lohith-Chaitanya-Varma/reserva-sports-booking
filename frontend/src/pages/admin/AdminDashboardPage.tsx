import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { Calendar, Globe, Info } from 'lucide-react';
import { PlatformOverviewContent } from '@/components/admin/PlatformOverviewContent';
import { PeriodSelector } from '@/components/owner/analytics/PeriodSelector';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { useAdminOverview } from '@/hooks/useAnalytics';
import {
  type AllowedAnalyticsPeriod,
  formatDateWithYear,
  parseAllowedPeriodDays,
} from '@/utils/analyticsFormatters';

export const AdminDashboardPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();

  const rawPeriodParam = searchParams.get('period_days');
  const periodDays = parseAllowedPeriodDays(rawPeriodParam);
  const hadUnsupportedPeriodParam =
    rawPeriodParam !== null && rawPeriodParam !== '' && String(periodDays) !== rawPeriodParam;

  const overviewQuery = useAdminOverview({ period_days: periodDays });
  const overview = overviewQuery.data;

  const handlePeriodChange = (nextPeriod: AllowedAnalyticsPeriod) => {
    const next = new URLSearchParams(searchParams);
    next.set('period_days', String(nextPeriod));
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="space-y-6">
      {/* Header & Period Controls */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
              Platform Overview
            </h1>
            <Badge variant="info">Admin Console</Badge>
            <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-600">
              <Globe className="h-3 w-3 text-slate-400" aria-hidden="true" />
              Timezone: {overview?.period_timezone ?? 'UTC'}
            </span>
          </div>
          <p className="text-sm text-slate-600">
            Monitor all-time platform users, venues, and bookings alongside trailing{' '}
            {periodDays}-day UTC tenant and facility growth.
          </p>
        </div>

        <PeriodSelector value={periodDays} onChange={handlePeriodChange} />
      </div>

      {hadUnsupportedPeriodParam && (
        <Alert variant="warning" title="Unsupported period adjusted">
          Only 7, 14, 30, 90, and 365 day trailing windows are supported. Showing the default 30-day
          platform window.
        </Alert>
      )}

      {/* Period Boundary & Scope Summary */}
      <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
        <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
          <div className="flex items-start gap-2">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
            <p>
              <span className="font-semibold text-slate-800">Metric scopes:</span> User counts,
              facility totals, total bookings, confirmed bookings, and Platform GMV reflect{' '}
              <span className="font-semibold text-slate-800">all-time</span> totals. Tenant and
              facility growth compare equal adjacent{' '}
              <span className="font-semibold text-slate-800">{periodDays}-day UTC</span> windows.
            </p>
          </div>
          {overview?.period_start_date && overview.period_end_date && (
            <div className="inline-flex shrink-0 items-center gap-1.5 font-medium text-slate-700">
              <Calendar className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
              <span>
                UTC Window: {formatDateWithYear(overview.period_start_date)} –{' '}
                {formatDateWithYear(overview.period_end_date)}
              </span>
            </div>
          )}
        </div>
      </div>

      <PlatformOverviewContent
        data={overview}
        isLoading={overviewQuery.isLoading}
        error={overviewQuery.error}
        periodDays={periodDays}
        onRetry={() => void overviewQuery.refetch()}
      />
    </div>
  );
};
