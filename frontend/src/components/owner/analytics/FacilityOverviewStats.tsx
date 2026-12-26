import React from 'react';
import {
  CalendarCheck,
  Clock,
  DollarSign,
  Gauge,
  Layers,
} from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import type { FacilityOverviewResponse } from '@/types/analytics.types';
import { toFiniteNumber } from '@/utils/analyticsFormatters';
import { formatCurrency } from '@/utils/currencyUtils';
import { parseApiError } from '@/utils/errorUtils';

export interface FacilityOverviewStatsProps {
  data?: FacilityOverviewResponse;
  isLoading: boolean;
  error: unknown;
  periodDays: number;
  onRetry: () => void;
}

export const FacilityOverviewStats: React.FC<FacilityOverviewStatsProps> = ({
  data,
  isLoading,
  error,
  periodDays,
  onRetry,
}) => {
  if (isLoading) {
    return (
      <div
        aria-label="Loading facility overview metrics"
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5"
      >
        {Array.from({ length: 5 }).map((_, idx) => (
          <Card key={idx} className="animate-pulse">
            <CardContent className="space-y-3 p-5">
              <div className="flex items-center justify-between">
                <div className="h-3.5 w-24 rounded bg-slate-200" />
                <div className="h-5 w-16 rounded-full bg-slate-100" />
              </div>
              <div className="h-8 w-28 rounded bg-slate-200" />
              <div className="h-3 w-32 rounded bg-slate-100" />
            </CardContent>
          </Card>
        ))}
      </div>
    );
  }

  if (error || !data) {
    const parsed = error ? parseApiError(error) : null;
    return (
      <Alert variant="error" title="Could not load facility overview metrics">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <span>{parsed?.message ?? 'Overview analytics data is currently unavailable.'}</span>
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      </Alert>
    );
  }

  const bookingHours = toFiniteNumber(data.total_booking_hours);
  const utilisationRate = toFiniteNumber(data.utilisation_rate);
  const activePeriodDays = data.period_days || periodDays;

  const cards = [
    {
      key: 'total-bookings',
      label: 'Total Bookings',
      scopeLabel: 'All-time',
      scopeVariant: 'neutral' as const,
      value: data.total_bookings.toLocaleString('en-US'),
      subtext: `${data.cancelled_bookings.toLocaleString('en-US')} cancelled`,
      icon: Layers,
      iconBg: 'bg-slate-100 text-slate-700',
    },
    {
      key: 'confirmed-bookings',
      label: 'Confirmed Bookings',
      scopeLabel: 'All-time',
      scopeVariant: 'neutral' as const,
      value: data.confirmed_bookings.toLocaleString('en-US'),
      subtext: 'Lifetime completed & active bookings',
      icon: CalendarCheck,
      iconBg: 'bg-reserva-100 text-reserva-700',
    },
    {
      key: 'total-revenue',
      label: 'Total Revenue',
      scopeLabel: 'All-time',
      scopeVariant: 'neutral' as const,
      value: formatCurrency(data.total_revenue),
      subtext: 'Lifetime confirmed booking revenue',
      icon: DollarSign,
      iconBg: 'bg-emerald-100 text-emerald-700',
    },
    {
      key: 'booked-hours',
      label: 'Total Booked Hours',
      scopeLabel: 'All-time',
      scopeVariant: 'neutral' as const,
      value: `${bookingHours.toFixed(1)} hrs`,
      subtext: 'Lifetime confirmed court hours',
      icon: Clock,
      iconBg: 'bg-sky-100 text-sky-700',
    },
    {
      key: 'utilisation-rate',
      label: 'Utilisation Rate',
      scopeLabel: `Trailing ${activePeriodDays}d`,
      scopeVariant: 'info' as const,
      value: `${utilisationRate.toFixed(2)}%`,
      subtext: `Last ${activePeriodDays} days vs open capacity`,
      icon: Gauge,
      iconBg: 'bg-indigo-100 text-indigo-700',
    },
  ];

  return (
    <section aria-label="Facility overview key metrics" className="space-y-3">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <Card key={card.key} className="h-full">
              <CardContent className="flex h-full flex-col justify-between gap-3 p-5">
                <div className="flex items-start justify-between gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    {card.label}
                  </span>
                  <Badge variant={card.scopeVariant}>{card.scopeLabel}</Badge>
                </div>

                <div className="flex items-end justify-between gap-2">
                  <p className="text-2xl font-extrabold tracking-tight text-slate-900">
                    {card.value}
                  </p>
                  <div
                    className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${card.iconBg}`}
                  >
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                </div>

                <p className="text-xs text-slate-500">{card.subtext}</p>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </section>
  );
};
