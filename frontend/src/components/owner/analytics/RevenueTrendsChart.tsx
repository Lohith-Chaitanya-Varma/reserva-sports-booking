import React, { useMemo, useState } from 'react';
import { Globe, TrendingUp } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import type { FacilityTrendsResponse } from '@/types/analytics.types';
import {
  formatShortChartDate,
  toFiniteNumber,
} from '@/utils/analyticsFormatters';
import { formatCurrency } from '@/utils/currencyUtils';
import { parseApiError } from '@/utils/errorUtils';

export interface RevenueTrendsChartProps {
  data?: FacilityTrendsResponse;
  isLoading: boolean;
  error: unknown;
  periodDays: number;
  onRetry: () => void;
}

interface ChartPoint {
  date: string;
  label: string;
  revenue: number;
  bookingCount: number;
  confirmedBookings: number;
  x: number;
  y: number;
}

const SVG_WIDTH = 720;
const SVG_HEIGHT = 250;
const PAD_LEFT = 68;
const PAD_RIGHT = 20;
const PAD_TOP = 20;
const PAD_BOTTOM = 36;
const PLOT_WIDTH = SVG_WIDTH - PAD_LEFT - PAD_RIGHT;
const PLOT_HEIGHT = SVG_HEIGHT - PAD_TOP - PAD_BOTTOM;
const BASELINE_Y = PAD_TOP + PLOT_HEIGHT;

function formatCompactAxisCurrency(amount: number): string {
  if (amount >= 1_000_000) return `$${(amount / 1_000_000).toFixed(1)}M`;
  if (amount >= 1_000) return `$${(amount / 1_000).toFixed(1)}k`;
  return `$${amount.toFixed(0)}`;
}

