import React, { useEffect, useState } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiClient } from './api/client';
import { Activity, Database, Server, ShieldCheck, CheckCircle2, AlertTriangle } from 'lucide-react';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

interface HealthStatus {
  status: string;
  version: string;
  environment: string;
  timestamp: string;
  database: {
    status: string;
    latency_ms: number;
    required_extensions?: {
      btree_gist: boolean;
      pgcrypto: boolean;
    };
    error?: string;
  };
}

const FoundationDashboard: React.FC = () => {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchHealth = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await apiClient.get<HealthStatus>('/health');
      setHealth(response.data);
    } catch (err: any) {
      setError(err.message || 'Failed to connect to backend service');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHealth();
  }, []);

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col justify-between">
      {/* Top Navigation Bar */}
      <header className="bg-white border-b border-slate-200 px-6 py-4 shadow-sm">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <div className="bg-reserva-600 text-white p-2 rounded-lg font-bold text-xl flex items-center justify-center w-10 h-10 shadow-sm">
              R
            </div>
            <div>
              <h1 className="text-xl font-bold tracking-tight text-slate-900">RESERVA</h1>
              <p className="text-xs text-slate-500">Smart Sports Facility Booking & Management Platform</p>
            </div>
          </div>
          <div className="flex items-center space-x-2">
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-reserva-100 text-reserva-800">
              Phase 2: Milestone 1
            </span>
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700">
              v2.11 Architecture
            </span>
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="max-w-5xl mx-auto w-full px-6 py-10 flex-grow">
        <div className="mb-8 text-center sm:text-left">
          <h2 className="text-3xl font-extrabold text-slate-900 tracking-tight">Foundation Infrastructure Verification</h2>
          <p className="mt-2 text-base text-slate-600">
            Core baseline verification for React 18, FastAPI, PostgreSQL 16, asyncpg, and Alembic extensions.
          </p>
        </div>

        {/* Live Backend & Database Health Card */}
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 mb-8">
          <div className="flex items-center justify-between border-b border-slate-100 pb-4 mb-6">
            <div className="flex items-center space-x-2">
              <Activity className="w-5 h-5 text-reserva-600" />
              <h3 className="text-lg font-semibold text-slate-900">Live Backend & Database Connectivity</h3>
            </div>
            <button
              onClick={fetchHealth}
              disabled={loading}
              className="px-3 py-1.5 text-xs font-medium bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-md transition-colors disabled:opacity-50"
            >
              {loading ? 'Probing...' : 'Re-probe /health'}
            </button>
          </div>

          {loading ? (
            <div className="py-8 text-center text-slate-500 flex items-center justify-center space-x-2">
              <span className="animate-spin rounded-full h-5 w-5 border-b-2 border-reserva-600"></span>
              <span>Testing connection to backend API...</span>
            </div>
          ) : error ? (
            <div className="bg-amber-50 border border-amber-200 rounded-lg p-4 flex items-start space-x-3">
              <AlertTriangle className="w-5 h-5 text-amber-600 mt-0.5 flex-shrink-0" />
              <div>
                <h4 className="text-sm font-semibold text-amber-800">Backend Unreachable (Standby Mode)</h4>
                <p className="text-xs text-amber-700 mt-1">{error}</p>
                <p className="text-xs text-amber-600 mt-2 font-mono">
                  Target: http://localhost:8000/api/v1/health
                </p>
              </div>
            </div>
          ) : health ? (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {/* API Status */}
              <div className="bg-slate-50 rounded-lg p-4 border border-slate-200">
                <div className="flex items-center space-x-2 text-slate-700 mb-2">
                  <Server className="w-4 h-4 text-reserva-600" />
                  <span className="text-xs font-semibold uppercase tracking-wider">FastAPI Service</span>
                </div>
                <div className="flex items-center space-x-2 mt-1">
                  <CheckCircle2 className="w-5 h-5 text-reserva-600" />
                  <span className="text-xl font-bold text-slate-900 capitalize">{health.status}</span>
                </div>
                <div className="text-xs text-slate-500 mt-2">
                  Version: <span className="font-mono">{health.version}</span> ({health.environment})
                </div>
              </div>

              {/* Database Status */}
              <div className="bg-slate-50 rounded-lg p-4 border border-slate-200">
                <div className="flex items-center space-x-2 text-slate-700 mb-2">
                  <Database className="w-4 h-4 text-reserva-600" />
                  <span className="text-xs font-semibold uppercase tracking-wider">PostgreSQL 16 Engine</span>
                </div>
                <div className="flex items-center space-x-2 mt-1">
                  <CheckCircle2 className="w-5 h-5 text-reserva-600" />
                  <span className="text-xl font-bold text-slate-900 capitalize">{health.database.status}</span>
                </div>
                <div className="text-xs text-slate-500 mt-2">
                  Latency: <span className="font-mono">{health.database.latency_ms} ms</span>
                </div>
              </div>

              {/* Required Extensions */}
              <div className="bg-slate-50 rounded-lg p-4 border border-slate-200">
                <div className="flex items-center space-x-2 text-slate-700 mb-2">
                  <ShieldCheck className="w-4 h-4 text-reserva-600" />
                  <span className="text-xs font-semibold uppercase tracking-wider">PostgreSQL Extensions</span>
                </div>
                <div className="space-y-1 mt-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono">btree_gist</span>
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-reserva-100 text-reserva-800">
                      {health.database.required_extensions?.btree_gist ? 'ENABLED' : 'PENDING MIGRATION'}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="font-mono">pgcrypto</span>
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-reserva-100 text-reserva-800">
                      {health.database.required_extensions?.pgcrypto ? 'ENABLED' : 'PENDING MIGRATION'}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          ) : null}
        </div>

        {/* Milestone 1 Checklist Card */}
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6">
          <h3 className="text-base font-semibold text-slate-900 mb-4">Milestone 1 Implementation Checklist</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>React 18 + TypeScript + Vite + Tailwind CSS Frontend</span>
            </div>
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>Python 3.12 + FastAPI Async Application Factory</span>
            </div>
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>SQLAlchemy 2.0 Async + asyncpg Engine Pool</span>
            </div>
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>Alembic Migration Setup & Async Execution Harness</span>
            </div>
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>Initial Migration: <code className="text-xs bg-slate-100 px-1 py-0.5 rounded">0001_enable_extensions.py</code></span>
            </div>
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>Multi-container Docker Compose (<code className="text-xs bg-slate-100 px-1 py-0.5 rounded">postgres:16-alpine</code>)</span>
            </div>
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>Environment Templates (<code className="text-xs bg-slate-100 px-1 py-0.5 rounded">.env.example</code>)</span>
            </div>
            <div className="flex items-center space-x-2 text-slate-700">
              <CheckCircle2 className="w-4 h-4 text-reserva-600 flex-shrink-0" />
              <span>Health Endpoint: <code className="text-xs bg-slate-100 px-1 py-0.5 rounded">/api/v1/health</code></span>
            </div>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 py-4 px-6 text-center text-xs text-slate-500">
        RESERVA &copy; 2026 &bull; Phase 1 Master Architecture v2.11 &bull; Strictly Zero External Brokers (No Redis/Celery)
      </footer>
    </div>
  );
};

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <FoundationDashboard />
    </QueryClientProvider>
  );
}

