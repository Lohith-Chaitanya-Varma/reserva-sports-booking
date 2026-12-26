import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { adminApi } from '@/api/admin';
import { facilitiesApi } from '@/api/facilities';
import { analyticsKeys } from '@/hooks/useAnalytics';
import { facilityKeys } from '@/hooks/useFacilities';
import { ownerFacilityKeys } from '@/hooks/useOwnerFacilities';
import type {
  AdminFacilityListParams,
  AdminFacilityListResponse,
  AdminUserEraseResponse,
  AdminUserListParams,
  AdminUserListResponse,
  AdminUserStatusUpdateRequest,
} from '@/types/admin.types';
import type { UserResponse } from '@/types/auth.types';
import type { FacilityResponse, ResourceResponse } from '@/types/facility.types';

export const adminKeys = {
  all: ['admin'] as const,
  users: () => [...adminKeys.all, 'users'] as const,
  usersList: (params: AdminUserListParams) => [...adminKeys.users(), 'list', params] as const,
  facilities: () => [...adminKeys.all, 'facilities'] as const,
  facilitiesList: (params: AdminFacilityListParams) =>
    [...adminKeys.facilities(), 'list', params] as const,
  facilityDetail: (facilityId: string) =>
    [...adminKeys.facilities(), 'detail', facilityId] as const,
  facilityResources: (facilityId: string) =>
    [...adminKeys.facilities(), 'resources', facilityId] as const,
};

export function useAdminUsers(params: AdminUserListParams = {}) {
  return useQuery<AdminUserListResponse>({
    queryKey: adminKeys.usersList(params),
    queryFn: () => adminApi.listUsers(params),
    placeholderData: (prev) => prev,
  });
}

export function useUpdateAdminUserStatus() {
  const queryClient = useQueryClient();

  return useMutation<
    UserResponse,
    unknown,
    { userId: string; payload: AdminUserStatusUpdateRequest }
  >({
    mutationFn: ({ userId, payload }) => adminApi.updateUserStatus(userId, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminKeys.users() });
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.admin() });
    },
  });
}

export function useEraseAdminUser() {
  const queryClient = useQueryClient();

  return useMutation<AdminUserEraseResponse, unknown, string>({
    mutationFn: (userId) => adminApi.eraseUser(userId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: adminKeys.users() });
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.admin() });
    },
  });
}

export function useAdminFacilities(params: AdminFacilityListParams = {}) {
  return useQuery<AdminFacilityListResponse>({
    queryKey: adminKeys.facilitiesList(params),
    queryFn: () => adminApi.listFacilities(params),
    placeholderData: (prev) => prev,
  });
}

export function useAdminFacilityDetail(facilityId?: string) {
  return useQuery<FacilityResponse>({
    queryKey: adminKeys.facilityDetail(facilityId ?? ''),
    queryFn: () => facilitiesApi.getOwnerFacility(facilityId!),
    enabled: Boolean(facilityId),
  });
}

export function useAdminFacilityResources(facilityId?: string) {
  return useQuery<ResourceResponse[]>({
    queryKey: adminKeys.facilityResources(facilityId ?? ''),
    queryFn: () => facilitiesApi.listOwnerFacilityResources(facilityId!, {}),
    enabled: Boolean(facilityId),
  });
}

function invalidateFacilityGovernanceCaches(
  queryClient: ReturnType<typeof useQueryClient>,
  facilityId: string
) {
  void queryClient.invalidateQueries({ queryKey: adminKeys.facilities() });
  void queryClient.invalidateQueries({ queryKey: adminKeys.facilityDetail(facilityId) });
  void queryClient.invalidateQueries({ queryKey: analyticsKeys.admin() });
  void queryClient.invalidateQueries({ queryKey: facilityKeys.all });
  void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.all });
}

export function useAdminActivateFacility() {
  const queryClient = useQueryClient();

  return useMutation<FacilityResponse, unknown, string>({
    mutationFn: (facilityId) => facilitiesApi.activateFacility(facilityId),
    onSuccess: (_updated, facilityId) => {
      invalidateFacilityGovernanceCaches(queryClient, facilityId);
    },
  });
}

export function useAdminDeactivateFacility() {
  const queryClient = useQueryClient();

  return useMutation<void, unknown, string>({
    mutationFn: (facilityId) => facilitiesApi.deactivateFacility(facilityId),
    onSuccess: (_void, facilityId) => {
      invalidateFacilityGovernanceCaches(queryClient, facilityId);
    },
  });
}
