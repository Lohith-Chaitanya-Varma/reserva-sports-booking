import React, { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  BarChart3,
  CalendarClock,
  CalendarOff,
  DollarSign,
  Layers,
  Power,
} from 'lucide-react';
import { FacilityForm } from '@/components/owner/FacilityForm';
import { FacilityStatusToggleModal } from '@/components/owner/FacilityStatusToggleModal';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import { Spinner } from '@/components/ui/Spinner';
import { useToast } from '@/components/ui/Toast';
import { useOwnerFacility, useUpdateFacility } from '@/hooks/useOwnerFacilities';
import type { FacilityFormValues } from '@/schemas/facility.schema';
import { formatDateTimeInZone } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

export const FacilityDetailManagePage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { showToast } = useToast();
  const [toggleModalOpen, setToggleModalOpen] = useState(false);

  const facilityQuery = useOwnerFacility(id);
  const updateMutation = useUpdateFacility();

  const facility = facilityQuery.data;

  const handleUpdate = async (values: FacilityFormValues) => {
    if (!id) return;
    const updated = await updateMutation.mutateAsync({
      facilityId: id,
      payload: values,
    });
    showToast(`Saved changes for "${updated.name}".`, 'success');
  };

  if (facilityQuery.isLoading) {
    return (
      <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3">
        <Spinner size="lg" label="Loading facility details..." />
        <p className="text-sm text-slate-600">Loading facility details...</p>
      </div>
    );
  }

  if (facilityQuery.error || !facility) {
    const parsed = facilityQuery.error ? parseApiError(facilityQuery.error) : null;
    return (
      <div className="space-y-4">
        <Link
          to="/owner/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to My Facilities
        </Link>
        <Alert variant="error" title="Could not load facility">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parsed?.message ?? 'Facility not found.'}</span>
            <Button variant="outline" size="sm" onClick={() => void facilityQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Breadcrumb & Header */}
      <div className="space-y-3">
        <Link
          to="/owner/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to My Facilities
        </Link>

        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
                {facility.name}
              </h1>
              <Badge variant={facility.is_active ? 'success' : 'neutral'}>
                {facility.is_active ? 'Active' : 'Inactive'}
              </Badge>
            </div>
            <p className="font-mono text-xs text-slate-500">
              Slug: /{facility.slug} &bull; Updated{' '}
              {formatDateTimeInZone(facility.updated_at, facility.timezone)}
            </p>
          </div>

          <Button
            type="button"
            variant={facility.is_active ? 'outline' : 'primary'}
            onClick={() => setToggleModalOpen(true)}
          >
            <Power className="h-4 w-4" aria-hidden="true" />
            {facility.is_active ? 'Deactivate Facility' : 'Reactivate Facility'}
          </Button>
        </div>
      </div>

      {/* Status Notice */}
      {!facility.is_active ? (
        <Alert variant="warning" title="This facility is currently inactive">
          Customers cannot view or book slots while the venue is inactive. Reactivating this
          facility will restore the venue only—child courts/resources remain inactive until
          reactivated individually in{' '}
          <Link
            to={`/owner/facilities/${facility.id}/resources`}
            className="font-semibold underline"
          >
            Resources
          </Link>
          .
        </Alert>
      ) : (
        <Alert variant="info">
          This facility is active and visible in the public catalog. Deactivating it will also
          deactivate all child resources while preserving existing resource definitions and
          historical bookings.
        </Alert>
      )}

      {/* Quick Links to Facility Sections */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <Link
          to={`/owner/facilities/${facility.id}/resources`}
          className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 text-sm font-semibold text-slate-800 shadow-sm transition hover:border-reserva-300 hover:bg-reserva-50/40"
        >
          <Layers className="h-4 w-4 text-reserva-600" aria-hidden="true" />
          Resources
        </Link>
        <Link
          to={`/owner/facilities/${facility.id}/hours`}
          className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 text-sm font-semibold text-slate-800 shadow-sm transition hover:border-reserva-300 hover:bg-reserva-50/40"
        >
          <CalendarClock className="h-4 w-4 text-reserva-600" aria-hidden="true" />
          Operating Hours
        </Link>
        <Link
          to={`/owner/facilities/${facility.id}/blackouts`}
          className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 text-sm font-semibold text-slate-800 shadow-sm transition hover:border-reserva-300 hover:bg-reserva-50/40"
        >
          <CalendarOff className="h-4 w-4 text-reserva-600" aria-hidden="true" />
          Blackout Dates
        </Link>
        <Link
          to={`/owner/facilities/${facility.id}/pricing`}
          className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 text-sm font-semibold text-slate-800 shadow-sm transition hover:border-reserva-300 hover:bg-reserva-50/40"
        >
          <DollarSign className="h-4 w-4 text-reserva-600" aria-hidden="true" />
          Pricing Rules
        </Link>
        <Link
          to={`/owner/facilities/${facility.id}/analytics`}
          className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 text-sm font-semibold text-slate-800 shadow-sm transition hover:border-reserva-300 hover:bg-reserva-50/40"
        >
          <BarChart3 className="h-4 w-4 text-reserva-600" aria-hidden="true" />
          Analytics
        </Link>
      </div>

      {/* Edit Facility Form */}
      <Card>
        <CardHeader>
          <h2 className="text-base font-semibold text-slate-900">Edit Facility Profile</h2>
        </CardHeader>
        <CardContent>
          <FacilityForm
            initialFacility={facility}
            onSubmit={handleUpdate}
            isSubmitting={updateMutation.isPending}
            submitError={updateMutation.error}
            submitLabel="Save Changes"
          />
        </CardContent>
      </Card>

      <FacilityStatusToggleModal
        facility={toggleModalOpen ? facility : null}
        onClose={() => setToggleModalOpen(false)}
      />
    </div>
  );
};
