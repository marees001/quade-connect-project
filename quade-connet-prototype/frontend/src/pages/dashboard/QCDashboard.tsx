import React from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  CheckCircle2,
  ClipboardCheck,
  Cpu,
  Eye,
  FolderKanban,
  History,
  XCircle,
} from 'lucide-react';
import DashboardLayout from '../../layouts/DashboardLayout';
import QCAutomationPanel from '../../components/QCAutomationPanel';
import { dashboardAPI, projectAPI, type ProjectRecord } from '../../lib/api';

export default function QCDashboard() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const activeTab = (searchParams.get('tab') || 'overview').toLowerCase();
  const focusedWorkOrderId = searchParams.get('workOrderId') || undefined;

  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard', 'qc'],
    queryFn: () => dashboardAPI.getQC(),
    staleTime: 30000,
  });

  const { data: projectsRes } = useQuery({
    queryKey: ['qcProjects'],
    queryFn: () => projectAPI.list({ page_size: 100 }),
    staleTime: 30000,
  });
  const projects: ProjectRecord[] = projectsRes?.items ?? [];

  return (
    <DashboardLayout title="QC Review Center">
      <div className="space-y-6">
        {error && (
          <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs">
            Failed to load QC metrics: {(error as Error).message}
          </div>
        )}

        {/* QC Automation Studio (R1-R6 + B1 S3 Drawing Audit) */}
        {activeTab === 'automation' && (
          <QCAutomationPanel
            queue={data?.queue ?? []}
            initialWorkOrderId={focusedWorkOrderId}
          />
        )}

        {/* Row 1: 3 KPI Cards */}
        {activeTab !== 'automation' && (isLoading || !data ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {Array.from({ length: 3 }).map((_, i) => (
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
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                  Pending Reviews
                </span>
                <ClipboardCheck className="w-4 h-4 text-amber-400" />
              </div>
              <div className="mt-2 text-2xl font-semibold tracking-tight text-amber-400">
                {data.pending_reviews}
              </div>
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                  Approved Today
                </span>
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              </div>
              <div className="mt-2 text-2xl font-semibold tracking-tight text-emerald-400">
                {data.approved_today}
              </div>
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                  Rejected Today
                </span>
                <XCircle className="w-4 h-4 text-red-400" />
              </div>
              <div className="mt-2 text-2xl font-semibold tracking-tight text-red-400">
                {data.rejected_today}
              </div>
            </div>
          </div>
        ))}

        {/* Quick Launch Banner to S3 QC Automation on Overview */}
        {activeTab === 'overview' && (
          <div className="bg-[#141520] border border-indigo-500/30 rounded-lg p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-md bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center text-indigo-300 shrink-0">
                <Cpu className="w-4 h-4" />
              </div>
              <div>
                <div className="text-sm font-semibold text-white">S3 Automated Drawing QC (R1–R6 + B1)</div>
                <div className="text-xs text-slate-400">
                  Run automated Title Block, Cross-Sheet Matrix, Scale, Arch Ref &amp; Material Tag audits directly on S3 shop drawings.
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => navigate('/dashboard/qc?tab=automation')}
              className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium shrink-0"
            >
              Open QC Automation
            </button>
          </div>
        )}

        {/* Projects List (Admin-style navigation for QC Reviewers) */}
        {(activeTab === 'projects' || activeTab === 'overview') && (
          <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FolderKanban className="w-4 h-4 text-indigo-400" />
                <h2 className="text-sm font-semibold text-white">Projects for QC Inspection ({projects.length})</h2>
              </div>
              <span className="text-xs text-slate-400">Click any project to inspect shop drawings</span>
            </div>
            {projects.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-400">No projects currently assigned for QC.</div>
            ) : (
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
                    {projects.map((p) => (
                      <tr
                        key={p.id}
                        onClick={() => navigate(`/projects/${p.id}/workspace?tab=shop-drawings`)}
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
                              navigate(`/projects/${p.id}/workspace?tab=shop-drawings`);
                            }}
                            className="px-2.5 py-1 rounded bg-indigo-600/20 hover:bg-indigo-600 text-indigo-300 hover:text-white text-xs font-medium"
                          >
                            Inspect Drawings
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

        {/* Row 2: Dense QC Queue Table */}
        {(activeTab === 'overview' || activeTab === 'queue') && (
        <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Ready for QC Queue</h2>
            <span className="text-xs text-slate-400">{data?.queue.length ?? 0} awaiting review</span>
          </div>

          {isLoading || !data ? (
            <div className="p-4 space-y-2 animate-pulse">
              {Array.from({ length: 4 }).map((_, i) => (
                <div key={i} className="h-9 bg-slate-800/60 rounded" />
              ))}
            </div>
          ) : data.queue.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-400">
              No work orders are currently waiting for QC review.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#101116] border-b border-slate-800 text-slate-400 uppercase tracking-wider">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">WO Code</th>
                    <th className="px-4 py-2.5 font-medium">Room</th>
                    <th className="px-4 py-2.5 font-medium">Engineer</th>
                    <th className="px-4 py-2.5 font-medium">Submitted Date</th>
                    <th className="px-4 py-2.5 font-medium text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {data.queue.map((wo) => (
                    <tr key={wo.id} className="hover:bg-slate-800/40 transition-colors">
                      <td className="px-4 py-2 font-mono text-indigo-400 whitespace-nowrap">
                        {wo.code}
                      </td>
                      <td className="px-4 py-2 text-white font-medium truncate max-w-[220px]">
                        {wo.room_name}
                      </td>
                      <td className="px-4 py-2 text-slate-300 whitespace-nowrap">
                        {wo.engineer_name}
                      </td>
                      <td className="px-4 py-2 text-slate-400 whitespace-nowrap">
                        {wo.submitted_date ? new Date(wo.submitted_date).toLocaleDateString() : '—'}
                      </td>
                      <td className="px-4 py-2 text-right whitespace-nowrap space-x-2">
                        <button
                          type="button"
                          onClick={() => navigate(`/dashboard/qc?tab=automation&workOrderId=${wo.id}`)}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-emerald-600/20 hover:bg-emerald-600 text-emerald-300 hover:text-white border border-emerald-500/30 font-medium transition-colors"
                        >
                          <Cpu className="w-3.5 h-3.5" />
                          <span>Auto QC Inspect</span>
                        </button>
                        <Link
                          to={`/projects/${wo.project_id}/work-orders/${wo.id}`}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-medium transition-colors"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          Review
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        )}

        {/* Row 3: QC Recent History */}
        {(activeTab === 'overview' || activeTab === 'history') && (
        <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center gap-2">
            <History className="w-4 h-4 text-indigo-400" />
            <h2 className="text-sm font-semibold text-white">Recent QC Actions</h2>
          </div>

          {isLoading || !data ? (
            <div className="p-4 space-y-2 animate-pulse">
              {Array.from({ length: 3 }).map((_, i) => (
                <div key={i} className="h-8 bg-slate-800/60 rounded" />
              ))}
            </div>
          ) : data.recent_history.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-400">
              No recent QC approvals or rejections recorded for your account.
            </div>
          ) : (
            <div className="divide-y divide-slate-800">
              {data.recent_history.map((item) => (
                <div key={item.id} className="px-4 py-2.5 flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2.5 min-w-0">
                    {item.action === 'Approved' ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                    ) : (
                      <XCircle className="w-4 h-4 text-red-400 shrink-0" />
                    )}
                    <span
                      className={`font-medium ${
                        item.action === 'Approved' ? 'text-emerald-400' : 'text-red-400'
                      }`}
                    >
                      {item.action} {item.wo_code}
                    </span>
                    {item.notes && (
                      <span className="text-slate-400 truncate max-w-[340px]">— {item.notes}</span>
                    )}
                  </div>
                  <span className="text-[11px] text-slate-500 shrink-0">
                    {item.timestamp ? new Date(item.timestamp).toLocaleString() : ''}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
        )}
      </div>
    </DashboardLayout>
  );
}
