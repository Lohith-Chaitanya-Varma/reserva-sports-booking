import React from 'react';
import { Check, Clock, Users } from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import type { ResourceResponse } from '@/types/facility.types';
import { cn } from '@/utils/cn';

export interface ResourceCardProps {
  resource: ResourceResponse;
  isSelected: boolean;
  onSelect: (resource: ResourceResponse) => void;
}

export const ResourceCard: React.FC<ResourceCardProps> = ({
  resource,
  isSelected,
  onSelect,
}) => {
  return (
    <button
      type="button"
      aria-pressed={isSelected}
      onClick={() => onSelect(resource)}
      className={cn(
        'w-full rounded-xl border p-4 text-left transition-all',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-reserva-500 focus-visible:ring-offset-2',
        isSelected
          ? 'border-reserva-600 bg-reserva-50/70 ring-1 ring-reserva-600 shadow-sm'
          : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/60'
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-900">{resource.name}</span>
            <Badge variant={isSelected ? 'success' : 'neutral'} className="capitalize">
              {resource.sport_type}
            </Badge>
          </div>
          {resource.description && (
            <p className="text-xs text-slate-600">{resource.description}</p>
          )}
        </div>
        {isSelected && (
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-reserva-600 text-white">
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
          {resource.slot_duration_minutes} min slots
        </span>
        {resource.capacity !== null && (
          <span className="inline-flex items-center gap-1">
            <Users className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            Up to {resource.capacity} players
          </span>
        )}
      </div>
    </button>
  );
};
