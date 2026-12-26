import {
  ANALYTICS_DEFAULT_PERIOD_DAYS,
  type PeakHourBucket,
} from '@/types/analytics.types';

export const ALLOWED_ANALYTICS_PERIODS = [7, 14, 30, 90, 365] as const;

export type AllowedAnalyticsPeriod = (typeof ALLOWED_ANALYTICS_PERIODS)[number];

const SHORT_MONTH_NAMES = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

/**
 * Validates raw period input against the supported period presets (7, 14, 30, 90, 365).
 * Defaults cleanly to 30 days when missing or unsupported.
 */
export function parseAllowedPeriodDays(
  raw: string | number | null | undefined
): AllowedAnalyticsPeriod {
  if (raw === null || raw === undefined || raw === '') {
    return ANALYTICS_DEFAULT_PERIOD_DAYS;
  }
  const parsed = typeof raw === 'number' ? raw : Number(raw);
  if (!Number.isInteger(parsed)) {
    return ANALYTICS_DEFAULT_PERIOD_DAYS;
  }
  const match = ALLOWED_ANALYTICS_PERIODS.find((value) => value === parsed);
  return match ?? ANALYTICS_DEFAULT_PERIOD_DAYS;
}

/**
 * Parses a decimal string/number safely into a finite number (fallback 0).
 */
export function toFiniteNumber(value: string | number | null | undefined): number {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : 0;
  }
  if (typeof value === 'string') {
    const num = Number(value);
    return Number.isFinite(num) ? num : 0;
  }
  return 0;
}

/**
 * Formats an ISO calendar date string (YYYY-MM-DD) for concise chart axis & tooltip display.
 */
export function formatShortChartDate(ymd: string | null | undefined): string {
  if (!ymd) return '—';
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd);
  if (!match) return ymd;
  const monthIdx = Number(match[2]) - 1;
  const day = Number(match[3]);
  const monthLabel = SHORT_MONTH_NAMES[monthIdx];
  if (!monthLabel) return ymd;
  return `${monthLabel} ${day}`;
}

/**
 * Formats YYYY-MM-DD with year when displaying trailing period ranges.
 */
export function formatDateWithYear(ymd: string | null | undefined): string {
  if (!ymd) return '—';
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(ymd);
  if (!match) return ymd;
  const year = match[1];
  const monthIdx = Number(match[2]) - 1;
  const day = Number(match[3]);
  const monthLabel = SHORT_MONTH_NAMES[monthIdx];
  if (!monthLabel) return ymd;
  return `${monthLabel} ${day}, ${year}`;
}

/**
 * Formats a 24-hour index (0..23) as zero-padded HH:00.
 */
export function formatHourBucket24(hour: number): string {
  const clamped = Math.max(0, Math.min(23, Math.trunc(hour)));
  return `${String(clamped).padStart(2, '0')}:00`;
}

/**
 * Formats a 24-hour index (0..23) as a human-readable 12h start-window label.
 */
export function formatHourWindow12(hour: number): string {
  const clamped = Math.max(0, Math.min(23, Math.trunc(hour)));
  const formatSingle = (h: number) => {
    const normalized = h % 24;
    const suffix = normalized >= 12 ? 'PM' : 'AM';
    const hour12 = normalized % 12 === 0 ? 12 : normalized % 12;
    return `${hour12} ${suffix}`;
  };
  return `${formatSingle(clamped)}–${formatSingle(clamped + 1)}`;
}

/**
 * Guarantees a complete, sorted 24-bucket array (hours 0..23) for the peak-hour chart.
 */
export function normalizeHourlyBuckets(buckets: PeakHourBucket[] | undefined): PeakHourBucket[] {
  const countsByHour = new Map<number, number>();
  for (const item of buckets ?? []) {
    if (Number.isInteger(item.hour) && item.hour >= 0 && item.hour <= 23) {
      countsByHour.set(item.hour, Math.max(0, item.confirmed_bookings));
    }
  }
  return Array.from({ length: 24 }, (_, hour) => ({
    hour,
    confirmed_bookings: countsByHour.get(hour) ?? 0,
  }));
}

export interface PeriodGrowthSummary {
  delta: number;
  pct: number | null;
  direction: 'positive' | 'negative' | 'neutral';
}

/**
 * Computes period-over-period growth delta and percentage cleanly without fabricating a 0% rate
 * when the previous period has zero items.
 */
export function computePeriodGrowth(
  current: number,
  previous: number,
  providedDelta?: number,
  providedPct?: string | number | null
): PeriodGrowthSummary {
  const delta = providedDelta ?? current - previous;
  let pct: number | null;

  if (providedPct !== undefined) {
    pct = providedPct === null ? null : toFiniteNumber(providedPct);
  } else {
    pct = previous === 0 ? null : Number((((delta / previous) * 100)).toFixed(2));
  }

  const direction: PeriodGrowthSummary['direction'] =
    delta > 0 ? 'positive' : delta < 0 ? 'negative' : 'neutral';

  return { delta, pct, direction };
}

export function formatSignedDelta(delta: number): string {
  if (delta > 0) return `+${delta.toLocaleString('en-US')}`;
  if (delta < 0) return delta.toLocaleString('en-US');
  return '0';
}

export function formatGrowthPercentage(pct: number | null): string {
  if (pct === null) return 'N/A';
  const sign = pct > 0 ? '+' : '';
  return `${sign}${pct.toFixed(2)}%`;
}

