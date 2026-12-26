import { apiClient } from './client';
import type {
  AdminFacilityListParams,
  AdminFacilityListResponse,
  AdminUserEraseResponse,
  AdminUserListParams,
  AdminUserListResponse,
  AdminUserStatusUpdateRequest,
} from '@/types/admin.types';
import type { UserResponse } from '@/types/auth.types';

export const adminApi = {
  async listUsers(params: AdminUserListParams = {}): Promise<AdminUserListResponse> {
    const cleanParams: Record<string, string | number | boolean> = {};
    if (params.role !== undefined) cleanParams.role = params.role;
    if (params.is_active !== undefined) cleanParams.is_active = params.is_active;
    if (params.search?.trim()) cleanParams.search = params.search.trim();
    if (params.page !== undefined) cleanParams.page = params.page;
    if (params.limit !== undefined) cleanParams.limit = params.limit;

    const response = await apiClient.get<AdminUserListResponse>('/admin/users', {
      params: cleanParams,
    });
    return response.data;
  },

  async updateUserStatus(
    userId: string,
    payload: AdminUserStatusUpdateRequest
  ): Promise<UserResponse> {
    const response = await apiClient.patch<UserResponse>(`/admin/users/${userId}`, payload);
    return response.data;
  },

  async eraseUser(userId: string): Promise<AdminUserEraseResponse> {
    const response = await apiClient.post<AdminUserEraseResponse>(`/admin/users/${userId}/erase`);
    return response.data;
  },

  async listFacilities(params: AdminFacilityListParams = {}): Promise<AdminFacilityListResponse> {
    const cleanParams: Record<string, number | boolean> = {};
    if (params.is_active !== undefined) cleanParams.is_active = params.is_active;
    if (params.page !== undefined) cleanParams.page = params.page;
    if (params.limit !== undefined) cleanParams.limit = params.limit;

    const response = await apiClient.get<AdminFacilityListResponse>('/admin/facilities', {
      params: cleanParams,
    });
    return response.data;
  },
};
