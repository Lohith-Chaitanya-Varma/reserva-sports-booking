import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { facilitiesApi } from '@/api/facilities';
import { analyticsKeys } from '@/hooks/useAnalytics';
import { availabilityKeys } from '@/hooks/useAvailability';
import { facilityKeys } from '@/hooks/useFacilities';
import type {
  BlackoutDateCreateRequest,
  BlackoutDateResponse,
  FacilityCreateRequest,
  FacilityListResponse,
  FacilityResponse,
  FacilityUpdateRequest,
  OperatingHoursResponse,
  OperatingHoursUpdateRequest,
  OwnerFacilityListParams,
  OwnerResourceListParams,
  ResourceCreateRequest,
  ResourceResponse,
  ResourceUpdateRequest,
} from '@/types/facility.types';

export const ownerFacilityKeys = {
  all: ['owner-facilities'] as const,
  lists: () => [...ownerFacilityKeys.all, 'list'] as const,
  list: (params: OwnerFacilityListParams) => [...ownerFacilityKeys.lists(), params] as const,
  details: () => [...ownerFacilityKeys.all, 'detail'] as const,
  detail: (facilityId: string) => [...ownerFacilityKeys.details(), facilityId] as const,
  resources: (facilityId: string, params?: OwnerResourceListParams) =>
    params === undefined
      ? ([...ownerFacilityKeys.detail(facilityId), 'resources'] as const)
      : ([...ownerFacilityKeys.detail(facilityId), 'resources', params] as const),
  hours: (facilityId: string) => [...ownerFacilityKeys.detail(facilityId), 'hours'] as const,
  blackouts: (facilityId: string) => [...ownerFacilityKeys.detail(facilityId), 'blackouts'] as const,
};

export function useOwnerFacilities(
  params: OwnerFacilityListParams = {},
  options?: { enabled?: boolean }
) {
  return useQuery<FacilityListResponse>({
    queryKey: ownerFacilityKeys.list(params),
    queryFn: () => facilitiesApi.listOwnerFacilities(params),
    placeholderData: (prev) => prev,
    enabled: options?.enabled ?? true,
  });
}

export function useOwnerFacility(facilityId?: string) {
  return useQuery<FacilityResponse>({
    queryKey: ownerFacilityKeys.detail(facilityId ?? ''),
    queryFn: () => facilitiesApi.getOwnerFacility(facilityId!),
    enabled: Boolean(facilityId),
  });
}

export function useOwnerFacilityResources(
  facilityId?: string,
  params: OwnerResourceListParams = {}
) {
  return useQuery<ResourceResponse[]>({
    queryKey: ownerFacilityKeys.resources(facilityId ?? '', params),
    queryFn: () => facilitiesApi.listOwnerFacilityResources(facilityId!, params),
    enabled: Boolean(facilityId),
  });
}

export function useOwnerFacilityHours(facilityId?: string) {
  return useQuery<OperatingHoursResponse[]>({
    queryKey: ownerFacilityKeys.hours(facilityId ?? ''),
    queryFn: () => facilitiesApi.getOwnerFacilityHours(facilityId!),
    enabled: Boolean(facilityId),
  });
}

export function useOwnerFacilityBlackouts(facilityId?: string) {
  return useQuery<BlackoutDateResponse[]>({
    queryKey: ownerFacilityKeys.blackouts(facilityId ?? ''),
    queryFn: () => facilitiesApi.getOwnerFacilityBlackouts(facilityId!),
    enabled: Boolean(facilityId),
  });
}

export function useCreateFacility() {
  const queryClient = useQueryClient();

  return useMutation<FacilityResponse, Error, FacilityCreateRequest>({
    mutationFn: (payload) => facilitiesApi.createFacility(payload),
    onSuccess: (facility) => {
      queryClient.setQueryData(ownerFacilityKeys.detail(facility.id), facility);
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.lists() });
    },
  });
}

export interface UpdateFacilityVariables {
  facilityId: string;
  payload: FacilityUpdateRequest;
}

export function useUpdateFacility() {
  const queryClient = useQueryClient();

  return useMutation<FacilityResponse, Error, UpdateFacilityVariables>({
    mutationFn: ({ facilityId, payload }) => facilitiesApi.updateFacility(facilityId, payload),
    onSuccess: (facility, variables) => {
      queryClient.setQueryData(ownerFacilityKeys.detail(facility.id), facility);
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.lists() });
      if (variables.payload.is_active !== undefined) {
        void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.resources(facility.id) });
      }
      void queryClient.invalidateQueries({ queryKey: facilityKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.detail(facility.id) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}

export function useActivateFacility() {
  const queryClient = useQueryClient();

  return useMutation<FacilityResponse, Error, string>({
    mutationFn: (facilityId) => facilitiesApi.activateFacility(facilityId),
    onSuccess: (facility) => {
      queryClient.setQueryData(ownerFacilityKeys.detail(facility.id), facility);
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.detail(facility.id) });
    },
  });
}

