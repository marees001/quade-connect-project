import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  Award,
  BookOpen,
  Calendar,
  CheckCircle2,
  Clock,
  FolderKanban,
  ListChecks,
  Mail,
  MessageSquare,
  Plus,
  Send,
  Sparkles,
  Trophy,
  Zap,
} from 'lucide-react';
import {
  analyticsAPI,
  engagementAPI,
  type ProjectRecord,
} from '../lib/api';

interface OverviewFocusHubProps {
  userName: string;
  projects: ProjectRecord[];
  openTasksCount: number;
  completedTasksCount: number;
  teamHoursLogged: number;
  pendingReviewCount: number;
  onCreateProject?: () => void;
  onOpenReviewQueue?: () => void;
}

export default function OverviewFocusHub({
  userName,
  projects,
  openTasksCount,
  completedTasksCount,
  teamHoursLogged,
  pendingReviewCount,
  onCreateProject,
  onOpenReviewQueue,
}: OverviewFocusHubProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [snapInput, setSnapInput] = useState('');
  const [postingSnap, setPostingSnap] = useState(false);

  const { data: quoteData } = useQuery({
    queryKey: ['engagement', 'quote'],
    queryFn: () => engagementAPI.getQuote(),
    staleTime: 60 * 60 * 1000,
  });

  const { data: snapsData } = useQuery({
    queryKey: ['engagement', 'snaps'],
    queryFn: () => engagementAPI.listSnaps(8),
    staleTime: 15_000,
  });

  const { data: achData } = useQuery({
    queryKey: ['engagement', 'achievements'],
    queryFn: () => engagementAPI.getAchievements(),
    staleTime: 60_000,
  });

  const { data: profData } = useQuery({
    queryKey: ['analytics', 'profitability'],
    queryFn: () => analyticsAPI.getProfitability(),
    staleTime: 60_000,
    retry: false,
  });

  const handlePostSnap = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!snapInput.trim() || postingSnap) return;
    setPostingSnap(true);
    try {
      await engagementAPI.createSnap(snapInput.trim());
      setSnapInput('');
      await queryClient.invalidateQueries({ queryKey: ['engagement', 'snaps'] });
    } finally {
      setPostingSnap(false);
    }
  };

  const activeProjects = projects.filter(
    (p) => !['archived', 'closeout', 'completed'].includes((p.status || '').toLowerCase())
  );

  const efficiencyRatio = profData?.efficiency_ratio ?? 100;
  const hasLowEfficiency = (profData?.total_actual_hours ?? 0) > 0 && efficiencyRatio < 80;

  return (
    <div className="space-y-5">
      {/* Welcome Block */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-slate-100">
            Your work, in focus.
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Good morning, <span className="text-slate-200 font-medium">{userName}</span>. Here&apos;s where your team stands today.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <a
            href="mailto:clients@quadeconnect.com?subject=QUADE%20CONNECT%20Project%20Update"
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#141520] border border-[#25273a] text-xs font-medium text-slate-300 hover:text-white hover:border-[#36c9c0]/60 transition-colors"
          >
            <Mail className="w-3.5 h-3.5 text-[#36c9c0]" />
            Send Email
          </a>
          <button
            type="button"
            onClick={() =>
              window.open('https://calendar.google.com/calendar/u/0/r', '_blank', 'noopener,noreferrer')
            }
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#141520] border border-[#25273a] text-xs font-medium text-slate-300 hover:text-white hover:border-[#a98ae8]/60 transition-colors"
          >
            <Calendar className="w-3.5 h-3.5 text-[#a98ae8]" />
            Connect Google Calendar
          </button>
          {onCreateProject && (
            <button
              type="button"
              onClick={onCreateProject}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89df0] text-[#101116] text-xs font-semibold transition-colors"
            >
              <Plus className="w-3.5 h-3.5" />
              Create project
            </button>
          )}
        </div>
      </div>

      {/* Part 2G: Achievement Unlocked Banner */}
      {achData?.unlocked && (
        <div className="bg-[#1a1b26] border border-[#a98ae8]/40 rounded-lg px-4 py-2.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Trophy className="w-4 h-4 text-amber-400 shrink-0" />
            <span className="text-xs font-medium text-slate-100">
              {achData.banner_text || '🏆 Achievement Unlocked! Yesterday completion rate exceeded 80%.'}
            </span>
          </div>
          <span className="text-[11px] font-mono text-[#36c9c0]">
            {achData.yesterday_completion_pct}% completed
          </span>
        </div>
      )}

      {/* TODAY'S FOCUS Gradient Banner (Subtle #a98ae8 -> #36c9c0) */}
      <div className="rounded-xl p-4 border border-[#a98ae8]/30 bg-gradient-to-r from-[#a98ae8]/15 via-[#1a1b26] to-[#36c9c0]/15 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1 max-w-2xl">
          <div className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-widest text-[#36c9c0]">
            <Sparkles className="w-3.5 h-3.5" />
            Today&apos;s Focus
          </div>
          <p className="text-sm font-medium text-slate-100">
            {pendingReviewCount > 0
              ? `You have ${pendingReviewCount} project intake item(s) waiting in the Review Queue. Clearing approvals unlocks engineering WBS execution.`
              : 'All intake approvals are clear — focus on active Work Orders, live QC reviews, and on-time sheet submittals.'}
          </p>
          {quoteData && (
            <p className="text-[11px] text-slate-400 italic">
              &ldquo;{quoteData.text}&rdquo; — {quoteData.author}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={() =>
            onOpenReviewQueue ? onOpenReviewQueue() : navigate('/dashboard/admin?view=review-queue')
          }
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#141520] hover:bg-[#1a1b26] border border-[#a98ae8]/50 text-xs font-semibold text-[#a98ae8] transition-colors shrink-0"
        >
          Open review queue
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* KPI Row: 4 Dense Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            <span>Active Projects</span>
            <FolderKanban className="w-4 h-4 text-[#a98ae8]" />
          </div>
          <div className="mt-2 text-2xl font-bold font-mono text-slate-100">
            {activeProjects.length}
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            {projects.length} total in portfolio
          </div>
        </div>

        <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            <span>Open Tasks</span>
            <ListChecks className="w-4 h-4 text-amber-400" />
          </div>
          <div className="mt-2 text-2xl font-bold font-mono text-slate-100">
            {openTasksCount}
          </div>
          <div className="mt-1 text-[11px] text-slate-400">In progress &amp; pending QC</div>
        </div>

        <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            <span>Completed Tasks</span>
            <CheckCircle2 className="w-4 h-4 text-[#36c9c0]" />
          </div>
          <div className="mt-2 text-2xl font-bold font-mono text-[#36c9c0]">
            {completedTasksCount}
          </div>
          <div className="mt-1 text-[11px] text-slate-400">Approved &amp; delivered</div>
        </div>

        <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            <span>Team Work Hours</span>
            <Clock className="w-4 h-4 text-[#a98ae8]" />
          </div>
          <div className="mt-2 text-2xl font-bold font-mono text-slate-100">
            {teamHoursLogged.toFixed(1)}h
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            Efficiency:{' '}
            <span className={hasLowEfficiency ? 'text-rose-400 font-semibold' : 'text-[#36c9c0]'}>
              {efficiencyRatio.toFixed(0)}%
            </span>
          </div>
        </div>
      </div>

      {/* Bottom Row: 2 Columns (Left: Project Pulse + Snap Shorts | Right: Needs Your Attention + Course of the Week) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Left Column (7 cols) */}
        <div className="lg:col-span-7 space-y-4">
          {/* Project Pulse */}
          <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <Zap className="w-4 h-4 text-[#a98ae8]" />
                <h3 className="text-sm font-semibold text-slate-100">Project pulse</h3>
              </div>
              <Link
                to="/dashboard/admin?view=projects"
                className="text-[11px] text-[#a98ae8] hover:underline"
              >
                View all ({projects.length})
              </Link>
            </div>

            {projects.length === 0 ? (
              <div className="py-8 text-center text-xs text-slate-500 border border-dashed border-[#25273a] rounded-lg">
                No projects yet. Click &ldquo;Create project&rdquo; to launch your first package.
              </div>
            ) : (
              <div className="space-y-2.5">
                {projects.slice(0, 5).map((proj) => {
                  const pct = Math.min(100, Math.max(0, Number(proj.progress ?? 0)));
                  const atRisk =
                    (proj.status || '').toLowerCase().includes('reject') ||
                    (proj.priority || '').toUpperCase() === 'CRITICAL';
                  return (
                    <div
                      key={proj.id}
                      className="p-3 rounded-lg bg-[#1a1b26] border border-[#25273a] hover:border-[#a98ae8]/40 transition-colors"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <Link
                          to={`/projects/${proj.id}/workspace`}
                          className="text-xs font-semibold text-slate-100 hover:text-[#a98ae8] truncate"
                        >
                          {proj.project_number ? `${proj.project_number} · ` : ''}
                          {proj.name}
                        </Link>
                        <div className="flex items-center gap-2 shrink-0">
                          <a
                            href={`mailto:?subject=${encodeURIComponent(`Project Update: ${proj.name}`)}`}
                            className="p-1 rounded text-slate-400 hover:text-[#36c9c0]"
                            title="Send email about this project"
                          >
                            <Mail className="w-3.5 h-3.5" />
                          </a>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                              atRisk
                                ? 'bg-rose-500/15 text-rose-300 border border-rose-500/30'
                                : 'bg-[#36c9c0]/15 text-[#36c9c0] border border-[#36c9c0]/30'
                            }`}
                          >
                            {atRisk ? 'At risk' : 'On track'}
                          </span>
                        </div>
                      </div>
                      <div className="mt-2 flex items-center gap-2">
                        <div className="flex-1 h-1.5 rounded-full bg-[#101116] overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              atRisk ? 'bg-rose-500' : 'bg-gradient-to-r from-[#a98ae8] to-[#36c9c0]'
                            }`}
                            style={{ width: `${Math.max(8, pct)}%` }}
                          />
                        </div>
                        <span className="text-[10px] font-mono text-slate-400 w-9 text-right">
                          {pct.toFixed(0)}%
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Part 2A: Snap Shorts Team Micro-Feed */}
          <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <MessageSquare className="w-4 h-4 text-[#36c9c0]" />
                <h3 className="text-sm font-semibold text-slate-100">Snap Shorts</h3>
              </div>
              <span className="text-[10px] text-slate-500">1-sentence team pulse updates</span>
            </div>

            <form onSubmit={handlePostSnap} className="flex gap-2 mb-3">
              <input
                type="text"
                value={snapInput}
                onChange={(e) => setSnapInput(e.target.value)}
                maxLength={280}
                placeholder="Share a quick 1-sentence win or update with the team..."
                className="flex-1 rounded-lg bg-[#101116] border border-[#25273a] px-3 py-1.5 text-xs text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-[#a98ae8]"
              />
              <button
                type="submit"
                disabled={postingSnap || !snapInput.trim()}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#a98ae8] hover:bg-[#b89df0] text-[#101116] text-xs font-semibold disabled:opacity-50"
              >
                <Send className="w-3 h-3" />
                Post
              </button>
            </form>

            <div className="space-y-2 max-h-44 overflow-y-auto">
              {(snapsData?.items ?? []).length === 0 ? (
                <div className="text-[11px] text-slate-500 text-center py-3">
                  No Snap Shorts yet — post the first update of the day!
                </div>
              ) : (
                (snapsData?.items ?? []).map((snap) => (
                  <div
                    key={snap.id}
                    className="px-3 py-2 rounded-md bg-[#1a1b26] border border-[#25273a] text-xs"
                  >
                    <div className="flex items-center justify-between text-[10px] text-slate-400">
                      <span className="font-semibold text-[#a98ae8]">{snap.author_name}</span>
                      <span>{snap.author_role}</span>
                    </div>
                    <p className="text-slate-200 mt-0.5">{snap.content}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Right Column (5 cols) */}
        <div className="lg:col-span-5 space-y-4">
          {/* Needs Your Attention (with Part 2B Performance Alert) */}
          <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
            <div className="flex items-center gap-2 mb-3">
              <AlertTriangle className="w-4 h-4 text-amber-400" />
              <h3 className="text-sm font-semibold text-slate-100">Needs your attention</h3>
            </div>

            <div className="space-y-2.5">
              {hasLowEfficiency && (
                <div className="p-3 rounded-lg bg-[#1a1b26] border border-[#25273a] border-l-4 border-l-rose-500">
                  <div className="text-xs font-semibold text-rose-300">
                    Performance Alert: Efficiency Below 80%
                  </div>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    Current portfolio efficiency is {efficiencyRatio.toFixed(1)}%. Review overrun projects in Executive Analytics.
                  </p>
                  <Link
                    to="/dashboard/admin/analytics"
                    className="inline-flex items-center gap-1 text-[11px] text-rose-300 hover:underline mt-1.5"
                  >
                    Inspect Profitability <ArrowRight className="w-3 h-3" />
                  </Link>
                </div>
              )}

              {pendingReviewCount > 0 && (
                <div className="p-3 rounded-lg bg-[#1a1b26] border border-[#25273a] border-l-4 border-l-amber-400">
                  <div className="text-xs font-semibold text-amber-300">
                    {pendingReviewCount} Intake Project(s) Awaiting Approval
                  </div>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    Review client specifications and approve to unlock WBS Work Orders.
                  </p>
                </div>
              )}

              <div className="p-3 rounded-lg bg-[#1a1b26] border border-[#25273a] border-l-4 border-l-[#a98ae8]">
                <div className="text-xs font-semibold text-[#a98ae8]">
                  Employee KPI &amp; Quality Leaderboard
                </div>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Track MVP performers, QC error rates, and daily check-in streaks.
                </p>
                <Link
                  to="/dashboard/admin?view=kpi"
                  className="inline-flex items-center gap-1 text-[11px] text-[#a98ae8] hover:underline mt-1.5"
                >
                  Open KPI &amp; Performance <ArrowRight className="w-3 h-3" />
                </Link>
              </div>

              <div className="p-3 rounded-lg bg-[#1a1b26] border border-[#25273a] border-l-4 border-l-[#36c9c0]">
                <div className="text-xs font-semibold text-[#36c9c0]">
                  Automated QC Engine (R1–R6, B1)
                </div>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Run S3-backed drawing compliance checks with 1:1 bounding-box redlines.
                </p>
              </div>
            </div>
          </div>

          {/* Part 2H: Course of the Week Study Materials Card */}
          <div className="bg-[#141520] border border-[#25273a] rounded-lg p-4">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <BookOpen className="w-4 h-4 text-[#a98ae8]" />
                <h3 className="text-sm font-semibold text-slate-100">Course of the Week</h3>
              </div>
              <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-[#a98ae8]/15 text-[#a98ae8] border border-[#a98ae8]/30">
                SOP-102
              </span>
            </div>
            <div className="p-3 rounded-lg bg-[#1a1b26] border border-[#25273a] space-y-2">
              <div className="text-xs font-semibold text-slate-100">
                101 QC Checklist Mastery &amp; Zero-Defect Shop Drawings
              </div>
              <p className="text-[11px] text-slate-400">
                Eliminate R1–R6 title block, scale, and cross-sheet consistency errors before your first QC submittal.
              </p>
              <div className="flex items-center justify-between pt-1">
                <span className="text-[10px] text-slate-500 flex items-center gap-1">
                  <Award className="w-3 h-3 text-[#36c9c0]" /> 18 min · Millwork QC
                </span>
                <Link
                  to="/dashboard/employee?tab=learning"
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#36c9c0] hover:underline"
                >
                  Open Learning Center <ArrowRight className="w-3 h-3" />
                </Link>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
