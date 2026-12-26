import { AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { adminApi } from '@/api/admin';
import { analyticsApi } from '@/api/analytics';
import { authApi } from '@/api/auth';
import { availabilityApi } from '@/api/availability';
import { bookingsApi } from '@/api/bookings';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { facilitiesApi } from '@/api/facilities';
import { paymentsApi } from '@/api/payments';
import { pricingRulesApi } from '@/api/pricingRules';
import { useAuthStore } from '@/stores/authStore';

const originalAdapter = apiClient.defaults.adapter;

describe('API modules contract alignment', () => {
  let lastRequest: InternalAxiosRequestConfig | null = null;

  beforeEach(() => {
    lastRequest = null;
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
    apiClient.defaults.adapter = async (config) => {
      lastRequest = config;
      return {
        status: 200,
        statusText: 'OK',
        headers: new AxiosHeaders(),
        config,
        data: {},
      };
    };
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  it('calls authApi endpoints with exact paths and methods', async () => {
    await authApi.register({
      email: 'c@ex.com',
      full_name: 'Cust',
      password: 'Password123!',
      role: 'customer',
    });
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/auth/register');

    await authApi.login({ email: 'c@ex.com', password: 'Password123!' });
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/auth/login');

    await authApi.getMe();
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/auth/me');

    await authApi.logout();
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/auth/logout');
  });

  it('calls facilitiesApi and availabilityApi while omitting empty query filters', async () => {
    await facilitiesApi.listFacilities({ sport: '  ', city: 'Mumbai', page: 2, limit: 12 });
    expect(lastRequest?.url).toBe('/facilities');
    expect(lastRequest?.params).toEqual({ city: 'Mumbai', page: 2, limit: 12 });

    await facilitiesApi.getFacility('fac-1');
    expect(lastRequest?.url).toBe('/facilities/fac-1');

    await facilitiesApi.listFacilityResources('fac-1');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources');

    await facilitiesApi.getFacilityHours('fac-1');
    expect(lastRequest?.url).toBe('/facilities/fac-1/hours');

    await facilitiesApi.getFacilityBlackouts('fac-1');
    expect(lastRequest?.url).toBe('/facilities/fac-1/blackouts');

    await availabilityApi.getResourceAvailability('res-9', '2026-12-01');
    expect(lastRequest?.url).toBe('/resources/res-9/availability');
    expect(lastRequest?.params).toEqual({ date: '2026-12-01' });
  });

  it('calls bookingsApi endpoints including skip/limit history and cancel', async () => {
    await bookingsApi.createBookingHold({
      resource_id: 'res-9',
      start_time: '2026-12-01T10:00:00Z',
      end_time: '2026-12-01T11:00:00Z',
      idempotency_key: 'idem-1',
    });
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/bookings');

    await bookingsApi.listCustomerBookings({ status: 'confirmed', skip: 10, limit: 20 });
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/bookings');
    expect(lastRequest?.params).toEqual({ status: 'confirmed', skip: 10, limit: 20 });

    await bookingsApi.getBookingById('book-42');
    expect(lastRequest?.url).toBe('/bookings/book-42');

    await bookingsApi.cancelBooking('book-42', { cancellation_reason: 'Rain delay' });
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/bookings/book-42/cancel');
  });

  it('calls paymentsApi endpoints and passes booking_id to GET /payments/{booking_id}', async () => {
    await paymentsApi.initiatePayment({ booking_id: 'book-42' });
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/payments/initiate');

    await paymentsApi.simulatePayment({ booking_id: 'book-42', action: 'succeeded' });
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/payments/simulate');

    await paymentsApi.getBookingPayment('book-42');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/payments/book-42');
  });

  it('calls owner facility, resource, operating hours, and blackout management endpoints', async () => {
    await facilitiesApi.listOwnerFacilities({ is_active: false, page: 1, limit: 20 });
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/facilities/mine');
    expect(lastRequest?.params).toEqual({ is_active: false, page: 1, limit: 20 });

    await facilitiesApi.listOwnerFacilities({});
    expect(lastRequest?.params).toEqual({});

    await facilitiesApi.getOwnerFacility('fac-1');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/facilities/fac-1/manage');

    const createFacPayload = {
      name: 'Apex Arena',
      sport_categories: ['badminton'],
      timezone: 'Asia/Kolkata',
      hold_duration_minutes: 10,
    };
    await facilitiesApi.createFacility(createFacPayload);
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/facilities');
    expect(JSON.parse(lastRequest?.data as string)).toEqual(createFacPayload);

    await facilitiesApi.updateFacility('fac-1', { name: 'Apex Arena Pro' });
    expect(lastRequest?.method).toBe('patch');
    expect(lastRequest?.url).toBe('/facilities/fac-1');
    expect(JSON.parse(lastRequest?.data as string)).toEqual({ name: 'Apex Arena Pro' });

    await facilitiesApi.activateFacility('fac-1');
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/facilities/fac-1/activate');

    await facilitiesApi.deactivateFacility('fac-1');
    expect(lastRequest?.method).toBe('delete');
    expect(lastRequest?.url).toBe('/facilities/fac-1');

    await facilitiesApi.listOwnerFacilityResources('fac-1', { is_active: false });
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/manage');
    expect(lastRequest?.params).toEqual({ is_active: false });

    const createResPayload = {
      name: 'Court 1',
      sport_type: 'badminton',
      capacity: 4,
      slot_duration_minutes: 60,
    };
    await facilitiesApi.createResource('fac-1', createResPayload);
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources');
    expect(JSON.parse(lastRequest?.data as string)).toEqual(createResPayload);

    await facilitiesApi.updateResource('fac-1', 'res-1', { capacity: 6 });
    expect(lastRequest?.method).toBe('patch');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/res-1');
    expect(JSON.parse(lastRequest?.data as string)).toEqual({ capacity: 6 });

    await facilitiesApi.activateResource('fac-1', 'res-1');
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/res-1/activate');

    await facilitiesApi.deactivateResource('fac-1', 'res-1');
    expect(lastRequest?.method).toBe('delete');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/res-1');

    await facilitiesApi.getOwnerFacilityHours('fac-1');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/facilities/fac-1/hours/manage');

    const hoursPayload = {
      hours: Array.from({ length: 7 }, (_, day) => ({
        day_of_week: day,
        is_closed: day === 6,
        is_24_hours: false,
        open_time: day === 6 ? null : '08:00:00',
        close_time: day === 6 ? null : '22:00:00',
      })),
    };
    await facilitiesApi.setFacilityHours('fac-1', hoursPayload);
    expect(lastRequest?.method).toBe('put');
    expect(lastRequest?.url).toBe('/facilities/fac-1/hours');
    expect(JSON.parse(lastRequest?.data as string)).toEqual(hoursPayload);

    await facilitiesApi.getOwnerFacilityBlackouts('fac-1');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/facilities/fac-1/blackouts/manage');

    await facilitiesApi.createBlackoutDate('fac-1', { date: '2026-12-25', reason: 'Holiday' });
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/facilities/fac-1/blackouts');
    expect(JSON.parse(lastRequest?.data as string)).toEqual({
      date: '2026-12-25',
      reason: 'Holiday',
    });

    await facilitiesApi.deleteBlackoutDate('fac-1', 'bo-1');
    expect(lastRequest?.method).toBe('delete');
    expect(lastRequest?.url).toBe('/facilities/fac-1/blackouts/bo-1');
  });

  it('calls pricingRulesApi and analyticsApi endpoints with exact paths and payloads', async () => {
    await pricingRulesApi.listPricingRules('fac-1', 'res-1');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/res-1/pricing-rules');

    const rulePayload = {
      name: 'Peak Evening',
      price_per_hour: 60,
      valid_from: '2026-12-01',
      valid_until: '2026-12-31',
      applies_to_days: [4, 5],
      start_time: '18:00:00',
      end_time: '22:00:00',
      priority: 5,
    };
    await pricingRulesApi.createPricingRule('fac-1', 'res-1', rulePayload);
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/res-1/pricing-rules');
    expect(JSON.parse(lastRequest?.data as string)).toEqual(rulePayload);

    await pricingRulesApi.updatePricingRule('fac-1', 'res-1', 'rule-1', { price_per_hour: 65 });
    expect(lastRequest?.method).toBe('patch');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/res-1/pricing-rules/rule-1');
    expect(JSON.parse(lastRequest?.data as string)).toEqual({ price_per_hour: 65 });

    await pricingRulesApi.deletePricingRule('fac-1', 'res-1', 'rule-1');
    expect(lastRequest?.method).toBe('delete');
    expect(lastRequest?.url).toBe('/facilities/fac-1/resources/res-1/pricing-rules/rule-1');

    await analyticsApi.getFacilityOverview('fac-1');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/analytics/facility/fac-1/overview');
    expect(lastRequest?.params).toBeUndefined();

    await analyticsApi.getFacilityOverview('fac-1', { period_days: undefined });
    expect(lastRequest?.url).toBe('/analytics/facility/fac-1/overview');
    expect(lastRequest?.params).toBeUndefined();

    await analyticsApi.getFacilityOverview('fac-1', { period_days: 7 });
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/analytics/facility/fac-1/overview');
    expect(lastRequest?.params).toEqual({ period_days: 7 });

    await analyticsApi.getFacilityTrends('fac-1');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/analytics/facility/fac-1/trends');
    expect(lastRequest?.params).toBeUndefined();

    await analyticsApi.getFacilityTrends('fac-1', { period_days: 14 });
    expect(lastRequest?.url).toBe('/analytics/facility/fac-1/trends');
    expect(lastRequest?.params).toEqual({ period_days: 14 });

    await analyticsApi.getFacilityPeakHours('fac-1');
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/analytics/facility/fac-1/peak-hours');
    expect(lastRequest?.params).toBeUndefined();

    await analyticsApi.getFacilityPeakHours('fac-1', { period_days: 90 });
    expect(lastRequest?.url).toBe('/analytics/facility/fac-1/peak-hours');
    expect(lastRequest?.params).toEqual({ period_days: 90 });

    await analyticsApi.getAdminOverview();
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/analytics/admin/overview');
    expect(lastRequest?.params).toBeUndefined();

    await analyticsApi.getAdminOverview({ period_days: 1 });
    expect(lastRequest?.url).toBe('/analytics/admin/overview');
    expect(lastRequest?.params).toEqual({ period_days: 1 });

    await analyticsApi.getAdminOverview({ period_days: 365 });
    expect(lastRequest?.url).toBe('/analytics/admin/overview');
    expect(lastRequest?.params).toEqual({ period_days: 365 });

    expect(() => analyticsApi.getFacilityOverview('fac-1', { period_days: 0 })).toThrow(RangeError);
    expect(() => analyticsApi.getFacilityTrends('fac-1', { period_days: 366 })).toThrow(RangeError);
    expect(() => analyticsApi.getFacilityPeakHours('fac-1', { period_days: 7.5 })).toThrow(RangeError);
    expect(() => analyticsApi.getAdminOverview({ period_days: -5 })).toThrow(RangeError);

    await adminApi.listUsers({ role: 'owner', is_active: true, search: 'alice', page: 2, limit: 10 });
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/admin/users');
    expect(lastRequest?.params).toEqual({
      role: 'owner',
      is_active: true,
      search: 'alice',
      page: 2,
      limit: 10,
    });

    await adminApi.updateUserStatus('usr-1', { is_active: false });
    expect(lastRequest?.method).toBe('patch');
    expect(lastRequest?.url).toBe('/admin/users/usr-1');
    expect(JSON.parse(String(lastRequest?.data))).toEqual({ is_active: false });

    await adminApi.eraseUser('usr-1');
    expect(lastRequest?.method).toBe('post');
    expect(lastRequest?.url).toBe('/admin/users/usr-1/erase');

    await adminApi.listFacilities({ is_active: false, page: 1, limit: 25 });
    expect(lastRequest?.method).toBe('get');
    expect(lastRequest?.url).toBe('/admin/facilities');
    expect(lastRequest?.params).toEqual({ is_active: false, page: 1, limit: 25 });
  });
});
