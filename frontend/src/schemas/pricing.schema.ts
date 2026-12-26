import { z } from 'zod';
import { isValidCalendarDate, normalizeClockTimeToHms } from './facility.schema';

const TIME_PATTERN = /^([01]\d|2[0-3]):([0-5]\d):([0-5]\d)$/;

const optionalDateSchema = z
  .string()
  .nullable()
  .optional()
  .transform((val) => {
    if (val === null || val === undefined) return null;
    const trimmed = val.trim();
    return trimmed.length > 0 ? trimmed : null;
  })
  .refine((val) => val === null || isValidCalendarDate(val), {
    message: 'Date must be a valid calendar date (YYYY-MM-DD).',
  });

const optionalTimeSchema = z
  .string()
  .nullable()
  .optional()
  .transform((val) => normalizeClockTimeToHms(val))
  .refine((val) => val === null || TIME_PATTERN.test(val), {
    message: 'Time must be in HH:MM or HH:MM:SS 24-hour format.',
  });

export const pricingRuleFormSchema = z
  .object({
    name: z
      .string()
      .trim()
      .max(100, 'Rule name cannot exceed 100 characters.')
      .nullable()
      .optional()
      .transform((val) => {
        if (val === null || val === undefined) return null;
        return val.length > 0 ? val : null;
      }),
    price_per_hour: z.coerce
      .number({ invalid_type_error: 'Hourly price must be a valid number.' })
      .finite('Hourly price must be a finite number.')
      .positive('Hourly price must be greater than $0.00.')
      .max(99999999.99, 'Hourly price exceeds maximum allowed value.')
      .refine((val) => Math.abs(val * 100 - Math.round(val * 100)) < 1e-6, {
        message: 'Hourly price can have at most 2 decimal places.',
      }),
    valid_from: optionalDateSchema,
    valid_until: optionalDateSchema,
    applies_to_days: z
      .array(z.number().int().min(0).max(6))
      .nullable()
      .optional()
      .transform((days) => {
        if (!days || days.length === 0) return null;
        return Array.from(new Set(days)).sort((a, b) => a - b);
      }),
    start_time: optionalTimeSchema,
    end_time: optionalTimeSchema,
    priority: z.coerce
      .number({ invalid_type_error: 'Priority must be a number.' })
      .int('Priority must be a whole integer.')
      .min(0, 'Priority must be 0 or higher.'),
  })
  .superRefine((rule, ctx) => {
    if (rule.valid_from && rule.valid_until && rule.valid_until < rule.valid_from) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'End date cannot be earlier than start date.',
        path: ['valid_until'],
      });
    }

    const hasStart = rule.start_time !== null;
    const hasEnd = rule.end_time !== null;
    if (hasStart !== hasEnd) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'Provide both start time and end time, or leave both blank.',
        path: hasStart ? ['end_time'] : ['start_time'],
      });
    }
  });

export type PricingRuleFormValues = z.infer<typeof pricingRuleFormSchema>;
