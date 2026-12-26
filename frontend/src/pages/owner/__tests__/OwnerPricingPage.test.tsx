import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/client';
import { ToastProvider } from '@/components/ui/Toast';
import { availabilityKeys } from '@/hooks/useAvailability';
import { pricingRuleKeys } from '@/hooks/usePricingRules';
import { AppRoutes } from '@/routes';
import { useAuthStore } from '@/stores/authStore';
import type { UserResponse } from '@/types/auth.types';
import type { FacilityResponse, ResourceResponse } from '@/types/facility.types';
import type { PricingRuleResponse } from '@/types/pricing.types';

const originalAdapter = apiClient.defaults.adapter;

const OWNER_USER: UserResponse = {
  id: 'own-1',
  email: 'owner@example.com',
  full_name: 'Olivia Owner',
  role: 'owner',
  is_active: true,
  created_at: '2026-12-01T00:00:00Z',
};

function makeFacility(overrides: Partial<FacilityResponse> = {}): FacilityResponse {
  return {
    id: 'fac-1',
    owner_id: 'own-1',
    name: 'Apex Sports Club',
    slug: 'apex-sports-club-111111',
    description: null,
    sport_categories: ['badminton', 'tennis'],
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
    ...overrides,
  };
}

function makeResource(overrides: Partial<ResourceResponse> = {}): ResourceResponse {
  return {
    id: 'res-1',
    facility_id: 'fac-1',
    name: 'Court 1',
    sport_type: 'badminton',
    description: null,
    capacity: 4,
    slot_duration_minutes: 60,
    is_active: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  };
}

function makeRule(overrides: Partial<PricingRuleResponse> = {}): PricingRuleResponse {
  return {
    id: 'pr-1',
    resource_id: 'res-1',
    name: 'Standard Rate',
    price_per_hour: '40.00',
    valid_from: null,
    valid_until: null,
    applies_to_days: null,
    start_time: null,
    end_time: null,
    priority: 0,
    updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  };
}

function makeAxiosError(config: InternalAxiosRequestConfig, status: number, detail: string) {
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, undefined, {
    status,
    statusText: String(status),
    headers: new AxiosHeaders(),
    config,
    data: { detail },
  });
}

function renderPricingPage(path: string = '/owner/facilities/fac-1/pricing', customQc?: QueryClient) {
  const qc =
    customQc ??
    new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}

