import { describe, expect, it } from 'vitest';
import {
  ALLOWED_ANALYTICS_PERIODS,
  computePeriodGrowth,
  formatDateWithYear,
  formatGrowthPercentage,
  formatHourBucket24,
  formatHourWindow12,
  formatShortChartDate,
  formatSignedDelta,
  normalizeHourlyBuckets,
  parseAllowedPeriodDays,
} from '@/utils/analyticsFormatters';

describe('analyticsFormatters', () => {
  it('validates allowed period presets and falls back to 30 for invalid values', () => {
    for (const allowed of ALLOWED_ANALYTICS_PERIODS) {
      expect(parseAllowedPeriodDays(allowed)).toBe(allowed);
      expect(parseAllowedPeriodDays(String(allowed))).toBe(allowed);
    }

    expect(parseAllowedPeriodDays(undefined)).toBe(30);
    expect(parseAllowedPeriodDays(null)).toBe(30);
    expect(parseAllowedPeriodDays('')).toBe(30);
    expect(parseAllowedPeriodDays('999')).toBe(30);
    expect(parseAllowedPeriodDays('0')).toBe(30);
    expect(parseAllowedPeriodDays('-7')).toBe(30);
    expect(parseAllowedPeriodDays('15')).toBe(30);
    expect(parseAllowedPeriodDays('abc')).toBe(30);
    expect(parseAllowedPeriodDays(7.5)).toBe(30);
  });

  it('normalizes hourly buckets across all 24 hours 0..23 in ascending order', () => {
    const normalized = normalizeHourlyBuckets([
      { hour: 19, confirmed_bookings: 5 },
      { hour: 8, confirmed_bookings: 2 },
      { hour: 99, confirmed_bookings: 10 },
    ]);

    expect(normalized).toHaveLength(24);
    expect(normalized[0]).toEqual({ hour: 0, confirmed_bookings: 0 });
    expect(normalized[8]).toEqual({ hour: 8, confirmed_bookings: 2 });
    expect(normalized[19]).toEqual({ hour: 19, confirmed_bookings: 5 });
    expect(normalized[23]).toEqual({ hour: 23, confirmed_bookings: 0 });
  });

  it('formats chart dates and hour buckets cleanly', () => {
    expect(formatShortChartDate('2026-12-03')).toBe('Dec 3');
    expect(formatDateWithYear('2026-11-04')).toBe('Nov 4, 2026');
    expect(formatHourBucket24(0)).toBe('00:00');
    expect(formatHourBucket24(18)).toBe('18:00');
    expect(formatHourWindow12(0)).toBe('12 AM–1 AM');
    expect(formatHourWindow12(18)).toBe('6 PM–7 PM');
  });

  it('computes and formats positive, negative, zero, and null-baseline growth', () => {
    const positive = computePeriodGrowth(6, 4);
    expect(positive).toEqual({ delta: 2, pct: 50, direction: 'positive' });
    expect(formatSignedDelta(positive.delta)).toBe('+2');
    expect(formatGrowthPercentage(positive.pct)).toBe('+50.00%');

    const negative = computePeriodGrowth(2, 4, -2, '-50.00');
    expect(negative).toEqual({ delta: -2, pct: -50, direction: 'negative' });
    expect(formatSignedDelta(negative.delta)).toBe('-2');
    expect(formatGrowthPercentage(negative.pct)).toBe('-50.00%');

    const zeroChange = computePeriodGrowth(4, 4, 0, '0.00');
    expect(zeroChange).toEqual({ delta: 0, pct: 0, direction: 'neutral' });
    expect(formatSignedDelta(zeroChange.delta)).toBe('0');
    expect(formatGrowthPercentage(zeroChange.pct)).toBe('0.00%');

    const zeroBaseline = computePeriodGrowth(3, 0, 3, null);
    expect(zeroBaseline).toEqual({ delta: 3, pct: null, direction: 'positive' });
    expect(formatGrowthPercentage(zeroBaseline.pct)).toBe('N/A');

    const computedZeroBaseline = computePeriodGrowth(0, 0);
    expect(computedZeroBaseline).toEqual({ delta: 0, pct: null, direction: 'neutral' });
    expect(formatGrowthPercentage(computedZeroBaseline.pct)).toBe('N/A');
  });
});
