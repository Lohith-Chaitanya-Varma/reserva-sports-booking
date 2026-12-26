import React from 'react';
import { Link } from 'react-router-dom';
import {
  BarChart3,
  CalendarClock,
  CalendarOff,
  Clock,
  DollarSign,
  Globe,
  Layers,
  MapPin,
  Power,
  Settings2,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardFooter } from '@/components/ui/Card';
import type { FacilityResponse } from '@/types/facility.types';

export interface OwnerFacilityCardProps {
  facility: FacilityResponse;
  onRequestToggleStatus: (facility: FacilityResponse) => void;
}

export const OwnerFacilityCard: React.FC<OwnerFacilityCardProps> = ({
  facility,
  onRequestToggleStatus,
}) => {
  const locationParts = [facility.city, facility.country].filter(Boolean).join(', ');

  return (
    <Card className="flex h-full flex-col transition-shadow hover:shadow-md">
      <CardContent className="flex-1 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="truncate text-lg font-bold tracking-tight text-slate-900">
                {facility.name}
              </h2>
              <Badge variant={facility.is_active ? 'success' : 'neutral'}>
                {facility.is_active ? 'Active' : 'Inactive'}
              </Badge>
            </div>
            <p className="font-mono text-xs text-slate-500">/{facility.slug}</p>
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {facility.sport_categories.map((sport) => (
            <Badge key={sport} variant="info" className="capitalize">
              {sport}
            </Badge>
          ))}
        </div>

        <p className="line-clamp-2 text-sm text-slate-600">
          {facility.description || 'No description provided yet.'}
        </p>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-500">
          {locationParts && (
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
              {locationParts}
            </span>
          )}
          <span className="inline-flex items-center gap-1">
            <Globe className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            {facility.timezone}
          </span>
          <span className="inline-flex items-center gap-1">
            <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            {facility.hold_duration_minutes}m hold
          </span>
        </div>

        <div className="flex flex-wrap gap-1.5 border-t border-slate-100 pt-3">
          <Link
            to={`/owner/facilities/${facility.id}/resources`}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <Layers className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            Resources
          </Link>
          <Link
            to={`/owner/facilities/${facility.id}/hours`}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <CalendarClock className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            Hours
          </Link>
          <Link
            to={`/owner/facilities/${facility.id}/blackouts`}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <CalendarOff className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            Blackouts
          </Link>
          <Link
            to={`/owner/facilities/${facility.id}/pricing`}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <DollarSign className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            Pricing
          </Link>
          <Link
            to={`/owner/facilities/${facility.id}/analytics`}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            <BarChart3 className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            Analytics
          </Link>
        </div>
      </CardContent>

      <CardFooter className="flex flex-wrap items-center justify-between gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => onRequestToggleStatus(facility)}
        >
          <Power className="h-3.5 w-3.5" aria-hidden="true" />
          {facility.is_active ? 'Deactivate' : 'Reactivate'}
        </Button>
        <Link
          to={`/owner/facilities/${facility.id}`}
          className="inline-flex items-center gap-1.5 rounded-lg bg-reserva-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-reserva-700"
        >
          <Settings2 className="h-3.5 w-3.5" aria-hidden="true" />
          Manage Facility
        </Link>
      </CardFooter>
    </Card>
  );
};
