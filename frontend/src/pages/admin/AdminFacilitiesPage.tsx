import React, { useRef, useState } from 'react';
import {
  Building2,
  ChevronLeft,
  ChevronRight,
  Eye,
  Power,
} from 'lucide-react';
import { AdminFacilityDetailModal } from '@/components/admin/AdminFacilityDetailModal';
import { ConfirmActionModal } from '@/components/owner/ConfirmActionModal';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { useToast } from '@/components/ui/Toast';
import {
  useAdminActivateFacility,
  useAdminDeactivateFacility,
  useAdminFacilities,
} from '@/hooks/useAdmin';
import type { AdminFacilityListParams, AdminFacilityResponse } from '@/types/admin.types';
import { formatDateTimeInZone, getUserTimeZone } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

const PAGE_LIMIT = 20;

export const AdminFacilitiesPage: React.FC = () => {
  const { showToast } = useToast();
  const localTz = getUserTimeZone();

  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [page, setPage] = useState(1);

  const [inspectTarget, setInspectTarget] = useState<AdminFacilityResponse | null>(null);
  const [toggleTarget, setToggleTarget] = useState<AdminFacilityResponse | null>(null);
  const toggleLockRef = useRef(false);

  const queryParams: AdminFacilityListParams = {
    page,
    limit: PAGE_LIMIT,
    ...(statusFilter === 'active'
      ? { is_active: true }
      : statusFilter === 'inactive'
      ? { is_active: false }
      : {}),
  };

  const facilitiesQuery = useAdminFacilities(queryParams);
  const activateMutation = useAdminActivateFacility();
  const deactivateMutation = useAdminDeactivateFacility();

  const facilities = facilitiesQuery.data?.items ?? [];
  const total = facilitiesQuery.data?.total ?? 0;
  const pages = facilitiesQuery.data?.pages ?? 1;

  const isDeactivating = Boolean(toggleTarget?.is_active);
  const activeMutation = isDeactivating ? deactivateMutation : activateMutation;
  const toggleErrorMessage = activeMutation.error
    ? parseApiError(activeMutation.error).message
    : null;

  const handleConfirmToggle = async () => {
    if (!toggleTarget || toggleLockRef.current || activeMutation.isPending) {
      return;
    }

    toggleLockRef.current = true;
    try {
      if (toggleTarget.is_active) {
        await deactivateMutation.mutateAsync(toggleTarget.id);
        showToast(
          `Deactivated "${toggleTarget.name}" and its child resources.`,
          'info'
        );
      } else {
        await activateMutation.mutateAsync(toggleTarget.id);
        showToast(
          `Reactivated "${toggleTarget.name}". Child resources remain inactive until reactivated individually.`,
          'success'
        );
      }
      activateMutation.reset();
      deactivateMutation.reset();
      setToggleTarget(null);
    } catch {
      // Displayed inside ConfirmActionModal
    } finally {
      toggleLockRef.current = false;
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
              Facility Governance
            </h1>
            <Badge variant="info">Cross-Tenant Oversight</Badge>
          </div>
          <p className="text-sm text-slate-600">
            Audit registered venues across all facility owners, inspect resource configurations, and
            manage platform active status.
          </p>
        </div>

        <div className="w-full space-y-1 sm:w-48">
          <label
            htmlFor="admin-facility-status-filter"
            className="block text-xs font-medium text-slate-600"
          >
            Status filter
          </label>
          <select
            id="admin-facility-status-filter"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as 'all' | 'active' | 'inactive');
              setPage(1);
            }}
            className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200"
          >
            <option value="all">All statuses</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </div>
      </div>

      {/* Content */}
      {facilitiesQuery.isLoading ? (
        <Card className="animate-pulse">
          <CardContent aria-label="Loading facilities list" className="space-y-3 p-6">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div key={idx} className="h-12 w-full rounded bg-slate-100" />
            ))}
          </CardContent>
        </Card>
      ) : facilitiesQuery.error ? (
        <Alert variant="error" title="Could not load facilities">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(facilitiesQuery.error).message}</span>
            <Button variant="outline" size="sm" onClick={() => void facilitiesQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      ) : facilities.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center space-y-3 py-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-600">
              <Building2 className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h2 className="text-base font-bold text-slate-900">No facilities found</h2>
              <p className="text-sm text-slate-600">
                {statusFilter !== 'all'
                  ? 'No venues match the selected status filter.'
                  : 'No facilities have been registered on the platform yet.'}
              </p>
            </div>
            {statusFilter !== 'all' && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setStatusFilter('all');
                  setPage(1);
                }}
              >
                Show all statuses
              </Button>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-4">
          {/* Desktop Table */}
          <Card className="hidden overflow-hidden md:block">
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <tr>
                    <th scope="col" className="px-5 py-3.5">
                      Facility
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Owner
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Location
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Status
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Created
                    </th>
                    <th scope="col" className="px-5 py-3.5 text-right">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white">
                  {facilities.map((fac) => {
                    const location = [fac.city, fac.country].filter(Boolean).join(', ') || '—';
                    return (
                      <tr key={fac.id} className="hover:bg-slate-50/70">
                        <td className="px-5 py-3.5">
                          <div className="space-y-0.5">
                            <p className="font-semibold text-slate-900">{fac.name}</p>
                            <p className="font-mono text-[11px] text-slate-500">
                              /{fac.slug} &bull; {fac.id}
                            </p>
                          </div>
                        </td>
                        <td className="px-5 py-3.5">
                          <div className="space-y-0.5">
                            <p className="text-xs font-medium text-slate-800">{fac.owner_email}</p>
                            <p className="font-mono text-[11px] text-slate-400">{fac.owner_id}</p>
                          </div>
                        </td>
                        <td className="px-5 py-3.5 text-xs text-slate-600">{location}</td>
                        <td className="px-5 py-3.5">
                          <Badge variant={fac.is_active ? 'success' : 'neutral'}>
                            {fac.is_active ? 'Active' : 'Inactive'}
                          </Badge>
                        </td>
                        <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">
                          {formatDateTimeInZone(fac.created_at, localTz)}
                        </td>
                        <td className="px-5 py-3.5 text-right">
                          <div className="inline-flex flex-wrap items-center justify-end gap-2">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              aria-label={`Inspect ${fac.name}`}
                              onClick={() => setInspectTarget(fac)}
                            >
                              <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                              Inspect
                            </Button>
                            <Button
                              type="button"
                              variant={fac.is_active ? 'danger' : 'primary'}
                              size="sm"
                              aria-label={`${fac.is_active ? 'Deactivate' : 'Activate'} ${fac.name}`}
                              onClick={() => {
                                activateMutation.reset();
                                deactivateMutation.reset();
                                setToggleTarget(fac);
                              }}
                            >
                              <Power className="h-3.5 w-3.5" aria-hidden="true" />
                              {fac.is_active ? 'Deactivate' : 'Activate'}
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          {/* Mobile Card List */}
          <div className="space-y-3 md:hidden">
            {facilities.map((fac) => {
              const location = [fac.city, fac.country].filter(Boolean).join(', ') || '—';
              return (
                <Card key={fac.id}>
                  <CardContent className="space-y-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-slate-900">{fac.name}</p>
                        <p className="truncate font-mono text-[11px] text-slate-500">
                          /{fac.slug}
                        </p>
                      </div>
                      <Badge variant={fac.is_active ? 'success' : 'neutral'}>
                        {fac.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                    </div>

                    <div className="space-y-1 text-xs text-slate-600">
                      <p>Owner: {fac.owner_email}</p>
                      <p>Location: {location}</p>
                      <p>Created: {formatDateTimeInZone(fac.created_at, localTz)}</p>
                    </div>

                    <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-3">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setInspectTarget(fac)}
                      >
                        <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                        Inspect
                      </Button>
                      <Button
                        type="button"
                        variant={fac.is_active ? 'danger' : 'primary'}
                        size="sm"
                        onClick={() => {
                          activateMutation.reset();
                          deactivateMutation.reset();
                          setToggleTarget(fac);
                        }}
                      >
                        <Power className="h-3.5 w-3.5" aria-hidden="true" />
                        {fac.is_active ? 'Deactivate' : 'Activate'}
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              );
            })}
          </div>

          {/* Pagination */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600">
            <span>
              Page <strong className="text-slate-900">{page}</strong> of{' '}
              <strong className="text-slate-900">{pages}</strong> &bull;{' '}
              <strong className="text-slate-900">{total.toLocaleString('en-US')}</strong> total
              facilities
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                Previous
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={page >= pages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Facility Inspection Modal */}
      <AdminFacilityDetailModal
        facilitySummary={inspectTarget}
        onClose={() => setInspectTarget(null)}
      />

      {/* Activation / Deactivation Confirmation Modal */}
      <ConfirmActionModal
        isOpen={Boolean(toggleTarget)}
        onClose={() => {
          if (activeMutation.isPending) return;
          activateMutation.reset();
          deactivateMutation.reset();
          setToggleTarget(null);
        }}
        onConfirm={handleConfirmToggle}
        title={isDeactivating ? 'Deactivate Facility' : 'Activate Facility'}
        description={
          isDeactivating
            ? `Are you sure you want to deactivate "${toggleTarget?.name ?? ''}" (${toggleTarget?.owner_email ?? ''})? It will be removed from public catalog discovery.`
            : `Reactivate "${toggleTarget?.name ?? ''}" (${toggleTarget?.owner_email ?? ''}) so it becomes eligible for public discovery again?`
        }
        warningText={
          isDeactivating
            ? 'Deactivating a facility cascades deactivation to all of its child courts/resources while preserving resource definitions and historical bookings.'
            : 'Reactivating a facility restores only the venue itself; child courts/resources remain inactive until reactivated individually.'
        }
        confirmLabel={isDeactivating ? 'Confirm Deactivation' : 'Confirm Activation'}
        confirmVariant={isDeactivating ? 'danger' : 'primary'}
        isPending={activeMutation.isPending}
        errorMessage={toggleErrorMessage}
      />
    </div>
  );
};
