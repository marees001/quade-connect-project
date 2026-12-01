import React, { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import {
  Activity,
  AlertTriangle,
  Award,
  BarChart3,
  Clock,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
  Users,
} from 'lucide-react';
import DashboardLayout from '../../layouts/DashboardLayout';
import { analyticsAPI } from '../../lib/api';

const PIE_COLORS = [
  '#f43f5e', // rose-500
  '#f59e0b', // amber-500
  '#6366f1', // indigo-500
  '#06b6d4', // cyan-500
  '#a855f7', // purple-500
  '#10b981', // emerald-500
  '#ec4899', // pink-500
  '#64748b', // slate-500
];

export default function AnalyticsDashboard() {
  const profitabilityQuery = useQuery({
    queryKey: ['analytics', 'profitability'],
    queryFn: () => analyticsAPI.getProfitability(),
    staleTime: 60_000,
  });

  const performanceQuery = useQuery({
    queryKey: ['analytics', 'engineer-performance'],
    queryFn: () => analyticsAPI.getEngineerPerformance(),
    staleTime: 60_000,
  });

  const qcInsightsQuery = useQuery({
    queryKey: ['analytics', 'qc-insights'],
    queryFn: () => analyticsAPI.getQCInsights(),
    staleTime: 60_000,
  });

  const isLoading =
    profitabilityQuery.isLoading ||
    performanceQuery.isLoading ||
    qcInsightsQuery.isLoading;

  const isFetching =
    profitabilityQuery.isFetching ||
    performanceQuery.isFetching ||
    qcInsightsQuery.isFetching;

  const errorMessage =
    (profitabilityQuery.error as Error | null)?.message ||
    (performanceQuery.error as Error | null)?.message ||
    (qcInsightsQuery.error as Error | null)?.message ||
    null;

  const handleRefresh = () => {
    void profitabilityQuery.refetch();
    void performanceQuery.refetch();
    void qcInsightsQuery.refetch();
  };

  const prof = profitabilityQuery.data;
  const engStats = performanceQuery.data?.engineer_stats ?? [];
  const qc = qcInsightsQuery.data;

  const efficiencyRatio = prof?.efficiency_ratio ?? 0;
  const efficiencyColorClass =
    (prof?.total_actual_hours ?? 0) === 0
      ? 'text-slate-300'
      : efficiencyRatio > 90
      ? 'text-emerald-400'
      : efficiencyRatio < 80
      ? 'text-rose-400'
      : 'text-amber-400';

  const efficiencyBadgeText =
    (prof?.total_actual_hours ?? 0) === 0
      ? 'Awaiting Time Logs'
      : efficiencyRatio > 90
      ? 'Optimal Margin'
      : efficiencyRatio < 80
      ? 'Overrun Risk'
      : 'Watch Margin';

  const netVariance = useMemo(() => {
    if (!prof) return 0;
    return Number((prof.total_estimated_hours - prof.total_actual_hours).toFixed(2));
  }, [prof]);

  const { topPerformerId, mostRejectionsId } = useMemo(() => {
    if (engStats.length === 0) {
      return { topPerformerId: null as string | null, mostRejectionsId: null as string | null };
    }
    // Top performer: highest score combining completed tasks + hours logged (already sorted by hours desc)
    const sortedForTop = [...engStats].sort((a, b) => {
      if (b.total_tasks_completed !== a.total_tasks_completed) {
        return b.total_tasks_completed - a.total_tasks_completed;
      }
      return b.total_hours_logged - a.total_hours_logged;
    });
    const topCandidate = sortedForTop[0];
    const topId =
      topCandidate && (topCandidate.total_tasks_completed > 0 || topCandidate.total_hours_logged > 0)
        ? topCandidate.engineer_id
        : null;

    // Most rejections (only flag when qc_rejections > 0)
    const sortedForRej = [...engStats].sort((a, b) => b.qc_rejections - a.qc_rejections);
    const rejCandidate = sortedForRej[0];
    const rejId = rejCandidate && rejCandidate.qc_rejections > 0 ? rejCandidate.engineer_id : null;

    return { topPerformerId: topId, mostRejectionsId: rejId };
  }, [engStats]);

  const barChartData = useMemo(() => {
    return (prof?.project_profitability ?? []).slice(0, 12).map((p) => ({
      name: p.project_name.length > 20 ? `${p.project_name.slice(0, 18)}…` : p.project_name,
      fullName: p.project_name,
      estimated_hours: p.estimated_hours,
      actual_hours: p.actual_hours,
      variance_hours: p.variance_hours,
    }));
  }, [prof]);

  const pieChartData = useMemo(() => {
    return (qc?.top_failed_rules ?? []).map((r) => ({
      name: r.rule_name,
      value: r.count,
      rule_id: r.rule_id,
    }));
  }, [qc]);

  return (
    <DashboardLayout title="Executive Analytics & Profitability Hub">
      <div className="space-y-4">
        {/* Top Action Bar */}
        <div className="bg-[#141520] border border-slate-800 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-md bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center">
              <BarChart3 className="w-4 h-4 text-indigo-400" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-white tracking-tight">
                Operational Profitability &amp; QC Telemetry
              </h2>
              <p className="text-xs text-slate-400">
                Live SQLAlchemy aggregations across Work Orders, WBS Time Logs, and Automated QC Inspections (60s cache)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={isFetching}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-[#101116] border border-slate-700 text-slate-200 hover:border-indigo-500 hover:text-white transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? 'animate-spin' : ''}`} />
            Refresh Data
          </button>
        </div>

        {errorMessage && (
          <div className="bg-rose-500/10 border border-rose-500/30 rounded-lg px-4 py-3 text-xs text-rose-300 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 text-rose-400" />
            <span>Failed to load analytics: {errorMessage}</span>
          </div>
        )}

        {/* Row 1: 4 Dense Executive KPI Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {/* KPI 1: Project Efficiency */}
          <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Project Efficiency
              </span>
              <TrendingUp className="w-4 h-4 text-indigo-400" />
            </div>
            <div className={`mt-2 text-2xl font-bold font-mono ${efficiencyColorClass}`}>
              {isLoading ? '—' : `${efficiencyRatio.toFixed(1)}%`}
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px]">
              <span className="text-slate-400">Est / Actual Ratio</span>
              <span
                className={`px-1.5 py-0.5 rounded font-medium ${
                  (prof?.total_actual_hours ?? 0) === 0
                    ? 'bg-slate-800 text-slate-400'
                    : efficiencyRatio > 90
                    ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                    : efficiencyRatio < 80
                    ? 'bg-rose-500/10 text-rose-400 border border-rose-500/20'
                    : 'bg-amber-500/10 text-amber-400 border border-amber-500/20'
                }`}
              >
                {efficiencyBadgeText}
              </span>
            </div>
          </div>

          {/* KPI 2: Total Estimated Hours */}
          <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Total Est. Hours
              </span>
              <Clock className="w-4 h-4 text-cyan-400" />
            </div>
            <div className="mt-2 text-2xl font-bold font-mono text-white">
              {isLoading ? '—' : `${(prof?.total_estimated_hours ?? 0).toFixed(1)}h`}
            </div>
            <div className="mt-1.5 text-[11px] text-slate-400">
              Across {prof?.project_profitability.length ?? 0} tracked project(s)
            </div>
          </div>

          {/* KPI 3: Total Actual Hours */}
          <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Total Actual Hours
              </span>
              <Activity className="w-4 h-4 text-emerald-400" />
            </div>
            <div className="mt-2 text-2xl font-bold font-mono text-white">
              {isLoading ? '—' : `${(prof?.total_actual_hours ?? 0).toFixed(1)}h`}
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px]">
              <span className="text-slate-400">Budget Variance</span>
              <span
                className={`font-mono font-medium ${
                  netVariance >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {netVariance >= 0 ? `+${netVariance}h` : `${netVariance}h`}
              </span>
            </div>
          </div>

          {/* KPI 4: QC Rejection Rate */}
          <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                QC Rejection Rate
              </span>
              <ShieldAlert className="w-4 h-4 text-rose-400" />
            </div>
            <div
              className={`mt-2 text-2xl font-bold font-mono ${
                (qc?.rejection_rate ?? 0) > 20
                  ? 'text-rose-400'
                  : (qc?.rejection_rate ?? 0) > 0
                  ? 'text-amber-400'
                  : 'text-emerald-400'
              }`}
            >
              {isLoading ? '—' : `${(qc?.rejection_rate ?? 0).toFixed(1)}%`}
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
              <span>
                {qc?.rejected_work_orders ?? 0} / {qc?.total_work_orders ?? 0} WOs
              </span>
              <span className="font-mono text-slate-300">
                Avg QC: {(qc?.avg_time_in_qc ?? 0).toFixed(1)}h
              </span>
            </div>
          </div>
        </div>

        {/* Row 2: Recharts (Project Profitability BarChart + Top Failed QC Rules PieChart) */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Bar Chart: Project Profitability (7 cols) */}
          <div className="lg:col-span-7 bg-[#141520] border border-slate-800 rounded-lg p-4 flex flex-col">
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Project Profitability (Estimated vs. Actual Hours)
                </h3>
                <p className="text-[11px] text-slate-400">
                  Side-by-side comparison of budgeted WBS hours against logged execution hours
                </p>
              </div>
              <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                Hours
              </span>
            </div>

            <div className="h-[300px] w-full">
              {barChartData.length === 0 ? (
                <div className="h-full flex items-center justify-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-md">
                  No project hours recorded yet.
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={barChartData}
                    margin={{ top: 8, right: 16, left: 0, bottom: 16 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                    <XAxis
                      dataKey="name"
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
                      axisLine={{ stroke: '#334155' }}
                      tickLine={false}
                      interval={0}
                      angle={barChartData.length > 5 ? -18 : 0}
                      textAnchor={barChartData.length > 5 ? 'end' : 'middle'}
                    />
                    <YAxis
                      tick={{ fill: '#94a3b8', fontSize: 11 }}
                      axisLine={{ stroke: '#334155' }}
                      tickLine={false}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#101116',
                        borderColor: '#334155',
                        borderRadius: '6px',
                        fontSize: '12px',
                        color: '#f8fafc',
                      }}
                      labelFormatter={(_label, payload) => {
                        const first = payload?.[0]?.payload as { fullName?: string } | undefined;
                        return first?.fullName || String(_label);
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '11px', color: '#cbd5e1' }} />
                    <Bar
                      dataKey="estimated_hours"
                      name="Estimated Hours"
                      fill="#6366f1"
                      radius={[3, 3, 0, 0]}
                      maxBarSize={36}
                    />
                    <Bar
                      dataKey="actual_hours"
                      name="Actual Hours"
                      fill="#10b981"
                      radius={[3, 3, 0, 0]}
                      maxBarSize={36}
                    />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>

          {/* Pie Chart: Top Failed QC Rules (5 cols) */}
          <div className="lg:col-span-5 bg-[#141520] border border-slate-800 rounded-lg p-4 flex flex-col">
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Top Failed QC Rules (R1–R6, B1)
                </h3>
                <p className="text-[11px] text-slate-400">
                  Root-cause breakdown of automated &amp; redline QC failures
                </p>
              </div>
              <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded bg-rose-500/10 text-rose-400 border border-rose-500/20">
                Defects
              </span>
            </div>

            {pieChartData.length === 0 ? (
              <div className="flex-1 min-h-[260px] flex flex-col items-center justify-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-md gap-1.5">
                <ShieldAlert className="w-5 h-5 text-slate-600" />
                <span>No failed QC rule violations recorded yet.</span>
              </div>
            ) : (
              <div className="flex-1 flex flex-col">
                <div className="h-[210px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={pieChartData}
                        dataKey="value"
                        nameKey="name"
                        cx="50%"
                        cy="50%"
                        innerRadius={48}
                        outerRadius={82}
                        paddingAngle={2}
                      >
                        {pieChartData.map((entry, idx) => (
                          <Cell
                            key={`${entry.rule_id}-${idx}`}
                            fill={PIE_COLORS[idx % PIE_COLORS.length]}
                            stroke="#141520"
                            strokeWidth={2}
                          />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#101116',
                          borderColor: '#334155',
                          borderRadius: '6px',
                          fontSize: '12px',
                          color: '#f8fafc',
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>

                {/* Compact Legend Table */}
                <div className="mt-2 space-y-1 max-h-[92px] overflow-y-auto pr-1">
                  {pieChartData.map((item, idx) => (
                    <div
                      key={`${item.name}-${idx}`}
                      className="flex items-center justify-between text-[11px] px-2 py-1 rounded bg-[#101116] border border-slate-800/80"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span
                          className="w-2.5 h-2.5 rounded-sm shrink-0"
                          style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }}
                        />
                        <span className="text-slate-300 truncate">{item.name}</span>
                      </div>
                      <span className="font-mono font-semibold text-white ml-2 shrink-0">
                        {item.value}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Row 3: Engineer Performance Leaderboard */}
        <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Users className="w-4 h-4 text-indigo-400" />
              <div>
                <h3 className="text-sm font-semibold text-white">
                  Engineer Performance Leaderboard
                </h3>
                <p className="text-[11px] text-slate-400">
                  Sorted by total hours logged. Top performer highlighted in green; highest QC rejections highlighted in red.
                </p>
              </div>
            </div>
            <span className="text-[11px] font-mono text-slate-400">
              {engStats.length} Engineer{engStats.length === 1 ? '' : 's'}
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-800 bg-[#101116] text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <th className="py-2.5 px-4">Engineer Name</th>
                  <th className="py-2.5 px-4 text-right">Tasks Completed</th>
                  <th className="py-2.5 px-4 text-right">Hours Logged</th>
                  <th className="py-2.5 px-4 text-right">QC Rejections</th>
                  <th className="py-2.5 px-4 text-right">Standing</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80 text-xs">
                {engStats.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-slate-500">
                      No engineer performance records available yet.
                    </td>
                  </tr>
                ) : (
                  engStats.map((eng) => {
                    const isMostRejections = mostRejectionsId === eng.engineer_id;
                    const isTopPerformer = topPerformerId === eng.engineer_id && !isMostRejections;
                    const rowClass = isMostRejections
                      ? 'bg-rose-500/10 hover:bg-rose-500/15 border-l-2 border-l-rose-500'
                      : isTopPerformer
                      ? 'bg-emerald-500/10 hover:bg-emerald-500/15 border-l-2 border-l-emerald-500'
                      : 'hover:bg-slate-800/40';

                    return (
                      <tr key={eng.engineer_id} className={`transition-colors ${rowClass}`}>
                        <td className="py-2.5 px-4">
                          <div className="font-medium text-white flex items-center gap-2">
                            <span>{eng.name}</span>
                            {isTopPerformer && (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                                <Award className="w-3 h-3" />
                                Top Performer
                              </span>
                            )}
                            {isMostRejections && (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-rose-500/15 text-rose-300 border border-rose-500/30">
                                <AlertTriangle className="w-3 h-3" />
                                Highest Rejections
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-slate-400">{eng.email}</div>
                        </td>
                        <td className="py-2.5 px-4 text-right font-mono text-slate-200">
                          {eng.total_tasks_completed}
                        </td>
                        <td className="py-2.5 px-4 text-right font-mono font-semibold text-white">
                          {eng.total_hours_logged.toFixed(2)}h
                        </td>
                        <td className="py-2.5 px-4 text-right font-mono">
                          <span
                            className={`px-2 py-0.5 rounded font-semibold ${
                              eng.qc_rejections > 0
                                ? 'bg-rose-500/15 text-rose-300 border border-rose-500/30'
                                : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                            }`}
                          >
                            {eng.qc_rejections}
                          </span>
                        </td>
                        <td className="py-2.5 px-4 text-right">
                          {isMostRejections ? (
                            <span className="text-[11px] font-medium text-rose-400">
                              Needs QC Coaching
                            </span>
                          ) : isTopPerformer ? (
                            <span className="text-[11px] font-medium text-emerald-400">
                              Leading Output
                            </span>
                          ) : (
                            <span className="text-[11px] text-slate-400">On Track</span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}
