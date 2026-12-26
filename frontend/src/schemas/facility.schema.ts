import { z } from 'zod';

const TIME_PATTERN = /^([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$/;
const YMD_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;

export function isValidIanaTimeZone(tz: string): boolean {
  const trimmed = tz.trim();
  if (!trimmed) return false;
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: trimmed });
    return true;
  } catch {
    return false;
  }
}

export function isValidCalendarDate(ymd: string): boolean {
  const match = YMD_PATTERN.exec(ymd);
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (
    dt.getUTCFullYear() === year &&
    dt.getUTCMonth() === month - 1 &&
    dt.getUTCDate() === day
  );
}

/**
 * Normalizes HH:MM or HH:MM:SS clock strings to HH:MM:SS for backend time comparisons.
 */
export function normalizeClockTimeToHms(value: string | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  const match = TIME_PATTERN.exec(trimmed);
  if (!match) return trimmed;
  const [, hh, mm, ss] = match;
  return `${hh}:${mm}:${ss ?? '00'}`;
}

function optionalTrimmedString(maxLength?: number, label?: string) {
  let base = z.string().trim();
  if (maxLength !== undefined) {
    base = base.max(maxLength, `${label ?? 'Field'} cannot exceed ${maxLength} characters.`);
  }
  return base
    .nullable()
    .optional()
    .transform((val) => {
      if (val === null || val === undefined) return null;
      return val.length > 0 ? val : null;
    });
}

export const facilityFormSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, 'Facility name is required.')
    .max(255, 'Facility name cannot exceed 255 characters.'),
  description: optionalTrimmedString(),
  sport_categories: z
    .array(
      z
        .string()
        .trim()
        .max(100, 'Sport category cannot exceed 100 characters.')
    )
    .transform((items) => {
      const unique: string[] = [];
      for (const raw of items) {
        const clean = raw.trim().toLowerCase();
        if (clean && !unique.includes(clean)) {
          unique.push(clean);
        }
      }
      return unique;
    })
    .refine((items) => items.length >= 1, {
      message: 'At least one sport category is required.',
    }),
  address_line: optionalTrimmedString(500, 'Address line'),
  city: optionalTrimmedString(100, 'City'),
  country: optionalTrimmedString(100, 'Country'),
  phone: optionalTrimmedString(30, 'Phone number'),
  email: z
    .string()
    .nullable()
    .optional()
    .transform((val) => {
      if (val === null || val === undefined) return null;
      const trimmed = val.trim();
      return trimmed.length > 0 ? trimmed : null;
    })
    .refine((val) => val === null || z.string().email().safeParse(val).success, {
      message: 'Please enter a valid email address.',
    }),
  timezone: z
    .string()
    .trim()
    .min(1, 'Timezone is required.')
    .max(50, 'Timezone cannot exceed 50 characters.')
    .refine(isValidIanaTimeZone, {
      message: 'Please enter a valid IANA timezone identifier (e.g. Asia/Kolkata, UTC).',
    }),
  hold_duration_minutes: z.coerce
    .number({ invalid_type_error: 'Hold duration must be a number.' })
    .int('Hold duration must be a whole number of minutes.')
    .min(5, 'Hold duration must be at least 5 minutes.')
    .max(60, 'Hold duration cannot exceed 60 minutes.'),
});

export type FacilityFormValues = z.infer<typeof facilityFormSchema>;

export const resourceFormSchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, 'Resource name is required.')
    .max(255, 'Resource name cannot exceed 255 characters.'),
  sport_type: z
    .string()
    .trim()
    .min(1, 'Sport type is required.')
    .max(100, 'Sport type cannot exceed 100 characters.'),
  description: optionalTrimmedString(),
  capacity: z
    .union([z.string(), z.number(), z.null(), z.undefined()])
    .transform((val) => {
      if (val === null || val === undefined || val === '') return null;
      return Number(val);
    })
    .refine((val) => val === null || (Number.isInteger(val) && val > 0), {
      message: 'Capacity must be a positive whole number.',
    }),
  slot_duration_minutes: z.coerce
    .number({ invalid_type_error: 'Slot duration must be a number.' })
    .int('Slot duration must be a whole number of minutes.')
    .min(1, 'Slot duration must be greater than 0 minutes.'),
});

export type ResourceFormValues = z.infer<typeof resourceFormSchema>;

const nullableClockTimeSchema = z
  .string()
  .nullable()
  .optional()
  .transform((val) => normalizeClockTimeToHms(val))
  .refine((val) => val === null || TIME_PATTERN.test(val), {
    message: 'Time must be in HH:MM or HH:MM:SS 24-hour format.',
  });

export const operatingHoursEntrySchema = z
  .object({
    day_of_week: z.number().int().min(0).max(6),
    is_closed: z.boolean(),
    is_24_hours: z.boolean(),
    open_time: nullableClockTimeSchema,
    close_time: nullableClockTimeSchema,
  })
  .superRefine((entry, ctx) => {
    if (entry.is_closed && entry.is_24_hours) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'A day cannot be both closed and open 24 hours.',
        path: ['is_24_hours'],
      });
      return;
    }

    if (entry.is_closed) {
      if (entry.open_time !== null || entry.close_time !== null) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: 'Open and close times must be empty when closed.',
          path: ['open_time'],
        });
      }
      return;
    }

    if (entry.is_24_hours) {
      if (entry.open_time !== null || entry.close_time !== null) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: 'Open and close times must be empty for 24-hour operation.',
          path: ['open_time'],
        });
      }
      return;
    }

    if (entry.open_time === null || entry.close_time === null) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'Both opening and closing times are required when open.',
        path: entry.open_time === null ? ['open_time'] : ['close_time'],
      });
      return;
    }

    if (entry.open_time === entry.close_time) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: 'Opening and closing times cannot be identical.',
        path: ['close_time'],
      });
    }
  });

export const operatingHoursFormSchema = z.object({
  hours: z
    .array(operatingHoursEntrySchema)
    .length(7, 'Schedule must include all 7 days (Monday through Sunday).')
    .refine(
      (entries) => {
        const sortedDays = entries.map((e) => e.day_of_week).sort((a, b) => a - b);
        return sortedDays.every((day, idx) => day === idx);
      },
      {
        message: 'Schedule must contain each weekday (0–6) exactly once.',
      }
    ),
});

export type OperatingHoursEntryFormValues = z.infer<typeof operatingHoursEntrySchema>;
export type OperatingHoursFormValues = z.infer<typeof operatingHoursFormSchema>;

export const blackoutDateFormSchema = z.object({
  date: z
    .string()
    .trim()
    .min(1, 'Blackout date is required.')
    .refine(isValidCalendarDate, {
      message: 'Please provide a valid date in YYYY-MM-DD format.',
    }),
  reason: optionalTrimmedString(255, 'Reason'),
});

export type BlackoutDateFormValues = z.infer<typeof blackoutDateFormSchema>;
