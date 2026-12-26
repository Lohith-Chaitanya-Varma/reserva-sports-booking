import React from 'react';
import { Minus, TrendingDown, TrendingUp } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import {
  computePeriodGrowth,
  formatGrowthPercentage,
  formatSignedDelta,
} from '@/utils/analyticsFormatters';

export interface PeriodGrowthCardProps {
  title: string;
  description: string;
  itemLabel: string;
  currentCount: number;
  previousCount: number;
  providedDelta?: number;
  providedPct?: string | number | null;
  currentWindowLabel: string;
  previousWindowLabel: string;
  periodDays: number;
}

export const PeriodGrowthCard: React.FC<PeriodGrowthCardProps> = ({
  title,
  description,
  itemLabel,
  currentCount,
  previousCount,
  providedDelta,
  providedPct,
  currentWindowLabel,
  previousWindowLabel,
  periodDays,
}) => {
  const growth = computePeriodGrowth(currentCount, previousCount, providedDelta, providedPct);

  const badgeVariant =
    growth.direction === 'positive'
      ? 'success'
      : growth.direction === 'negative'
      ? 'danger'
      : 'neutral';

  const TrendIcon =
    growth.direction === 'positive'
      ? TrendingUp
      : growth.direction === 'negative'
      ? TrendingDown
      : Minus;

  const maxCount = Math.max(currentCount, previousCount);
  const scaleMax = maxCount > 0 ? maxCount : 1;
  const maxBarWidth = 160;
  const prevBarWidth = previousCount > 0 ? Math.max(6, (previousCount / scaleMax) * maxBarWidth) : 2;
  const currBarWidth = currentCount > 0 ? Math.max(6, (currentCount / scaleMax) * maxBarWidth) : 2;

  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-base font-bold text-slate-900">{title}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{description}</p>
        </div>
        <Badge variant="info">Trailing {periodDays}d UTC</Badge>
      </CardHeader>

      <CardContent className="flex flex-1 flex-col justify-between space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-3">
            <p className="text-xs font-medium text-slate-500">Current Period</p>
            <p className="mt-1 text-xl font-extrabold text-slate-900">
              {currentCount.toLocaleString('en-US')}
            </p>
          </div>

          <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-3">
            <p className="text-xs font-medium text-slate-500">Previous Period</p>
            <p className="mt-1 text-xl font-extrabold text-slate-900">
              {previousCount.toLocaleString('en-US')}
            </p>
          </div>

          <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-3">
            <p className="text-xs font-medium text-slate-500">Growth Delta</p>
            <div className="mt-1 flex items-center gap-1.5">
              <Badge variant={badgeVariant} className="gap-1 text-xs font-bold">
                <TrendIcon className="h-3 w-3" aria-hidden="true" />
                {formatSignedDelta(growth.delta)}
              </Badge>
            </div>
          </div>

          <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-3">
            <p className="text-xs font-medium text-slate-500">Growth Rate</p>
            <p
              className={`mt-1 text-lg font-extrabold ${
                growth.pct === null
                  ? 'text-slate-600'
                  : growth.direction === 'positive'
                  ? 'text-reserva-700'
                  : growth.direction === 'negative'
                  ? 'text-red-700'
                  : 'text-slate-700'
              }`}
            >
              {formatGrowthPercentage(growth.pct)}
            </p>
            {growth.pct === null && (
              <p className="mt-0.5 text-[11px] leading-tight text-slate-500">
                No prior-period baseline
              </p>
            )}
          </div>
        </div>

        {/* Custom responsive SVG 2-period comparison bar */}
        <div className="rounded-lg border border-slate-100 bg-slate-50/50 p-3">
          <svg
            viewBox="0 0 360 72"
            role="img"
            aria-label={`${title} period comparison: previous ${previousCount} vs current ${currentCount} ${itemLabel}`}
            className="h-auto w-full select-none"
          >
            <text x={4} y={24} fontSize="11" fill="#475569" fontWeight="600">
              Previous
            </text>
            <rect
              x={76}
              y={12}
              width={prevBarWidth}
              height={16}
              rx={4}
              fill={previousCount === 0 ? '#e2e8f0' : '#94a3b8'}
            />
            <text x={76 + prevBarWidth + 8} y={24} fontSize="11" fill="#334155" fontWeight="600">
              {previousCount}
            </text>

            <text x={4} y={54} fontSize="11" fill="#0f172a" fontWeight="600">
              Current
            </text>
            <rect
              x={76}
              y={42}
              width={currBarWidth}
              height={16}
              rx={4}
              fill={currentCount === 0 ? '#e2e8f0' : '#0f766e'}
            />
            <text x={76 + currBarWidth + 8} y={54} fontSize="11" fill="#0f172a" fontWeight="700">
              {currentCount}
            </text>
          </svg>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <span>Prev: {previousWindowLabel}</span>
          <span>Curr: {currentWindowLabel}</span>
        </div>
      </CardContent>
    </Card>
  );
};
