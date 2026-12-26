import React from 'react';
import {
  Activity,
  Building2,
  CalendarCheck,
  CheckCircle2,
  DollarSign,
  Layers,
  Shield,
  UserCheck,
  Users,
} from 'lucide-react';
import { PeriodGrowthCard } from '@/components/admin/PeriodGrowthCard';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import type { PlatformOverviewResponse } from '@/types/analytics.types';
import { formatDateWithYear } from '@/utils/analyticsFormatters';
import { formatCurrency } from '@/utils/currencyUtils';
import { parseApiError } from '@/utils/errorUtils';

export interface PlatformOverviewContentProps {
  data?: PlatformOverviewResponse;
  isLoading: boolean;
  error: unknown;
  periodDays: number;
  onRetry: () => void;
}

export const PlatformOverviewContent: React.FC<PlatformOverviewContentProps> = ({
  data,
  isLoading,
  error,
  periodDays,
  onRetry,
}) => {
  if (isLoading) {
    return (
      <div aria-label="Loading platform overview" className="space-y-6">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {Array.from({ length: 3 }).map((_, idx) => (
            <Card key={idx} className="animate-pulse">
              <CardContent className="space-y-3 p-5">
                <div className="h-4 w-28 rounded bg-slate-200" />
                <div className="h-8 w-20 rounded bg-slate-200" />
                <div className="h-3 w-36 rounded bg-slate-100" />
              </CardContent>
            </Card>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {Array.from({ length: 2 }).map((_, idx) => (
            <Card key={idx} className="animate-pulse">
              <CardContent className="space-y-4 p-6">
                <div className="h-5 w-40 rounded bg-slate-200" />
                <div className="h-24 w-full rounded bg-slate-100" />
              </CardContent>
            </Card>
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    const parsed = error ? parseApiError(error) : null;
    return (
      <Alert variant="error" title="Could not load platform overview">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <span>{parsed?.message ?? 'Platform overview metrics are currently unavailable.'}</span>
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      </Alert>
    );
  }

  const activePeriodDays = data.period_days || periodDays;
  const currentWindowLabel =
    data.period_start_date && data.period_end_date
      ? `${formatDateWithYear(data.period_start_date)} – ${formatDateWithYear(data.period_end_date)} (UTC)`
      : `Trailing ${activePeriodDays} days (UTC)`;
  const previousWindowLabel =
    data.previous_period_start_date && data.previous_period_end_date
      ? `${formatDateWithYear(data.previous_period_start_date)} – ${formatDateWithYear(data.previous_period_end_date)} (UTC)`
      : `Prior ${activePeriodDays} days (UTC)`;

  const isCompletelyEmpty =
    data.total_users === 0 && data.total_facilities === 0 && data.total_bookings === 0;

  const userCards = [
    {
      key: 'users',
      title: 'Total Users',
      total: data.total_users,
      active: data.active_users,
      icon: Users,
      iconBg: 'bg-slate-100 text-slate-700',
    },
    {
      key: 'customers',
      title: 'Total Customers',
      total: data.total_customers,
      active: data.active_customers,
      icon: UserCheck,
      iconBg: 'bg-sky-100 text-sky-700',
    },
    {
      key: 'owners',
      title: 'Total Owners',
      total: data.total_owners,
      active: data.active_owners,
      icon: Shield,
      iconBg: 'bg-reserva-100 text-reserva-700',
    },
  ];

  const activityCards = [
    {
      key: 'bookings',
      title: 'Total Bookings',
      value: data.total_bookings.toLocaleString('en-US'),
      subtext: 'All booking states created on RESERVA',
      icon: Layers,
      iconBg: 'bg-slate-100 text-slate-700',
    },
    {
      key: 'confirmed',
      title: 'Confirmed Bookings',
      value: data.confirmed_bookings.toLocaleString('en-US'),
      subtext: 'Confirmed reservations across all venues',
      icon: CalendarCheck,
      iconBg: 'bg-reserva-100 text-reserva-700',
    },
    {
      key: 'gmv',
      title: 'Platform GMV',
      value: formatCurrency(data.platform_gmv),
      subtext: 'Cumulative gross merchandise volume from succeeded payments',
      icon: DollarSign,
      iconBg: 'bg-emerald-100 text-emerald-700',
    },
  ];

  return (
    <div className="space-y-8">
      {isCompletelyEmpty && (
        <Alert variant="info" title="No platform activity recorded yet">
          No users, facilities, or bookings have been recorded on the platform yet. Metrics will
          populate automatically as accounts and venues are created.
        </Alert>
      )}

      {/* Section D: Platform Activity */}
      <section aria-label="Platform activity totals" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-reserva-600" aria-hidden="true" />
            <h2 className="text-lg font-bold text-slate-900">Platform Activity</h2>
          </div>
          <Badge variant="neutral">All-time totals</Badge>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {activityCards.map((card) => {
            const Icon = card.icon;
            return (
              <Card key={card.key}>
                <CardContent className="flex h-full flex-col justify-between gap-3 p-5">
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      {card.title}
                    </span>
                    <Badge variant="neutral">All-time</Badge>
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

      {/* Section A: User Metrics */}
      <section aria-label="User account metrics" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-reserva-600" aria-hidden="true" />
            <h2 className="text-lg font-bold text-slate-900">User Metrics</h2>
          </div>
          <Badge variant="neutral">All-time account counts</Badge>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {userCards.map((card) => {
            const Icon = card.icon;
            const activePercent =
              card.total > 0 ? Math.min(100, Math.round((card.active / card.total) * 100)) : 0;
            return (
              <Card key={card.key}>
                <CardContent className="space-y-3 p-5">
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      {card.title}
                    </span>
                    <Badge variant="neutral">All-time</Badge>
                  </div>

                  <div className="flex items-end justify-between gap-2">
                    <div>
                      <p className="text-2xl font-extrabold text-slate-900">
                        {card.total.toLocaleString('en-US')}
                      </p>
                      <p className="text-xs font-medium text-reserva-700">
                        {card.active.toLocaleString('en-US')} active
                      </p>
                    </div>
                    <div
                      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${card.iconBg}`}
                    >
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </div>
                  </div>

                  <div className="space-y-1">
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full rounded-full bg-reserva-600"
                        style={{ width: `${activePercent}%` }}
                      />
                    </div>
                    <p className="text-[11px] text-slate-500">
                      {card.total > 0
                        ? `${activePercent}% of ${card.title.toLowerCase()} active`
                        : 'No accounts recorded'}
                    </p>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      </section>

      {/* Section B: Facility Totals Snapshot */}
      <section aria-label="Facility inventory metrics" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Building2 className="h-4 w-4 text-reserva-600" aria-hidden="true" />
            <h2 className="text-lg font-bold text-slate-900">Facility Metrics & Period Growth</h2>
          </div>
          <Badge variant="info">Totals: All-time &bull; Growth: Trailing {activePeriodDays}d UTC</Badge>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Card>
            <CardContent className="flex items-center justify-between p-5">
              <div>
                <div className="flex items-center gap-2">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Total Facilities
                  </p>
                  <Badge variant="neutral">All-time</Badge>
                </div>
                <p className="mt-2 text-3xl font-extrabold text-slate-900">
                  {data.total_facilities.toLocaleString('en-US')}
                </p>
              </div>
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-slate-100 text-slate-700">
                <Building2 className="h-5 w-5" aria-hidden="true" />
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex items-center justify-between p-5">
              <div>
                <div className="flex items-center gap-2">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Active Facilities
                  </p>
                  <Badge variant="neutral">All-time</Badge>
                </div>
                <p className="mt-2 text-3xl font-extrabold text-reserva-700">
                  {data.active_facilities.toLocaleString('en-US')}
                </p>
              </div>
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-reserva-100 text-reserva-700">
                <CheckCircle2 className="h-5 w-5" aria-hidden="true" />
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Section C & Facility Growth Side-by-Side */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <PeriodGrowthCard
            title="Tenant Growth"
            description="Newly registered facility owner (tenant) accounts across adjacent UTC windows"
            itemLabel="tenants"
            currentCount={data.new_tenants_current_period}
            previousCount={data.new_tenants_previous_period}
            providedDelta={data.tenant_growth_delta}
            providedPct={data.tenant_growth_pct}
            currentWindowLabel={currentWindowLabel}
            previousWindowLabel={previousWindowLabel}
            periodDays={activePeriodDays}
          />

          <PeriodGrowthCard
            title="Facility Growth"
            description="Newly created sports venues across adjacent UTC windows"
            itemLabel="facilities"
            currentCount={data.new_facilities_current_period}
            previousCount={data.new_facilities_previous_period}
            currentWindowLabel={currentWindowLabel}
            previousWindowLabel={previousWindowLabel}
            periodDays={activePeriodDays}
          />
        </div>
      </section>
    </div>
  );
};
