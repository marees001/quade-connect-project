import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  Award,
  Flame,
  RefreshCw,
  ShieldAlert,
  Trophy,
  X,
} from 'lucide-react';
import { analyticsAPI, type EmployeeKpiDetail } from '../lib/api';

export default function EmployeeKpiTab() {
  const [selectedEmp, setSelectedEmp] = useState<EmployeeKpiDetail | null>(null);

  const { data, isLoading, isFetching, refetch, error } = useQuery({
    queryKey: ['analytics', 'all-employees-kpi'],
    queryFn: () => analyticsAPI.getAllEmployeesKpi(),
    staleTime: 60_000,
  });

  const employees = data?.employees ?? [];

  return (
    <div className="space-y-4">
      <div className="bg-[#141520] border border-slate-800 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-md bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
            <Award className="w-4 h-4 text-indigo-400" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Employee KPI &amp; Error Tracking Leaderboard
            </h2>
            <p className="text-[11px] text-slate-400">
              Composite score (40% Quality, 40% Efficiency, 20% Attendance). Click any employee to inspect QC rule failures.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => refetch()}
          disabled={isFetching}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#101116] border border-[#25273a] text-xs text-slate-200 hover:border-[#a98ae8]"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? 'animate-spin' : ''}`} />
          Refresh KPIs
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          Failed to load KPI data: {(error as Error).message}
        </div>
      )}

      <div className="bg-[#141520] border border-[#25273a] rounded-lg overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-[#25273a] bg-[#101116] text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                <th className="py-2.5 px-4">Employee Name</th>
                <th className="py-2.5 px-4">KPI Score</th>
                <th className="py-2.5 px-4 text-right">Error Rate</th>
                <th className="py-2.5 px-4 text-right">Tasks Completed</th>
                <th className="py-2.5 px-4 text-right">Login Streak</th>
                <th className="py-2.5 px-4 text-right">Badges</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#25273a] text-xs">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-500">
                    Calculating employee KPI scores...
                  </td>
                </tr>
              ) : employees.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-500">
                    No internal employees found.
                  </td>
                </tr>
              ) : (
                employees.map((emp) => {
                  const isMvp = emp.badges?.includes('MVP');
                  const needsTraining = emp.badges?.includes('Needs Training');
                  return (
                    <tr
                      key={emp.user_id}
                      onClick={() => setSelectedEmp(emp)}
                      className="hover:bg-[#1a1b26] cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-4">
                        <div className="font-semibold text-slate-100">{emp.name}</div>
                        <div className="text-[11px] text-slate-400">
                          {emp.email} · {emp.role}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <div className="flex items-center gap-2.5">
                          <span className="font-mono font-bold text-slate-100 w-10">
                            {emp.kpi_score.toFixed(1)}
                          </span>
                          <div className="w-24 h-1.5 rounded-full bg-[#101116] overflow-hidden">
                            <div
                              className={`h-full rounded-full ${
                                emp.kpi_score >= 85
                                  ? 'bg-[#36c9c0]'
                                  : emp.kpi_score >= 65
                                  ? 'bg-[#a98ae8]'
                                  : 'bg-rose-500'
                              }`}
                              style={{ width: `${Math.min(100, emp.kpi_score)}%` }}
                            />
                          </div>
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right font-mono">
                        <span
                          className={`px-2 py-0.5 rounded font-semibold ${
                            emp.error_rate > 20
                              ? 'bg-rose-500/15 text-rose-300 border border-rose-500/30'
                              : 'bg-[#36c9c0]/10 text-[#36c9c0] border border-[#36c9c0]/25'
                          }`}
                        >
                          {emp.error_rate.toFixed(1)}%
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-slate-200">
                        {emp.tasks_completed}
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-slate-200">
                        <span className="inline-flex items-center gap-1">
                          <Flame className="w-3.5 h-3.5 text-amber-400" />
                          {emp.login_streak}d
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right">
                        <div className="inline-flex items-center gap-1.5 justify-end">
                          {isMvp && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30">
                              <Trophy className="w-3 h-3" /> 🏆 MVP
                            </span>
                          )}
                          {needsTraining && (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-rose-500/15 text-rose-300 border border-rose-500/30">
                              <AlertTriangle className="w-3 h-3" /> ⚠️ Needs Training
                            </span>
                          )}
                          {!isMvp && !needsTraining && (
                            <span className="text-[11px] text-slate-500">Good Standing</span>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Employee Error Drill-Down Modal */}
      {selectedEmp && (
        <div
          className="fixed inset-0 z-[75] bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setSelectedEmp(null)}
        >
          <div
            className="w-full max-w-lg bg-[#141520] border border-[#25273a] rounded-xl shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-[#25273a] bg-[#1a1b26] flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">{selectedEmp.name}</h3>
                <p className="text-[11px] text-slate-400">
                  KPI Drill-Down · {selectedEmp.role} · Score {selectedEmp.kpi_score}/100
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedEmp(null)}
                className="p-1 text-slate-400 hover:text-white rounded"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 space-y-4">
              <div className="grid grid-cols-3 gap-3">
                <div className="p-3 rounded-lg bg-[#101116] border border-[#25273a]">
                  <div className="text-[10px] uppercase text-slate-400">Error Rate</div>
                  <div className="text-base font-bold font-mono text-rose-300 mt-0.5">
                    {selectedEmp.error_rate.toFixed(1)}%
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[#101116] border border-[#25273a]">
                  <div className="text-[10px] uppercase text-slate-400">Avg vs Est Hrs</div>
                  <div className="text-base font-bold font-mono text-[#36c9c0] mt-0.5">
                    {selectedEmp.avg_completion_time}h / {selectedEmp.avg_estimated_time}h
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[#101116] border border-[#25273a]">
                  <div className="text-[10px] uppercase text-slate-400">Login Streak</div>
                  <div className="text-base font-bold font-mono text-[#a98ae8] mt-0.5">
                    {selectedEmp.login_streak} days
                  </div>
                </div>
              </div>

              <div>
                <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200 mb-2">
                  <ShieldAlert className="w-4 h-4 text-rose-400" />
                  Most Frequently Failed QC Rules
                </div>
                {selectedEmp.failed_rules.length === 0 ? (
                  <div className="p-4 rounded-lg bg-[#101116] border border-[#25273a] text-xs text-slate-400 text-center">
                    No automated QC rule failures recorded for this employee.
                  </div>
                ) : (
                  <div className="space-y-1.5">
                    {selectedEmp.failed_rules.map((r) => (
                      <div
                        key={r.rule_name}
                        className="flex items-center justify-between px-3 py-2 rounded-md bg-[#101116] border border-[#25273a] text-xs"
                      >
                        <span className="text-slate-200">{r.rule_name}</span>
                        <span className="font-mono font-semibold text-rose-300">
                          {r.count} failure{r.count === 1 ? '' : 's'}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
