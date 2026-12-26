import React from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Calendar,
  Clock,
  CreditCard,
  Eye,
  MapPin,
  Receipt,
  XCircle,
} from 'lucide-react';
import { BookingStatusBadge, PaymentStatusBadge } from '@/components/bookings/BookingStatusBadge';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardFooter } from '@/components/ui/Card';
import { useCountdown } from '@/hooks/useCountdown';
import { useBookingPayment } from '@/hooks/usePayments';
import type { BookingContextMeta, BookingResponse } from '@/types/booking.types';
import { cn } from '@/utils/cn';
import { formatCurrency } from '@/utils/currencyUtils';
import { formatDateInZone, formatTimeInZone, getUserTimeZone } from '@/utils/dateUtils';

export interface BookingCardProps {
  booking: BookingResponse;
  contextMeta?: BookingContextMeta | null;
  onViewDetails: (booking: BookingResponse) => void;
  onRequestCancel: (booking: BookingResponse) => void;
}

export const BookingCard: React.FC<BookingCardProps> = ({
  booking,
  contextMeta,
  onViewDetails,
  onRequestCancel,
}) => {
  const isHoldActiveStatus =
    booking.status === 'pending_hold' || booking.status === 'pending_payment';
  const countdown = useCountdown(booking.expires_at, isHoldActiveStatus);

  const shouldCheckPayment = booking.status !== 'pending_hold' && booking.status !== 'expired';
  const paymentQuery = useBookingPayment(booking.id, shouldCheckPayment);
  const payment = paymentQuery.data;

  const userTz = getUserTimeZone();
  const displayTz = contextMeta?.facilityTimezone || userTz;
  const showUserTz = Boolean(contextMeta?.facilityTimezone && contextMeta.facilityTimezone !== userTz);

  const canCompleteCheckout = isHoldActiveStatus && !countdown.isExpired;
  const canCancel =
    booking.status === 'pending_hold' ||
    booking.status === 'pending_payment' ||
    booking.status === 'confirmed';

  const durationMinutes = Math.max(
    1,
    Math.round((Date.parse(booking.end_time) - Date.parse(booking.start_time)) / 60000)
  );

  return (
    <Card className="flex flex-col transition-shadow hover:shadow-md">
      <CardContent className="flex-1 space-y-4">
        {/* Header Row */}
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <BookingStatusBadge status={booking.status} />
              {contextMeta?.sportType && (
                <Badge variant="neutral" className="capitalize">
                  {contextMeta.sportType}
                </Badge>
              )}
              {isHoldActiveStatus && booking.expires_at && (
                <Badge
                  variant={countdown.isExpired ? 'danger' : countdown.isWarning ? 'warning' : 'info'}
                  className="tabular-nums"
                >
                  <Clock className="mr-1 h-3 w-3" aria-hidden="true" />
                  {countdown.isExpired ? 'Hold Expired' : `Expires in ${countdown.formatted}`}
                </Badge>
              )}
            </div>

            <h3 className="text-lg font-bold tracking-tight text-slate-900">
              {contextMeta?.facilityName || 'Sports Facility Reservation'}
            </h3>
            <p className="flex items-center gap-1.5 text-sm text-slate-600">
              <MapPin className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
              <span>
                {contextMeta?.resourceName || `Resource #${booking.resource_id.slice(0, 8)}`}
              </span>
            </p>
          </div>

          <div className="text-left sm:text-right">
            <p className="text-lg font-extrabold text-reserva-700">
              {formatCurrency(
                payment?.amount ?? booking.total_price,
                payment?.currency ?? 'USD'
              )}
            </p>
            <div className="mt-0.5 flex items-center gap-1.5 sm:justify-end">
              <CreditCard className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
              {payment ? (
                <PaymentStatusBadge status={payment.status} />
              ) : (
                <span className="text-xs text-slate-500">
                  {booking.status === 'pending_hold' ? 'Checkout pending' : 'No payment'}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Schedule & Reference Details */}
        <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-100 bg-slate-50/70 p-3 text-sm sm:grid-cols-3">
          <div>
            <p className="text-xs font-medium text-slate-500">Date &amp; Time</p>
            <p className="mt-0.5 flex items-center gap-1.5 font-semibold text-slate-900">
              <Calendar className="h-3.5 w-3.5 text-reserva-600" aria-hidden="true" />
              <span>{formatDateInZone(booking.start_time, displayTz)}</span>
            </p>
            <p className="text-xs text-slate-600">
              {formatTimeInZone(booking.start_time, displayTz)} –{' '}
              {formatTimeInZone(booking.end_time, displayTz)} ({displayTz})
            </p>
            {showUserTz && (
              <p className="text-[11px] text-slate-500">
                Your time: {formatTimeInZone(booking.start_time, userTz)} –{' '}
                {formatTimeInZone(booking.end_time, userTz)} ({userTz})
              </p>
            )}
          </div>

          <div>
            <p className="text-xs font-medium text-slate-500">Duration</p>
            <p className="mt-0.5 font-semibold text-slate-900">{durationMinutes} minutes</p>
          </div>

          <div>
            <p className="text-xs font-medium text-slate-500">Booking Reference</p>
            <p className="mt-0.5 font-mono text-xs font-semibold text-slate-800" title={booking.id}>
              #{booking.id.slice(0, 8)}
            </p>
          </div>
        </div>

        {booking.cancellation_reason && (
          <p className="rounded-md bg-slate-100 px-3 py-2 text-xs text-slate-700">
            <span className="font-semibold">Cancellation reason:</span>{' '}
            {booking.cancellation_reason}
          </p>
        )}
      </CardContent>

      <CardFooter className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => onViewDetails(booking)}
          >
            <Eye className="h-3.5 w-3.5" aria-hidden="true" />
            Details
          </Button>

          {canCancel && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className={cn('text-red-600 hover:bg-red-50 hover:text-red-700')}
              onClick={() => onRequestCancel(booking)}
            >
              <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
              Cancel
            </Button>
          )}
        </div>

        <div className="flex items-center gap-2">
          {canCompleteCheckout && (
            <Link
              to={`/bookings/${booking.id}/checkout`}
              state={contextMeta ? { bookingContext: contextMeta } : undefined}
              className="inline-flex items-center gap-1.5 rounded-lg bg-reserva-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-reserva-700"
            >
              Complete Checkout
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          )}

          {booking.status === 'confirmed' && (
            <Link
              to={`/bookings/${booking.id}/confirmation`}
              state={contextMeta ? { bookingContext: contextMeta } : undefined}
              className="inline-flex items-center gap-1.5 rounded-lg border border-reserva-200 bg-reserva-50 px-3.5 py-1.5 text-xs font-semibold text-reserva-800 hover:bg-reserva-100"
            >
              <Receipt className="h-3.5 w-3.5" aria-hidden="true" />
              View Receipt
            </Link>
          )}

          {(booking.status === 'expired' || booking.status === 'payment_failed') && (
            <Link
              to={
                contextMeta
                  ? `/facilities/${contextMeta.facilityId}?resource=${booking.resource_id}`
                  : '/facilities'
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Book Again
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          )}
        </div>
      </CardFooter>
    </Card>
  );
};
