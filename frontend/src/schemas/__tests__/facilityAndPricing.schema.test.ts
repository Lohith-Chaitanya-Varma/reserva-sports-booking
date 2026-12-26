import { describe, expect, it } from 'vitest';
import {
  blackoutDateFormSchema,
  facilityFormSchema,
  isValidCalendarDate,
  isValidIanaTimeZone,
  normalizeClockTimeToHms,
  operatingHoursEntrySchema,
  operatingHoursFormSchema,
  resourceFormSchema,
} from '@/schemas/facility.schema';
import { pricingRuleFormSchema } from '@/schemas/pricing.schema';

describe('facility.schema', () => {
  it('validates and normalizes facility fields matching FacilityCreate/FacilityUpdate', () => {
    const parsed = facilityFormSchema.parse({
      name: '  Apex Sports Arena  ',
      description: '   ',
      sport_categories: [' Badminton ', 'BADMINTON', 'Tennis'],
      address_line: '100 Court Way',
      city: 'Bengaluru',
      country: 'India',
      phone: '',
      email: '   ',
      timezone: 'Asia/Kolkata',
      hold_duration_minutes: '15',
    });

    expect(parsed).toEqual({
      name: 'Apex Sports Arena',
      description: null,
      sport_categories: ['badminton', 'tennis'],
      address_line: '100 Court Way',
      city: 'Bengaluru',
      country: 'India',
      phone: null,
      email: null,
      timezone: 'Asia/Kolkata',
      hold_duration_minutes: 15,
    });
  });

  it('rejects invalid facility timezone, empty sports, invalid email, and out-of-range hold duration', () => {
    expect(isValidIanaTimeZone('Asia/Kolkata')).toBe(true);
    expect(isValidIanaTimeZone('Invalid/Zone_Name')).toBe(false);

    const base = {
      name: 'Club',
      sport_categories: ['tennis'],
      timezone: 'UTC',
      hold_duration_minutes: 10,
    };

    expect(facilityFormSchema.safeParse({ ...base, name: '   ' }).success).toBe(false);
    expect(facilityFormSchema.safeParse({ ...base, sport_categories: ['  '] }).success).toBe(false);
    expect(facilityFormSchema.safeParse({ ...base, timezone: 'Not/A_Timezone' }).success).toBe(false);
    expect(facilityFormSchema.safeParse({ ...base, email: 'not-an-email' }).success).toBe(false);
    expect(facilityFormSchema.safeParse({ ...base, hold_duration_minutes: 4 }).success).toBe(false);
    expect(facilityFormSchema.safeParse({ ...base, hold_duration_minutes: 61 }).success).toBe(false);
  });

  it('validates resource fields including optional capacity and positive slot duration', () => {
    const valid = resourceFormSchema.parse({
      name: 'Court 1',
      sport_type: 'badminton',
      description: '',
      capacity: '',
      slot_duration_minutes: '60',
    });
    expect(valid).toEqual({
      name: 'Court 1',
      sport_type: 'badminton',
      description: null,
      capacity: null,
      slot_duration_minutes: 60,
    });

    const withCapacity = resourceFormSchema.parse({
      name: 'Turf A',
      sport_type: 'football',
      capacity: '14',
      slot_duration_minutes: 90,
    });
    expect(withCapacity.capacity).toBe(14);

    expect(
      resourceFormSchema.safeParse({
        name: 'Court 1',
        sport_type: 'tennis',
        capacity: 0,
        slot_duration_minutes: 60,
      }).success
    ).toBe(false);

    expect(
      resourceFormSchema.safeParse({
        name: 'Court 1',
        sport_type: 'tennis',
        slot_duration_minutes: 0,
      }).success
    ).toBe(false);
  });

  it('enforces all 4 operating hours modes, overnight support, zero-duration rejection, and 7-day coverage', () => {
    expect(normalizeClockTimeToHms('08:30')).toBe('08:30:00');
    expect(normalizeClockTimeToHms('')).toBeNull();

    // Mode 1: Closed
    expect(
      operatingHoursEntrySchema.safeParse({
        day_of_week: 6,
        is_closed: true,
        is_24_hours: false,
        open_time: null,
        close_time: null,
      }).success
    ).toBe(true);

    // Mode 2: 24-hour
    expect(
      operatingHoursEntrySchema.safeParse({
        day_of_week: 5,
        is_closed: false,
        is_24_hours: true,
        open_time: null,
        close_time: null,
      }).success
    ).toBe(true);

    // Mode 3: Daytime
    const daytime = operatingHoursEntrySchema.parse({
      day_of_week: 0,
      is_closed: false,
      is_24_hours: false,
      open_time: '08:00',
      close_time: '22:00',
    });
    expect(daytime.open_time).toBe('08:00:00');
    expect(daytime.close_time).toBe('22:00:00');

    // Mode 4: Overnight (close_time < open_time)
    expect(
      operatingHoursEntrySchema.safeParse({
        day_of_week: 4,
        is_closed: false,
        is_24_hours: false,
        open_time: '18:00',
        close_time: '02:00',
      }).success
    ).toBe(true);

    // Invalid combinations
    expect(
      operatingHoursEntrySchema.safeParse({
        day_of_week: 0,
        is_closed: true,
        is_24_hours: true,
        open_time: null,
        close_time: null,
      }).success
    ).toBe(false);

    expect(
      operatingHoursEntrySchema.safeParse({
        day_of_week: 0,
        is_closed: true,
        is_24_hours: false,
        open_time: '08:00',
        close_time: null,
      }).success
    ).toBe(false);

    expect(
      operatingHoursEntrySchema.safeParse({
        day_of_week: 0,
        is_closed: false,
        is_24_hours: false,
        open_time: '09:00',
        close_time: '09:00:00',
      }).success
    ).toBe(false);

    // Full 7-day validation
    const fullWeek = Array.from({ length: 7 }, (_, day) => ({
      day_of_week: day,
      is_closed: day === 6,
      is_24_hours: day === 5,
      open_time: day < 5 ? '08:00' : null,
      close_time: day < 5 ? '22:00' : null,
    }));
    expect(operatingHoursFormSchema.safeParse({ hours: fullWeek }).success).toBe(true);
    expect(operatingHoursFormSchema.safeParse({ hours: fullWeek.slice(0, 6) }).success).toBe(false);

    const duplicateDay = [...fullWeek.slice(0, 6), { ...fullWeek[6], day_of_week: 0 }];
    expect(operatingHoursFormSchema.safeParse({ hours: duplicateDay }).success).toBe(false);
  });

  it('validates blackout dates and rejects impossible calendar dates', () => {
    expect(isValidCalendarDate('2026-12-25')).toBe(true);
    expect(isValidCalendarDate('2026-02-30')).toBe(false);

    const parsed = blackoutDateFormSchema.parse({
      date: '2026-12-25',
      reason: '  Annual maintenance  ',
    });
    expect(parsed).toEqual({
      date: '2026-12-25',
      reason: 'Annual maintenance',
    });

    expect(blackoutDateFormSchema.safeParse({ date: '2026-02-30', reason: 'Invalid' }).success).toBe(
      false
    );
    expect(
      blackoutDateFormSchema.safeParse({ date: '2026-12-25', reason: 'x'.repeat(256) }).success
    ).toBe(false);
  });
});

