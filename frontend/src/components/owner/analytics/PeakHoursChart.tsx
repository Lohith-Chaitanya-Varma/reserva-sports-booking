import React, { useMemo, useState } from 'react';
import { BarChart3, Clock, Globe, Info } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import type { FacilityPeakHoursResponse } from '@/types/analytics.types';
import {
  formatDateWithYear,
  formatHourBucket24,
  formatHourWindow12,
  normalizeHourlyBuckets,
} from '@/utils/analyticsFormatters';
import { parseApiError } from '@/utils/errorUtils';

export interface PeakHoursChartProps {
  data?: FacilityPeakHoursResponse;
  isLoading: boolean;
  error: unknown;
  periodDays: number;
  onRetry: () => void;
}

const SVG_WIDTH = 720;
const SVG_HEIGHT = 240;
const PAD_LEFT = 42;
const PAD_RIGHT = 16;
const PAD_TOP = 18;
const PAD_BOTTOM = 38;
const PLOT_WIDTH = SVG_WIDTH - PAD_LEFT - PAD_RIGHT;
const PLOT_HEIGHT = SVG_HEIGHT - PAD_TOP - PAD_BOTTOM;
const BASELINE_Y = PAD_TOP + PLOT_HEIGHT;

export const PeakHoursChart: React.FC<PeakHoursChartProps> = ({
  data,
  isLoading,
  error,
  periodDays,
  onRetry,
}) => {
  const [selectedHour, setSelectedHour] = useState<number | null>(null);

  const buckets = useMemo(
    () => normalizeHourlyBuckets(data?.hourly_distribution),
    [data?.hourly_distribution]
  );

  const peakHourSet = useMemo(() => new Set(data?.peak_hours ?? []), [data?.peak_hours]);

  const maxCount = useMemo(
    () => buckets.reduce((max, b) => Math.max(max, b.confirmed_bookings), 0),
    [buckets]
  );

  if (isLoading) {
    return (
      <Card className="animate-pulse">
        <CardHeader>
          <div className="h-5 w-56 rounded bg-slate-200" />
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="h-52 w-full rounded-lg bg-slate-100" />
          <div className="h-12 w-full rounded-lg bg-slate-100" />
        </CardContent>
      </Card>
    );
  }

  if (error || !data) {
    const parsed = error ? parseApiError(error) : null;
    return (
      <Card>
        <CardHeader>
          <h2 className="text-base font-bold text-slate-900">Peak Booking Start Hours</h2>
        </CardHeader>
        <CardContent>
          <Alert variant="error" title="Could not load peak booking hours">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <span>{parsed?.message ?? 'Peak-hour analytics are currently unavailable.'}</span>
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
  const scaleMax = maxCount > 0 ? maxCount : 1;
  const slotWidth = PLOT_WIDTH / 24;
  const barWidth = Math.max(10, slotWidth - 6);

  const inspectedBucket =
    selectedHour !== null
      ? buckets[selectedHour]
      : data.peak_hours.length > 0
      ? buckets[data.peak_hours[0]]
      : null;

  const yTicks = maxCount > 0 ? [0, Math.ceil(maxCount / 2), maxCount] : [0, 1];
  const uniqueYTicks = Array.from(new Set(yTicks));

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <BarChart3 className="h-4 w-4 text-reserva-600" aria-hidden="true" />
            <h2 className="text-base font-bold text-slate-900">
              Peak Booking Start Hours (24-Hour Distribution)
            </h2>
          </div>
          <p className="text-xs text-slate-500">
            Booking-start distribution across {formatDateWithYear(data.period_start_date)} –{' '}
            {formatDateWithYear(data.period_end_date)} ({data.total_confirmed_bookings.toLocaleString('en-US')}{' '}
            confirmed bookings)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="info">Last {activePeriodDays} days</Badge>
          <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-700">
            <Globe className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            Local TZ: {data.facility_timezone}
          </span>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-100 bg-slate-50/80 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <Clock className="h-4 w-4 text-slate-500" aria-hidden="true" />
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Peak Start Hour{data.peak_hours.length === 1 ? '' : 's'}:
            </span>
            {data.peak_hours.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {data.peak_hours.map((hour) => (
                  <Badge key={hour} variant="success">
                    {formatHourBucket24(hour)} ({formatHourWindow12(hour)})
                  </Badge>
                ))}
              </div>
            ) : (
              <span className="text-xs font-medium text-slate-600">
                No peak hour yet in this period
              </span>
            )}
          </div>

          <div className="flex items-center gap-4 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-reserva-600" aria-hidden="true" />
              Peak start hour
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-reserva-300" aria-hidden="true" />
              Other bookings
            </span>
          </div>
        </div>

        {data.total_confirmed_bookings === 0 && (
          <p className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
            No confirmed bookings in the last {activePeriodDays} days to identify peak start hours.
          </p>
        )}

        <div className="w-full overflow-x-auto">
          <svg
            viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
            role="img"
            aria-label={`24-hour booking-start distribution chart in ${data.facility_timezone} over ${activePeriodDays} days`}
            className="h-auto w-full min-w-[540px] select-none"
          >
            {uniqueYTicks.map((tick) => {
              const yPos = BASELINE_Y - (tick / scaleMax) * PLOT_HEIGHT;
              return (
                <g key={tick}>
                  <line
                    x1={PAD_LEFT}
                    x2={SVG_WIDTH - PAD_RIGHT}
                    y1={yPos}
                    y2={yPos}
                    stroke={tick === 0 ? '#cbd5e1' : '#e2e8f0'}
                    strokeWidth={1}
                    strokeDasharray={tick === 0 ? undefined : '4 4'}
                  />
                  <text
                    x={PAD_LEFT - 8}
                    y={yPos + 4}
                    textAnchor="end"
                    fontSize="11"
                    fill="#64748b"
                  >
                    {tick}
                  </text>
                </g>
              );
            })}

            {buckets.map((bucket) => {
              const xCenter = PAD_LEFT + (bucket.hour + 0.5) * slotWidth;
              const x = xCenter - barWidth / 2;
              const rawHeight =
                maxCount > 0 ? (bucket.confirmed_bookings / scaleMax) * PLOT_HEIGHT : 0;
              const barHeight = bucket.confirmed_bookings > 0 ? Math.max(4, rawHeight) : 2;
              const y = BASELINE_Y - barHeight;
              const isPeak = peakHourSet.has(bucket.hour) && bucket.confirmed_bookings > 0;
              const fill =
                bucket.confirmed_bookings === 0
                  ? '#e2e8f0'
                  : isPeak
                  ? '#0f766e'
                  : '#5eead4';

              const showHourLabel = bucket.hour % 2 === 0 || bucket.hour === 23;

              return (
                <g
                  key={bucket.hour}
                  tabIndex={0}
                  role="button"
                  aria-label={`Hour ${String(bucket.hour).padStart(2, '0')}: ${bucket.confirmed_bookings} confirmed booking starts`}
                  onMouseEnter={() => setSelectedHour(bucket.hour)}
                  onFocus={() => setSelectedHour(bucket.hour)}
                  className="cursor-pointer outline-none"
                >
                  <rect
                    x={x}
                    y={y}
                    width={barWidth}
                    height={barHeight}
                    rx={3}
                    fill={fill}
                  >
                    <title>
                      {`${formatHourBucket24(bucket.hour)} (${formatHourWindow12(bucket.hour)} ${data.facility_timezone}): ${bucket.confirmed_bookings} confirmed booking starts`}
                    </title>
                  </rect>
                  {showHourLabel && (
                    <text
                      x={xCenter}
                      y={SVG_HEIGHT - 12}
                      textAnchor="middle"
                      fontSize="10.5"
                      fill={isPeak ? '#0f172a' : '#64748b'}
                      fontWeight={isPeak ? '700' : '400'}
                    >
                      {String(bucket.hour).padStart(2, '0')}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        </div>

        {inspectedBucket && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs text-slate-600">
            <span className="font-semibold text-slate-900">
              Start hour {formatHourBucket24(inspectedBucket.hour)} (
              {formatHourWindow12(inspectedBucket.hour)} {data.facility_timezone})
            </span>
            <span>
              Confirmed bookings starting in this hour:{' '}
              <strong className="text-slate-900">
                {inspectedBucket.confirmed_bookings.toLocaleString('en-US')}
              </strong>
            </span>
          </div>
        )}

        <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3 text-xs leading-relaxed text-slate-600">
          <div className="flex items-start gap-2">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
            <p>
              <span className="font-semibold text-slate-800">Booking-start distribution:</span>{' '}
              Each confirmed booking is attributed once to the facility-local hour (
              <span className="font-medium text-slate-800">{data.facility_timezone}</span>) in which
              it starts. Multi-hour bookings are counted only at their start hour; this chart does
              not represent every occupied hour.
            </p>
          </div>
        </div>
      </CardContent>
    </Card>
  );
};
