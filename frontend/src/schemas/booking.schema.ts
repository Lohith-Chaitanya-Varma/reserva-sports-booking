import { z } from 'zod';

export const createBookingHoldSchema = z.object({
  notes: z
    .string()
    .max(1000, 'Notes cannot exceed 1000 characters.')
    .optional()
    .transform((val) => {
      const trimmed = val?.trim();
      return trimmed ? trimmed : undefined;
    }),
});

export const cancelBookingSchema = z.object({
  cancellation_reason: z
    .string()
    .max(500, 'Cancellation reason cannot exceed 500 characters.')
    .optional()
    .transform((val) => {
      const trimmed = val?.trim();
      return trimmed ? trimmed : undefined;
    }),
});

export type CreateBookingHoldFormValues = z.infer<typeof createBookingHoldSchema>;
export type CancelBookingFormValues = z.infer<typeof cancelBookingSchema>;