describe('pricing.schema', () => {
  it('validates base and dynamic pricing rules including overnight windows', () => {
    const baseRule = pricingRuleFormSchema.parse({
      name: '  ',
      price_per_hour: '45.50',
      valid_from: '',
      valid_until: '',
      applies_to_days: [],
      start_time: '',
      end_time: '',
      priority: '0',
    });

    expect(baseRule).toEqual({
      name: null,
      price_per_hour: 45.5,
      valid_from: null,
      valid_until: null,
      applies_to_days: null,
      start_time: null,
      end_time: null,
      priority: 0,
    });

    const dynamicOvernight = pricingRuleFormSchema.parse({
      name: 'Late Night Prime',
      price_per_hour: 75,
      valid_from: '2026-12-01',
      valid_until: '2026-12-31',
      applies_to_days: [5, 4, 5],
      start_time: '22:00',
      end_time: '02:00',
      priority: 10,
    });

    expect(dynamicOvernight.applies_to_days).toEqual([4, 5]);
    expect(dynamicOvernight.start_time).toBe('22:00:00');
    expect(dynamicOvernight.end_time).toBe('02:00:00');
  });

  it('rejects invalid price, negative priority, inverted dates, and unpaired time bounds', () => {
    const base = {
      name: 'Rule',
      price_per_hour: 50,
      priority: 1,
    };

    expect(pricingRuleFormSchema.safeParse({ ...base, price_per_hour: 0 }).success).toBe(false);
    expect(pricingRuleFormSchema.safeParse({ ...base, price_per_hour: 12.345 }).success).toBe(false);
    expect(pricingRuleFormSchema.safeParse({ ...base, priority: -1 }).success).toBe(false);
    expect(
      pricingRuleFormSchema.safeParse({
        ...base,
        valid_from: '2026-12-10',
        valid_until: '2026-12-01',
      }).success
    ).toBe(false);
    expect(
      pricingRuleFormSchema.safeParse({
        ...base,
        start_time: '18:00',
        end_time: null,
      }).success
    ).toBe(false);
    expect(
      pricingRuleFormSchema.safeParse({
        ...base,
        applies_to_days: [7],
      }).success
    ).toBe(false);
  });
});
