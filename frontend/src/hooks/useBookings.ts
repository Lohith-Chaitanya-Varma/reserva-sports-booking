import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { bookingsApi } from '@/api/bookings';
import { availabilityKeys } from '@/hooks/useAvailability';
import { paymentKeys } from '@/hooks/usePayments';
import type {
  BookingCancelRequest,
  BookingCreateRequest,
  BookingListParams,
  BookingListResponse,
  BookingResponse,
} from '@/types/booking.types';

export const bookingKeys = {
  all: ['bookings'] as const,
  lists: () => [...bookingKeys.all, 'list'] as const,
  list: (params: BookingListParams) => [...bookingKeys.lists(), params] as const,
  details: () => [...bookingKeys.all, 'detail'] as const,
  detail: (bookingId: string) => [...bookingKeys.details(), bookingId] as const,
};

export function useCustomerBookings(params: BookingListParams = {}) {
  return useQuery<BookingListResponse>({
    queryKey: bookingKeys.list(params),
    queryFn: () => bookingsApi.listCustomerBookings(params),
    placeholderData: (prev) => prev,
  });
}

export function useBooking(bookingId?: string) {
  return useQuery<BookingResponse>({
    queryKey: bookingKeys.detail(bookingId ?? ''),
    queryFn: () => bookingsApi.getBookingById(bookingId!),
    enabled: Boolean(bookingId),
  });
}

export function useCreateBookingHold() {
  const queryClient = useQueryClient();

  return useMutation<BookingResponse, Error, BookingCreateRequest>({
    mutationFn: (payload) => bookingsApi.createBookingHold(payload),
    onSuccess: (booking) => {
      queryClient.setQueryData(bookingKeys.detail(booking.id), booking);
      void queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
    onError: () => {
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}

export interface CancelBookingVariables {
  bookingId: string;
  payload?: BookingCancelRequest;
}

export function useCancelBooking() {
  const queryClient = useQueryClient();

  return useMutation<BookingResponse, Error, CancelBookingVariables>({
    mutationFn: ({ bookingId, payload }) => bookingsApi.cancelBooking(bookingId, payload),
    onSuccess: (updatedBooking) => {
      queryClient.setQueryData(bookingKeys.detail(updatedBooking.id), updatedBooking);
      void queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: paymentKeys.detail(updatedBooking.id) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
    onError: (_err, variables) => {
      // Refresh authoritative booking status on 409 state conflicts
      void queryClient.invalidateQueries({ queryKey: bookingKeys.detail(variables.bookingId) });
      void queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}
