import React, { useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Power,
  Search,
  Trash2,
  Users,
} from 'lucide-react';
import { UserEraseModal } from '@/components/admin/UserEraseModal';
import { ConfirmActionModal } from '@/components/owner/ConfirmActionModal';
import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Card, CardContent } from '@/components/ui/Card';
import { useToast } from '@/components/ui/Toast';
import { useAdminUsers, useUpdateAdminUserStatus } from '@/hooks/useAdmin';
import { useAuth } from '@/hooks/useAuth';
import type { AdminUserListParams } from '@/types/admin.types';
import type { UserResponse, UserRole } from '@/types/auth.types';
import { formatDateTimeInZone, getUserTimeZone } from '@/utils/dateUtils';
import { parseApiError } from '@/utils/errorUtils';

const PAGE_LIMIT = 20;

export const AdminUsersPage: React.FC = () => {
  const { user: currentAdmin } = useAuth();
  const { showToast } = useToast();
  const localTz = getUserTimeZone();

  const [searchInput, setSearchInput] = useState('');
  const [appliedSearch, setAppliedSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<'all' | UserRole>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [page, setPage] = useState(1);

  const [statusTarget, setStatusTarget] = useState<UserResponse | null>(null);
  const [eraseTarget, setEraseTarget] = useState<UserResponse | null>(null);
  const statusLockRef = useRef(false);

  const queryParams: AdminUserListParams = {
    page,
    limit: PAGE_LIMIT,
    ...(roleFilter !== 'all' ? { role: roleFilter } : {}),
    ...(statusFilter === 'active'
      ? { is_active: true }
      : statusFilter === 'inactive'
      ? { is_active: false }
      : {}),
    ...(appliedSearch ? { search: appliedSearch } : {}),
  };

  const usersQuery = useAdminUsers(queryParams);
  const statusMutation = useUpdateAdminUserStatus();

  const users = usersQuery.data?.items ?? [];
  const total = usersQuery.data?.total ?? 0;
  const pages = usersQuery.data?.pages ?? 1;

  const hasActiveFilters =
    Boolean(appliedSearch) || roleFilter !== 'all' || statusFilter !== 'all';

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setAppliedSearch(searchInput.trim());
    setPage(1);
  };

  const handleClearFilters = () => {
    setSearchInput('');
    setAppliedSearch('');
    setRoleFilter('all');
    setStatusFilter('all');
    setPage(1);
  };

  const handleConfirmStatusChange = async () => {
    if (!statusTarget || statusLockRef.current || statusMutation.isPending) {
      return;
    }
    statusLockRef.current = true;
    const nextActive = !statusTarget.is_active;
    try {
      await statusMutation.mutateAsync({
        userId: statusTarget.id,
        payload: { is_active: nextActive },
      });
      showToast(
        nextActive
          ? `Activated account for ${statusTarget.email}.`
          : `Deactivated account for ${statusTarget.email} and revoked active sessions.`,
        nextActive ? 'success' : 'info'
      );
      statusMutation.reset();
      setStatusTarget(null);
    } catch {
      // Displayed inside ConfirmActionModal
    } finally {
      statusLockRef.current = false;
    }
  };

  const statusErrorMessage = statusMutation.error
    ? parseApiError(statusMutation.error).message
    : null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
            User Management
          </h1>
          <Badge variant="info">Platform Administration</Badge>
        </div>
        <p className="text-sm text-slate-600">
          Review registered accounts, toggle account active status, or execute irreversible PII
          pseudonymization.
        </p>
      </div>

      {/* Filters */}
      <Card>
        <CardContent className="p-4">
          <form
            onSubmit={handleSearchSubmit}
            className="flex flex-col gap-3 lg:flex-row lg:items-end"
          >
            <div className="flex-1 space-y-1">
              <label htmlFor="admin-user-search" className="block text-xs font-medium text-slate-600">
                Search name or email
              </label>
              <div className="relative">
                <Search
                  className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  id="admin-user-search"
                  type="search"
                  maxLength={100}
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Search by full name or email..."
                  className="w-full rounded-lg border border-slate-300 bg-white py-2 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:w-auto">
              <div className="space-y-1">
                <label htmlFor="admin-user-role-filter" className="block text-xs font-medium text-slate-600">
                  Role
                </label>
                <select
                  id="admin-user-role-filter"
                  value={roleFilter}
                  onChange={(e) => {
                    setRoleFilter(e.target.value as 'all' | UserRole);
                    setPage(1);
                  }}
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-reserva-500 focus:outline-none focus:ring-2 focus:ring-reserva-200"
                >
                  <option value="all">All roles</option>
                  <option value="customer">Customer</option>
                  <option value="owner">Owner</option>
                  <option value="admin">Admin</option>
                </select>
              </div>

              <div className="space-y-1">
                <label htmlFor="admin-user-status-filter" className="block text-xs font-medium text-slate-600">
                  Account status
                </label>
                <select
                  id="admin-user-status-filter"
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

            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" size="sm">
                Search
              </Button>
              {hasActiveFilters && (
                <Button type="button" variant="outline" size="sm" onClick={handleClearFilters}>
                  Clear
                </Button>
              )}
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Content */}
      {usersQuery.isLoading ? (
        <Card className="animate-pulse">
          <CardContent aria-label="Loading users list" className="space-y-3 p-6">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div key={idx} className="h-12 w-full rounded bg-slate-100" />
            ))}
          </CardContent>
        </Card>
      ) : usersQuery.error ? (
        <Alert variant="error" title="Could not load users">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <span>{parseApiError(usersQuery.error).message}</span>
            <Button variant="outline" size="sm" onClick={() => void usersQuery.refetch()}>
              Try again
            </Button>
          </div>
        </Alert>
      ) : users.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center space-y-3 py-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-600">
              <Users className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h2 className="text-base font-bold text-slate-900">No matching users found</h2>
              <p className="text-sm text-slate-600">
                {hasActiveFilters
                  ? 'Try adjusting or clearing your search, role, or status filters.'
                  : 'No user accounts have been registered on the platform yet.'}
              </p>
            </div>
            {hasActiveFilters && (
              <Button type="button" variant="outline" size="sm" onClick={handleClearFilters}>
                Reset filters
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
                      User
                    </th>
                    <th scope="col" className="px-5 py-3.5">
                      Role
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
                  {users.map((item) => {
                    const isSelf = currentAdmin?.id === item.id;
                    const disableSelfDeactivate = isSelf && item.is_active;

                    return (
                      <tr key={item.id} className="hover:bg-slate-50/70">
                        <td className="px-5 py-3.5">
                          <div className="space-y-0.5">
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-slate-900">{item.full_name}</span>
                              {isSelf && <Badge variant="info">You</Badge>}
                            </div>
                            <p className="text-xs text-slate-600">{item.email}</p>
                            <p className="font-mono text-[11px] text-slate-400">{item.id}</p>
                          </div>
                        </td>
                        <td className="px-5 py-3.5">
                          <Badge variant="neutral" className="capitalize">
                            {item.role}
                          </Badge>
                        </td>
                        <td className="px-5 py-3.5">
                          <Badge variant={item.is_active ? 'success' : 'neutral'}>
                            {item.is_active ? 'Active' : 'Inactive'}
                          </Badge>
                        </td>
                        <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">
                          {formatDateTimeInZone(item.created_at, localTz)}
                        </td>
                        <td className="px-5 py-3.5 text-right">
                          <div className="inline-flex flex-wrap items-center justify-end gap-2">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              disabled={disableSelfDeactivate}
                              title={
                                disableSelfDeactivate
                                  ? 'Administrators cannot deactivate their own active account.'
                                  : undefined
                              }
                              aria-label={`${item.is_active ? 'Deactivate' : 'Activate'} ${item.email}`}
                              onClick={() => {
                                statusMutation.reset();
                                setStatusTarget(item);
                              }}
                            >
                              <Power className="h-3.5 w-3.5" aria-hidden="true" />
                              {item.is_active ? 'Deactivate' : 'Activate'}
                            </Button>

                            <Button
                              type="button"
                              variant="danger"
                              size="sm"
                              disabled={isSelf}
                              title={
                                isSelf
                                  ? 'Administrators cannot erase their own account.'
                                  : undefined
                              }
                              aria-label={`Erase PII for ${item.email}`}
                              onClick={() => setEraseTarget(item)}
                            >
                              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              Erase PII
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
            {users.map((item) => {
              const isSelf = currentAdmin?.id === item.id;
              const disableSelfDeactivate = isSelf && item.is_active;

              return (
                <Card key={item.id}>
                  <CardContent className="space-y-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <p className="truncate font-semibold text-slate-900">{item.full_name}</p>
                          {isSelf && <Badge variant="info">You</Badge>}
                        </div>
                        <p className="truncate text-xs text-slate-600">{item.email}</p>
                        <p className="truncate font-mono text-[11px] text-slate-400">{item.id}</p>
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1">
                        <Badge variant={item.is_active ? 'success' : 'neutral'}>
                          {item.is_active ? 'Active' : 'Inactive'}
                        </Badge>
                        <Badge variant="neutral" className="capitalize">
                          {item.role}
                        </Badge>
                      </div>
                    </div>

                    <p className="text-xs text-slate-500">
                      Created: {formatDateTimeInZone(item.created_at, localTz)}
                    </p>

                    <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-3">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={disableSelfDeactivate}
                        onClick={() => {
                          statusMutation.reset();
                          setStatusTarget(item);
                        }}
                      >
                        <Power className="h-3.5 w-3.5" aria-hidden="true" />
                        {item.is_active ? 'Deactivate' : 'Activate'}
                      </Button>
                      <Button
                        type="button"
                        variant="danger"
                        size="sm"
                        disabled={isSelf}
                        onClick={() => setEraseTarget(item)}
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Erase PII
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
              <strong className="text-slate-900">{total.toLocaleString('en-US')}</strong> total users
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

      {/* Reversible Status Toggle Modal */}
      <ConfirmActionModal
        isOpen={Boolean(statusTarget)}
        onClose={() => {
          if (statusMutation.isPending) return;
          statusMutation.reset();
          setStatusTarget(null);
        }}
        onConfirm={handleConfirmStatusChange}
        title={statusTarget?.is_active ? 'Deactivate User Account' : 'Activate User Account'}
        description={
          statusTarget?.is_active
            ? `Deactivate "${statusTarget?.email ?? ''}"? The user will no longer be able to sign in until reactivated.`
            : `Reactivate "${statusTarget?.email ?? ''}" so they can sign in again?`
        }
        warningText={
          statusTarget?.is_active
            ? 'Deactivation revokes all active refresh tokens immediately while preserving user profile data and historical ledgers. Use Erase PII instead if irreversible pseudonymization is required.'
            : 'Reactivating an account restores sign-in access without modifying existing bookings or roles.'
        }
        confirmLabel={statusTarget?.is_active ? 'Deactivate Account' : 'Activate Account'}
        confirmVariant={statusTarget?.is_active ? 'danger' : 'primary'}
        isPending={statusMutation.isPending}
        errorMessage={statusErrorMessage}
      />

      {/* Irreversible PII Pseudonymization Modal */}
      <UserEraseModal
        user={eraseTarget}
        currentAdminId={currentAdmin?.id}
        onClose={() => setEraseTarget(null)}
      />
    </div>
  );
};
