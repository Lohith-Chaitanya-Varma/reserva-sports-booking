import { beforeEach, describe, expect, it } from 'vitest';
import { useAuthStore } from '@/stores/authStore';
import type { UserResponse } from '@/types/auth.types';

const sampleUser: UserResponse = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'customer@example.com',
  full_name: 'Alex Customer',
  role: 'customer',
  is_active: true,
  created_at: '2026-11-27T00:00:00Z',
};

describe('authStore', () => {
  beforeEach(() => {
    useAuthStore.getState().resetStore();
  });

  it('starts unauthenticated and uninitialized', () => {
    const state = useAuthStore.getState();
    expect(state.accessToken).toBeNull();
    expect(state.user).toBeNull();
    expect(state.isInitialized).toBe(false);
    expect(state.isRefreshing).toBe(false);
  });

  it('stores session in memory and clears tokens while preserving isInitialized', () => {
    useAuthStore.getState().setSession('jwt-token-123', sampleUser);

    let state = useAuthStore.getState();
    expect(state.accessToken).toBe('jwt-token-123');
    expect(state.user).toEqual(sampleUser);
    expect(state.isInitialized).toBe(true);

    useAuthStore.getState().clearAuth();
    state = useAuthStore.getState();
    expect(state.accessToken).toBeNull();
    expect(state.user).toBeNull();
    expect(state.isInitialized).toBe(true);
    expect(state.isRefreshing).toBe(false);
  });

  it('supports updating accessToken and user independently', () => {
    useAuthStore.getState().setAccessToken('new-token');
    useAuthStore.getState().setUser(sampleUser);

    const state = useAuthStore.getState();
    expect(state.accessToken).toBe('new-token');
    expect(state.user?.role).toBe('customer');
  });
});
