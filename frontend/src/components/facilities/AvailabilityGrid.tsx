import React, { useEffect } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { Link } from 'react-router-dom';
import { Calendar, CalendarOff, ChevronLeft, ChevronRight, Clock, Globe } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import {
  createBookingHoldSchema,
  type CreateBookingHoldFormValues,
} from '@/schemas/booking.schema';
import type { UserRole } from '@/types/auth.types';
import type { AvailabilityResponse, SlotResponse } from '@/types/availability.types';
import type {
  BlackoutDateResponse,
  OperatingHoursResponse,
  ResourceResponse,
} from '@/types/facility.types';
import { cn } from '@/utils/cn';
import { formatCurrency } from '@/utils/currencyUtils';
import {
  formatTimeInZone,
  getCalendarDateInTimeZone,
  getTodayInTimeZone,
  getUserTimeZone,
  getWeekdayMondayIndex,
  hasDateShiftBetweenZones,
  shiftCalendarDate,
} from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

export interface AvailabilityGridProps {
  facilityTimezone: string;
  holdDurationMinutes?: number;
  selectedResource: ResourceResponse | null;
  selectedDate: string;
  onDateChange: (nextDate: string) => void;
  availability?: AvailabilityResponse;
  isLoading: boolean;
  error: unknown;
  onRetry: () => void;
  selectedSlot: SlotResponse | null;
  onSelectSlot: (slot: SlotResponse) => void;
  blackouts: BlackoutDateResponse[];
  hours: OperatingHoursResponse[];
  isAuthenticated?: boolean;
  userRole?: UserRole;
  loginRedirectUrl?: string;
  onReserveSlot?: (notes?: string) => void;
  isReserving?: boolean;
  reserveError?: unknown;
  onDismissReserveError?: () => void;
}