export function useDeactivateFacility() {
  const queryClient = useQueryClient();

  return useMutation<void, Error, string>({
    mutationFn: (facilityId) => facilitiesApi.deactivateFacility(facilityId),
    onSuccess: (_void, facilityId) => {
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.detail(facilityId) });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.lists() });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.detail(facilityId) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}

export interface CreateResourceVariables {
  facilityId: string;
  payload: ResourceCreateRequest;
}

export function useCreateResource() {
  const queryClient = useQueryClient();

  return useMutation<ResourceResponse, Error, CreateResourceVariables>({
    mutationFn: ({ facilityId, payload }) => facilitiesApi.createResource(facilityId, payload),
    onSuccess: (_resource, { facilityId }) => {
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.resources(facilityId) });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.resources(facilityId) });
    },
  });
}

export interface UpdateResourceVariables {
  facilityId: string;
  resourceId: string;
  payload: ResourceUpdateRequest;
}

export function useUpdateResource() {
  const queryClient = useQueryClient();

  return useMutation<ResourceResponse, Error, UpdateResourceVariables>({
    mutationFn: ({ facilityId, resourceId, payload }) =>
      facilitiesApi.updateResource(facilityId, resourceId, payload),
    onSuccess: (_resource, { facilityId, resourceId }) => {
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.resources(facilityId) });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.resources(facilityId) });
      void queryClient.invalidateQueries({ queryKey: [...availabilityKeys.all, resourceId] });
    },
  });
}

export interface ResourceActionVariables {
  facilityId: string;
  resourceId: string;
}

export function useActivateResource() {
  const queryClient = useQueryClient();

  return useMutation<ResourceResponse, Error, ResourceActionVariables>({
    mutationFn: ({ facilityId, resourceId }) =>
      facilitiesApi.activateResource(facilityId, resourceId),
    onSuccess: (_resource, { facilityId, resourceId }) => {
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.resources(facilityId) });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.resources(facilityId) });
      void queryClient.invalidateQueries({ queryKey: [...availabilityKeys.all, resourceId] });
    },
  });
}

export function useDeactivateResource() {
  const queryClient = useQueryClient();

  return useMutation<void, Error, ResourceActionVariables>({
    mutationFn: ({ facilityId, resourceId }) =>
      facilitiesApi.deactivateResource(facilityId, resourceId),
    onSuccess: (_void, { facilityId, resourceId }) => {
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.resources(facilityId) });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.resources(facilityId) });
      void queryClient.invalidateQueries({ queryKey: [...availabilityKeys.all, resourceId] });
    },
  });
}

export interface SetFacilityHoursVariables {
  facilityId: string;
  payload: OperatingHoursUpdateRequest;
}

export function useSetFacilityHours() {
  const queryClient = useQueryClient();

  return useMutation<OperatingHoursResponse[], Error, SetFacilityHoursVariables>({
    mutationFn: ({ facilityId, payload }) => facilitiesApi.setFacilityHours(facilityId, payload),
    onSuccess: (hours, { facilityId }) => {
      queryClient.setQueryData(ownerFacilityKeys.hours(facilityId), hours);
      void queryClient.invalidateQueries({ queryKey: facilityKeys.hours(facilityId) });
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.overview(facilityId) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}

export interface CreateBlackoutDateVariables {
  facilityId: string;
  payload: BlackoutDateCreateRequest;
}

export function useCreateBlackoutDate() {
  const queryClient = useQueryClient();

  return useMutation<BlackoutDateResponse, Error, CreateBlackoutDateVariables>({
    mutationFn: ({ facilityId, payload }) => facilitiesApi.createBlackoutDate(facilityId, payload),
    onSuccess: (_blackout, { facilityId }) => {
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.blackouts(facilityId) });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.blackouts(facilityId) });
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.overview(facilityId) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}

export interface DeleteBlackoutDateVariables {
  facilityId: string;
  blackoutId: string;
}

export function useDeleteBlackoutDate() {
  const queryClient = useQueryClient();

  return useMutation<void, Error, DeleteBlackoutDateVariables>({
    mutationFn: ({ facilityId, blackoutId }) =>
      facilitiesApi.deleteBlackoutDate(facilityId, blackoutId),
    onSuccess: (_void, { facilityId }) => {
      void queryClient.invalidateQueries({ queryKey: ownerFacilityKeys.blackouts(facilityId) });
      void queryClient.invalidateQueries({ queryKey: facilityKeys.blackouts(facilityId) });
      void queryClient.invalidateQueries({ queryKey: analyticsKeys.overview(facilityId) });
      void queryClient.invalidateQueries({ queryKey: availabilityKeys.all });
    },
  });
}
