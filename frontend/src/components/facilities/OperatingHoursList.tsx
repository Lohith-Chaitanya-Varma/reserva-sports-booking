import React from 'react';
import type { OperatingHoursResponse } from '@/types/facility.types';
import { cn } from '@/utils/cn';
import { formatClockTime } from '@/utils/dateUtils';

const WEEKDAY_NAMES = [
  'Monday',
  'Tuesday',
  'Wednesday',
  'Thursday',
  'Friday',
  'Saturday',
  'Sunday',
];

export interface OperatingHoursListProps {
  hours: OperatingHoursResponse[];
  highlightedDay?: number;
}

function describeSchedule(entry?: OperatingHoursResponse): string {
  if (!entry || entry.is_closed) {
    return 'Closed';
  }
  if (entry.is_24_hours) {
    return 'Open 24 hours';
  }
  if (!entry.open_time || !entry.close_time) {
    return 'Schedule unavailable';
  }
  const openFormatted = formatClockTime(entry.open_time);
  const closeFormatted = formatClockTime(entry.close_time);
  const isOvernight = entry.close_time < entry.open_time;
  return isOvernight
    ? `${openFormatted} – ${closeFormatted} (next day)`
    : `${openFormatted} – ${closeFormatted}`;
}

export const OperatingHoursList: React.FC<OperatingHoursListProps> = ({
  hours,
  highlightedDay,
}) => {
  const byDay = new Map<number, OperatingHoursResponse>(
    hours.map((item) => [item.day_of_week, item])
  );

  return (
    <ul className="divide-y divide-slate-100 text-sm">
      {WEEKDAY_NAMES.map((dayName, idx) => {
        const entry = byDay.get(idx);
        const isCurrent = highlightedDay === idx;
        const scheduleLabel = describeSchedule(entry);
        const isClosed = !entry || entry.is_closed;

        return (
          <li
            key={dayName}
            className={cn(
              'flex items-center justify-between py-2',
              isCurrent && 'rounded-md bg-reserva-50/70 px-2 font-medium text-reserva-900'
            )}
          >
            <span className={cn(isCurrent ? 'text-reserva-900' : 'text-slate-700')}>
              {dayName}
            </span>
            <span className={cn(isClosed ? 'text-slate-400' : 'text-slate-600')}>
              {scheduleLabel}
            </span>
          </li>
        );
      })}
    </ul>
  );
};
