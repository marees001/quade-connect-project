import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  BarChart,
  Bar,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  ArrowRight,
  Calculator,
  ClipboardList,
  FolderKanban,
  Search,
  UserPlus,
} from 'lucide-react';
import DashboardLayout from '../../layouts/DashboardLayout';
import AdminReviewQueue from '../../components/AdminReviewQueue';
import EmployeeKpiTab from '../../components/EmployeeKpiTab';
import { dashboardAPI, projectAPI, tokenManager, type ProjectRecord } from '../../lib/api';

export default function PEDashboard() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const activeTab = (searchParams.get('tab') || 'overview').toLowerCase();
  const [searchQuery, setSearchQuery] = useState('');

  const roleLabel =
    (tokenManager.getUserRole() || '').toUpperCase() === 'TEAM_LEAD'
      ? 'Team Lead Command Center'
      : 'Product Engineer Command Center';

  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard', 'product-engineer'],
    queryFn: () => dashboardAPI.getProductEngineer(),
    staleTime: 30000,
  });

  const { data: projectsRes, isLoading: projectsLoading } = useQuery({
    queryKey: ['peProjects'],
    queryFn: () => projectAPI.list({ page_size: 100 }),
    staleTime: 30000,
  });
  const projects: ProjectRecord[] = projectsRes?.items ?? [];
  const filteredProjects = projects.filter((p) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      p.name.toLowerCase().includes(q) ||
      p.project_number.toLowerCase().includes(q) ||
      (p.customer_name || '').toLowerCase().includes(q)
    );
  });

  const pageTitle =
    activeTab === 'projects'
      ? `${roleLabel} — Projects`
      : activeTab === 'work-orders'
      ? `${roleLabel} — Work Orders`
      : activeTab === 'review-queue'
      ? `${roleLabel} — Review Queue`
      : activeTab === 'kpi'
      ? `${roleLabel} — KPI & Performance`
      : roleLabel;

  return (
    <DashboardLayout title={pageTitle}>
      <div className="space-y-6">
        {activeTab === 'kpi' && <EmployeeKpiTab />}
        {error && (
          <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs">
            Failed to load metrics: {(error as Error).message}
          </div>
        )}

        {/* ══ OVERVIEW VIEW ══ */}
        {activeTab === 'overview' && (
          <>
            {/* Row 1: 4 KPI Cards (Admin-style density, role-scoped without financials) */}
            {isLoading || !data ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {Array.from({ length: 4 }).map((_, i) => (
                  <div
                    key={i}
                    className="bg-[#141520] border border-slate-800 rounded-lg p-4 animate-pulse space-y-3"
                  >
                    <div className="h-3 w-28 bg-slate-800 rounded" />
                    <div className="h-7 w-16 bg-slate-800 rounded" />
                  </div>
                ))}
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 font-medium">Active projects</span>
                    <FolderKanban className="w-4 h-4 text-indigo-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-white tabular-nums">
                    {projects.length}
                  </div>
                </div>

                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 font-medium">Unassigned WOs</span>
                    <ClipboardList className="w-4 h-4 text-amber-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-amber-400 tabular-nums">
                    {data.unassigned_work_orders}
                  </div>
                </div>

                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 font-medium">Pending estimations</span>
                    <Calculator className="w-4 h-4 text-indigo-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-white tabular-nums">
                    {data.pending_estimations}
                  </div>
                </div>

                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 font-medium">QC rejections</span>
                    <AlertTriangle className="w-4 h-4 text-red-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-red-400 tabular-nums">
                    {data.rejected_by_qc}
                  </div>
                </div>
              </div>
            )}

            {/* Row 2: Engineer Workload BarChart */}
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
              <h2 className="text-sm font-semibold text-white mb-4">Workload per Engineer (Assigned Hours)</h2>
              {isLoading || !data ? (
                <div className="h-64 bg-slate-800/50 rounded animate-pulse" />
              ) : data.engineer_workload.length === 0 ? (
                <div className="h-48 flex items-center justify-center text-xs text-slate-400">
                  No engineer allocations recorded yet.
                </div>
              ) : (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.engineer_workload}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="engineer_name" stroke="#94a3b8" fontSize={12} />
                      <YAxis stroke="#94a3b8" fontSize={12} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#141520',
                          borderColor: '#1e293b',
                          borderRadius: '6px',
                          fontSize: '12px',
                          color: '#f8fafc',
                        }}
                      />
                      <Bar dataKey="assigned_hours" fill="#6366f1" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            {/* Row 3: Projects Portfolio Quick Access */}
            <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Active Projects</h2>
                <Link
                  to="/dashboard/product-engineer?tab=projects"
                  className="text-xs text-indigo-400 hover:underline inline-flex items-center gap-1"
                >
                  <span>View all</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#101116] text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="p-3">Project</th>
                      <th className="p-3">Client</th>
                      <th className="p-3">Stage</th>
                      <th className="p-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {projects.slice(0, 6).map((p) => (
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
            </div>
          </>
        )}

        {/* ══ PROJECTS VIEW ══ */}
        {activeTab === 'projects' && (
          <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-white">Projects Portfolio ({filteredProjects.length})</h2>
                <p className="text-xs text-slate-400">
                  Click any project to manage work orders, review shop drawings, and submit final diagrams to the client.
                </p>
              </div>
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search projects..."
                  className="bg-[#0b0d14] border border-slate-800 rounded-md pl-8 pr-3 py-1.5 text-xs text-white w-56"
                />
              </div>
            </div>

            {projectsLoading ? (
              <div className="space-y-2 animate-pulse">
                {Array.from({ length: 4 }).map((_, i) => (
                  <div key={i} className="h-10 bg-slate-800/60 rounded" />
                ))}
              </div>
            ) : filteredProjects.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400 border border-dashed border-slate-800 rounded-lg">
                No projects found.
              </div>
            ) : (
              <div className="overflow-x-auto border border-slate-800 rounded-lg">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#101116] text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="p-3">Project</th>
                      <th className="p-3">Client</th>
                      <th className="p-3">Location</th>
                      <th className="p-3">Workflow Stage</th>
                      <th className="p-3 text-right">Workspace</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {filteredProjects.map((p) => (
                      <tr
                        key={p.id}
                        onClick={() => navigate(`/projects/${p.id}/workspace`)}
                        className="hover:bg-slate-800/40 cursor-pointer transition-colors"
                      >
                        <td className="p-3">
                          <div className="font-medium text-white">{p.name}</div>
                          <div className="text-[11px] font-mono text-indigo-400">{p.project_number}</div>
                        </td>
                        <td className="p-3 text-slate-300">{p.customer_name || 'Client'}</td>
                        <td className="p-3 text-slate-400">{p.site_location || '—'}</td>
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
                            className="px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium"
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

        {/* ══ WORK ORDERS VIEW (Unassigned & Estimation Queue) ══ */}
        {(activeTab === 'overview' || activeTab === 'work-orders') && (
          <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Action Required — Unassigned Work Orders</h2>
              <span className="text-xs text-amber-400 font-medium">
                {data?.unassigned_list.length ?? 0} awaiting engineer
              </span>
            </div>

            {isLoading || !data ? (
              <div className="p-4 space-y-2 animate-pulse">
                {Array.from({ length: 4 }).map((_, i) => (
                  <div key={i} className="h-10 bg-slate-800/60 rounded" />
                ))}
              </div>
            ) : data.unassigned_list.length === 0 ? (
              <div className="p-6 text-center text-xs text-emerald-400">
                All work orders are currently assigned to an engineer.
              </div>
            ) : (
              <div className="divide-y divide-slate-800">
                {data.unassigned_list.map((wo) => (
                  <div
                    key={wo.id}
                    className="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-slate-800/40 transition-colors"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono text-indigo-400">{wo.code}</span>
                        <span className="text-xs font-medium text-white truncate">{wo.title}</span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5">
                        {wo.room_name || 'General'} &middot; {wo.estimated_hours.toFixed(1)}h est &middot; Priority: {wo.priority}
                      </div>
                    </div>
                    <Link
                      to={`/projects/${wo.project_id}/workspace?tab=work-orders&workOrderId=${wo.id}`}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium shrink-0 transition-colors"
                    >
                      <UserPlus className="w-3.5 h-3.5" />
                      <span>Assign in Workspace</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </Link>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* ══ REVIEW QUEUE VIEW ══ */}
        {activeTab === 'review-queue' && <AdminReviewQueue />}
      </div>
    </DashboardLayout>
  );
}
