import React from 'react';
import { Link } from 'react-router-dom';
import { BookingStatusBadge, PaymentStatusBadge } from '@/components/bookings/BookingStatusBadge';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Modal } from '@/components/ui/Modal';
import { Spinner } from '@/components/ui/Spinner';
import { useBooking } from '@/hooks/useBookings';
import { useBookingPayment } from '@/hooks/usePayments';
import type { BookingContextMeta, BookingResponse } from '@/types/booking.types';
import { formatCurrency } from '@/utils/currencyUtils';
import {
  formatDateInZone,
  formatDateTimeInZone,
  formatTimeInZone,
  getUserTimeZone,
} from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

export interface BookingDetailModalProps {
  booking: BookingResponse | null;
  contextMeta?: BookingContextMeta | null;
  onClose: () => void;
  onRequestCancel: (booking: BookingResponse) => void;
}

export const BookingDetailModal: React.FC<BookingDetailModalProps> = ({
  booking,
  contextMeta,
  onClose,
  onRequestCancel,
}) => {
  const isOpen = Boolean(booking);

  // Authoritative refresh-safe fetch whenever details dialog is open
  const freshBookingQuery = useBooking(booking?.id);
  const activeBooking = freshBookingQuery.data ?? booking;

  const shouldFetchPayment = Boolean(
    activeBooking && activeBooking.status !== 'pending_hold' && activeBooking.status !== 'expired'
  );
  const paymentQuery = useBookingPayment(activeBooking?.id, shouldFetchPayment);
  const payment = paymentQuery.data;

  if (!booking || !activeBooking) {
    return null;
  }

  const userTz = getUserTimeZone();
  const displayTz = contextMeta?.facilityTimezone || userTz;
  const showUserTz = Boolean(
    contextMeta?.facilityTimezone && contextMeta.facilityTimezone !== userTz
  );
  const durationMinutes = Math.max(
    1,
    Math.round(
      (Date.parse(activeBooking.end_time) - Date.parse(activeBooking.start_time)) / 60000
    )
  );

  const canCancel =
    activeBooking.status === 'pending_hold' ||
    activeBooking.status === 'pending_payment' ||
    activeBooking.status === 'confirmed';

  const paymentErr = paymentQuery.error ? parseApiError(paymentQuery.error) : null;
  const showPaymentError = paymentErr && paymentErr.status !== 404;

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Booking Details" className="max-w-xl">
      <div className="space-y-5 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-medium text-slate-500">Booking Reference</p>
            <p className="font-mono text-xs font-semibold text-slate-900">
              {activeBooking.id}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <BookingStatusBadge status={activeBooking.status} />
            {payment && <PaymentStatusBadge status={payment.status} />}
          </div>
        </div>

        {freshBookingQuery.isFetching && !freshBookingQuery.data && (
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Spinner size="sm" label="Refreshing booking details..." />
            <span>Syncing latest server state...</span>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2">
          <div>
            <p className="text-xs font-medium text-slate-500">Facility</p>
            <p className="font-semibold text-slate-900">
              {contextMeta?.facilityName || 'Venue info unavailable'}
            </p>
          </div>
          <div>
            <p className="text-xs font-medium text-slate-500">Court / Resource</p>
            <p className="font-semibold text-slate-900">
              {contextMeta?.resourceName || `Resource #${activeBooking.resource_id.slice(0, 8)}`}
            </p>
          </div>
          <div>
            <p className="text-xs font-medium text-slate-500">
              Session ({displayTz})
            </p>
            <p className="font-semibold text-slate-900">
              {formatDateInZone(activeBooking.start_time, displayTz)}
            </p>
            <p className="text-xs text-slate-600">
              {formatTimeInZone(activeBooking.start_time, displayTz)} –{' '}
              {formatTimeInZone(activeBooking.end_time, displayTz)} ({durationMinutes} mins)
            </p>
            {showUserTz && (
              <p className="mt-1 text-xs text-slate-500">
                Your local time: {formatTimeInZone(activeBooking.start_time, userTz)} –{' '}
                {formatTimeInZone(activeBooking.end_time, userTz)} ({userTz})
              </p>
            )}
          </div>
          <div>
            <p className="text-xs font-medium text-slate-500">Total Amount</p>
            <p className="text-lg font-extrabold text-reserva-700">
              {formatCurrency(
                payment?.amount ?? activeBooking.total_price,
                payment?.currency ?? 'USD'
              )}
            </p>
            {payment?.mock_provider_ref && (
              <p className="font-mono text-[11px] text-slate-500">
                Ref: {payment.mock_provider_ref}
              </p>
            )}
          </div>
        </div>

        {showPaymentError && (
          <Alert variant="warning">
            Could not load payment details: {paymentErr.message}
          </Alert>
        )}

        <div className="space-y-1.5 text-xs text-slate-600">
          <div className="flex justify-between gap-2">
            <span>Created at</span>
            <span className="font-medium text-slate-800">
              {formatDateTimeInZone(activeBooking.created_at, displayTz)}
            </span>
          </div>
          {activeBooking.confirmed_at && (
            <div className="flex justify-between gap-2">
              <span>Confirmed at</span>
              <span className="font-medium text-slate-800">
                {formatDateTimeInZone(activeBooking.confirmed_at, displayTz)}
              </span>
            </div>
          )}
          {activeBooking.cancelled_at && (
            <div className="flex justify-between gap-2">
              <span>Cancelled at</span>
              <span className="font-medium text-slate-800">
                {formatDateTimeInZone(activeBooking.cancelled_at, displayTz)}
              </span>
            </div>
          )}
          {activeBooking.expires_at &&
            (activeBooking.status === 'pending_hold' ||
              activeBooking.status === 'pending_payment') && (
              <div className="flex justify-between gap-2">
                <span>Hold expires at</span>
                <span className="font-medium text-slate-800">
                  {formatDateTimeInZone(activeBooking.expires_at, displayTz)}
                </span>
              </div>
            )}
        </div>

        {activeBooking.notes && (
          <div className="rounded-lg border border-slate-200 p-3">
            <p className="text-xs font-medium text-slate-500">Notes</p>
            <p className="mt-1 text-slate-700">{activeBooking.notes}</p>
          </div>
        )}

        {activeBooking.cancellation_reason && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p className="text-xs font-medium text-slate-500">Cancellation Reason</p>
            <p className="mt-1 text-slate-700">{activeBooking.cancellation_reason}</p>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Close
          </Button>
          <div className="flex flex-wrap items-center gap-2">
            {canCancel && (
              <Button
                type="button"
                variant="danger"
                size="sm"
                onClick={() => {
                  onClose();
                  onRequestCancel(activeBooking);
                }}
              >
                Cancel Booking
              </Button>
            )}
            {activeBooking.status === 'confirmed' && (
              <Link
                to={`/bookings/${activeBooking.id}/confirmation`}
                state={contextMeta ? { bookingContext: contextMeta } : undefined}
                onClick={onClose}
                className="inline-flex items-center rounded-lg bg-reserva-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-reserva-700"
              >
                Open Receipt
              </Link>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
};
