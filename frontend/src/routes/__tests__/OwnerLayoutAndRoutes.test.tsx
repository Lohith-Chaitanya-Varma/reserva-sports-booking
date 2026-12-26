import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosHeaders } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { _resetRefreshPromiseForTest, apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { _resetBootPromiseForTest, useAuthInit } from '@/hooks/useAuth';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { UserResponse } from '@/types/auth.types';

const originalAdapter = apiClient.defaults.adapter;

const TestShell: React.FC<{ initialEntries: string[] }> = ({ initialEntries }) => {
  useAuthInit();
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });

  return (
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={initialEntries}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
};

const OWNER_USER: UserResponse = {
  id: 'own-1',
  email: 'owner@example.com',
  full_name: 'Olivia Owner',
  role: 'owner',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

const ADMIN_USER: UserResponse = {
  id: 'adm-1',
  email: 'admin@example.com',
  full_name: 'Adam Admin',
  role: 'admin',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

const CUSTOMER_USER: UserResponse = {
  id: 'cust-1',
  email: 'cust@example.com',
  full_name: 'Casey Customer',
  role: 'customer',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

const MOCK_FACILITIES = [
  {
    id: 'fac-1',
    owner_id: 'own-1',
    name: 'North Courts',
    slug: 'north-courts-111111',
    description: null,
    sport_categories: ['tennis'],
    address_line: null,
    city: 'Bengaluru',
    country: 'India',
    phone: null,
    email: null,
    timezone: 'Asia/Kolkata',
    hold_duration_minutes: 10,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
  {
    id: 'fac-2',
    owner_id: 'own-1',
    name: 'South Arena',
    slug: 'south-arena-222222',
    description: null,
    sport_categories: ['badminton'],
    address_line: null,
    city: 'Mumbai',
    country: 'India',
    phone: null,
    email: null,
    timezone: 'Asia/Kolkata',
    hold_duration_minutes: 10,
    is_active: false,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  },
];

describe('Owner Layout, Navigation & Route Guards', () => {
  beforeEach(() => {
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
    document.cookie = 'csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/';
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
    _resetRefreshPromiseForTest();
    _resetBootPromiseForTest();
  });

  it('redirects unauthenticated visitors on nested /owner routes to /login', async () => {
    render(<TestShell initialEntries={['/owner/facilities/fac-1/hours']} />);
    expect(await screen.findByRole('heading', { name: /sign in to reserva/i })).toBeInTheDocument();
  });

  it('enforces owner-only /owner routes against customer and admin, and hides admin nav from owners', async () => {
    useAuthStore.getState().setSession('jwt-cust', CUSTOMER_USER);
    render(<TestShell initialEntries={['/owner']} />);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /go to your dashboard/i })).toHaveAttribute(
      'href',
      '/facilities'
    );

    cleanup();
    useAuthStore.getState().setSession('jwt-adm', ADMIN_USER);
    render(<TestShell initialEntries={['/owner/facilities/fac-1']} />);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /go to your dashboard/i })).toHaveAttribute(
      'href',
      '/admin'
    );
    expect(screen.queryByRole('link', { name: /owner portal/i })).not.toBeInTheDocument();

    cleanup();
    useAuthStore.getState().setSession('jwt-own', OWNER_USER);
    render(<TestShell initialEntries={['/admin']} />);
    expect(await screen.findByRole('heading', { name: /access restricted/i })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /admin console/i })).not.toBeInTheDocument();
  });

  it('recovers owner session on reload directly on nested /owner/facilities/:id/hours', async () => {
    document.cookie = 'csrf_token=owner-csrf-123; path=/';

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url.includes('/auth/refresh')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { access_token: 'restored-owner-jwt', token_type: 'bearer' },
        };
      }
      if (url.includes('/auth/me')) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: OWNER_USER,
        };
      }
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: MOCK_FACILITIES, total: 2, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: MOCK_FACILITIES[0],
        };
      }
      if (url === '/facilities/fac-1/hours/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [],
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    render(<TestShell initialEntries={['/owner/facilities/fac-1/hours']} />);

    expect(
      await screen.findByRole('heading', { level: 1, name: /operating hours/i })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('navigation', { name: /owner portal navigation/i })
    ).toBeInTheDocument();
  });

  it('renders owner navigation links, switches facilities while preserving section, and shows owner 404', async () => {
    const user = userEvent.setup();
    useAuthStore.getState().setSession('jwt-own', OWNER_USER);

    apiClient.defaults.adapter = async (config) => {
      if (config.url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: MOCK_FACILITIES, total: 2, page: 1, limit: 100, pages: 1 },
        };
      }
      if (config.url === '/facilities/fac-1/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: MOCK_FACILITIES[0],
        };
      }
      if (config.url === '/facilities/fac-1/resources/manage') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: [],
        };
      }
      throw new Error(`Unexpected URL: ${config.url}`);
    };

    render(<TestShell initialEntries={['/owner']} />);

    expect(await screen.findByRole('heading', { name: /owner portal/i })).toBeInTheDocument();
    const ownerNav = screen.getByRole('navigation', { name: /owner portal navigation/i });
    await waitFor(() => {
      expect(within(ownerNav).getByRole('link', { name: /resources/i })).toBeInTheDocument();
    });
    expect(ownerNav).toHaveTextContent('Dashboard');
    expect(ownerNav).toHaveTextContent('Facilities');
    expect(ownerNav).toHaveTextContent('Facility Management');
    expect(ownerNav).toHaveTextContent('Resources');
    expect(ownerNav).toHaveTextContent('Operating Hours');
    expect(ownerNav).toHaveTextContent('Blackout Dates');
    expect(ownerNav).toHaveTextContent('Pricing Rules');

    // Navigate to Resources for fac-1, then switch to fac-2
    await user.click(within(ownerNav).getByRole('link', { name: /resources/i }));
    expect(await screen.findByRole('heading', { name: /resources & courts/i })).toBeInTheDocument();

    const switcher = screen.getByLabelText(/selected facility/i);
    await user.selectOptions(switcher, 'fac-2');
    expect(screen.getByRole('link', { name: /operating hours/i })).toHaveAttribute(
      'href',
      '/owner/facilities/fac-2/hours'
    );

    // Unknown nested /owner path shows owner-scoped not-found card
    cleanup();
    render(<TestShell initialEntries={['/owner/does-not-exist']} />);
    expect(await screen.findByRole('heading', { name: /owner page not found/i })).toBeInTheDocument();
  });
});
