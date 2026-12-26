export function getUserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  } catch {
    return 'UTC';
  }
}

export function getCalendarDateInTimeZone(date: Date, timeZone: string): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(date);

  const year = parts.find((p) => p.type === 'year')?.value ?? '1970';
  const month = parts.find((p) => p.type === 'month')?.value ?? '01';
  const day = parts.find((p) => p.type === 'day')?.value ?? '01';
  return `${year}-${month}-${day}`;
}

export function getTodayInTimeZone(timeZone: string, now: Date = new Date()): string {
  return getCalendarDateInTimeZone(now, timeZone);
}

/**
 * Returns backend weekday index (0 = Monday through 6 = Sunday) for YYYY-MM-DD.
 */
export function getWeekdayMondayIndex(ymd: string): number {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd);
  if (!match) return 0;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const jsDay = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
  return (jsDay + 6) % 7;
}

export function shiftCalendarDate(ymd: string, deltaDays: number): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd);
  if (!match) return ymd;
  const dt = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]) + deltaDays));
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, '0');
  const d = String(dt.getUTCDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function formatClockTime(hhmmss: string | null): string {
  if (!hhmmss) return '';
  const match = /^(\d{2}):(\d{2})/.exec(hhmmss);
  if (!match) return hhmmss;
  const hour24 = Number(match[1]);
  const minute = match[2];
  if (Number.isNaN(hour24) || hour24 > 23) return hhmmss;
  const period = hour24 >= 12 ? 'PM' : 'AM';
  const hour12 = hour24 % 12 === 0 ? 12 : hour24 % 12;
  return `${hour12}:${minute} ${period}`;
}

export function formatTimeInZone(isoString: string, timeZone: string, locale: string = 'en-US'): string {
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;

  return new Intl.DateTimeFormat(locale, {
    timeZone,
    hour: 'numeric',
    minute: '2-digit',
  }).format(d);
}

export function formatDateInZone(isoString: string, timeZone: string, locale: string = 'en-US'): string {
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;

  return new Intl.DateTimeFormat(locale, {
    timeZone,
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  }).format(d);
}

export function formatDateTimeInZone(isoString: string, timeZone: string, locale: string = 'en-US'): string {
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;

  return new Intl.DateTimeFormat(locale, {
    timeZone,
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  }).format(d);
}

export function hasDateShiftBetweenZones(
  isoString: string,
  zoneA: string,
  zoneB: string
): boolean {
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return false;
  return getCalendarDateInTimeZone(d, zoneA) !== getCalendarDateInTimeZone(d, zoneB);
}

export function getRemainingSeconds(expiresAtIso: string | null, nowMs: number = Date.now()): number {
  if (!expiresAtIso) return 0;
  const expiresMs = new Date(expiresAtIso).getTime();
  if (Number.isNaN(expiresMs)) return 0;
  return Math.max(0, Math.floor((expiresMs - nowMs) / 1000));
}

export function formatCountdown(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}
