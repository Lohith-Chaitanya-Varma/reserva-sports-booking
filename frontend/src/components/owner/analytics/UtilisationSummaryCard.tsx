import React from 'react';
import { Calendar, Gauge, Globe, Info } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import type { FacilityOverviewResponse } from '@/types/analytics.types';
import {
  formatDateWithYear,
  toFiniteNumber,
} from '@/utils/analyticsFormatters';
import { parseApiError } from '@/utils/errorUtils';

export interface UtilisationSummaryCardProps {
  data?: FacilityOverviewResponse;
  isLoading: boolean;
  error: unknown;
  periodDays: number;
  onRetry: () => void;
}

export const UtilisationSummaryCard: React.FC<UtilisationSummaryCardProps> = ({
  data,
  isLoading,
  error,
  periodDays,
  onRetry,
}) => {
  if (isLoading) {
    return (
      <Card className="animate-pulse">
        <CardHeader>
          <div className="h-5 w-44 rounded bg-slate-200" />
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="h-10 w-32 rounded bg-slate-200" />
          <div className="h-3.5 w-full rounded-full bg-slate-100" />
          <div className="h-16 w-full rounded-lg bg-slate-100" />
        </CardContent>
      </Card>
    );
  }

  if (error || !data) {
    const parsed = error ? parseApiError(error) : null;
    return (
      <Card>
        <CardHeader>
          <h2 className="text-base font-bold text-slate-900">Capacity Utilisation</h2>
        </CardHeader>
        <CardContent>
          <Alert variant="error" title="Could not load utilisation data">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <span>{parsed?.message ?? 'Utilisation metrics unavailable.'}</span>
              <Button variant="outline" size="sm" onClick={onRetry}>
                Try again
              </Button>
            </div>
          </Alert>
        </CardContent>
      </Card>
    );
  }

  const activePeriodDays = data.period_days || periodDays;
  const rate = toFiniteNumber(data.utilisation_rate);
  const clampedPercent = Math.max(0, Math.min(100, rate));
  const lifetimeBookedHours = toFiniteNumber(data.total_booking_hours);
  const hasWindowDates =
    Boolean(data.utilisation_window_start_date) && Boolean(data.utilisation_window_end_date);

  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Gauge className="h-4 w-4 text-reserva-600" aria-hidden="true" />
          <h2 className="text-base font-bold text-slate-900">Capacity Utilisation</h2>
        </div>
        <Badge variant="info">Trailing {activePeriodDays}-day window</Badge>
      </CardHeader>

      <CardContent className="flex flex-1 flex-col justify-between space-y-5">
        <div className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <p className="text-3xl font-extrabold tracking-tight text-slate-900">
                {rate.toFixed(2)}%
              </p>
              <p className="mt-0.5 text-xs text-slate-500">
                Share of scheduled facility operating hours booked in the trailing{' '}
                <span className="font-semibold text-slate-700">{activePeriodDays} days</span>
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-600">
              <Globe className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
              {data.facility_timezone}
            </span>
          </div>

          <div
            role="progressbar"
            aria-label={`Utilisation rate for trailing ${activePeriodDays} days`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Number(clampedPercent.toFixed(2))}
            className="h-3 w-full overflow-hidden rounded-full bg-slate-100"
          >
            <div
              className="h-full rounded-full bg-reserva-600"
              style={{ width: `${clampedPercent}%` }}
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <Calendar className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
              {hasWindowDates
                ? `Window: ${formatDateWithYear(data.utilisation_window_start_date)} – ${formatDateWithYear(data.utilisation_window_end_date)}`
                : `Trailing ${activePeriodDays} local calendar days`}
            </span>
            <span>Scope: {data.utilisation_scope}</span>
          </div>
        </div>

        <div className="rounded-lg border border-sky-200 bg-sky-50/70 p-3.5 text-xs leading-relaxed text-sky-900">
          <div className="flex items-start gap-2">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-600" aria-hidden="true" />
            <div>
              <span className="font-semibold">Period vs. Lifetime Scope:</span> Utilisation rate
              measures only the selected trailing {activePeriodDays}-day window against configured
              operating hours. By contrast, Total Booked Hours ({lifetimeBookedHours.toFixed(1)}{' '}
              hrs), Total Bookings ({data.total_bookings.toLocaleString('en-US')}), and Total Revenue
              represent all-time facility totals.
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
};
