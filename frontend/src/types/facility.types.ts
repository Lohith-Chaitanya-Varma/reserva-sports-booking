import type { PaginatedResponse } from './api.types';

export interface FacilityResponse {
  id: string;
  owner_id: string;
  name: string;
  slug: string;
  description: string | null;
  sport_categories: string[];
  address_line: string | null;
  city: string | null;
  country: string | null;
  phone: string | null;
  email: string | null;
  timezone: string;
  hold_duration_minutes: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export type FacilityListResponse = PaginatedResponse<FacilityResponse>;

export interface FacilityListParams {
  sport?: string;
  city?: string;
  page?: number;
  limit?: number;
}

export interface OwnerFacilityListParams {
  is_active?: boolean;
  page?: number;
  limit?: number;
}

export interface FacilityCreateRequest {
  name: string;
  description?: string | null;
  sport_categories: string[];
  address_line?: string | null;
  city?: string | null;
  country?: string | null;
  phone?: string | null;
  email?: string | null;
  timezone: string;
  hold_duration_minutes: number;
}

export interface FacilityUpdateRequest {
  name?: string;
  description?: string | null;
  sport_categories?: string[];
  address_line?: string | null;
  city?: string | null;
  country?: string | null;
  phone?: string | null;
  email?: string | null;
  timezone?: string;
  hold_duration_minutes?: number;
  is_active?: boolean;
}

export interface ResourceResponse {
  id: string;
  facility_id: string;
  name: string;
  sport_type: string;
  description: string | null;
  capacity: number | null;
  slot_duration_minutes: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface OwnerResourceListParams {
  is_active?: boolean;
}

export interface ResourceCreateRequest {
  name: string;
  sport_type: string;
  description?: string | null;
  capacity?: number | null;
  slot_duration_minutes: number;
}

export interface ResourceUpdateRequest {
  name?: string;
  sport_type?: string;
  description?: string | null;
  capacity?: number | null;
  slot_duration_minutes?: number;
  is_active?: boolean;
}

export type OperatingScheduleMode = 'closed' | 'all_day_24h' | 'daytime' | 'overnight';

export interface OperatingHoursEntry {
  day_of_week: number;
  is_closed: boolean;
  is_24_hours: boolean;
  open_time: string | null;
  close_time: string | null;
}

export interface OperatingHoursUpdateRequest {
  hours: OperatingHoursEntry[];
}

export interface OperatingHoursResponse {
  id: string;
  facility_id: string;
  day_of_week: number;
  is_closed: boolean;
  is_24_hours: boolean;
  open_time: string | null;
  close_time: string | null;
  updated_at: string;
}

export interface BlackoutDateCreateRequest {
  date: string;
  reason?: string | null;
}

export interface BlackoutDateResponse {
  id: string;
  facility_id: string;
  date: string;
  reason: string | null;
}