describe('Pricing Rules Management (Step 8)', () => {
  beforeEach(() => {
    useAuthStore.getState().setSession('jwt-owner', OWNER_USER);
  });

  afterEach(() => {
    cleanup();
    apiClient.defaults.adapter = originalAdapter;
    useAuthStore.getState().resetStore();
  });

  it('lists unrestricted and conditional rules, supports resource switching, and warns for inactive resources', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    const resources = [
      makeResource({ id: 'res-1', name: 'Court 1', slot_duration_minutes: 60, is_active: true }),
      makeResource({ id: 'res-2', name: 'Court 2', sport_type: 'tennis', slot_duration_minutes: 90, is_active: false }),
    ];

    const rulesByResource: Record<string, PricingRuleResponse[]> = {
      'res-1': [
        makeRule({ id: 'pr-base', name: 'Standard Rate', price_per_hour: '40.00', priority: 0 }),
        makeRule({
          id: 'pr-night',
          name: 'Late Night Prime',
          price_per_hour: '65.50',
          valid_from: '2026-12-01',
          valid_until: '2026-12-31',
          applies_to_days: [4, 5],
          start_time: '22:00:00',
          end_time: '02:00:00',
          priority: 10,
        }),
      ],
      'res-2': [],
    };

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: facility };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: resources };
      }
      if (url === '/facilities/fac-1/resources/res-1/pricing-rules') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: rulesByResource['res-1'] };
      }
      if (url === '/facilities/fac-1/resources/res-2/pricing-rules') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: rulesByResource['res-2'] };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderPricingPage();

    expect(await screen.findByRole('heading', { name: 'Standard Rate' })).toBeInTheDocument();
    expect(screen.getByText('Unrestricted Base Rule')).toBeInTheDocument();
    expect(screen.getByText('$40.00')).toBeInTheDocument();

    expect(screen.getByRole('heading', { name: 'Late Night Prime' })).toBeInTheDocument();
    expect(screen.getByText('Conditional Rule')).toBeInTheDocument();
    expect(screen.getByText('$65.50')).toBeInTheDocument();
    expect(screen.getByText('Priority: 10')).toBeInTheDocument();
    expect(screen.getByText('Specificity: 7/7')).toBeInTheDocument();
    expect(screen.getByText(/2026-12-01 to 2026-12-31/i)).toBeInTheDocument();
    expect(screen.getByText(/Fri, Sat/i)).toBeInTheDocument();
    expect(screen.getByText('Overnight')).toBeInTheDocument();

    // Switch to inactive res-2 with zero rules
    await user.selectOptions(screen.getByLabelText(/select resource/i), 'res-2');
    expect(await screen.findByText(/selected resource is inactive/i)).toBeInTheDocument();
    expect(screen.getByText(/no pricing rules configured for court 2/i)).toBeInTheDocument();
  });

  it('validates decimal price, priority, date range, and paired times; creates overnight rule and handles server errors', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    const resource = makeResource();
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');

    let rules: PricingRuleResponse[] = [];
    let rejectServer = true;
    let submittedPayload: Record<string, unknown> | null = null;

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: facility };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [resource] };
      }
      if (url === '/facilities/fac-1/resources/res-1/pricing-rules' && config.method === 'get') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: rules };
      }
      if (url === '/facilities/fac-1/resources/res-1/pricing-rules' && config.method === 'post') {
        if (rejectServer) {
          throw makeAxiosError(config, 422, 'Pricing rule rejected by server.');
        }
        submittedPayload = JSON.parse(config.data as string);
        const created = makeRule({
          id: 'pr-created',
          ...(submittedPayload as Partial<PricingRuleResponse>),
          price_per_hour: String(submittedPayload?.price_per_hour),
        });
        rules = [created];
        return { status: 201, statusText: 'Created', headers: new AxiosHeaders(), config, data: created };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderPricingPage('/owner/facilities/fac-1/pricing', qc);

    await user.click(await screen.findByRole('button', { name: /add pricing rule/i }));
    const dialog = screen.getByRole('dialog');

    // Invalid decimal precision, negative priority, inverted dates, unpaired time
    const priceInput = within(dialog).getByLabelText(/price \/ hour/i);
    const priorityInput = within(dialog).getByLabelText(/priority/i);
    await user.clear(priceInput);
    await user.type(priceInput, '45.123');
    await user.clear(priorityInput);
    await user.type(priorityInput, '-1');
    fireEvent.change(within(dialog).getByLabelText(/valid from/i), {
      target: { value: '2026-12-20' },
    });
    fireEvent.change(within(dialog).getByLabelText(/valid until/i), {
      target: { value: '2026-12-10' },
    });
    fireEvent.change(within(dialog).getByLabelText(/start time/i), {
      target: { value: '22:00' },
    });

    await user.click(within(dialog).getByRole('button', { name: /create rule/i }));

    expect(
      await within(dialog).findByText(/at most 2 decimal places/i)
    ).toBeInTheDocument();
    expect(within(dialog).getByText(/priority must be 0 or higher/i)).toBeInTheDocument();
    expect(
      within(dialog).getByText(/end date cannot be earlier than start date/i)
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(/provide both start time and end time/i)
    ).toBeInTheDocument();

    // Fix inputs including overnight end_time & weekdays
    await user.type(within(dialog).getByLabelText(/rule name/i), 'Weekend Night');
    await user.clear(priceInput);
    await user.type(priceInput, '59.95');
    await user.clear(priorityInput);
    await user.type(priorityInput, '5');
    fireEvent.change(within(dialog).getByLabelText(/valid until/i), {
      target: { value: '2026-12-31' },
    });
    await user.click(within(dialog).getByRole('button', { name: 'Fri' }));
    await user.click(within(dialog).getByRole('button', { name: 'Sat' }));
    fireEvent.change(within(dialog).getByLabelText(/end time/i), {
      target: { value: '02:00' },
    });
    expect(within(dialog).getByText('Overnight window')).toBeInTheDocument();

    // Server error displayed clearly
    await user.click(within(dialog).getByRole('button', { name: /create rule/i }));
    expect(
      await within(dialog).findByText(/pricing rule rejected by server/i)
    ).toBeInTheDocument();

    // Retry succeeds & invalidates pricing + resource availability caches
    rejectServer = false;
    invalidateSpy.mockClear();
    await user.click(within(dialog).getByRole('button', { name: /create rule/i }));

    expect(await screen.findByRole('heading', { name: 'Weekend Night' })).toBeInTheDocument();
    expect(submittedPayload).toEqual({
      name: 'Weekend Night',
      price_per_hour: 59.95,
      valid_from: '2026-12-20',
      valid_until: '2026-12-31',
      applies_to_days: [4, 5],
      start_time: '22:00:00',
      end_time: '02:00:00',
      priority: 5,
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: pricingRuleKeys.list('fac-1', 'res-1'),
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: [...availabilityKeys.all, 'res-1'],
    });
  });

  it('edits and deletes a pricing rule with confirmation and handles API error retry', async () => {
    const user = userEvent.setup();
    const facility = makeFacility();
    const resource = makeResource();
    let shouldFailList = true;
    let rules = [makeRule({ id: 'pr-1', name: 'Base Rate', price_per_hour: '35.00', priority: 0 })];

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: facility };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [resource] };
      }
      if (url === '/facilities/fac-1/resources/res-1/pricing-rules' && config.method === 'get') {
        if (shouldFailList) {
          throw makeAxiosError(config, 500, 'Could not fetch pricing rules.');
        }
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: rules };
      }
      if (url === '/facilities/fac-1/resources/res-1/pricing-rules/pr-1' && config.method === 'patch') {
        const body = JSON.parse(config.data as string);
        rules = [{ ...rules[0], ...body, price_per_hour: String(body.price_per_hour ?? rules[0].price_per_hour) }];
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: rules[0] };
      }
      if (url === '/facilities/fac-1/resources/res-1/pricing-rules/pr-1' && config.method === 'delete') {
        rules = [];
        return { status: 204, statusText: 'No Content', headers: new AxiosHeaders(), config, data: null };
      }
      throw new Error(`Unexpected request: ${config.method} ${url}`);
    };

    renderPricingPage();

    expect(await screen.findByText(/could not fetch pricing rules/i)).toBeInTheDocument();

    shouldFailList = false;
    await user.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByRole('heading', { name: 'Base Rate' })).toBeInTheDocument();

    // Edit rule
    await user.click(screen.getByRole('button', { name: /^edit$/i }));
    const editDialog = screen.getByRole('dialog');
    const priceInput = within(editDialog).getByLabelText(/price \/ hour/i);
    await user.clear(priceInput);
    await user.type(priceInput, '42.50');
    await user.click(within(editDialog).getByRole('button', { name: /save rule/i }));

    expect(await screen.findByText('$42.50')).toBeInTheDocument();

    // Delete rule with confirmation
    await user.click(screen.getByRole('button', { name: /^delete$/i }));
    const delDialog = await screen.findByRole('dialog');
    await user.click(within(delDialog).getByRole('button', { name: /delete rule/i }));

    await waitFor(() => {
      expect(screen.getByText(/no pricing rules configured for court 1/i)).toBeInTheDocument();
    });
  });

  it('displays exact precedence tie-breakers and rounds per-slot USD price half-up', async () => {
    const facility = makeFacility();
    const resource = makeResource({ id: 'res-30', name: 'Half-Hour Court', slot_duration_minutes: 30 });
    const rule = makeRule({ id: 'pr-half', resource_id: 'res-30', name: 'Odd Cent Hourly', price_per_hour: '33.33' });

    apiClient.defaults.adapter = async (config) => {
      const url = config.url ?? '';
      if (url === '/facilities/mine') {
        return {
          status: 200,
          statusText: 'OK',
          headers: new AxiosHeaders(),
          config,
          data: { items: [facility], total: 1, page: 1, limit: 100, pages: 1 },
        };
      }
      if (url === '/facilities/fac-1/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: facility };
      }
      if (url === '/facilities/fac-1/resources/manage') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [resource] };
      }
      if (url === '/facilities/fac-1/resources/res-30/pricing-rules') {
        return { status: 200, statusText: 'OK', headers: new AxiosHeaders(), config, data: [rule] };
      }
      throw new Error(`Unexpected URL: ${url}`);
    };

    renderPricingPage();

    expect(await screen.findByText('$33.33')).toBeInTheDocument();
    // (33.33 * 30) / 60 = 16.665 -> ROUND_HALF_UP = $16.67
    expect(screen.getByText(/\$16\.67 \/ 30m slot/i)).toBeInTheDocument();
    expect(screen.getByText(/then most recently updated, then highest rule ID/i)).toBeInTheDocument();
  });
});
