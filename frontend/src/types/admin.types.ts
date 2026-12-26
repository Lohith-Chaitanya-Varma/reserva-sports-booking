import type { PaginatedResponse } from './api.types';
import type { UserResponse, UserRole } from './auth.types';
import type { FacilityResponse } from './facility.types';

export interface AdminUserListParams {
  role?: UserRole;
  is_active?: boolean;
  search?: string;
  page?: number;
  limit?: number;
}

export type AdminUserListResponse = PaginatedResponse<UserResponse>;

export interface AdminUserStatusUpdateRequest {
  is_active: boolean;
}

export interface AdminUserEraseResponse {
  user_id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  tokens_revoked_count: number;
  notes_scrubbed_count: number;
  cancellation_reasons_scrubbed_count: number;
  pseudonymized_at: string;
}

export interface AdminFacilityListParams {
  is_active?: boolean;
  page?: number;
  limit?: number;
}

export interface AdminFacilityResponse extends FacilityResponse {
  owner_email: string;
}

export type AdminFacilityListResponse = PaginatedResponse<AdminFacilityResponse>;
