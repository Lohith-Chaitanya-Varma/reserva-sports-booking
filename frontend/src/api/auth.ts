import { apiClient, refreshAccessToken } from './client';
import type {
  LogoutResponse,
  TokenResponse,
  UserLoginRequest,
  UserRegisterRequest,
  UserResponse,
} from '@/types/auth.types';

export const authApi = {
  async register(payload: UserRegisterRequest): Promise<UserResponse> {
    const response = await apiClient.post<UserResponse>('/auth/register', payload);
    return response.data;
  },

  async login(payload: UserLoginRequest): Promise<TokenResponse> {
    const response = await apiClient.post<TokenResponse>('/auth/login', payload);
    return response.data;
  },

  async refresh(): Promise<TokenResponse> {
    const accessToken = await refreshAccessToken();
    return {
      access_token: accessToken,
      token_type: 'bearer',
    };
  },

  async getMe(): Promise<UserResponse> {
    const response = await apiClient.get<UserResponse>('/auth/me');
    return response.data;
  },

  async logout(): Promise<LogoutResponse> {
    const response = await apiClient.post<LogoutResponse>('/auth/logout', {});
    return response.data;
  },
};
