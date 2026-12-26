import React, { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Ban,
  CalendarCheck,
  ChevronLeft,
  ChevronRight,
  Clock,
  Compass,
  History,
} from 'lucide-react';
import { BookingCard } from '@/components/bookings/BookingCard';
import { BookingDetailModal } from '@/components/bookings/BookingDetailModal';
import { CancelModal } from '@/components/bookings/CancelModal';
import { PageContainer } from '@/components/layout/PageContainer';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { useCustomerBookings } from '@/hooks/useBookings';
import { useBookingContextLookup } from '@/hooks/useFacilityLookup';
import type { BookingResponse, BookingStatus } from '@/types/booking.types';
import { cn } from '@/utils/cn';
import { parseApiError } from '@/utils/errorUtils';

const PAGE_LIMIT = 10;

type DashboardTab =
  | 'all'
  | 'upcoming'
  | 'active_holds'
  | 'awaiting_payment'
  | 'past'
  | 'cancelled'
  | 'expired'
  | 'payment_failed';

const TAB_OPTIONS: Array<{ id: DashboardTab; label: string; apiStatus?: BookingStatus }> = [
  { id: 'all', label: 'All' },
  { id: 'upcoming', label: 'Upcoming Confirmed', apiStatus: 'confirmed' },
  { id: 'active_holds', label: 'Pending Holds', apiStatus: 'pending_hold' },
  { id: 'awaiting_payment', label: 'Awaiting Payment', apiStatus: 'pending_payment' },
  { id: 'past', label: 'Past', apiStatus: 'confirmed' },
  { id: 'cancelled', label: 'Cancelled', apiStatus: 'cancelled' },
  { id: 'expired', label: 'Expired', apiStatus: 'expired' },
  { id: 'payment_failed', label: 'Payment Failed', apiStatus: 'payment_failed' },
];

function isValidTab(raw: string | null): raw is DashboardTab {
  return TAB_OPTIONS.some((t) => t.id === raw);
}

