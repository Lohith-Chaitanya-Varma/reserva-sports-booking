import { describe, expect, it } from 'vitest';
import {
  formatClockTime,
  formatCountdown,
  formatDateInZone,
  formatDateTimeInZone,
  formatTimeInZone,
  getCalendarDateInTimeZone,
  getRemainingSeconds,
  getWeekdayMondayIndex,
  hasDateShiftBetweenZones,
  shiftCalendarDate,
} from '@/utils/dateUtils';

describe('dateUtils', () => {
  it('formats calendar date and time accurately across IANA timezones', () => {
    const utcIso = '2026-11-15T20:00:00Z';
    const d = new Date(utcIso);

    expect(getCalendarDateInTimeZone(d, 'UTC')).toBe('2026-11-15');
    expect(getCalendarDateInTimeZone(d, 'Asia/Kolkata')).toBe('2026-11-16');
    expect(getCalendarDateInTimeZone(d, 'America/New_York')).toBe('2026-11-15');

    expect(formatTimeInZone(utcIso, 'Asia/Kolkata')).toMatch(/1:30\s*AM/i);
    expect(formatTimeInZone(utcIso, 'America/New_York')).toMatch(/3:00\s*PM/i);
    expect(formatDateInZone(utcIso, 'Asia/Kolkata')).toContain('Nov 16, 2026');
    expect(formatDateTimeInZone(utcIso, 'UTC')).toContain('2026');
  });

  it('detects calendar date shifts between facility timezone and user timezone', () => {
    const utcIso = '2026-11-15T20:00:00Z';
    expect(hasDateShiftBetweenZones(utcIso, 'Asia/Kolkata', 'America/New_York')).toBe(true);
    expect(hasDateShiftBetweenZones(utcIso, 'UTC', 'America/New_York')).toBe(false);
  });

  it('computes and formats hold countdown remaining seconds safely', () => {
    const baseMs = Date.parse('2026-11-27T12:00:00Z');
    expect(getRemainingSeconds('2026-11-27T12:09:45Z', baseMs)).toBe(585);
    expect(getRemainingSeconds('2026-11-27T11:59:50Z', baseMs)).toBe(0);
    expect(getRemainingSeconds(null, baseMs)).toBe(0);
    expect(getRemainingSeconds('invalid-date', baseMs)).toBe(0);

    expect(formatCountdown(585)).toBe('09:45');
    expect(formatCountdown(5)).toBe('00:05');
    expect(formatCountdown(-12)).toBe('00:00');
  });

  it('maps YYYY-MM-DD weekdays (0=Mon..6=Sun), shifts calendar dates, and formats clock strings', () => {
    // 2026-11-23 is Monday, 2026-11-29 is Sunday
    expect(getWeekdayMondayIndex('2026-11-23')).toBe(0);
    expect(getWeekdayMondayIndex('2026-11-27')).toBe(4);
    expect(getWeekdayMondayIndex('2026-11-29')).toBe(6);

    expect(shiftCalendarDate('2026-11-30', 1)).toBe('2026-12-01');
    expect(shiftCalendarDate('2026-12-01', -1)).toBe('2026-11-30');

    expect(formatClockTime('00:00:00')).toBe('12:00 AM');
    expect(formatClockTime('08:30:00')).toBe('8:30 AM');
    expect(formatClockTime('12:00:00')).toBe('12:00 PM');
    expect(formatClockTime('22:15:00')).toBe('10:15 PM');
  });
});
