import React, { useEffect, useRef, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Clock,
  CreditCard,
  FlaskConical,
  Globe,
  XCircle,
} from 'lucide-react';
import { BookingCountdown } from '@/components/bookings/BookingCountdown';
import { BookingStatusBadge } from '@/components/bookings/BookingStatusBadge';
import { PageContainer } from '@/components/layout/PageContainer';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import { Input } from '@/components/ui/Input';
import { Spinner } from '@/components/ui/Spinner';
import { useToast } from '@/components/ui/Toast';
import { useBooking } from '@/hooks/useBookings';
import { useCountdown } from '@/hooks/useCountdown';
import { useInitiatePayment, useSimulatePayment } from '@/hooks/usePayments';
import type { PaymentInitiateResponse } from '@/types/payment.types';
import { loadBookingContext } from '@/utils/bookingContextStorage';
import { formatCurrency } from '@/utils/currencyUtils';
import {
  formatDateInZone,
  formatTimeInZone,
  getUserTimeZone,
} from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

export const CheckoutPage: React.FC = () => {
  const { id: bookingId } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const { showToast } = useToast();

  const bookingQuery = useBooking(bookingId);
  const initiateMutation = useInitiatePayment();
  const simulateMutation = useSimulatePayment();

  const [paymentSession, setPaymentSession] = useState<PaymentInitiateResponse | null>(null);
  const [initiateError, setInitiateError] = useState<unknown>(null);
  const [simulateError, setSimulateError] = useState<unknown>(null);
  const [failureReason, setFailureReason] = useState('');

  const initiatedBookingRef = useRef<string | null>(null);
  const booking = bookingQuery.data;
  const bookingContext = loadBookingContext(bookingId, location.state);

  const isHoldActiveStatus =
    booking?.status === 'pending_hold' || booking?.status === 'pending_payment';
  const countdown = useCountdown(booking?.expires_at ?? null, Boolean(isHoldActiveStatus));

  const triggerInitiate = async (targetBookingId: string) => {
    setInitiateError(null);
    try {
      const res = await initiateMutation.mutateAsync({ booking_id: targetBookingId });
      setPaymentSession(res);
    } catch (err) {
      setInitiateError(err);
      initiatedBookingRef.current = null;
    }
  };

  useEffect(() => {
    if (!booking || !isHoldActiveStatus || countdown.isExpired) {
      return;
    }
    if (initiatedBookingRef.current === booking.id) {
      return;
    }
    initiatedBookingRef.current = booking.id;
    void triggerInitiate(booking.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [booking?.id, isHoldActiveStatus, countdown.isExpired]);

  if (bookingQuery.isLoading) {
    return (
      <PageContainer className="flex min-h-[55vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Loading checkout session..." />
        <p className="text-sm text-slate-600">Loading booking summary...</p>
      </PageContainer>
    );
  }

  if (bookingQuery.error || !booking) {
    const parsed = bookingQuery.error ? parseApiError(bookingQuery.error) : null;
    return (
      <PageContainer className="space-y-4">
        <Link
          to="/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to facilities
        </Link>
        <Alert variant="error" title="Could not load checkout">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parsed?.message || 'Booking record could not be retrieved.'}</span>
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

  // Never show checkout actions for an already-confirmed booking; route to authoritative confirmation page
  if (booking.status === 'confirmed') {
    return (
      <Navigate
        to={`/bookings/${booking.id}/confirmation`}
        state={{ bookingContext }}
        replace
      />
    );
  }

  const userTimeZone = getUserTimeZone();
  const facilityTimezone = bookingContext?.facilityTimezone || 'UTC';
  const showUserZone = userTimeZone !== facilityTimezone;

  const durationMinutes = Math.max(
    1,
    Math.round((Date.parse(booking.end_time) - Date.parse(booking.start_time)) / 60000)
  );

  const backToAvailabilityHref = bookingContext
    ? `/facilities/${bookingContext.facilityId}?resource=${booking.resource_id}`
    : '/facilities';

  const isExpiredOrTerminal =
    booking.status === 'expired' ||
    booking.status === 'payment_failed' ||
    booking.status === 'cancelled' ||
    (isHoldActiveStatus && countdown.isExpired);

  const handleSimulate = async (action: 'succeeded' | 'failed') => {
    if (isExpiredOrTerminal || simulateMutation.isPending) return;
    setSimulateError(null);

    try {
      await simulateMutation.mutateAsync({
        booking_id: booking.id,
        action,
        failure_reason:
          action === 'failed' && failureReason.trim()
            ? failureReason.trim()
            : undefined,
      });

      // Verify authoritative state from backend before navigating or declaring status
      const refreshed = await bookingQuery.refetch();
      const verifiedStatus = refreshed.data?.status;

      if (verifiedStatus === 'confirmed') {
        showToast('Simulated payment succeeded. Booking confirmed!', 'success');
        navigate(`/bookings/${booking.id}/confirmation`, {
          state: { bookingContext },
          replace: true,
        });
      } else if (verifiedStatus === 'payment_failed') {
        showToast('Simulated payment failed. Slot released.', 'error');
      }
    } catch (err) {
      setSimulateError(err);
      void bookingQuery.refetch();
    }
  };

  const parsedInitiateError = initiateError ? parseApiError(initiateError) : null;
  const parsedSimulateError = simulateError ? parseApiError(simulateError) : null;

  return (
    <PageContainer className="max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          to={backToAvailabilityHref}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to availability
        </Link>
        <BookingStatusBadge status={booking.status} />
      </div>

      <div className="space-y-1">
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
          Reservation Checkout
        </h1>
        <p className="text-sm text-slate-600">
          Review your booking hold and complete the development payment simulation before expiration.
        </p>
      </div>

      {isHoldActiveStatus && (
        <BookingCountdown
          expiresAt={booking.expires_at}
          countdown={countdown}
          facilityTimezone={facilityTimezone}
        />
      )}

      {/* Lifecycle Guards: Expired / Payment Failed / Cancelled */}
      {(booking.status === 'expired' || (isHoldActiveStatus && countdown.isExpired)) && (
        <Alert variant="warning" title="Reservation hold expired">
          <div className="space-y-3">
            <p>
              This reservation hold has expired and payment attempts are disabled. Please select
              another available time slot to create a fresh booking.
            </p>
            <Link
              to={backToAvailabilityHref}
              className="inline-flex items-center justify-center rounded-lg bg-amber-700 px-4 py-2 text-xs font-semibold text-white hover:bg-amber-800"
            >
              Return to facility availability
            </Link>
          </div>
        </Alert>
      )}

      {booking.status === 'payment_failed' && (
        <Alert variant="error" title="Payment failed — new booking required">
          <div className="space-y-3">
            <p>
              The payment simulation failed and this reservation entered a terminal{' '}
              <code>payment_failed</code> state. Retrying payment on the same booking is not
              permitted; return to availability to start a fresh hold.
            </p>
            <Link
              to={backToAvailabilityHref}
              className="inline-flex items-center justify-center rounded-lg bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-700"
            >
              Book a new time slot
            </Link>
          </div>
        </Alert>
      )}

      {booking.status === 'cancelled' && (
        <Alert variant="info" title="Booking cancelled">
          <div className="space-y-3">
            <p>This booking has been cancelled and cannot be paid.</p>
            <Link
              to={backToAvailabilityHref}
              className="inline-flex items-center justify-center rounded-lg bg-sky-700 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-800"
            >
              Browse available slots
            </Link>
          </div>
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Booking Details Summary */}
        <Card className="lg:col-span-7">
          <CardHeader>
            <h2 className="text-lg font-bold text-slate-900">Booking Summary</h2>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
                <p className="text-xs font-medium text-slate-500">Facility Date &amp; Time</p>
                <p className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
                  <Calendar className="h-4 w-4 text-reserva-600" aria-hidden="true" />
                  <span>{formatDateInZone(booking.start_time, facilityTimezone)}</span>
                </p>
                <p className="text-xs text-slate-600">
                  {formatTimeInZone(booking.start_time, facilityTimezone)} –{' '}
                  {formatTimeInZone(booking.end_time, facilityTimezone)} ({facilityTimezone})
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-slate-500">Duration</p>
                <p className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
                  <Clock className="h-4 w-4 text-slate-400" aria-hidden="true" />
                  <span>{durationMinutes} minutes</span>
                </p>
              </div>
            </div>

            {showUserZone && (
              <div className="flex items-start gap-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
                <Globe className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                <div>
                  <span className="font-semibold text-slate-700">Your local time ({userTimeZone}):</span>{' '}
                  {formatDateInZone(booking.start_time, userTimeZone)},{' '}
                  {formatTimeInZone(booking.start_time, userTimeZone)} –{' '}
                  {formatTimeInZone(booking.end_time, userTimeZone)}
                </div>
              </div>
            )}

            {booking.notes && (
              <div className="border-t border-slate-100 pt-3">
                <p className="text-xs font-medium text-slate-500">Reservation Notes</p>
                <p className="mt-0.5 text-slate-700">{booking.notes}</p>
              </div>
            )}

            <div className="flex items-center justify-between border-t border-slate-100 pt-4">
              <span className="font-semibold text-slate-700">Total Due</span>
              <span className="text-2xl font-extrabold text-reserva-700">
                {formatCurrency(
                  paymentSession?.amount ?? booking.total_price,
                  paymentSession?.currency ?? 'USD'
                )}
              </span>
            </div>
          </CardContent>
        </Card>

        {/* Simulated Gateway Panel */}
        <Card className="lg:col-span-5">
          <CardHeader className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900">
                <CreditCard className="h-5 w-5 text-reserva-600" aria-hidden="true" />
                Mock Payment
              </h2>
              <Badge variant="warning">Dev Simulation</Badge>
            </div>
            <p className="flex items-center gap-1.5 text-xs text-slate-600">
              <FlaskConical className="h-3.5 w-3.5 shrink-0 text-amber-600" aria-hidden="true" />
              Development-only simulated payment gateway. No real charge occurs.
            </p>
          </CardHeader>

          <CardContent className="space-y-4">
            {isExpiredOrTerminal ? (
              <p className="text-sm text-slate-500">
                Payment controls are locked because this booking is{' '}
                <strong className="lowercase">
                  {countdown.isExpired && isHoldActiveStatus ? 'expired' : booking.status}
                </strong>
                .
              </p>
            ) : initiateMutation.isPending ? (
              <div className="flex items-center gap-2 py-4 text-sm text-slate-600">
                <Spinner size="sm" label="Preparing payment session..." />
                <span>Initializing checkout session...</span>
              </div>
            ) : parsedInitiateError ? (
              <Alert variant="error" title="Checkout initialization failed">
                <div className="space-y-2">
                  <p>{parsedInitiateError.message}</p>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void triggerInitiate(booking.id)}
                  >
                    Retry initialization
                  </Button>
                </div>
              </Alert>
            ) : paymentSession ? (
              <div className="space-y-4">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600 space-y-1">
                  <div className="flex justify-between">
                    <span>Session status</span>
                    <span className="font-semibold uppercase text-slate-900">
                      {paymentSession.status}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span>Payment ID</span>
                    <span className="font-mono text-[11px] text-slate-800 truncate">
                      {paymentSession.payment_id}
                    </span>
                  </div>
                </div>

                {parsedSimulateError && (
                  <Alert variant="error" title="Simulation error">
                    {parsedSimulateError.message}
                  </Alert>
                )}

                <Input
                  label="Simulated failure reason (optional)"
                  type="text"
                  placeholder="e.g. Insufficient simulated funds"
                  value={failureReason}
                  onChange={(e) => setFailureReason(e.target.value)}
                  disabled={simulateMutation.isPending}
                />

                <div className="space-y-2.5">
                  <Button
                    type="button"
                    className="w-full"
                    disabled={isExpiredOrTerminal || simulateMutation.isPending}
                    isLoading={simulateMutation.isPending}
                    onClick={() => void handleSimulate('succeeded')}
                  >
                    <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                    Simulate Payment Succeeded
                  </Button>

                  <Button
                    type="button"
                    variant="danger"
                    className="w-full"
                    disabled={isExpiredOrTerminal || simulateMutation.isPending}
                    onClick={() => void handleSimulate('failed')}
                  >
                    <XCircle className="h-4 w-4" aria-hidden="true" />
                    Simulate Payment Failed
                  </Button>
                </div>
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </PageContainer>
  );
};