export const BookingHistoryPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [detailTarget, setDetailTarget] = useState<BookingResponse | null>(null);
  const [cancelTarget, setCancelTarget] = useState<BookingResponse | null>(null);

  const rawTab = searchParams.get('tab');
  const activeTab: DashboardTab = isValidTab(rawTab) ? rawTab : 'all';
  const rawPage = Number(searchParams.get('page') ?? '1');
  const page = Number.isInteger(rawPage) && rawPage >= 1 ? rawPage : 1;
  const skip = (page - 1) * PAGE_LIMIT;

  const selectedTabConfig = TAB_OPTIONS.find((t) => t.id === activeTab)!;

  // Overview count summary across up to 100 latest bookings
  const overviewQuery = useCustomerBookings({ skip: 0, limit: 100 });
  const listQuery = useCustomerBookings({
    status: selectedTabConfig.apiStatus,
    skip,
    limit: PAGE_LIMIT,
  });

  const nowMs = Date.now();

  const overviewStats = useMemo(() => {
    const items = overviewQuery.data?.items ?? [];
    let upcoming = 0;
    let activeHolds = 0;
    let past = 0;
    let cancelledOrExpired = 0;

    for (const item of items) {
      if (item.status === 'confirmed') {
        if (Date.parse(item.end_time) > nowMs) {
          upcoming += 1;
        } else {
          past += 1;
        }
      } else if (item.status === 'pending_hold' || item.status === 'pending_payment') {
        activeHolds += 1;
      } else if (item.status === 'cancelled' || item.status === 'expired') {
        cancelledOrExpired += 1;
      }
    }

    return { upcoming, activeHolds, past, cancelledOrExpired };
  }, [overviewQuery.data?.items, nowMs]);

  const displayedBookings = useMemo(() => {
    const rawItems = listQuery.data?.items ?? [];
    if (activeTab === 'upcoming') {
      return rawItems.filter((b) => Date.parse(b.end_time) > nowMs);
    }
    if (activeTab === 'past') {
      return rawItems.filter((b) => Date.parse(b.end_time) <= nowMs);
    }
    return rawItems;
  }, [listQuery.data?.items, activeTab, nowMs]);

  const contextByBookingId = useBookingContextLookup(displayedBookings);

  const totalBackendItems = listQuery.data?.total ?? 0;
  const totalPages = totalBackendItems > 0 ? Math.ceil(totalBackendItems / PAGE_LIMIT) : 1;

  const setTabAndPage = (nextTab: DashboardTab, nextPage: number) => {
    const params = new URLSearchParams();
    if (nextTab !== 'all') params.set('tab', nextTab);
    if (nextPage > 1) params.set('page', String(nextPage));
    setSearchParams(params);
  };

  const rangeStart = totalBackendItems === 0 ? 0 : skip + 1;
  const rangeEnd = Math.min(totalBackendItems, skip + (listQuery.data?.items.length ?? 0));

  return (
    <PageContainer className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
            My Bookings
          </h1>
          <p className="text-sm text-slate-600">
            Track active holds, manage confirmed reservations, view receipts, or cancel upcoming sessions.
          </p>
        </div>

        <Link
          to="/facilities"
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-reserva-600 px-4 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-reserva-700"
        >
          <Compass className="h-4 w-4" aria-hidden="true" />
          Browse Facilities
        </Link>
      </div>

      {/* Overview Summary Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <button
          type="button"
          onClick={() => setTabAndPage('upcoming', 1)}
          className={cn(
            'rounded-xl border bg-white p-4 text-left shadow-sm transition hover:border-reserva-400',
            activeTab === 'upcoming' ? 'border-reserva-600 ring-1 ring-reserva-600' : 'border-slate-200'
          )}
        >
          <div className="flex items-center justify-between text-slate-600">
            <span className="text-xs font-semibold uppercase tracking-wide">Upcoming Confirmed</span>
            <CalendarCheck className="h-4 w-4 text-reserva-600" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-extrabold text-slate-900">{overviewStats.upcoming}</p>
        </button>

        <button
          type="button"
          onClick={() => setTabAndPage('active_holds', 1)}
          className={cn(
            'rounded-xl border bg-white p-4 text-left shadow-sm transition hover:border-sky-400',
            activeTab === 'active_holds' ? 'border-sky-600 ring-1 ring-sky-600' : 'border-slate-200'
          )}
        >
          <div className="flex items-center justify-between text-slate-600">
            <span className="text-xs font-semibold uppercase tracking-wide">Active Holds</span>
            <Clock className="h-4 w-4 text-sky-600" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-extrabold text-slate-900">{overviewStats.activeHolds}</p>
        </button>

        <button
          type="button"
          onClick={() => setTabAndPage('past', 1)}
          className={cn(
            'rounded-xl border bg-white p-4 text-left shadow-sm transition hover:border-slate-400',
            activeTab === 'past' ? 'border-slate-700 ring-1 ring-slate-700' : 'border-slate-200'
          )}
        >
          <div className="flex items-center justify-between text-slate-600">
            <span className="text-xs font-semibold uppercase tracking-wide">Past Bookings</span>
            <History className="h-4 w-4 text-slate-500" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-extrabold text-slate-900">{overviewStats.past}</p>
        </button>

        <button
          type="button"
          onClick={() => setTabAndPage('cancelled', 1)}
          className={cn(
            'rounded-xl border bg-white p-4 text-left shadow-sm transition hover:border-slate-400',
            activeTab === 'cancelled' || activeTab === 'expired'
              ? 'border-slate-700 ring-1 ring-slate-700'
              : 'border-slate-200'
          )}
        >
          <div className="flex items-center justify-between text-slate-600">
            <span className="text-xs font-semibold uppercase tracking-wide">Cancelled &amp; Expired</span>
            <Ban className="h-4 w-4 text-slate-500" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-extrabold text-slate-900">
            {overviewStats.cancelledOrExpired}
          </p>
        </button>
      </div>

      {/* Category Filter Tabs */}
      <div
        role="tablist"
        aria-label="Filter bookings by status category"
        className="flex flex-wrap gap-2 border-b border-slate-200 pb-3"
      >
        {TAB_OPTIONS.map((tab) => {
          const isSelected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isSelected}
              onClick={() => setTabAndPage(tab.id, 1)}
              className={cn(
                'rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-reserva-500',
                isSelected
                  ? 'bg-reserva-600 text-white shadow-sm'
                  : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
              )}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Loading / Error / Empty / List */}
      {listQuery.isLoading ? (
        <div
          aria-label="Loading bookings"
          className="grid grid-cols-1 gap-4 lg:grid-cols-2"
        >
          {Array.from({ length: 4 }).map((_, idx) => (
            <Card key={idx} className="animate-pulse">
              <CardContent className="space-y-4">
                <div className="flex justify-between">
                  <div className="h-5 w-28 rounded-full bg-slate-200" />
                  <div className="h-6 w-16 rounded bg-slate-200" />
                </div>
                <div className="h-6 w-2/3 rounded bg-slate-200" />
                <div className="h-16 w-full rounded-lg bg-slate-100" />
                <div className="flex justify-between">
                  <div className="h-8 w-24 rounded-lg bg-slate-200" />
                  <div className="h-8 w-32 rounded-lg bg-slate-200" />
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : listQuery.error ? (
        <Alert variant="error" title="Could not load bookings">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(listQuery.error).message}</span>
            <Button variant="outline" size="sm" onClick={() => void listQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      ) : displayedBookings.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center space-y-4 py-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-500">
              <CalendarCheck className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h2 className="text-lg font-semibold text-slate-900">
                {activeTab === 'all'
                  ? 'No reservations yet'
                  : `No ${selectedTabConfig.label.toLowerCase()} bookings`}
              </h2>
              <p className="max-w-md text-sm text-slate-600">
                {activeTab === 'all'
                  ? 'Explore local sports venues and book your first court session in seconds.'
                  : 'Try switching status tabs or browse active venues to reserve a new slot.'}
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-3">
              {activeTab !== 'all' && (
                <Button variant="outline" size="sm" onClick={() => setTabAndPage('all', 1)}>
                  Show All Bookings
                </Button>
              )}
              <Link
                to="/facilities"
                className="inline-flex items-center gap-2 rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
              >
                <Compass className="h-4 w-4" aria-hidden="true" />
                Browse Facilities
              </Link>
            </div>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="flex items-center justify-between text-xs text-slate-600">
            <p>
              Showing {rangeStart}–{rangeEnd} of {totalBackendItems}{' '}
              {totalBackendItems === 1 ? 'reservation' : 'reservations'}
            </p>
            {listQuery.isFetching && <span>Refreshing...</span>}
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {displayedBookings.map((booking) => (
              <BookingCard
                key={booking.id}
                booking={booking}
                contextMeta={contextByBookingId.get(booking.id) ?? null}
                onViewDetails={setDetailTarget}
                onRequestCancel={setCancelTarget}
              />
            ))}
          </div>

          {totalPages > 1 && (
            <nav
              aria-label="Booking history pagination"
              className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 pt-4"
            >
              <p className="text-sm text-slate-600">
                Page <span className="font-semibold text-slate-900">{page}</span> of{' '}
                <span className="font-semibold text-slate-900">{totalPages}</span>
              </p>

              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setTabAndPage(activeTab, page - 1)}
                >
                  <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                  Previous
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => setTabAndPage(activeTab, page + 1)}
                >
                  Next
                  <ChevronRight className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            </nav>
          )}
        </>
      )}

      <BookingDetailModal
        booking={detailTarget}
        contextMeta={detailTarget ? (contextByBookingId.get(detailTarget.id) ?? null) : null}
        onClose={() => setDetailTarget(null)}
        onRequestCancel={setCancelTarget}
      />

      <CancelModal
        booking={cancelTarget}
        contextMeta={cancelTarget ? (contextByBookingId.get(cancelTarget.id) ?? null) : null}
        onClose={() => setCancelTarget(null)}
      />
    </PageContainer>
  );
};
