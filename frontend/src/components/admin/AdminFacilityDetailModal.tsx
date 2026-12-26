import React from 'react';
import { Clock, Globe, Layers, Mail, MapPin, Phone } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Modal } from '@/components/ui/Modal';
import { Spinner } from '@/components/ui/Spinner';
import { useAdminFacilityDetail, useAdminFacilityResources } from '@/hooks/useAdmin';
import type { AdminFacilityResponse } from '@/types/admin.types';
import { formatDateTimeInZone } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

export interface AdminFacilityDetailModalProps {
  facilitySummary: AdminFacilityResponse | null;
  onClose: () => void;
}

export const AdminFacilityDetailModal: React.FC<AdminFacilityDetailModalProps> = ({
  facilitySummary,
  onClose,
}) => {
  const facilityId = facilitySummary?.id;
  const detailQuery = useAdminFacilityDetail(facilityId);
  const resourcesQuery = useAdminFacilityResources(facilityId);

  const facility = detailQuery.data ?? facilitySummary;
  const resources = resourcesQuery.data ?? [];

  return (
    <Modal
      isOpen={Boolean(facilitySummary)}
      onClose={onClose}
      title={facility ? `Inspect Venue: ${facility.name}` : 'Facility Details'}
      className="max-w-2xl"
    >
      {facilitySummary && (
        <div className="max-h-[75vh] space-y-5 overflow-y-auto pr-1 text-sm">
          {detailQuery.isLoading ? (
            <div className="flex items-center justify-center py-6">
              <Spinner size="md" label="Loading latest facility details..." />
            </div>
          ) : detailQuery.error ? (
            <Alert variant="error" title="Could not refresh facility details">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <span>{parseApiError(detailQuery.error).message}</span>
                <Button variant="outline" size="sm" onClick={() => void detailQuery.refetch()}>
                  Try again
                </Button>
              </div>
            </Alert>
          ) : null}

          {facility && (
            <>
              {/* Identity & Status */}
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-base font-bold text-slate-900">{facility.name}</h3>
                    <p className="font-mono text-xs text-slate-500">
                      /{facility.slug} &bull; ID: {facility.id}
                    </p>
                  </div>
                  <Badge variant={facility.is_active ? 'success' : 'neutral'}>
                    {facility.is_active ? 'Active' : 'Inactive'}
                  </Badge>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {facility.sport_categories.map((sport) => (
                    <Badge key={sport} variant="info" className="capitalize">
                      {sport}
                    </Badge>
                  ))}
                </div>

                {facility.description && (
                  <p className="text-xs leading-relaxed text-slate-600">{facility.description}</p>
                )}
              </div>

              {/* Owner & Venue Metadata */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-slate-200 p-3 space-y-1">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Owner Account
                  </p>
                  <p className="font-medium text-slate-900 break-all">
                    {facilitySummary.owner_email}
                  </p>
                  <p className="font-mono text-[11px] text-slate-400">
                    Owner ID: {facility.owner_id}
                  </p>
                </div>

                <div className="rounded-lg border border-slate-200 p-3 space-y-1 text-xs text-slate-600">
                  <p className="font-semibold uppercase tracking-wide text-slate-500">
                    Location &amp; Contact
                  </p>
                  <p className="flex items-start gap-1.5">
                    <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                    <span>
                      {[facility.address_line, facility.city, facility.country]
                        .filter(Boolean)
                        .join(', ') || 'No address listed'}
                    </span>
                  </p>
                  {facility.email && (
                    <p className="flex items-center gap-1.5">
                      <Mail className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                      <span>{facility.email}</span>
                    </p>
                  )}
                  {facility.phone && (
                    <p className="flex items-center gap-1.5">
                      <Phone className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                      <span>{facility.phone}</span>
                    </p>
                  )}
                </div>
              </div>

              {/* Scheduling & Timestamps */}
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 px-3.5 py-2.5 text-xs text-slate-600">
                <span className="inline-flex items-center gap-1.5">
                  <Globe className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                  Timezone: <strong className="text-slate-900">{facility.timezone}</strong>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                  Hold: <strong className="text-slate-900">{facility.hold_duration_minutes}m</strong>
                </span>
                <span>
                  Created: {formatDateTimeInZone(facility.created_at, facility.timezone)}
                </span>
              </div>

              {/* Courts / Resources */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <h4 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    <Layers className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    Venue Resources ({resources.length})
                  </h4>
                </div>

                {resourcesQuery.isLoading ? (
                  <div className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-4 text-center text-xs text-slate-500">
                    Loading facility resources...
                  </div>
                ) : resourcesQuery.error ? (
                  <Alert variant="error" title="Could not load facility resources">
                    <div className="flex items-center justify-between gap-2">
                      <span>{parseApiError(resourcesQuery.error).message}</span>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => void resourcesQuery.refetch()}
                      >
                        Retry
                      </Button>
                    </div>
                  </Alert>
                ) : resources.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-200 px-3 py-4 text-center text-xs text-slate-500">
                    No courts or resources registered for this facility yet.
                  </div>
                ) : (
                  <div className="divide-y divide-slate-100 rounded-lg border border-slate-200">
                    {resources.map((res) => (
                      <div
                        key={res.id}
                        className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs"
                      >
                        <div>
                          <p className="font-semibold text-slate-900">{res.name}</p>
                          <p className="text-slate-500 capitalize">
                            {res.sport_type} &bull; {res.slot_duration_minutes}m slot
                            {res.capacity ? ` • Capacity ${res.capacity}` : ''}
                          </p>
                        </div>
                        <Badge variant={res.is_active ? 'success' : 'neutral'}>
                          {res.is_active ? 'Active' : 'Inactive'}
                        </Badge>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          <div className="flex justify-end border-t border-slate-100 pt-3">
            <Button type="button" variant="outline" size="sm" onClick={onClose}>
              Close
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
};
