import React, { useMemo, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Award,
  BarChart3,
  Bell,
  BookOpen,
  CheckCheck,
  ClipboardCheck,
  Clock,
  Cpu,
  FolderKanban,
  History,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Moon,
  Search,
  Shield,
  User as UserIcon,
  Users,
  Wrench,
} from 'lucide-react';
import { authAPI, dailyLogAPI, notificationAPI, tokenManager } from '../lib/api';
import CommandPaletteModal from '../components/CommandPaletteModal';
import { EodCheckOutModal, MorningCheckInModal } from '../components/DailyLogModals';

interface NavItem {
  label: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  matchPaths?: string[];
}

function normalizeRoleKey(raw?: string | null): string {
  const key = (raw || '').trim().toLowerCase();
  if (key === 'qc_reviewer') return 'qc';
  if (key === 'pm') return 'project_manager';
  return key || 'admin';
}

function getNavigationForRole(rawRole?: string | null): NavItem[] {
  const role = normalizeRoleKey(rawRole);

  if (role === 'product_engineer' || role === 'team_lead' || role === 'project_manager') {
    const items: NavItem[] = [
      { label: 'Overview', to: '/dashboard/product-engineer', icon: LayoutDashboard, matchPaths: ['/dashboard/product-engineer'] },
      { label: 'Projects', to: '/dashboard/product-engineer?tab=projects', icon: FolderKanban },
      { label: 'Work Orders', to: '/dashboard/product-engineer?tab=work-orders', icon: ListChecks },
      { label: 'Review Queue', to: '/dashboard/product-engineer?tab=review-queue', icon: ClipboardCheck },
      { label: 'KPI & Performance', to: '/dashboard/product-engineer?tab=kpi', icon: Award },
    ];
    if (role === 'product_engineer') {
      items.push({
        label: 'Analytics',
        to: '/dashboard/admin/analytics',
        icon: BarChart3,
        matchPaths: ['/dashboard/admin/analytics'],
      });
    }
    items.push({ label: 'Learning Center', to: '/dashboard/employee?tab=learning', icon: BookOpen });
    return items;
  }

  if (role === 'engineer') {
    return [
      { label: 'Overview', to: '/dashboard/engineer', icon: LayoutDashboard, matchPaths: ['/dashboard/engineer'] },
      { label: 'Projects', to: '/dashboard/engineer?tab=projects', icon: FolderKanban },
      { label: 'My Work Orders', to: '/dashboard/engineer?tab=work-orders', icon: Wrench },
      { label: 'Learning Center', to: '/dashboard/employee?tab=learning', icon: BookOpen },
    ];
  }

  if (role === 'qc') {
    return [
      { label: 'Overview', to: '/dashboard/qc', icon: LayoutDashboard, matchPaths: ['/dashboard/qc'] },
      { label: 'Projects', to: '/dashboard/qc?tab=projects', icon: FolderKanban },
      { label: 'QC Queue', to: '/dashboard/qc?tab=queue', icon: ClipboardCheck },
      { label: 'QC Automation', to: '/dashboard/qc?tab=automation', icon: Cpu },
      { label: 'My History', to: '/dashboard/qc?tab=history', icon: History },
      { label: 'Learning Center', to: '/dashboard/employee?tab=learning', icon: BookOpen },
    ];
  }

  // ADMIN — Original clean flat navigation + Analytics, KPI & Learning Center
  return [
    { label: 'Overview', to: '/dashboard/admin', icon: LayoutDashboard, matchPaths: ['/dashboard/admin'] },
    { label: 'Analytics', to: '/dashboard/admin/analytics', icon: BarChart3, matchPaths: ['/dashboard/admin/analytics'] },
    { label: 'KPI & Performance', to: '/dashboard/admin?view=kpi', icon: Award },
    { label: 'Projects', to: '/dashboard/admin?view=projects', icon: FolderKanban },
    { label: 'Work Orders', to: '/dashboard/admin?view=work-orders', icon: ListChecks },
    { label: 'Team Management', to: '/dashboard/admin?view=team', icon: Users },
    { label: 'Review Queue', to: '/dashboard/admin?view=review-queue', icon: ClipboardCheck },
    { label: 'Learning Center', to: '/dashboard/employee?tab=learning', icon: BookOpen },
  ];
}

const ROUTE_TITLES: Record<string, string> = {
  '/dashboard/admin': 'Executive Operations Overview',
  '/dashboard/admin/analytics': 'Executive Analytics & Profitability Hub',
  '/dashboard/product-engineer': 'Product Engineer Command Center',
  '/dashboard/engineer': 'Engineering Workspace',
  '/dashboard/qc': 'QC Review Center',
  '/dashboard/employee': 'Employee Workspace',
  '/dashboard/client': 'Client Portal',
};

