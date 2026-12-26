export type UserRole = 'customer' | 'owner' | 'admin';

export interface UserRegisterRequest {
  email: string;
  full_name: string;
  password: string;
  role: Extract<UserRole, 'customer' | 'owner'>;
}

export interface UserLoginRequest {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface LogoutResponse {
  message: string;
}