export const RevenueTrendsChart: React.FC<RevenueTrendsChartProps> = ({
  data,
  isLoading,
  error,
  periodDays,
  onRetry,
}) => {
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  const trends = data?.trends ?? [];
  const activePeriodDays = data?.period_days || periodDays;

  const summary = useMemo(() => {
    let totalRevenue = 0;
    let totalConfirmed = 0;
    let maxRevenue = 0;

    for (const point of trends) {
      const rev = toFiniteNumber(point.daily_revenue);
      totalRevenue += rev;
      totalConfirmed += point.confirmed_bookings;
      if (rev > maxRevenue) maxRevenue = rev;
    }

    const scaleMax = maxRevenue > 0 ? maxRevenue * 1.1 : 1;

    const points: ChartPoint[] = trends.map((point, index) => {
      const revenue = toFiniteNumber(point.daily_revenue);
      const x =
        trends.length === 1
          ? PAD_LEFT + PLOT_WIDTH / 2
          : PAD_LEFT + (index / (trends.length - 1)) * PLOT_WIDTH;
      const ratio = scaleMax > 0 ? Math.max(0, revenue / scaleMax) : 0;
      const y = BASELINE_Y - ratio * PLOT_HEIGHT;
      return {
        date: point.date,
        label: formatShortChartDate(point.date),
        revenue,
        bookingCount: point.booking_count,
        confirmedBookings: point.confirmed_bookings,
        x,
        y,
      };
    });

    const linePath =
      points.length >= 2
        ? points
            .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
            .join(' ')
        : '';

    const areaPath =
      points.length >= 2
        ? `${linePath} L ${points[points.length - 1].x.toFixed(1)} ${BASELINE_Y} L ${points[0].x.toFixed(1)} ${BASELINE_Y} Z`
        : '';

    const xTickIndices: number[] = [];
    if (points.length === 1) {
      xTickIndices.push(0);
    } else if (points.length > 1) {
      const maxTicks = Math.min(6, points.length);
      const step = (points.length - 1) / (maxTicks - 1);
      const seen = new Set<number>();
      for (let i = 0; i < maxTicks; i++) {
        const idx = Math.round(i * step);
        if (!seen.has(idx)) {
          seen.add(idx);
          xTickIndices.push(idx);
        }
      }
    }

    return {
      totalRevenue,
      totalConfirmed,
      hasPositiveRevenue: maxRevenue > 0,
      scaleMax,
      points,
      linePath,
      areaPath,
      xTickIndices,
    };
  }, [trends]);

  const inspectedPoint =
    activeIndex !== null && summary.points[activeIndex]
      ? summary.points[activeIndex]
      : summary.points[summary.points.length - 1] ?? null;

  if (isLoading) {
    return (
      <Card className="animate-pulse">
        <CardHeader>
          <div className="h-5 w-48 rounded bg-slate-200" />
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="h-48 w-full rounded-lg bg-slate-100" />
        </CardContent>
      </Card>
    );
  }

  if (error || !data) {
    const parsed = error ? parseApiError(error) : null;
    return (
      <Card>
        <CardHeader>
          <h2 className="text-base font-bold text-slate-900">Revenue Trends</h2>
        </CardHeader>
        <CardContent>
          <Alert variant="error" title="Could not load revenue trends">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <span>{parsed?.message ?? 'Revenue trend data is currently unavailable.'}</span>
              <Button variant="outline" size="sm" onClick={onRetry}>
                Try again
              </Button>
            </div>
          </Alert>
        </CardContent>
      </Card>
    );
  }

  const yGridLevels = [0, 0.33, 0.67, 1];

  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-reserva-600" aria-hidden="true" />
            <h2 className="text-base font-bold text-slate-900">Revenue Trends</h2>
          </div>
          <p className="text-xs text-slate-500">
            Daily confirmed revenue across the trailing {activePeriodDays}-day window
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="info">Last {activePeriodDays} days</Badge>
          <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-600">
            <Globe className="h-3 w-3 text-slate-400" aria-hidden="true" />
            {data.facility_timezone}
          </span>
        </div>
      </CardHeader>

      <CardContent className="flex-1 space-y-4">
        <div className="flex flex-wrap items-baseline justify-between gap-3 rounded-lg border border-slate-100 bg-slate-50/80 px-4 py-3">
          <div>
            <p className="text-xs font-medium text-slate-500">
              Period Revenue ({activePeriodDays}d)
            </p>
            <p className="text-xl font-extrabold text-slate-900">
              {formatCurrency(summary.totalRevenue)}
            </p>
          </div>
          <div className="text-right">
            <p className="text-xs font-medium text-slate-500">Confirmed Bookings ({activePeriodDays}d)</p>
            <p className="text-base font-bold text-slate-800">
              {summary.totalConfirmed.toLocaleString('en-US')}
            </p>
          </div>
        </div>

        {trends.length === 0 ? (
          <div className="flex min-h-[180px] flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 bg-slate-50/50 p-6 text-center">
            <p className="text-sm font-semibold text-slate-700">
              No revenue trend data for the last {activePeriodDays} days
            </p>
            <p className="mt-1 max-w-md text-xs text-slate-500">
              Daily revenue points will appear here once bookings are recorded within the selected
              trailing period.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {!summary.hasPositiveRevenue && (
              <p className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                All recorded dates in this {activePeriodDays}-day period have $0.00 confirmed
                revenue.
              </p>
            )}

            <div className="w-full overflow-hidden">
              <svg
                viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
                role="img"
                aria-label={`Daily revenue trend chart over the trailing ${activePeriodDays} days`}
                className="h-auto w-full select-none"
              >
                <defs>
                  <linearGradient id="reservaRevenueArea" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#0f766e" stopOpacity="0.22" />
                    <stop offset="100%" stopColor="#0f766e" stopOpacity="0.02" />
                  </linearGradient>
                </defs>

                {yGridLevels.map((fraction) => {
                  const yPos = BASELINE_Y - fraction * PLOT_HEIGHT;
                  const value = summary.hasPositiveRevenue ? summary.scaleMax * fraction : fraction === 0 ? 0 : null;
                  return (
                    <g key={fraction}>
                      <line
                        x1={PAD_LEFT}
                        x2={SVG_WIDTH - PAD_RIGHT}
                        y1={yPos}
                        y2={yPos}
                        stroke={fraction === 0 ? '#cbd5e1' : '#e2e8f0'}
                        strokeWidth={1}
                        strokeDasharray={fraction === 0 ? undefined : '4 4'}
                      />
                      {value !== null && (
                        <text
                          x={PAD_LEFT - 8}
                          y={yPos + 4}
                          textAnchor="end"
                          fontSize="11"
                          fill="#64748b"
                        >
                          {formatCompactAxisCurrency(value)}
                        </text>
                      )}
                    </g>
                  );
                })}

                {summary.areaPath && (
                  <path d={summary.areaPath} fill="url(#reservaRevenueArea)" />
                )}

                {summary.linePath && (
                  <path
                    d={summary.linePath}
                    fill="none"
                    stroke="#0f766e"
                    strokeWidth={2.5}
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                )}

                {summary.points.map((point, index) => {
                  const isActive = inspectedPoint?.date === point.date;
                  return (
                    <g
                      key={point.date}
                      tabIndex={0}
                      role="button"
                      aria-label={`${point.label}: ${formatCurrency(point.revenue)}, ${point.confirmedBookings} confirmed bookings`}
                      onMouseEnter={() => setActiveIndex(index)}
                      onFocus={() => setActiveIndex(index)}
                      className="cursor-pointer outline-none"
                    >
                      {summary.points.length === 1 && (
                        <line
                          x1={point.x}
                          x2={point.x}
                          y1={BASELINE_Y}
                          y2={point.y}
                          stroke="#0f766e"
                          strokeWidth={3}
                          strokeOpacity={0.35}
                        />
                      )}
                      <circle
                        cx={point.x}
                        cy={point.y}
                        r={isActive ? 5.5 : summary.points.length > 45 ? 2.5 : 4}
                        fill={isActive ? '#0f766e' : '#ffffff'}
                        stroke="#0f766e"
                        strokeWidth={2}
                      >
                        <title>
                          {`${point.date}: ${formatCurrency(point.revenue)} (${point.confirmedBookings} confirmed / ${point.bookingCount} total)`}
                        </title>
                      </circle>
                    </g>
                  );
                })}

                {summary.xTickIndices.map((idx) => {
                  const pt = summary.points[idx];
                  if (!pt) return null;
                  return (
                    <text
                      key={pt.date}
                      x={pt.x}
                      y={SVG_HEIGHT - 10}
                      textAnchor="middle"
                      fontSize="11"
                      fill="#64748b"
                    >
                      {pt.label}
                    </text>
                  );
                })}
              </svg>
            </div>

            {inspectedPoint && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs text-slate-600">
                <span className="font-semibold text-slate-900">
                  {inspectedPoint.label} ({inspectedPoint.date})
                </span>
                <div className="flex flex-wrap items-center gap-3">
                  <span>
                    Revenue:{' '}
                    <strong className="text-slate-900">
                      {formatCurrency(inspectedPoint.revenue)}
                    </strong>
                  </span>
                  <span>
                    Confirmed:{' '}
                    <strong className="text-slate-900">
                      {inspectedPoint.confirmedBookings}
                    </strong>{' '}
                    / {inspectedPoint.bookingCount} total
                  </span>
                </div>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
};
