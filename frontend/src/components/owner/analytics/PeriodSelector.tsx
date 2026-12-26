import React from 'react';
import { CalendarRange } from 'lucide-react';
import {
  ALLOWED_ANALYTICS_PERIODS,
  type AllowedAnalyticsPeriod,
} from '@/utils/analyticsFormatters';
import { cn } from '@/utils/cn';

export interface PeriodSelectorProps {
  value: AllowedAnalyticsPeriod;
  onChange: (periodDays: AllowedAnalyticsPeriod) => void;
  disabled?: boolean;
}

export const PeriodSelector: React.FC<PeriodSelectorProps> = ({
  value,
  onChange,
  disabled = false,
}) => {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
        <CalendarRange className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
        Trailing Period
      </span>
      <div
        role="group"
        aria-label="Analytics trailing period"
        className="inline-flex flex-wrap rounded-lg border border-slate-200 bg-slate-50 p-1"
      >
        {ALLOWED_ANALYTICS_PERIODS.map((period) => {
          const isSelected = value === period;
          return (
            <button
              key={period}
              type="button"
              disabled={disabled}
              aria-pressed={isSelected}
              onClick={() => onChange(period)}
              className={cn(
                'rounded-md px-3 py-1.5 text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-reserva-500 disabled:cursor-not-allowed disabled:opacity-50',
                isSelected
                  ? 'bg-reserva-600 text-white shadow-sm'
                  : 'text-slate-600 hover:bg-white hover:text-slate-900'
              )}
            >
              {period}d
            </button>
          );
        })}
      </div>
    </div>
  );
};
