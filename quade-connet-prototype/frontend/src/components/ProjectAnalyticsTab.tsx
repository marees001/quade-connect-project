import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  PieChart as PieChartIcon,
  CheckCircle2,
  AlertTriangle,
  Clock,
  RefreshCw,
} from 'lucide-react';
import { projectAnalyticsAPI, type ProjectAnalyticsResponse } from '../lib/api';

interface ProjectAnalyticsTabProps {
  projectId: string;
}

const PIE_COLORS = ['#a98ae8', '#36c9c0', '#f0b45a', '#f87171', '#60a5fa', '#34d399', '#c084fc'];

export default function ProjectAnalyticsTab({ projectId }: ProjectAnalyticsTabProps) {
  const [data, setData] = useState<ProjectAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await projectAnalyticsAPI.get(projectId);
      setData(res);
    } catch (err: any) {
      setError(err?.message || 'Could not load project analytics.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAnalytics();
  }, [projectId]);

  if (loading && !data) {
    return (
      <div className="bg-[#141520] border border-[#25273a] rounded-xl p-8 text-center text-xs text-[#8c8d9e]">
        Calculating live SQLAlchemy project analytics...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="bg-[#141520] border border-[#ef4444]/40 rounded-xl p-6 text-xs text-[#f87171] flex items-center justify-between">
        <span>{error || 'Analytics unavailable.'}</span>
        <button
          type="button"
          onClick={() => void loadAnalytics()}
          className="px-3 py-1.5 rounded-lg bg-[#25273a] text-white font-semibold"
        >
          Retry
        </button>
      </div>
    );
  }

  const totalRejections = data.qc_rejection_reasons.reduce((sum, r) => sum + r.count, 0);
  const maxWorkloadHours = Math.max(
    1,
    ...data.engineer_workload.map((e) => Math.max(e.estimated_hours, e.actual_hours))
  );

  let cumulativeAngle = 0;
  const pieSlices = data.qc_rejection_reasons.map((item, idx) => {
    const fraction = totalRejections > 0 ? item.count / totalRejections : 0;
    const startAngle = cumulativeAngle;
    const endAngle = cumulativeAngle + fraction * 360;
    cumulativeAngle = endAngle;

    const toRad = (deg: number) => ((deg - 90) * Math.PI) / 180;
    const r = 72;
    const cx = 90;
    const cy = 90;
    const x1 = cx + r * Math.cos(toRad(startAngle));
    const y1 = cy + r * Math.sin(toRad(startAngle));
    const x2 = cx + r * Math.cos(toRad(endAngle));
    const y2 = cy + r * Math.sin(toRad(endAngle));
    const largeArc = endAngle - startAngle > 180 ? 1 : 0;

    const path =
      fraction >= 0.9999
        ? `M ${cx} ${cy - r} A ${r} ${r} 0 1 1 ${cx - 0.01} ${cy - r} Z`
        : `M ${cx} ${cy} L ${x1} ${y1} A ${r} ${r} 0 ${largeArc} 1 ${x2} ${y2} Z`;

    return {
      ...item,
      color: PIE_COLORS[idx % PIE_COLORS.length],
      path,
      pct: totalRejections > 0 ? Math.round((item.count / totalRejections) * 100) : 0,
    };
  });

  return (
    <div className="space-y-5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-extrabold text-white flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-[#a98ae8]" />
            <span>Live Project Analytics &middot; {data.project_name}</span>
          </h3>
          <p className="text-[11px] text-[#8c8d9e] mt-0.5">
            Computed directly from WBS tasks, work order statuses, QC 101 responses, and logged hours (zero mock numbers).
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAnalytics()}
          className="px-3 py-1.5 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] border border-[#2a2c40] text-white font-semibold inline-flex items-center gap-1.5"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-[#a98ae8] ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Live Data</span>
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-[#141520] border border-[#25273a] rounded-xl p-4 space-y-2">
          <div className="flex items-center justify-between text-[#8c8d9e]">
            <span>Project Completion (WBS)</span>
            <CheckCircle2 className="w-4 h-4 text-[#36c9c0]" />
          </div>
          <div className="text-2xl font-mono font-extrabold text-white">
            {data.completion_percent.toFixed(1)}%
          </div>
          <div className="h-2 bg-[#10111a] rounded-full overflow-hidden border border-[#25273a]">
            <div
              className="h-full bg-gradient-to-r from-[#a98ae8] to-[#36c9c0]"
              style={{ width: `${Math.min(data.completion_percent, 100)}%` }}
            />
          </div>
          <div className="text-[11px] text-[#8c8d9e]">
            {data.completed_wbs_tasks} / {data.total_wbs_tasks} WBS tasks completed
          </div>
        </div>

        <div className="bg-[#141520] border border-[#25273a] rounded-xl p-4 space-y-1.5">
          <div className="flex items-center justify-between text-[#8c8d9e]">
            <span>Work Orders</span>
            <BarChart3 className="w-4 h-4 text-[#a98ae8]" />
          </div>
          <div className="text-2xl font-mono font-extrabold text-white">
            {data.status_breakdown?.Completed || 0} / {data.total_work_orders}
          </div>
          <div className="text-[11px] text-[#36c9c0]">
            {data.total_work_orders > 0
              ? (((data.status_breakdown?.Completed || 0) / data.total_work_orders) * 100).toFixed(1)
              : '0.0'}
            % Work Orders approved
          </div>
        </div>

        <div className="bg-[#141520] border border-[#25273a] rounded-xl p-4 space-y-1.5">
          <div className="flex items-center justify-between text-[#8c8d9e]">
            <span>Estimated vs Actual Hours</span>
            <Clock className="w-4 h-4 text-[#f0b45a]" />
          </div>
          <div className="text-2xl font-mono font-extrabold text-[#f0b45a]">
            {data.estimated_vs_actual.total_actual_hours.toFixed(1)}h /{' '}
            {data.estimated_vs_actual.total_estimated_hours.toFixed(1)}h
          </div>
          <div className="text-[11px] text-[#8c8d9e]">
            Budget utilization:{' '}
            <strong className="text-white">
              {data.estimated_vs_actual.total_estimated_hours > 0
                ? `${Math.round(
                    (data.estimated_vs_actual.total_actual_hours /
                      data.estimated_vs_actual.total_estimated_hours) *
                      100
                  )}%`
                : '0%'}
            </strong>
          </div>
        </div>

        <div className="bg-[#141520] border border-[#25273a] rounded-xl p-4 space-y-1.5">
          <div className="flex items-center justify-between text-[#8c8d9e]">
            <span>QC Rejections &amp; Awaiting QC</span>
            <AlertTriangle className="w-4 h-4 text-[#f87171]" />
          </div>
          <div className="text-2xl font-mono font-extrabold text-[#f87171]">
            {data.status_breakdown?.Rejected || 0} Rejected
          </div>
          <div className="text-[11px] text-[#a5a3b2]">
            {data.status_breakdown?.['Awaiting QC'] || 0} awaiting QC &middot;{' '}
            {data.status_breakdown?.['In Progress'] || 0} in progress
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-[#25273a] pb-3">
            <h4 className="text-sm font-bold text-white flex items-center gap-2">
              <PieChartIcon className="w-4 h-4 text-[#a98ae8]" />
              <span>QC Rejection Reasons</span>
            </h4>
            <span className="text-[11px] text-[#8c8d9e] font-mono">
              {totalRejections} recorded failure(s)
            </span>
          </div>

          {totalRejections === 0 ? (
            <div className="py-10 text-center text-[#8c8d9e]">
              No QC rejections recorded for this project yet.
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row items-center gap-6">
              <svg viewBox="0 0 180 180" className="w-44 h-44 shrink-0">
                {pieSlices.map((s) => (
                  <path key={s.reason} d={s.path} fill={s.color} stroke="#141520" strokeWidth="2" />
                ))}
                <circle cx="90" cy="90" r="38" fill="#141520" />
                <text x="90" y="88" textAnchor="middle" fill="#ffffff" fontSize="16" fontWeight="800">
                  {totalRejections}
                </text>
                <text x="90" y="104" textAnchor="middle" fill="#8c8d9e" fontSize="9">
                  FAILS
                </text>
              </svg>

              <div className="flex-1 w-full space-y-2">
                {pieSlices.map((s) => (
                  <div key={s.reason} className="flex items-center justify-between gap-2 text-[11px]">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className="w-2.5 h-2.5 rounded-sm shrink-0"
                        style={{ backgroundColor: s.color }}
                      />
                      <span className="text-[#f3f2f7] truncate">{s.reason}</span>
                    </div>
                    <span className="font-mono font-bold text-[#a5a3b2] shrink-0">
                      {s.count} ({s.pct}%)
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-[#25273a] pb-3">
            <h4 className="text-sm font-bold text-white flex items-center gap-2">
              <BarChart3 className="w-4 h-4 text-[#36c9c0]" />
              <span>Engineer Workload (Est. vs Actual Hours)</span>
            </h4>
            <div className="flex items-center gap-3 text-[10px]">
              <span className="inline-flex items-center gap-1 text-[#a98ae8]">
                <span className="w-2 h-2 rounded-xs bg-[#a98ae8]" /> Est
              </span>
              <span className="inline-flex items-center gap-1 text-[#36c9c0]">
                <span className="w-2 h-2 rounded-xs bg-[#36c9c0]" /> Actual
              </span>
            </div>
          </div>

          {data.engineer_workload.length === 0 ? (
            <div className="py-10 text-center text-[#8c8d9e]">
              No engineers assigned to Work Orders in this project yet.
            </div>
          ) : (
            <div className="space-y-3.5">
              {data.engineer_workload.map((eng) => {
                const estPct = Math.round((eng.estimated_hours / maxWorkloadHours) * 100);
                const actPct = Math.round((eng.actual_hours / maxWorkloadHours) * 100);
                return (
                  <div key={eng.engineer_id} className="space-y-1.5">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-bold text-white">{eng.engineer_name}</span>
                      <span className="font-mono text-[#8c8d9e]">
                        {eng.completed_work_orders}/{eng.work_orders_count} WOs &middot;{' '}
                        <strong className="text-[#36c9c0]">{eng.actual_hours.toFixed(1)}h</strong> /{' '}
                        {eng.estimated_hours.toFixed(1)}h
                      </span>
                    </div>
                    <div className="space-y-1">
                      <div className="h-2 bg-[#10111a] rounded-full overflow-hidden">
                        <div
                          className="h-full bg-[#a98ae8] rounded-full"
                          style={{ width: `${Math.max(estPct, 2)}%` }}
                        />
                      </div>
                      <div className="h-2 bg-[#10111a] rounded-full overflow-hidden">
                        <div
                          className="h-full bg-[#36c9c0] rounded-full"
                          style={{ width: `${Math.max(actPct, 2)}%` }}
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
