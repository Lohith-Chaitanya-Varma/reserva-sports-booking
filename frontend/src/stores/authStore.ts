import { create } from 'zustand';
import type { UserResponse } from '@/types/auth.types';

export interface AuthState {
  accessToken: string | null;
  user: UserResponse | null;
  isInitialized: boolean;
  isRefreshing: boolean;
  setAccessToken: (accessToken: string | null) => void;
  setUser: (user: UserResponse | null) => void;
  setSession: (accessToken: string, user: UserResponse) => void;
  setInitialized: (isInitialized: boolean) => void;
  setRefreshing: (isRefreshing: boolean) => void;
  clearAuth: () => void;
  resetStore: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  accessToken: null,
  user: null,
  isInitialized: false,
  isRefreshing: false,

  setAccessToken: (accessToken) => set({ accessToken }),
  setUser: (user) => set({ user }),
  setSession: (accessToken, user) =>
    set({
      accessToken,
      user,
      isInitialized: true,
    }),
  setInitialized: (isInitialized) => set({ isInitialized }),
  setRefreshing: (isRefreshing) => set({ isRefreshing }),
  clearAuth: () =>
    set({
      accessToken: null,
      user: null,
      isInitialized: true,
      isRefreshing: false,
    }),
  resetStore: () =>
    set({
      accessToken: null,
      user: null,
      isInitialized: false,
      isRefreshing: false,
    }),
}));
