import React, { useEffect, useRef } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Modal } from '@/components/ui/Modal';
import { useToast } from '@/components/ui/Toast';
import { useCancelBooking } from '@/hooks/useBookings';
import {
  cancelBookingSchema,
  type CancelBookingFormValues,
} from '@/schemas/booking.schema';
import type { BookingContextMeta, BookingResponse } from '@/types/booking.types';
import { formatDateInZone, formatTimeInZone, getUserTimeZone } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

export interface CancelModalProps {
  booking: BookingResponse | null;
  contextMeta?: BookingContextMeta | null;
  onClose: () => void;
}

export const CancelModal: React.FC<CancelModalProps> = ({
  booking,
  contextMeta,
  onClose,
}) => {
  const { showToast } = useToast();
  const cancelMutation = useCancelBooking();
  const submitLockRef = useRef(false);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CancelBookingFormValues>({
    resolver: zodResolver(cancelBookingSchema),
    defaultValues: { cancellation_reason: '' },
  });

  useEffect(() => {
    reset({ cancellation_reason: '' });
    cancelMutation.reset();
    submitLockRef.current = false;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [booking?.id]);

  if (!booking) return null;

  const displayTz = contextMeta?.facilityTimezone || getUserTimeZone();
  const parsedError = cancelMutation.error ? parseApiError(cancelMutation.error) : null;

  const handleClose = () => {
    if (cancelMutation.isPending) return;
    onClose();
  };

  const onSubmit = async (values: CancelBookingFormValues) => {
    if (submitLockRef.current || cancelMutation.isPending) return;
    submitLockRef.current = true;

    try {
      await cancelMutation.mutateAsync({
        bookingId: booking.id,
        payload: values.cancellation_reason
          ? { cancellation_reason: values.cancellation_reason }
          : undefined,
      });
      showToast('Booking cancelled and time slot released.', 'success');
      onClose();
    } catch {
      // Handled via cancelMutation.error
    } finally {
      submitLockRef.current = false;
    }
  };

  return (
    <Modal isOpen={Boolean(booking)} onClose={handleClose} title="Cancel Reservation">
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-sm">
          <p className="font-semibold text-slate-900">
            {contextMeta?.facilityName || 'Sports Venue'} &bull;{' '}
            {contextMeta?.resourceName || `Resource #${booking.resource_id.slice(0, 8)}`}
          </p>
          <p className="mt-1 text-xs text-slate-600">
            {formatDateInZone(booking.start_time, displayTz)},{' '}
            {formatTimeInZone(booking.start_time, displayTz)} –{' '}
            {formatTimeInZone(booking.end_time, displayTz)} ({displayTz})
          </p>
        </div>

        <Alert variant={booking.status === 'confirmed' ? 'warning' : 'info'}>
          {booking.status === 'confirmed'
            ? 'Cancelling a confirmed reservation immediately frees the time slot for other players.'
            : 'Cancelling this reservation hold releases the slot immediately.'}
        </Alert>

        {parsedError && (
          <Alert
            variant="error"
            title={
              parsedError.status === 409
                ? 'Cannot cancel reservation'
                : 'Cancellation failed'
            }
          >
            {parsedError.message}
          </Alert>
        )}

        <div className="space-y-1.5">
          <label
            htmlFor="cancellation-reason"
            className="block text-sm font-medium text-slate-700"
          >
            Reason for cancellation (optional, max 500 characters)
          </label>
          <textarea
            id="cancellation-reason"
            rows={3}
            disabled={cancelMutation.isPending}
            placeholder="e.g. Schedule conflict, weather change..."
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200 disabled:bg-slate-100"
            {...register('cancellation_reason')}
          />
          {errors.cancellation_reason && (
            <p role="alert" className="text-xs font-medium text-red-600">
              {errors.cancellation_reason.message}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 pt-4">
          <Button
            type="button"
            variant="outline"
            disabled={cancelMutation.isPending}
            onClick={handleClose}
          >
            Keep Booking
          </Button>
          <Button
            type="submit"
            variant="danger"
            isLoading={cancelMutation.isPending}
          >
            Confirm Cancellation
          </Button>
        </div>
      </form>
    </Modal>
  );
};
