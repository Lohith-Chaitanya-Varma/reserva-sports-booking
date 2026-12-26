import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest } from '@/hooks/useAuth';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';

const originalAdapter = apiClient.defaults.adapter;

function makeError(config: InternalAxiosRequestConfig, status: number, detail: string) {
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, undefined, {
    status,
    statusText: String(status),
    headers: new AxiosHeaders(),
    config,
    data: { detail },
  });
}

function renderWithRouter(initialEntries: string[]) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={initialEntries}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('Login and Registration flows', () => {
  beforeEach(() => {
    useAuthStore.getState().resetStore();
    useAuthStore.getState().setInitialized(true);
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
  });

  it('validates login fields, handles 401 backend errors, and signs in with safe redirect', async () => {
    const user = userEvent.setup();
    let shouldFail = true;

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url.includes('/auth/login')) {
        if (shouldFail) {
          throw makeError(config, 401, 'Invalid credentials.');
        }
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { access_token: 'jwt-customer-1', token_type: 'bearer' },
        };
      }
      if (url.includes('/auth/me')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            id: 'cust-1',
            email: 'alex@example.com',
            full_name: 'Alex Morgan',
            role: 'customer',
            is_active: true,
            created_at: '2026-11-27T00:00:00Z',
          },
        };
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderWithRouter(['/login?redirect=%2Fmy-bookings']);

    // Submit blank form -> client Zod validation
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByText(/please enter a valid email address/i)).toBeInTheDocument();

    // Enter valid syntax but wrong credentials -> backend 401 Alert
    await user.type(screen.getByLabelText(/email address/i), 'alex@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'WrongPassword1!');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByText('Invalid credentials.')).toBeInTheDocument();

    // Succeed -> fetches /auth/me, stores session, redirects to /my-bookings
    shouldFail = false;
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    expect(await screen.findByRole('heading', { name: /my bookings/i })).toBeInTheDocument();
    expect(useAuthStore.getState().accessToken).toBe('jwt-customer-1');
    expect(useAuthStore.getState().user?.email).toBe('alex@example.com');
  });

  it('rejects open-redirect targets on login and routes by role', async () => {
    const user = userEvent.setup();

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url.includes('/auth/login')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { access_token: 'jwt-owner-1', token_type: 'bearer' },
        };
      }
      if (url.includes('/auth/me')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            id: 'own-1',
            email: 'owner@example.com',
            full_name: 'Olivia Owner',
            role: 'owner',
            is_active: true,
            created_at: '2026-11-27T00:00:00Z',
          },
        };
      }
      throw new Error(`Unexpected request: ${url}`);
    };

    renderWithRouter(['/login?redirect=//evil.example.com']);
    await user.type(screen.getByLabelText(/email address/i), 'owner@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'OwnerPass123!');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));

    // Should ignore //evil.example.com and navigate to owner default (/owner)
    expect(await screen.findByRole('heading', { name: /owner portal/i })).toBeInTheDocument();
  });

  it('validates registration fields and navigates to login after creating account', async () => {
    const user = userEvent.setup();
    let submittedPayload: unknown = null;

    apiClient.defaults.adapter = async (config) => {
      if ((config.url ?? '').includes('/auth/register')) {
        submittedPayload = JSON.parse(config.data as string);
        return {
          status: 201,
          statusText: 'Created',
          headers: new AxiosHeaders(),
          config,
          data: {
            id: 'new-u1',
            email: 'sam@example.com',
            full_name: 'Sam Player',
            role: 'customer',
            is_active: true,
            created_at: '2026-11-27T00:00:00Z',
          },
        };
      }
      throw new Error(`Unexpected request: ${config.url}`);
    };

    renderWithRouter(['/register']);

    await user.type(screen.getByLabelText(/full name/i), 'Sam Player');
    await user.type(screen.getByLabelText(/email address/i), 'sam@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'ValidPassword123!');
    await user.type(screen.getByLabelText(/confirm password/i), 'Mismatch123!');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    expect(await screen.findByText(/passwords do not match/i)).toBeInTheDocument();

    const confirmInput = screen.getByLabelText(/confirm password/i);
    await user.clear(confirmInput);
    await user.type(confirmInput, 'ValidPassword123!');
    await user.click(screen.getByRole('button', { name: /create account/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
    });

    expect(submittedPayload).toEqual({
      email: 'sam@example.com',
      full_name: 'Sam Player',
      password: 'ValidPassword123!',
      role: 'customer',
    });
    expect(screen.getByText(/your account is ready/i)).toBeInTheDocument();
  });
});
