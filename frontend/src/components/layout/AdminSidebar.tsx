import React, { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  Building2,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { useToast } from '@/components/ui/Toast';
import { useAuth, useLogout } from '@/hooks/useAuth';
import { cn } from '@/utils/cn';

const ADMIN_NAV_ITEMS = [
  {
    to: '/admin',
    label: 'Dashboard',
    icon: LayoutDashboard,
    end: true,
  },
  {
    to: '/admin/users',
    label: 'Users',
    icon: Users,
    end: false,
  },
  {
    to: '/admin/facilities',
    label: 'Facilities',
    icon: Building2,
    end: false,
  },
] as const;

export const AdminSidebar: React.FC = () => {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const { user } = useAuth();
  const logoutMutation = useLogout();
  const navigate = useNavigate();
  const { showToast } = useToast();

  const handleLogout = async () => {
    await logoutMutation.mutateAsync();
    setMobileNavOpen(false);
    showToast('You have been signed out.', 'info');
    navigate('/login');
  };

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    cn(
      'flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
      isActive
        ? 'bg-reserva-50 text-reserva-800 ring-1 ring-reserva-200'
        : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
    );

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between gap-6">
      <div className="space-y-6">
        <div className="flex items-center justify-between border-b border-slate-100 pb-4">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-reserva-600" aria-hidden="true" />
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Admin Workspace
            </span>
          </div>
          <Badge variant="info">Platform</Badge>
        </div>

        <nav aria-label="Admin portal navigation" className="space-y-1">
          <p className="px-3 pb-1 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Administration
          </p>
          {ADMIN_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={navLinkClass}
                onClick={() => setMobileNavOpen(false)}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>

      {user && (
        <div className="space-y-3 border-t border-slate-100 pt-4">
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-xs font-semibold text-slate-900">{user.full_name}</p>
              <Badge variant="success" className="capitalize">
                {user.role}
              </Badge>
            </div>
            <p className="mt-0.5 truncate text-xs text-slate-500">{user.email}</p>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="w-full justify-center"
            onClick={() => void handleLogout()}
            isLoading={logoutMutation.isPending}
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            Log out
          </Button>
        </div>
      )}
    </div>
  );

  return (
    <>
      {/* Mobile Sidebar Toggle Bar */}
      <div className="border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Admin Console
            </p>
            <p className="truncate text-sm font-semibold text-slate-900">
              Platform Administration
            </p>
          </div>
          <button
            type="button"
            onClick={() => setMobileNavOpen((prev) => !prev)}
            aria-expanded={mobileNavOpen}
            aria-label="Toggle admin sidebar"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {mobileNavOpen ? (
              <>
                <X className="h-4 w-4" aria-hidden="true" />
                Close Menu
              </>
            ) : (
              <>
                <Menu className="h-4 w-4" aria-hidden="true" />
                Admin Menu
              </>
            )}
          </button>
        </div>

        {mobileNavOpen && (
          <div className="mt-4 border-t border-slate-100 pt-4">{sidebarContent}</div>
        )}
      </div>

      {/* Desktop Fixed Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-slate-200 bg-white p-5 lg:block">
        {sidebarContent}
      </aside>
    </>
  );
};
