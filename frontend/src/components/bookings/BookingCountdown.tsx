import React from 'react';
import { Clock, TriangleAlert } from 'lucide-react';
import type { CountdownState } from '@/hooks/useCountdown';
import { cn } from '@/utils/cn';
import { formatDateTimeInZone, getUserTimeZone } from '@/utils/dateUtils';

export interface BookingCountdownProps {
  expiresAt: string | null;
  countdown: CountdownState;
  facilityTimezone?: string;
}

export const BookingCountdown: React.FC<BookingCountdownProps> = ({
  expiresAt,
  countdown,
  facilityTimezone,
}) => {
  const userTz = getUserTimeZone();
  const displayTz = facilityTimezone || userTz;

  if (!expiresAt) {
    return null;
  }

  return (
    <div
      className={cn(
        'rounded-xl border p-4 transition-colors',
        countdown.isExpired
          ? 'border-red-200 bg-red-50 text-red-900'
          : countdown.isWarning
            ? 'border-amber-200 bg-amber-50 text-amber-900'
            : 'border-reserva-200 bg-reserva-50 text-reserva-900'
      )}
    >
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2.5">
          {countdown.isExpired ? (
            <TriangleAlert className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-hidden="true" />
          ) : (
            <Clock
              className={cn(
                'mt-0.5 h-5 w-5 shrink-0',
                countdown.isWarning ? 'text-amber-600' : 'text-reserva-600'
              )}
              aria-hidden="true"
            />
          )}
          <div>
            <p className="text-sm font-semibold">
              {countdown.isExpired
                ? 'Reservation Hold Expired'
                : 'Time Remaining to Complete Checkout'}
            </p>
            <p className="text-xs opacity-85">
              Hold expires at {formatDateTimeInZone(expiresAt, displayTz)}
              {displayTz !== userTz && ` (${formatDateTimeInZone(expiresAt, userTz)})`}
            </p>
          </div>
        </div>

        <div
          aria-live={countdown.isExpired || countdown.isWarning ? 'polite' : 'off'}
          className="text-2xl font-extrabold tabular-nums tracking-tight"
        >
          {countdown.isExpired ? '00:00' : countdown.formatted}
        </div>
      </div>
    </div>
  );
};
