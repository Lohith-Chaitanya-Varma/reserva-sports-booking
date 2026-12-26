import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { paymentsApi } from '@/api/payments';
import { availabilityKeys } from '@/hooks/useAvailability';
import { bookingKeys } from '@/hooks/useBookings';
import type {
  PaymentInitiateRequest,
  PaymentInitiateResponse,
  PaymentResponse,
  PaymentSimulateRequest,
  PaymentSimulateResponse,
} from '@/types/payment.types';
import { ApiError } from '@/utils/errorUtils';

export const paymentKeys = {
  all: ['payments'] as const,
  detail: (bookingId: string) => [...paymentKeys.all, 'booking', bookingId] as const,
};

/**
 * Fetches authoritative payment status by booking_id per GET /api/v1/payments/{booking_id}.
 * Avoids retrying 403/404 responses (e.g. holds/cancelled bookings without payment rows).
 */
export function useBookingPayment(bookingId?: string, enabled: boolean = true) {
  return useQuery<PaymentResponse>({
    queryKey: paymentKeys.detail(bookingId ?? ''),
    queryFn: () => paymentsApi.getBookingPayment(bookingId!),
    enabled: Boolean(bookingId && enabled),
    retry: (failureCount, error) => {
      if (error instanceof ApiError && (error.status === 404 || error.status === 403)) {
        return false;
      }
      return failureCount < 1;
    },
  });
}

export function useInitiatePayment() {
  const queryClient = useQueryClient();

  return useMutation<PaymentInitiateResponse, Error, PaymentInitiateRequest>({
    mutationFn: (payload) => paymentsApi.initiatePayment(payload),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({ queryKey: bookingKeys.detail(variables.booking_id) });
      void queryClient.invalidateQueries({ queryKey: paymentKeys.detail(variables.booking_id) });
    },
    onError: (_err, variables) => {
      void queryClient.invalidateQueries({ queryKey: bookingKeys.detail(variables.booking_id) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}

export function useSimulatePayment() {
  const queryClient = useQueryClient();

  return useMutation<PaymentSimulateResponse, Error, PaymentSimulateRequest>({
    mutationFn: (payload) => paymentsApi.simulatePayment(payload),
    onSettled: (_data, _err, variables) => {
      void queryClient.invalidateQueries({ queryKey: bookingKeys.detail(variables.booking_id) });
      void queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: paymentKeys.detail(variables.booking_id) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}