export const AvailabilityGrid: React.FC<AvailabilityGridProps> = ({
  facilityTimezone,
  holdDurationMinutes = 10,
  selectedResource,
  selectedDate,
  onDateChange,
  availability,
  isLoading,
  error,
  onRetry,
  selectedSlot,
  onSelectSlot,
  blackouts,
  hours,
  isAuthenticated = false,
  userRole,
  loginRedirectUrl = '/login',
  onReserveSlot,
  isReserving = false,
  reserveError = null,
  onDismissReserveError,
}) => {
  const userTimeZone = getUserTimeZone();
  const showUserZoneHint = userTimeZone !== facilityTimezone;
  const minFacilityDate = getTodayInTimeZone(facilityTimezone);

  const blackoutEntry = blackouts.find((b) => b.date === selectedDate);
  const weekdayIdx = getWeekdayMondayIndex(selectedDate);
  const dayHours = hours.find((h) => h.day_of_week === weekdayIdx);
  const isClosedDay = Boolean(dayHours?.is_closed);

  const slots = availability?.slots ?? [];
  const activeTimezone = availability?.facility_timezone || facilityTimezone;

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CreateBookingHoldFormValues>({
    resolver: zodResolver(createBookingHoldSchema),
    defaultValues: { notes: '' },
  });

  useEffect(() => {
    reset({ notes: '' });
  }, [selectedResource?.id, selectedDate, selectedSlot?.start, reset]);

  const parsedReserveError = reserveError ? parseApiError(reserveError) : null;

  const handleFormSubmit = (values: CreateBookingHoldFormValues) => {
    if (onReserveSlot && !isReserving) {
      onReserveSlot(values.notes);
    }
  };

  return (
    <Card>
      <CardHeader className="space-y-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-lg font-bold text-slate-900">Available Time Slots</h2>
            {selectedResource ? (
              <p className="text-sm text-slate-600">
                Showing {selectedResource.slot_duration_minutes}-minute sessions for{' '}
                <span className="font-semibold text-slate-900">{selectedResource.name}</span>
              </p>
            ) : (
              <p className="text-sm text-slate-600">Select a court or resource above to view times.</p>
            )}
          </div>

          <div className="flex items-center gap-1.5">
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Previous day"
              disabled={!selectedResource || selectedDate <= minFacilityDate}
              onClick={() => onDateChange(shiftCalendarDate(selectedDate, -1))}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </Button>
            <div className="relative flex items-center">
              <Calendar
                className="pointer-events-none absolute left-2.5 h-4 w-4 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="date"
                aria-label="Facility local date"
                min={minFacilityDate}
                value={selectedDate}
                disabled={!selectedResource}
                onChange={(e) => {
                  if (e.target.value) {
                    onDateChange(e.target.value);
                  }
                }}
                className="rounded-lg border border-slate-300 bg-white py-1.5 pl-8 pr-2.5 text-sm text-slate-900 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200 disabled:bg-slate-100"
              />
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Next day"
              disabled={!selectedResource}
              onClick={() => onDateChange(shiftCalendarDate(selectedDate, 1))}
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
          <Globe className="h-4 w-4 shrink-0 text-reserva-600" aria-hidden="true" />
          <span>
            Facility local time: <strong className="text-slate-800">{activeTimezone}</strong>
          </span>
          {showUserZoneHint && (
            <span className="text-slate-500">
              &bull; Your local time (<strong className="text-slate-700">{userTimeZone}</strong>) shown below each slot
            </span>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {parsedReserveError && (
          <Alert
            variant={parsedReserveError.status === 409 ? 'warning' : 'error'}
            title={
              parsedReserveError.status === 409
                ? 'Slot no longer available'
                : 'Could not create booking hold'
            }
            onDismiss={onDismissReserveError}
          >
            {parsedReserveError.message}
          </Alert>
        )}

        {blackoutEntry && (
          <Alert variant="warning" title="Facility blackout date">
            This venue is closed on {selectedDate}
            {blackoutEntry.reason ? `: ${blackoutEntry.reason}` : '.'}
          </Alert>
        )}

        {!selectedResource ? (
          <p className="py-6 text-center text-sm text-slate-500">
            Choose a resource to inspect open booking windows.
          </p>
        ) : isLoading ? (
          <div className="flex flex-col items-center justify-center gap-2 py-10">
            <Spinner size="md" label="Loading available time slots..." />
            <p className="text-sm text-slate-500">Checking real-time availability...</p>
          </div>
        ) : error ? (
          <Alert variant="error" title="Could not load availability">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <span>{parseApiError(error).message}</span>
              <Button variant="outline" size="sm" onClick={onRetry}>
                Retry
              </Button>
            </div>
          </Alert>
        ) : slots.length === 0 ? (
          <div className="flex flex-col items-center space-y-2 py-8 text-center">
            <CalendarOff className="h-8 w-8 text-slate-400" aria-hidden="true" />
            <h3 className="text-base font-semibold text-slate-900">No slots available</h3>
            <p className="max-w-md text-sm text-slate-600">
              {blackoutEntry
                ? `Closed due to blackout${blackoutEntry.reason ? ` (${blackoutEntry.reason})` : ''}.`
                : isClosedDay
                  ? 'The facility is normally closed on this day of the week.'
                  : 'All sessions on this date are booked or the schedule has no open slots. Try another date.'}
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3">
            {slots.map((slot) => {
              const isSelected = selectedSlot?.start === slot.start && selectedSlot?.end === slot.end;
              const facStart = formatTimeInZone(slot.start, activeTimezone);
              const facEnd = formatTimeInZone(slot.end, activeTimezone);
              const userStart = formatTimeInZone(slot.start, userTimeZone);
              const userEnd = formatTimeInZone(slot.end, userTimeZone);
              const shiftedDate = showUserZoneHint
                ? hasDateShiftBetweenZones(slot.start, activeTimezone, userTimeZone)
                : false;
              const userCalDate = shiftedDate
                ? getCalendarDateInTimeZone(new Date(slot.start), userTimeZone)
                : null;

              return (
                <button
                  key={slot.start}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => onSelectSlot(slot)}
                  className={cn(
                    'flex flex-col justify-between rounded-xl border p-3.5 text-left transition-all',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-reserva-500 focus-visible:ring-offset-2',
                    isSelected
                      ? 'border-reserva-600 bg-reserva-50 ring-2 ring-reserva-600 shadow-sm'
                      : 'border-slate-200 bg-white hover:border-reserva-400 hover:bg-slate-50'
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
                      <Clock className="h-4 w-4 shrink-0 text-reserva-600" aria-hidden="true" />
                      <span>
                        {facStart} – {facEnd}
                      </span>
                    </div>
                    <Badge variant={isSelected ? 'success' : 'neutral'}>
                      {formatCurrency(slot.price, slot.currency)}
                    </Badge>
                  </div>

                  {showUserZoneHint && (
                    <p className="mt-2 text-xs text-slate-500">
                      Your time: {userStart} – {userEnd}
                      {userCalDate ? ` (${userCalDate})` : ''}
                    </p>
                  )}
                </button>
              );
            })}
          </div>
        )}

        {selectedSlot && selectedResource && (
          <div className="space-y-4 rounded-xl border border-reserva-200 bg-reserva-50/70 p-4 sm:p-5">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <p className="text-xs font-semibold uppercase tracking-wide text-reserva-800">
                  Selected Time Slot
                </p>
                <p className="text-base font-bold text-slate-900">
                  {selectedResource.name} &bull;{' '}
                  {formatTimeInZone(selectedSlot.start, activeTimezone)} –{' '}
                  {formatTimeInZone(selectedSlot.end, activeTimezone)} ({activeTimezone})
                </p>
                {showUserZoneHint && (
                  <p className="text-xs text-slate-600">
                    Your local time: {formatTimeInZone(selectedSlot.start, userTimeZone)} –{' '}
                    {formatTimeInZone(selectedSlot.end, userTimeZone)} ({userTimeZone})
                  </p>
                )}
              </div>
              <div className="text-left sm:text-right">
                <p className="text-lg font-extrabold text-reserva-800">
                  {formatCurrency(selectedSlot.price, selectedSlot.currency)}
                </p>
                <p className="text-xs text-slate-600">
                  Held for {holdDurationMinutes} minutes while completing checkout
                </p>
              </div>
            </div>

            {!isAuthenticated ? (
              <div className="flex flex-col gap-3 border-t border-reserva-200/80 pt-3 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-xs text-slate-700">
                  Sign in with a customer account to place a temporary reservation hold.
                </p>
                <Link
                  to={loginRedirectUrl}
                  className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-reserva-700"
                >
                  Sign in to reserve
                </Link>
              </div>
            ) : userRole !== 'customer' ? (
              <Alert variant="info">
                Slot reservations can only be created using a Customer account.
              </Alert>
            ) : (
              <form
                onSubmit={handleSubmit(handleFormSubmit)}
                className="space-y-3 border-t border-reserva-200/80 pt-3"
              >
                <div className="space-y-1">
                  <label
                    htmlFor="booking-notes"
                    className="block text-xs font-medium text-slate-700"
                  >
                    Optional booking notes (max 1000 characters)
                  </label>
                  <textarea
                    id="booking-notes"
                    rows={2}
                    placeholder="e.g. Bringing two extra rackets, court surface preference..."
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200"
                    {...register('notes')}
                  />
                  {errors.notes && (
                    <p role="alert" className="text-xs font-medium text-red-600">
                      {errors.notes.message}
                    </p>
                  )}
                </div>

                <div className="flex justify-end">
                  <Button type="submit" isLoading={isReserving}>
                    Reserve Hold &amp; Continue to Checkout
                  </Button>
                </div>
              </form>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
};
