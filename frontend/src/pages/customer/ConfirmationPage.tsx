import React from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  CheckCircle2,
  Printer,
  Receipt,
} from 'lucide-react';
import { BookingStatusBadge, PaymentStatusBadge } from '@/components/bookings/BookingStatusBadge';
import { PageContainer } from '@/components/layout/PageContainer';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardFooter, CardHeader } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { useBooking } from '@/hooks/useBookings';
import { useBookingPayment } from '@/hooks/usePayments';
import { loadBookingContext } from '@/utils/bookingContextStorage';
import { formatCurrency } from '@/utils/currencyUtils';
import {
  formatDateInZone,
  formatDateTimeInZone,
  formatTimeInZone,
  getUserTimeZone,
} from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

export const ConfirmationPage: React.FC = () => {
  const { id: bookingId } = useParams<{ id: string }>();
  const location = useLocation();
  const bookingContext = loadBookingContext(bookingId, location.state);

  const bookingQuery = useBooking(bookingId);
  const booking = bookingQuery.data;
  const isConfirmed = booking?.status === 'confirmed';

  // Strictly keyed by booking_id per GET /api/v1/payments/{booking_id}
  const paymentQuery = useBookingPayment(bookingId, isConfirmed);

  if (bookingQuery.isLoading || (isConfirmed && paymentQuery.isLoading)) {
    return (
      <PageContainer className="flex min-h-[55vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Verifying authoritative booking confirmation..." />
        <p className="text-sm text-slate-600">Verifying booking confirmation...</p>
      </PageContainer>
    );
  }

  if (bookingQuery.error || !booking) {
    const parsed = bookingQuery.error ? parseApiError(bookingQuery.error) : null;
    return (
      <PageContainer className="max-w-2xl space-y-4">
        <Link
          to="/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to facilities
        </Link>
        <Alert variant="error" title="Could not verify booking">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parsed?.message || 'Booking record could not be loaded.'}</span>
            {parsed?.status !== 404 && (
              <Button variant="outline" size="sm" onClick={() => void bookingQuery.refetch()}>
                Retry
              </Button>
            )}
          </div>
        </Alert>
      </PageContainer>
    );
  }

  // Strictly never display confirmed receipt if backend booking status is not confirmed
  if (!isConfirmed) {
    const canResumeCheckout =
      booking.status === 'pending_hold' || booking.status === 'pending_payment';

    return (
      <PageContainer className="max-w-2xl space-y-4">
        <Card>
          <CardHeader className="flex items-center justify-between gap-3">
            <h1 className="text-xl font-bold text-slate-900">Booking Not Confirmed</h1>
            <BookingStatusBadge status={booking.status} />
          </CardHeader>
          <CardContent className="space-y-4">
            <Alert variant="warning" title="Authoritative verification check">
              This reservation is currently <strong>{booking.status}</strong> on the server and
              cannot display a confirmed payment receipt.
            </Alert>
            <div className="flex flex-wrap gap-3">
              {canResumeCheckout ? (
                <Link
                  to={`/bookings/${booking.id}/checkout`}
                  state={{ bookingContext }}
                  className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
                >
                  Continue to Checkout
                </Link>
              ) : (
                <Link
                  to={
                    bookingContext
                      ? `/facilities/${bookingContext.facilityId}?resource=${booking.resource_id}`
                      : '/facilities'
                  }
                  className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
                >
                  Browse Available Slots
                </Link>
              )}
              <Link
                to="/my-bookings"
                className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                View My Bookings
              </Link>
            </div>
          </CardContent>
        </Card>
      </PageContainer>
    );
  }

  const payment = paymentQuery.data;
  const userTimeZone = getUserTimeZone();
  const facilityTimezone = bookingContext?.facilityTimezone || 'UTC';
  const showUserZone = userTimeZone !== facilityTimezone;
  const durationMinutes = Math.max(
    1,
    Math.round((Date.parse(booking.end_time) - Date.parse(booking.start_time)) / 60000)
  );

  return (
    <PageContainer className="max-w-3xl space-y-6">
      <div className="flex flex-col items-center space-y-2 text-center">
        <div className="flex h-14 w-14 items-center justify-center rounded-full bg-reserva-100 text-reserva-700">
          <CheckCircle2 className="h-8 w-8" aria-hidden="true" />
        </div>
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
          Booking Confirmed
        </h1>
        <p className="text-sm text-slate-600">
          Your court reservation and simulated payment have been verified by the server.
        </p>
      </div>

      {paymentQuery.error && (
        <Alert variant="warning" title="Receipt payment lookup warning">
          {parseApiError(paymentQuery.error).message}
        </Alert>
      )}

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2">
            <Receipt className="h-5 w-5 text-reserva-600" aria-hidden="true" />
            <div>
              <h2 className="text-lg font-bold text-slate-900">Reservation Receipt</h2>
              <p className="font-mono text-xs text-slate-500">Ref: {booking.id}</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <BookingStatusBadge status={booking.status} />
            {payment && <PaymentStatusBadge status={payment.status} />}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => window.print()}
            >
              <Printer className="h-4 w-4" aria-hidden="true" />
              Print
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-6 text-sm">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <p className="text-xs font-medium text-slate-500">Facility</p>
              <p className="font-semibold text-slate-900">
                {bookingContext?.facilityName || 'RESERVA Sports Venue'}
              </p>
            </div>
            <div>
              <p className="text-xs font-medium text-slate-500">Court / Resource</p>
              <p className="font-semibold text-slate-900">
                {bookingContext?.resourceName || `Resource ${booking.resource_id.slice(0, 8)}`}
              </p>
            </div>
            <div>
              <p className="text-xs font-medium text-slate-500">Date &amp; Session Time ({facilityTimezone})</p>
              <p className="font-semibold text-slate-900">
                {formatDateInZone(booking.start_time, facilityTimezone)}
              </p>
              <p className="text-slate-600">
                {formatTimeInZone(booking.start_time, facilityTimezone)} –{' '}
                {formatTimeInZone(booking.end_time, facilityTimezone)} ({durationMinutes} mins)
              </p>
            </div>
            {showUserZone ? (
              <div>
                <p className="text-xs font-medium text-slate-500">Your Local Time ({userTimeZone})</p>
                <p className="font-semibold text-slate-900">
                  {formatDateInZone(booking.start_time, userTimeZone)}
                </p>
                <p className="text-slate-600">
                  {formatTimeInZone(booking.start_time, userTimeZone)} –{' '}
                  {formatTimeInZone(booking.end_time, userTimeZone)}
                </p>
              </div>
            ) : (
              <div>
                <p className="text-xs font-medium text-slate-500">Confirmed At</p>
                <p className="font-semibold text-slate-900">
                  {booking.confirmed_at
                    ? formatDateTimeInZone(booking.confirmed_at, facilityTimezone)
                    : 'Confirmed'}
                </p>
              </div>
            )}
          </div>

          {booking.notes && (
            <div className="border-t border-slate-100 pt-4">
              <p className="text-xs font-medium text-slate-500">Booking Notes</p>
              <p className="mt-1 text-slate-700">{booking.notes}</p>
            </div>
          )}

          <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-4">
            <div className="flex items-center justify-between">
              <span className="text-slate-600">Amount Paid (Simulated)</span>
              <span className="text-lg font-extrabold text-reserva-700">
                {formatCurrency(
                  payment?.amount ?? booking.total_price,
                  payment?.currency ?? 'USD'
                )}
              </span>
            </div>
            {payment && (
              <>
                <div className="flex justify-between gap-4 text-xs text-slate-600">
                  <span>Payment ID</span>
                  <span className="font-mono text-slate-800">{payment.id}</span>
                </div>
                {payment.mock_provider_ref && (
                  <div className="flex justify-between gap-4 text-xs text-slate-600">
                    <span>Gateway Reference</span>
                    <span className="font-mono text-slate-800">{payment.mock_provider_ref}</span>
                  </div>
                )}
                {payment.processed_at && (
                  <div className="flex justify-between gap-4 text-xs text-slate-600">
                    <span>Processed At</span>
                    <span className="text-slate-800">
                      {formatDateTimeInZone(payment.processed_at, facilityTimezone)}
                    </span>
                  </div>
                )}
              </>
            )}
          </div>
        </CardContent>

        <CardFooter className="flex flex-wrap items-center justify-between gap-3">
          <Link
            to="/facilities"
            className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Browse More Venues
          </Link>
          <Link
            to="/my-bookings"
            className="inline-flex items-center justify-center rounded-lg bg-reserva-600 px-4 py-2 text-sm font-medium text-white hover:bg-reserva-700"
          >
            View My Bookings
          </Link>
        </CardFooter>
      </Card>
    </PageContainer>
  );
};
