import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertOctagon,
  ArrowRight,
  Clock,
  FolderKanban,
  ListChecks,
  Play,
  Square,
  Wrench,
} from 'lucide-react';
import DashboardLayout from '../../layouts/DashboardLayout';
import {
  dashboardAPI,
  engineerPhase5API,
  engineerWorkOrderAPI,
  projectAPI,
  type ProjectRecord,
  type WorkOrderRecord,
} from '../../lib/api';

export default function EngineerDashboard() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const activeTab = (searchParams.get('tab') || 'overview').toLowerCase();
  const queryClient = useQueryClient();
  const [timerBusyId, setTimerBusyId] = useState<string | null>(null);
  const [timerError, setTimerError] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard', 'engineer'],
    queryFn: () => dashboardAPI.getEngineer(),
    staleTime: 30000,
  });

  const { data: projectsRes } = useQuery({
    queryKey: ['engineerProjects'],
    queryFn: () => projectAPI.list({ page_size: 100 }),
    staleTime: 30000,
  });
  const projects: ProjectRecord[] = projectsRes?.items ?? [];

  const { data: activeTimerData } = useQuery({
    queryKey: ['engineer', 'active-timer'],
    queryFn: () => engineerWorkOrderAPI.getActiveTimer(),
    staleTime: 30000,
  });

  const { data: phase5WorkOrdersRes } = useQuery({
    queryKey: ['engineer', 'work-orders'],
    queryFn: () => engineerPhase5API.listWorkOrders(false),
    staleTime: 20000,
  });
  const activeAndRejectedWos: WorkOrderRecord[] = phase5WorkOrdersRes?.items ?? [];
  const rejectedWos = activeAndRejectedWos.filter(
    (w) =>
      (w.status || '').toLowerCase().includes('reject') ||
      (w.qc_status || '').toLowerCase().includes('reject')
  );

  const activeWorkOrderId = activeTimerData?.active?.work_order_id || null;

  const handleStartTimer = async (workOrderId: string) => {
    setTimerError(null);
    setTimerBusyId(workOrderId);
    try {
      await engineerWorkOrderAPI.startTimer(workOrderId);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['engineer', 'active-timer'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard', 'engineer'] }),
      ]);
    } catch (err) {
      setTimerError((err as Error).message || 'Could not start timer');
    } finally {
      setTimerBusyId(null);
    }
  };

  const handleStopTimer = async (workOrderId: string) => {
    setTimerError(null);
    setTimerBusyId(workOrderId);
    try {
      await engineerWorkOrderAPI.stopTimer();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['engineer', 'active-timer'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard', 'engineer'] }),
      ]);
    } catch (err) {
      setTimerError((err as Error).message || 'Could not stop timer');
    } finally {
      setTimerBusyId(null);
    }
  };

  const rejectedCount = data?.action_required.length ?? 0;

  return (
    <DashboardLayout title="Engineer Workspace">
      <div className="space-y-6">
        {(error || timerError) && (
          <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs">
            {timerError || (error as Error).message}
          </div>
        )}

        {/* Row 3 Banner (surfaced clearly when QC rejections exist) */}
        {!isLoading && rejectedCount > 0 && data && (
          <Link
            to={`/projects/${data.action_required[0].project_id}/work-orders/${data.action_required[0].id}`}
            className="block p-4 rounded-lg bg-red-500/10 border border-red-500/40 hover:bg-red-500/15 transition-colors"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <AlertOctagon className="w-5 h-5 text-red-400 shrink-0" />
                <div>
                  <div className="text-sm font-semibold text-red-300">
                    You have {rejectedCount} rejected drawing{rejectedCount === 1 ? '' : 's'}. Click to fix.
                  </div>
                  <div className="text-xs text-red-400/90 mt-0.5">
                    Latest rejection: {data.action_required[0].code} — {data.action_required[0].qc_notes}
                  </div>
                </div>
              </div>
              <ArrowRight className="w-4 h-4 text-red-300 shrink-0" />
            </div>
          </Link>
        )}

        {/* Row 1: 3 KPI Cards */}
        {isLoading || !data ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {Array.from({ length: 3 }).map((_, i) => (
              <div
                key={i}
                className="bg-[#141520] border border-slate-800 rounded-lg p-4 animate-pulse space-y-3"
              >
                <div className="h-3 w-24 bg-slate-800 rounded" />
                <div className="h-7 w-16 bg-slate-800 rounded" />
              </div>
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                  Tasks Today
                </span>
                <ListChecks className="w-4 h-4 text-indigo-400" />
              </div>
              <div className="mt-2 text-2xl font-semibold tracking-tight text-white">
                {data.my_tasks_today}
              </div>
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                  Hours Logged
                </span>
                <Clock className="w-4 h-4 text-emerald-400" />
              </div>
              <div className="mt-2 text-2xl font-semibold tracking-tight text-white">
                {data.my_hours_logged.toFixed(1)}h
              </div>
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                  Rejected Tasks
                </span>
                <AlertOctagon className="w-4 h-4 text-red-400" />
              </div>
              <div
                className={`mt-2 text-2xl font-semibold tracking-tight ${
                  rejectedCount > 0 ? 'text-red-400' : 'text-emerald-400'
                }`}
              >
                {rejectedCount}
              </div>
            </div>
          </div>
        )}

        {/* Assigned Projects View (Admin-style project list for Engineers) */}
        {(activeTab === 'projects' || activeTab === 'overview') && (
          <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FolderKanban className="w-4 h-4 text-indigo-400" />
                <h2 className="text-sm font-semibold text-white">Assigned Projects ({projects.length})</h2>
              </div>
              <span className="text-xs text-slate-400">Click any project to open workspace</span>
            </div>
            {projects.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400">
                No projects assigned to your account yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#101116] text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="p-3">Project</th>
                      <th className="p-3">Client</th>
                      <th className="p-3">Stage</th>
                      <th className="p-3 text-right">Workspace</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {projects.map((p) => (
                      <tr
                        key={p.id}
                        onClick={() => navigate(`/projects/${p.id}/workspace`)}
                        className="hover:bg-slate-800/40 cursor-pointer transition-colors"
                      >
                        <td className="p-3">
                          <span className="font-mono text-indigo-400 mr-2">{p.project_number}</span>
                          <span className="font-medium text-white">{p.name}</span>
                        </td>
                        <td className="p-3 text-slate-300">{p.customer_name || 'Client'}</td>
                        <td className="p-3">
                          <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-700 text-[11px]">
                            {p.workflow_state || p.status}
                          </span>
                        </td>
                        <td className="p-3 text-right">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              navigate(`/projects/${p.id}/workspace`);
                            }}
                            className="px-2.5 py-1 rounded bg-indigo-600/20 hover:bg-indigo-600 text-indigo-300 hover:text-white text-xs font-medium"
                          >
                            Open Workspace
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* Row 2: Focus List with Start Timer */}
        {activeTab !== 'projects' && (
        <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Wrench className="w-4 h-4 text-indigo-400" />
              <h2 className="text-sm font-semibold text-white">Today&apos;s Focus List</h2>
            </div>
            <span className="text-xs text-slate-400">
              {data?.today_tasks.length ?? 0} assigned item{(data?.today_tasks.length ?? 0) === 1 ? '' : 's'}
            </span>
          </div>

          {isLoading || !data ? (
            <div className="p-4 space-y-2 animate-pulse">
              {Array.from({ length: 4 }).map((_, i) => (
                <div key={i} className="h-11 bg-slate-800/60 rounded" />
              ))}
            </div>
          ) : data.today_tasks.length === 0 && activeAndRejectedWos.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-400">
              No pending engineering tasks assigned to you right now.
            </div>
          ) : (
            <div className="divide-y divide-slate-800">
              {/* Surface any Formal QC Rejected Work Orders prominently in Red with QC Notes */}
              {rejectedWos.map((wo) => (
                <div
                  key={`rej-${wo.id}`}
                  className="px-4 py-3.5 bg-red-500/10 border-l-4 border-l-red-500 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="px-2 py-0.5 rounded bg-red-600 text-white text-[10px] font-semibold uppercase">
                        Rejected by QC
                      </span>
                      <Link
                        to={`/engineer/work-orders/${wo.id}`}
                        className="text-xs font-mono text-red-300 font-semibold hover:underline"
                      >
                        {wo.code || wo.wo_number}
                      </Link>
                      <span className="text-xs font-medium text-white truncate">
                        {wo.room_name || wo.description || wo.scope}
                      </span>
                    </div>
                    <div className="text-xs text-red-300/90 flex items-center gap-1.5">
                      <AlertOctagon className="w-3.5 h-3.5 shrink-0" />
                      <span>QC Rejection Notes: {wo.qc_notes || 'Revision required — open workspace to fix and resubmit.'}</span>
                    </div>
                  </div>
                  <Link
                    to={`/engineer/work-orders/${wo.id}`}
                    className="px-3 py-1.5 rounded bg-red-600 hover:bg-red-500 text-white text-xs font-medium inline-flex items-center gap-1.5 shrink-0"
                  >
                    <span>Fix &amp; Resubmit</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </Link>
                </div>
              ))}

              {data.today_tasks.map((task) => {
                const isRunning = activeWorkOrderId === task.work_order_id;
                const isBusy = timerBusyId === task.work_order_id;
                const isTaskRejected = (task.status || '').toLowerCase().includes('reject');
                return (
                  <div
                    key={task.id}
                    className={`px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 transition-colors ${
                      isTaskRejected ? 'bg-red-500/5 hover:bg-red-500/10' : 'hover:bg-slate-800/40'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <Link
                          to={`/engineer/work-orders/${task.work_order_id}`}
                          className={`text-xs font-mono hover:underline ${
                            isTaskRejected ? 'text-red-400 font-semibold' : 'text-indigo-400'
                          }`}
                        >
                          {task.code}
                        </Link>
                        <span className="text-xs font-medium text-white truncate">{task.title}</span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5">
                        {task.room_name || 'Millwork Scope'} · Est {task.estimated_hours.toFixed(1)}h · Logged{' '}
                        {task.actual_hours.toFixed(1)}h · Status: {task.status}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {isRunning ? (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleStopTimer(task.work_order_id)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-red-600 hover:bg-red-500 text-white text-xs font-medium transition-colors disabled:opacity-50"
                        >
                          <Square className="w-3.5 h-3.5 fill-current" />
                          Stop Timer
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleStartTimer(task.work_order_id)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium transition-colors disabled:opacity-50"
                        >
                          <Play className="w-3.5 h-3.5 fill-current" />
                          Start Timer
                        </button>
                      )}
                      <Link
                        to={`/engineer/work-orders/${task.work_order_id}`}
                        className="px-2.5 py-1.5 rounded border border-slate-700 hover:border-slate-600 text-slate-300 text-xs font-medium"
                      >
                        Open 6-Tab Workspace
                      </Link>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
        )}
      </div>
    </DashboardLayout>
  );
}
