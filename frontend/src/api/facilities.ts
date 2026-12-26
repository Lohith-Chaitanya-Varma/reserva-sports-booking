import { apiClient } from './client';
import type {
  BlackoutDateCreateRequest,
  BlackoutDateResponse,
  FacilityCreateRequest,
  FacilityListParams,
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

export const facilitiesApi = {
  async listFacilities(params: FacilityListParams = {}): Promise<FacilityListResponse> {
    const cleanParams: Record<string, string | number> = {};
    if (params.sport?.trim()) cleanParams.sport = params.sport.trim();
    if (params.city?.trim()) cleanParams.city = params.city.trim();
    if (params.page !== undefined) cleanParams.page = params.page;
    if (params.limit !== undefined) cleanParams.limit = params.limit;

    const response = await apiClient.get<FacilityListResponse>('/facilities', {
      params: cleanParams,
    });
    return response.data;
  },

  async getFacility(facilityId: string): Promise<FacilityResponse> {
    const response = await apiClient.get<FacilityResponse>(`/facilities/${facilityId}`);
    return response.data;
  },

  async listFacilityResources(facilityId: string): Promise<ResourceResponse[]> {
    const response = await apiClient.get<ResourceResponse[]>(`/facilities/${facilityId}/resources`);
    return response.data;
  },

  async getFacilityHours(facilityId: string): Promise<OperatingHoursResponse[]> {
    const response = await apiClient.get<OperatingHoursResponse[]>(`/facilities/${facilityId}/hours`);
    return response.data;
  },

  async getFacilityBlackouts(facilityId: string): Promise<BlackoutDateResponse[]> {
    const response = await apiClient.get<BlackoutDateResponse[]>(`/facilities/${facilityId}/blackouts`);
    return response.data;
  },

  // Owner Management APIs

  async listOwnerFacilities(params: OwnerFacilityListParams = {}): Promise<FacilityListResponse> {
    const cleanParams: Record<string, string | number | boolean> = {};
    if (params.is_active !== undefined) cleanParams.is_active = params.is_active;
    if (params.page !== undefined) cleanParams.page = params.page;
    if (params.limit !== undefined) cleanParams.limit = params.limit;

    const response = await apiClient.get<FacilityListResponse>('/facilities/mine', {
      params: cleanParams,
    });
    return response.data;
  },

  async getOwnerFacility(facilityId: string): Promise<FacilityResponse> {
    const response = await apiClient.get<FacilityResponse>(`/facilities/${facilityId}/manage`);
    return response.data;
  },

  async createFacility(payload: FacilityCreateRequest): Promise<FacilityResponse> {
    const response = await apiClient.post<FacilityResponse>('/facilities', payload);
    return response.data;
  },

  async updateFacility(facilityId: string, payload: FacilityUpdateRequest): Promise<FacilityResponse> {
    const response = await apiClient.patch<FacilityResponse>(`/facilities/${facilityId}`, payload);
    return response.data;
  },

  async activateFacility(facilityId: string): Promise<FacilityResponse> {
    const response = await apiClient.post<FacilityResponse>(`/facilities/${facilityId}/activate`);
    return response.data;
  },

  async deactivateFacility(facilityId: string): Promise<void> {
    await apiClient.delete(`/facilities/${facilityId}`);
  },

  async listOwnerFacilityResources(
    facilityId: string,
    params: OwnerResourceListParams = {}
  ): Promise<ResourceResponse[]> {
    const cleanParams: Record<string, boolean> = {};
    if (params.is_active !== undefined) cleanParams.is_active = params.is_active;

    const response = await apiClient.get<ResourceResponse[]>(
      `/facilities/${facilityId}/resources/manage`,
      { params: cleanParams }
    );
    return response.data;
  },

  async createResource(
    facilityId: string,
    payload: ResourceCreateRequest
  ): Promise<ResourceResponse> {
    const response = await apiClient.post<ResourceResponse>(
      `/facilities/${facilityId}/resources`,
      payload
    );
    return response.data;
  },

  async updateResource(
    facilityId: string,
    resourceId: string,
    payload: ResourceUpdateRequest
  ): Promise<ResourceResponse> {
    const response = await apiClient.patch<ResourceResponse>(
      `/facilities/${facilityId}/resources/${resourceId}`,
      payload
    );
    return response.data;
  },

  async activateResource(facilityId: string, resourceId: string): Promise<ResourceResponse> {
    const response = await apiClient.post<ResourceResponse>(
      `/facilities/${facilityId}/resources/${resourceId}/activate`
    );
    return response.data;
  },

  async deactivateResource(facilityId: string, resourceId: string): Promise<void> {
    await apiClient.delete(`/facilities/${facilityId}/resources/${resourceId}`);
  },

  async getOwnerFacilityHours(facilityId: string): Promise<OperatingHoursResponse[]> {
    const response = await apiClient.get<OperatingHoursResponse[]>(
      `/facilities/${facilityId}/hours/manage`
    );
    return response.data;
  },

  async setFacilityHours(
    facilityId: string,
    payload: OperatingHoursUpdateRequest
  ): Promise<OperatingHoursResponse[]> {
    const response = await apiClient.put<OperatingHoursResponse[]>(
      `/facilities/${facilityId}/hours`,
      payload
    );
    return response.data;
  },

  async getOwnerFacilityBlackouts(facilityId: string): Promise<BlackoutDateResponse[]> {
    const response = await apiClient.get<BlackoutDateResponse[]>(
      `/facilities/${facilityId}/blackouts/manage`
    );
    return response.data;
  },

  async createBlackoutDate(
    facilityId: string,
    payload: BlackoutDateCreateRequest
  ): Promise<BlackoutDateResponse> {
    const response = await apiClient.post<BlackoutDateResponse>(
      `/facilities/${facilityId}/blackouts`,
      payload
    );
    return response.data;
  },

  async deleteBlackoutDate(facilityId: string, blackoutId: string): Promise<void> {
    await apiClient.delete(`/facilities/${facilityId}/blackouts/${blackoutId}`);
  },
};
