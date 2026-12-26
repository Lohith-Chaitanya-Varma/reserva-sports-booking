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
import type { FacilityResponse } from '@/types/facility.types';

const originalAdapter = apiClient.defaults.adapter;

function makeFacility(overrides: Partial<FacilityResponse> = {}): FacilityResponse {
  return {
    id: 'fac-1',
    owner_id: 'own-1',
    name: 'Emerald Padel Club',
    slug: 'emerald-padel-club',
    description: 'Glass-walled indoor courts with tournament lighting.',
    sport_categories: ['padel', 'tennis'],
    address_line: '42 Indiranagar',
    city: 'Bengaluru',
    country: 'India',
    phone: '+91-80-12345678',
    email: 'hello@emeraldpadel.in',
    timezone: 'Asia/Kolkata',
    hold_duration_minutes: 10,
    is_active: true,
    created_at: '2026-11-01T00:00:00Z',
    updated_at: '2026-11-01T00:00:00Z',
    ...overrides,
  };
}

function renderDirectory(initialPath: string = '/facilities') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('FacilityDirectoryPage', () => {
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

  it('renders facilities, supports backend-only sport/city filters, and paginates cleanly', async () => {
    const user = userEvent.setup();
    const seenParams: Array<Record<string, unknown>> = [];

    apiClient.defaults.adapter = async (config) => {
      seenParams.push({ ...(config.params as Record<string, unknown>) });
      const params = (config.params ?? {}) as Record<string, unknown>;

      if (params.city === 'Austin' && params.sport === 'tennis') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [], total: 0, page: 1, limit: 9, pages: 1 },
        };
      }

      if (params.page === 2) {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: {
            items: [makeFacility({ id: 'fac-2', name: 'Sunset Arena', city: 'Mumbai', sport_categories: ['football'] })],
            total: 10,
            page: 2,
            limit: 9,
            pages: 2,
          },
        };
      }

      return {
        status: 200,
        statusText: 'OK',
        headers: new AxiosHeaders(),
        config,
        data: {
          items: [makeFacility()],
          total: 10,
          page: 1,
          limit: 9,
          pages: 2,
        },
      };
    };

    renderDirectory();

    expect(await screen.findByText('Emerald Padel Club')).toBeInTheDocument();
    expect(screen.getByText(/showing 1–9 of 10 facilities/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /view courts & slots/i })).toHaveAttribute(
      'href',
      '/facilities/fac-1'
    );

    // Paginate to page 2
    await user.click(screen.getByRole('button', { name: /next/i }));
    expect(await screen.findByText('Sunset Arena')).toBeInTheDocument();

    // Filter by city & sport (resets to page 1, never sends unsupported search/q params)
    await user.type(screen.getByLabelText(/^city$/i), 'Austin');
    await user.selectOptions(screen.getByLabelText(/sport category/i), 'tennis');
    await user.click(screen.getByRole('button', { name: /apply/i }));

    expect(await screen.findByText(/no facilities found/i)).toBeInTheDocument();
    const lastParams = seenParams[seenParams.length - 1];
    expect(lastParams).toEqual({ city: 'Austin', sport: 'tennis', page: 1, limit: 9 });
    expect(Object.keys(lastParams)).not.toContain('search');
    expect(Object.keys(lastParams)).not.toContain('q');

    // Reset filters brings back facilities
    await user.click(screen.getByRole('button', { name: /reset filters/i }));
    expect(await screen.findByText('Emerald Padel Club')).toBeInTheDocument();
  });

  it('displays error banner and retries failed directory fetch', async () => {
    const user = userEvent.setup();
    let shouldFail = true;

    apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
      if (shouldFail) {
        throw new AxiosError('Server Error', 'ERR_BAD_RESPONSE', config, undefined, {
          status: 503,
          statusText: 'Service Unavailable',
          headers: new AxiosHeaders(),
          config,
          data: { detail: 'Database connection unavailable' },
        });
      }
      return {
        status: 200,
        statusText: 'OK',
        headers: new AxiosHeaders(),
        config,
        data: { items: [makeFacility()], total: 1, page: 1, limit: 9, pages: 1 },
      };
    };

    renderDirectory();

    expect(await screen.findByText('Database connection unavailable')).toBeInTheDocument();
    shouldFail = false;
    await user.click(screen.getByRole('button', { name: /try again/i }));
    await waitFor(() => {
      expect(screen.getByText('Emerald Padel Club')).toBeInTheDocument();
    });
  });
});