interface DashboardLayoutProps {
  title?: string;
  children: React.ReactNode;
}

export default function DashboardLayout({ title, children }: DashboardLayoutProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [notifOpen, setNotifOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [checkOutOpen, setCheckOutOpen] = useState(false);
  const [checkInDismissed, setCheckInDismissed] = useState(false);

  const { data: me } = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: () => authAPI.me(),
    staleTime: 30000,
    retry: 1,
  });

  const activeRole = me?.role || tokenManager.getUserRole() || 'ADMIN';
  const normalizedRole = normalizeRoleKey(activeRole);
  const isInternalEmployee = normalizedRole !== 'client';

  const { data: todayLogData } = useQuery({
    queryKey: ['employee', 'daily-log', 'today'],
    queryFn: () => dailyLogAPI.getToday(),
    enabled: isInternalEmployee,
    staleTime: 30_000,
    retry: false,
  });

  const { data: unreadCountData } = useQuery({
    queryKey: ['notifications', 'unread-count'],
    queryFn: () => notificationAPI.unreadCount(),
    staleTime: 4000,
    refetchInterval: 5000,
  });

  const { data: notifications = [] } = useQuery({
    queryKey: ['notifications', 'list'],
    queryFn: () => notificationAPI.list(false),
    enabled: notifOpen,
    staleTime: 5000,
  });

  // Real-time WebSocket subscription for instant QC rejection / assignment notifications
  React.useEffect(() => {
    if (!me?.id) return;
    const wsProto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsHost = window.location.hostname === 'localhost' ? '127.0.0.1:8000' : window.location.host;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(`${wsProto}//${wsHost}/api/v1/ws/user_${me.id}`);
      ws.onmessage = () => {
        void queryClient.invalidateQueries({ queryKey: ['notifications', 'unread-count'] });
        void queryClient.invalidateQueries({ queryKey: ['notifications', 'list'] });
        void queryClient.invalidateQueries({ queryKey: ['dashboard', 'engineer'] });
        void queryClient.invalidateQueries({ queryKey: ['engineer', 'work-orders'] });
      };
    } catch {
      // Polling fallback above keeps badge live even if WS is unavailable
    }
    return () => {
      try {
        ws?.close();
      } catch {
        // ignore
      }
    };
  }, [me?.id, queryClient]);

  const displayName = me?.name || tokenManager.getUserName() || 'Member';
  const displayEmail = me?.email || '';
  const unreadCount = unreadCountData?.unread ?? 0;

  const navItems = useMemo(() => getNavigationForRole(activeRole), [activeRole]);

  const resolvedTitle =
    title || ROUTE_TITLES[location.pathname] || 'QUADE CONNECT Workspace';

  const isNavItemActive = (item: NavItem) => {
    const currentFull = `${location.pathname}${location.search}`;
    if (item.to.includes('?')) {
      return currentFull === item.to;
    }
    if (item.matchPaths?.includes(location.pathname) && !location.search) {
      return true;
    }
    return currentFull === item.to;
  };

  const handleLogout = async () => {
    try {
      await authAPI.logout();
    } catch {
      // Ignore network/logout audit errors on expired token
    } finally {
      tokenManager.clearAll();
      queryClient.clear();
      navigate('/auth/login');
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await notificationAPI.markAllRead();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['notifications', 'unread-count'] }),
        queryClient.invalidateQueries({ queryKey: ['notifications', 'list'] }),
      ]);
    } catch {
      // ignore
    }
  };

  const handleMarkOneRead = async (id: string) => {
    try {
      await notificationAPI.markRead(id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['notifications', 'unread-count'] }),
        queryClient.invalidateQueries({ queryKey: ['notifications', 'list'] }),
      ]);
    } catch {
      // ignore
    }
  };

  const initials = displayName
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || '')
    .join('') || 'QC';

  const todayLog = todayLogData?.log ?? null;
  const shouldPromptCheckIn =
    isInternalEmployee &&
    todayLogData !== undefined &&
    !todayLogData.exists &&
    !checkInDismissed;

  const checkInTimeFormatted = todayLog?.check_in_at
    ? new Date(todayLog.check_in_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : null;

  return (
    <div className="min-h-screen bg-[#101116] text-slate-100 font-sans flex">
      {/* Fixed 248px Sidebar (Original Design) */}
      <aside className="fixed inset-y-0 left-0 w-[248px] bg-[#141520] border-r border-slate-800 flex flex-col z-40">
        <div className="h-14 px-4 border-b border-slate-800 flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-md bg-indigo-600 flex items-center justify-center shrink-0">
            <Shield className="w-4 h-4 text-white" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-semibold tracking-tight text-white truncate">
              QUADE CONNECT
            </div>
            <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400 truncate">
              {activeRole.replace('_', ' ')}
            </div>
          </div>
        </div>

        <nav className="flex-1 py-4 space-y-0.5 overflow-y-auto" aria-label="Primary Navigation">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = isNavItemActive(item);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`flex items-center gap-3 px-4 py-2.5 text-sm font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-indigo-500/60 ${
                  active
                    ? 'bg-indigo-500/10 text-indigo-400 border-r-2 border-indigo-500'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/50'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </Link>
            );
          })}
        </nav>

        {/* Compact Daily Log Tracker Widget (Original Slate/Indigo Styling) */}
        {isInternalEmployee && (
          <div className="mx-3 mb-3 p-2.5 rounded-md bg-[#101116] border border-slate-800 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-indigo-400 flex items-center gap-1">
                <Clock className="w-3 h-3" /> Today&apos;s Log
              </span>
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${
                  todayLog?.status === 'Completed'
                    ? 'bg-emerald-500/10 text-emerald-400'
                    : todayLog
                    ? 'bg-indigo-500/10 text-indigo-300'
                    : 'bg-amber-500/10 text-amber-400'
                }`}
              >
                {todayLog?.status || 'Pending'}
              </span>
            </div>
            {todayLog ? (
              <div className="text-[11px] text-slate-400 leading-snug">
                In at <span className="font-mono text-slate-200">{checkInTimeFormatted || 'Today'}</span> ·{' '}
                <span className="text-slate-200">{todayLog.tasks_completed_today}</span> tasks ·{' '}
                <span className="font-mono text-slate-200">
                  {(todayLog.logged_hours_today || todayLog.total_hours || 0).toFixed(1)}h
                </span>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setCheckInDismissed(false)}
                className="w-full mt-1 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-medium"
              >
                Start My Day
              </button>
            )}
          </div>
        )}

        <div className="p-4 border-t border-slate-800 text-xs text-slate-400">
          <div className="flex items-center justify-between">
            <span className="truncate font-medium text-slate-300">{displayName}</span>
            <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-[10px] font-medium">
              Live
            </span>
          </div>
          {displayEmail && <div className="truncate text-[11px] text-slate-500 mt-0.5">{displayEmail}</div>}
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 ml-[248px] flex flex-col min-w-0">
        {/* Topbar (Original Design + Quick Search Ctrl+K & Check Out) */}
        <header className="sticky top-0 z-30 h-14 bg-[#141520]/95 backdrop-blur border-b border-slate-800 px-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <h1 className="text-base font-semibold tracking-tight text-white truncate">
              {resolvedTitle}
            </h1>
          </div>

          <div className="flex items-center gap-2.5 relative">
            {/* Compact Command Palette Trigger (Ctrl+K) */}
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              className="hidden sm:inline-flex items-center gap-2 px-2.5 py-1.5 rounded-md border border-slate-800 bg-[#101116] text-xs text-slate-400 hover:text-white hover:border-slate-700 transition-colors"
              title="Open Command Palette (Ctrl+K)"
            >
              <Search className="w-3.5 h-3.5 text-slate-400" />
              <span>Search</span>
              <kbd className="px-1 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-slate-300">
                Ctrl+K
              </kbd>
            </button>

            {/* EOD Check-Out Button */}
            {isInternalEmployee && (
              <button
                type="button"
                onClick={() => setCheckOutOpen(true)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border text-xs font-medium transition-colors ${
                  todayLog?.status === 'Completed'
                    ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                    : 'bg-[#101116] border-slate-800 text-slate-300 hover:text-white hover:border-slate-700'
                }`}
              >
                <Moon className="w-3.5 h-3.5" />
                <span>{todayLog?.status === 'Completed' ? 'Checked Out' : 'Check Out'}</span>
              </button>
            )}

            {/* Notification Bell */}
            <div className="relative">
              <button
                type="button"
                aria-label="Notifications"
                onClick={() => {
                  setNotifOpen((prev) => !prev);
                  setUserMenuOpen(false);
                }}
                className="relative p-2 rounded-md border border-slate-800 bg-[#101116] text-slate-300 hover:text-white hover:border-slate-700 transition-colors focus:outline-none focus:ring-2 focus:ring-indigo-500"
              >
                <Bell className="w-4 h-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-red-500 text-white text-[10px] font-semibold flex items-center justify-center">
                    {unreadCount > 99 ? '99+' : unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 bg-[#141520] border border-slate-800 rounded-lg shadow-xl z-50 overflow-hidden">
                  <div className="px-4 py-2.5 border-b border-slate-800 flex items-center justify-between">
                    <span className="text-xs font-semibold text-white uppercase tracking-wider">
                      Notifications
                    </span>
                    <button
                      type="button"
                      onClick={handleMarkAllRead}
                      className="text-xs text-indigo-400 hover:text-indigo-300 inline-flex items-center gap-1"
                    >
                      <CheckCheck className="w-3.5 h-3.5" />
                      Mark all read
                    </button>
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-slate-800">
                    {notifications.length === 0 ? (
                      <div className="p-4 text-xs text-slate-400 text-center">
                        No notifications yet.
                      </div>
                    ) : (
                      notifications.slice(0, 10).map((n) => (
                        <button
                          key={n.id}
                          type="button"
                          onClick={async () => {
                            await handleMarkOneRead(n.id);
                            setNotifOpen(false);
                            const targetUrl =
                              n.action_url ||
                              (n.entity_type === 'work_order' && n.entity_id
                                ? `/engineer/work-orders/${n.entity_id}`
                                : n.entity_type === 'project' && n.entity_id
                                ? `/projects/${n.entity_id}/workspace`
                                : null);
                            if (targetUrl) {
                              navigate(targetUrl);
                            }
                          }}
                          className={`w-full text-left px-4 py-2.5 hover:bg-slate-800/50 transition-colors ${
                            n.is_read ? 'opacity-60' : 'bg-indigo-500/5'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="text-xs font-medium text-white truncate flex items-center gap-1.5">
                              {!n.is_read && (
                                <span className="w-1.5 h-1.5 rounded-full bg-indigo-400 shrink-0" />
                              )}
                              <span className="truncate">{n.title}</span>
                            </div>
                          </div>
                          {n.message && (
                            <div className="text-[11px] text-slate-400 mt-0.5 line-clamp-2">
                              {n.message}
                            </div>
                          )}
                        </button>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* User Avatar Dropdown */}
            <div className="relative">
              <button
                type="button"
                aria-label="User menu"
                onClick={() => {
                  setUserMenuOpen((prev) => !prev);
                  setNotifOpen(false);
                }}
                className="flex items-center gap-2 pl-2 pr-3 py-1.5 rounded-md border border-slate-800 bg-[#101116] hover:border-slate-700 transition-colors focus:outline-none focus:ring-2 focus:ring-indigo-500"
              >
                <div className="w-6 h-6 rounded-md bg-indigo-600 text-white text-xs font-semibold flex items-center justify-center">
                  {initials}
                </div>
                <span className="text-xs font-medium text-slate-200 max-w-[120px] truncate">
                  {displayName}
                </span>
              </button>

              {userMenuOpen && (
                <div className="absolute right-0 mt-2 w-52 bg-[#141520] border border-slate-800 rounded-lg shadow-xl z-50 py-1">
                  <div className="px-3 py-2 border-b border-slate-800">
                    <div className="text-xs font-semibold text-white truncate">{displayName}</div>
                    <div className="text-[11px] text-slate-400 truncate">{displayEmail}</div>
                  </div>
                  <Link
                    to="/dashboard"
                    onClick={() => setUserMenuOpen(false)}
                    className="flex items-center gap-2 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800/60 hover:text-white"
                  >
                    <UserIcon className="w-3.5 h-3.5" />
                    My Dashboard
                  </Link>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="w-full flex items-center gap-2 px-3 py-2 text-xs text-red-400 hover:bg-red-500/10"
                  >
                    <LogOut className="w-3.5 h-3.5" />
                    Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Main Content Canvas */}
        <main className="flex-1 p-6 min-w-0">{children}</main>
      </div>

      {/* Command Palette (Ctrl+K) */}
      <CommandPaletteModal
        open={cmdOpen}
        onOpenChange={setCmdOpen}
        role={activeRole}
        onOpenCheckOut={isInternalEmployee ? () => setCheckOutOpen(true) : undefined}
      />

      {/* Daily Log Check-In & Check-Out Modals */}
      <MorningCheckInModal
        open={shouldPromptCheckIn}
        userName={displayName}
        onDismiss={normalizedRole === 'admin' ? () => setCheckInDismissed(true) : undefined}
        onSuccess={() => {
          setCheckInDismissed(true);
          void queryClient.invalidateQueries({ queryKey: ['employee', 'daily-log', 'today'] });
        }}
      />
      <EodCheckOutModal
        open={checkOutOpen}
        onClose={() => setCheckOutOpen(false)}
        onSuccess={() => {
          void queryClient.invalidateQueries({ queryKey: ['employee', 'daily-log', 'today'] });
        }}
      />
    </div>
  );
}
