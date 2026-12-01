import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Calendar,
  CheckCircle,
  Clock,
  Cpu,
  GraduationCap,
  HelpCircle,
  LayoutDashboard,
  MessageSquare,
  Play,
  Plus,
  Send,
  Square,
  X,
} from 'lucide-react';
import LearningCenter from '../../components/LearningCenter';
import AIPlatformHub from '../../components/AIPlatformHub';
import CalendarIntegrationCard from '../../components/CalendarIntegrationCard';
import {
  employeeAPI,
  projectAPI,
  workOrderAPI,
  tokenManager,
  type EmployeeDashboardResponse,
  type EmployeeMyDayTask,
  type EmployeeQuestionRecord,
  type ProjectRecord,
  type WorkOrderRecord,
} from '../../lib/api';

type EmployeeTabKey = 'dashboard' | 'my_day' | 'questions' | 'learning' | 'ai_platform' | 'settings';

export default function EmployeeDashboard() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const initialTab = ((): EmployeeTabKey => {
    if (searchParams.get('calendar_status')) return 'settings';
    const t = (searchParams.get('tab') || '').toLowerCase();
    if (t === 'my_day' || t === 'my-day') return 'my_day';
    if (t === 'questions') return 'questions';
    if (t === 'learning') return 'learning';
    if (t === 'ai_platform' || t === 'ai') return 'ai_platform';
    if (t === 'settings' || t === 'calendar') return 'settings';
    return 'dashboard';
  })();

  const [activeTab, setActiveTab] = useState<EmployeeTabKey>(initialTab);
  const [highlightCourseId, setHighlightCourseId] = useState<string | null>(null);
  const [dashboardData, setDashboardData] = useState<EmployeeDashboardResponse | null>(null);
  const [myDayTasks, setMyDayTasks] = useState<EmployeeMyDayTask[]>([]);
  const [questions, setQuestions] = useState<EmployeeQuestionRecord[]>([]);
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [projectWos, setProjectWos] = useState<WorkOrderRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [busyTimerId, setBusyTimerId] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState<number>(0);
  const [toast, setToast] = useState<string | null>(null);

  // Create Question Modal State
  const [showAskModal, setShowAskModal] = useState(false);
  const [qTitle, setQTitle] = useState('');
  const [qDescription, setQDescription] = useState('');
  const [qProjectId, setQProjectId] = useState('');
  const [qWorkOrderId, setQWorkOrderId] = useState('');
  const [qIsBlocking, setQIsBlocking] = useState(false);
  const [submittingQuestion, setSubmittingQuestion] = useState(false);

  // Reply Thread Modal / Drawer State
  const [selectedQuestion, setSelectedQuestion] = useState<EmployeeQuestionRecord | null>(null);
  const [replyText, setReplyText] = useState('');
  const [sendingReply, setSendingReply] = useState(false);

  const userName = tokenManager.getUserName() || 'Engineer';
  const userRole = (tokenManager.getUserRole() || 'ENGINEER').toUpperCase();

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3500);
  };

  const loadEmployeeWorkspace = useCallback(async () => {
    setLoading(true);
    try {
      const [dashRes, dayRes, qRes, projRes] = await Promise.all([
        employeeAPI.getDashboard(),
        employeeAPI.getMyDay(),
        employeeAPI.getMyQuestions(),
        projectAPI.list({ page_size: 50 }).catch(() => ({ items: [] as ProjectRecord[] })),
      ]);
      setDashboardData(dashRes);
      setMyDayTasks(dayRes);
      setQuestions(qRes);
      setProjects(projRes.items || []);
      if (projRes.items && projRes.items.length > 0 && !qProjectId) {
        setQProjectId(projRes.items[0].id);
      }
    } catch (err: any) {
      notify(err?.message || 'Could not load Employee Workspace.');
    } finally {
      setLoading(false);
    }
  }, [qProjectId]);

  useEffect(() => {
    void loadEmployeeWorkspace();
  }, [loadEmployeeWorkspace]);

  // Live ticking seconds counter when any task timer is running in My Day
  const hasRunningTimer = myDayTasks.some((t) => t.is_timer_running);
  useEffect(() => {
    if (!hasRunningTimer) {
      setElapsedSeconds(0);
      return;
    }
    const interval = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [hasRunningTimer]);

  const formatElapsed = (totalSec: number) => {
    const hrs = Math.floor(totalSec / 3600);
    const mins = Math.floor((totalSec % 3600) / 60);
    const secs = totalSec % 60;
    return [hrs, mins, secs].map((v) => String(v).padStart(2, '0')).join(':');
  };

  useEffect(() => {
    if (!qProjectId) {
      setProjectWos([]);
      setQWorkOrderId('');
      return;
    }
    workOrderAPI
      .list(qProjectId)
      .then((list) => {
        setProjectWos(list);
      })
      .catch(() => setProjectWos([]));
  }, [qProjectId]);

  const handleToggleMyDayTimer = async (task: EmployeeMyDayTask) => {
    setBusyTimerId(task.id);
    try {
      if (task.is_timer_running) {
        const res = await workOrderAPI.stopBreakdownTimer(task.id);
        // Optimistic immediate UI update for Actual Hours
        setMyDayTasks((prev) =>
          prev.map((t) =>
            t.id === task.id
              ? {
                  ...t,
                  is_timer_running: false,
                  actual_hours: res.breakdown_actual_hours,
                }
              : t
          )
        );
        notify(
          `Stopped timer on "${task.task_name}" — Actual Hours updated to ${res.breakdown_actual_hours.toFixed(
            2
          )}h.`
        );
      } else {
        // Stop any currently running task timer first
        const currentlyRunning = myDayTasks.find((t) => t.is_timer_running);
        if (currentlyRunning) {
          const stoppedPrev = await workOrderAPI.stopBreakdownTimer(currentlyRunning.id);
          setMyDayTasks((prev) =>
            prev.map((t) =>
              t.id === currentlyRunning.id
                ? {
                    ...t,
                    is_timer_running: false,
                    actual_hours: stoppedPrev.breakdown_actual_hours,
                  }
                : t
            )
          );
        }
        await workOrderAPI.startBreakdownTimer(task.id);
        setMyDayTasks((prev) =>
          prev.map((t) =>
            t.id === task.id
              ? { ...t, is_timer_running: true, status: 'In Progress' }
              : { ...t, is_timer_running: false }
          )
        );
        notify(`Started timer on "${task.task_name}" (${task.work_order_code}).`);
      }
    } catch (err: any) {
      notify(err?.message || 'Timer action failed.');
    } finally {
      setBusyTimerId(null);
    }
  };

  const handleCreateQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!qTitle.trim()) {
      notify('Please enter a question title.');
      return;
    }
    setSubmittingQuestion(true);
    try {
      const created = await employeeAPI.createQuestion({
        title: qTitle.trim(),
        description: qDescription.trim() || undefined,
        project_id: qProjectId || null,
        work_order_id: qWorkOrderId || null,
        is_blocking: qIsBlocking,
      });
      setQuestions((prev) => [created, ...prev]);
      setDashboardData((prev) =>
        prev
          ? {
              ...prev,
              open_questions: prev.open_questions + 1,
              kpi: {
                ...prev.kpi,
                open_questions: prev.kpi.open_questions + 1,
              },
            }
          : prev
      );
      setShowAskModal(false);
      setQTitle('');
      setQDescription('');
      setQIsBlocking(false);
      notify('Technical question submitted! Assigned PM / Product Engineer notified.');
    } catch (err: any) {
      notify(err?.message || 'Failed to submit question.');
    } finally {
      setSubmittingQuestion(false);
    }
  };

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedQuestion || !replyText.trim()) return;
    setSendingReply(true);
    try {
      const updated = await employeeAPI.replyQuestion(selectedQuestion.id, {
        message: replyText.trim(),
      });
      setSelectedQuestion(updated);
      setQuestions((prev) => prev.map((q) => (q.id === updated.id ? updated : q)));
      setReplyText('');
      notify('Reply added to thread.');
    } catch (err: any) {
      notify(err?.message || 'Failed to send reply.');
    } finally {
      setSendingReply(false);
    }
  };

  const kpiTasks =
    dashboardData?.kpi?.total_assigned_tasks ??
    dashboardData?.kpi?.total_tasks_today ??
    dashboardData?.total_assigned_tasks ??
    myDayTasks.length;
  const kpiPendingQc = dashboardData?.kpi?.pending_qc ?? dashboardData?.pending_qc ?? 0;
  const kpiOpenQuestions =
    dashboardData?.kpi?.open_questions ?? dashboardData?.open_questions ?? questions.length;
  const rejectedTasks = dashboardData?.rejected_tasks || [];

  return (
    <div className="min-h-screen bg-[#101116] text-[#f3f2f7] flex flex-col font-['Inter',sans-serif]">
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-lg bg-[#20182b] border border-[#a98ae8] text-xs font-semibold text-white shadow-2xl">
          {toast}
        </div>
      )}

      {/* Top Sticky Workspace Header */}
      <header className="sticky top-0 z-30 bg-[#101116]/95 backdrop-blur border-b border-[#25273a] px-6 py-4">
        <div className="max-w-[1440px] mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => navigate('/dashboard/admin')}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#181926] hover:bg-[#222436] border border-[#2a2c40] text-xs font-semibold text-white transition"
            >
              <ArrowLeft className="w-3.5 h-3.5 text-[#a98ae8]" />
              <span>Projects Dashboard</span>
            </button>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-extrabold text-white tracking-tight">
                  Good morning, {userName}
                </h1>
                <span className="px-2 py-0.5 rounded bg-[#302044] text-[#a98ae8] font-mono text-[10px] font-bold">
                  {userRole}
                </span>
              </div>
              <p className="text-xs text-[#8c8d9e]">
                My Workspace &middot; Daily WBS Tasks, Live Timers, QC Redline Alerts &amp; Technical Questions
              </p>
            </div>
          </div>

          {/* 3-Tab Switcher */}
          <div className="flex items-center gap-1.5 bg-[#141520] p-1 rounded-xl border border-[#25273a] text-xs">
            <button
              type="button"
              onClick={() => setActiveTab('dashboard')}
              className={`px-3.5 py-2 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
                activeTab === 'dashboard'
                  ? 'bg-[#302044] text-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              <LayoutDashboard className="w-3.5 h-3.5" />
              <span>My Dashboard</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('my_day')}
              className={`px-3.5 py-2 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
                activeTab === 'my_day'
                  ? 'bg-[#302044] text-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              <Calendar className="w-3.5 h-3.5" />
              <span>My Day ({myDayTasks.length})</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('questions')}
              className={`px-3.5 py-2 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
                activeTab === 'questions'
                  ? 'bg-[#302044] text-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              <HelpCircle className="w-3.5 h-3.5" />
              <span>My Questions ({questions.length})</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('learning')}
              className={`px-3.5 py-2 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
                activeTab === 'learning'
                  ? 'bg-[#302044] text-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              <GraduationCap className="w-3.5 h-3.5" />
              <span>Learning Center</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('ai_platform')}
              className={`px-3.5 py-2 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
                activeTab === 'ai_platform'
                  ? 'bg-[#302044] text-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              <Cpu className="w-3.5 h-3.5 text-[#36c9c0]" />
              <span>AI Platform &amp; RAG</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('settings')}
              className={`px-3.5 py-2 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
                activeTab === 'settings'
                  ? 'bg-[#302044] text-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              <Calendar className="w-3.5 h-3.5 text-[#36c9c0]" />
              <span>Settings</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-[1440px] mx-auto w-full p-6 space-y-6 flex-1">
        {loading && !dashboardData ? (
          <div className="p-10 text-center text-xs text-[#8c8d9e]">
            Loading your workspace...
          </div>
        ) : (
          <>
            {/* ═══ TAB 1: MY DASHBOARD ═══ */}
            {activeTab === 'dashboard' && (
              <div className="space-y-6">
                {/* 3 KPI Cards */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
                  <div className="bg-[#141520] p-6 rounded-xl border border-[#25273a] flex items-center gap-4 shadow-lg">
                    <div className="w-12 h-12 rounded-xl bg-[#1a2238] border border-blue-500/30 flex items-center justify-center">
                      <Clock className="w-6 h-6 text-blue-400" />
                    </div>
                    <div>
                      <p className="text-xs font-semibold text-[#8c8d9e] uppercase tracking-wider">
                        Tasks Today
                      </p>
                      <p className="text-3xl font-extrabold text-white mt-0.5">{kpiTasks}</p>
                    </div>
                  </div>

                  <div className="bg-[#141520] p-6 rounded-xl border border-[#25273a] flex items-center gap-4 shadow-lg">
                    <div className="w-12 h-12 rounded-xl bg-[#2d2212] border border-[#f0b45a]/30 flex items-center justify-center">
                      <CheckCircle className="w-6 h-6 text-[#f0b45a]" />
                    </div>
                    <div>
                      <p className="text-xs font-semibold text-[#8c8d9e] uppercase tracking-wider">
                        Pending QC
                      </p>
                      <p className="text-3xl font-extrabold text-white mt-0.5">{kpiPendingQc}</p>
                    </div>
                  </div>

                  <div className="bg-[#141520] p-6 rounded-xl border border-[#25273a] flex items-center gap-4 shadow-lg">
                    <div className="w-12 h-12 rounded-xl bg-[#221938] border border-[#a98ae8]/30 flex items-center justify-center">
                      <MessageSquare className="w-6 h-6 text-[#a98ae8]" />
                    </div>
                    <div>
                      <p className="text-xs font-semibold text-[#8c8d9e] uppercase tracking-wider">
                        Open Questions
                      </p>
                      <p className="text-3xl font-extrabold text-white mt-0.5">
                        {kpiOpenQuestions}
                      </p>
                    </div>
                  </div>
                </div>

                {/* Quick Links Bar */}
                <div className="bg-[#141520] border border-[#25273a] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-bold text-white">Quick Actions</h2>
                    <p className="text-xs text-[#8c8d9e]">
                      Jump directly to your daily WBS timers or raise a technical doubt ticket for
                      your PM / Product Engineer.
                    </p>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <button
                      type="button"
                      onClick={() => setActiveTab('my_day')}
                      className="px-4 py-2 rounded-lg bg-[#102926] hover:bg-[#153632] text-[#36c9c0] border border-[#36c9c0]/40 text-xs font-bold inline-flex items-center gap-1.5 transition"
                    >
                      <Calendar className="w-3.5 h-3.5" />
                      <span>View My Day</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setActiveTab('questions');
                        setShowAskModal(true);
                      }}
                      className="px-4 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] text-xs font-extrabold inline-flex items-center gap-1.5 transition shadow"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Ask a Question</span>
                    </button>
                  </div>
                </div>

                {/* Action Center: Rejected Tasks */}
                <div className="space-y-3">
                  <h2 className="text-sm font-bold text-[#f87171] uppercase tracking-wider flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 text-[#ef4444]" />
                    <span>Action Required &middot; Rejected Tasks ({rejectedTasks.length})</span>
                  </h2>

                  {rejectedTasks.length === 0 ? (
                    <div className="bg-[#141520] p-6 rounded-xl border border-[#25273a] text-xs text-[#8c8d9e]">
                      You have no QC-rejected tasks right now. Great job!
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {rejectedTasks.map((task) => (
                        <div
                          key={task.work_order_id}
                          className="bg-[#2b1419]/80 border border-[#ef4444]/50 p-4 rounded-xl flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                        >
                          <div className="flex items-start gap-3">
                            <AlertCircle className="w-5 h-5 text-[#ef4444] shrink-0 mt-0.5" />
                            <div>
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-sm font-extrabold text-white">
                                  {task.code}
                                </span>
                                {task.room_name && (
                                  <span className="text-xs font-semibold text-[#f87171]">
                                    &middot; {task.room_name}
                                  </span>
                                )}
                                {task.project_name && (
                                  <span className="text-[11px] text-[#a5a3b2]">
                                    ({task.project_name})
                                  </span>
                                )}
                              </div>
                              <p className="text-xs text-red-200 mt-1">
                                <strong>QC Rejection Reason:</strong> {task.reason}
                              </p>
                              {task.training_course_title && (
                                <div className="mt-2 inline-flex items-center gap-2 px-2.5 py-1 rounded-md bg-[#1c162b] border border-[#a98ae8]/50 text-[11px] text-[#a98ae8] font-bold">
                                  <GraduationCap className="w-3.5 h-3.5 text-[#36c9c0]" />
                                  <span>
                                    Assigned Training: {task.training_course_title} (
                                    {task.training_progress ?? 0}%)
                                  </span>
                                </div>
                              )}
                            </div>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            {task.training_course_id && (
                              <button
                                type="button"
                                onClick={() => {
                                  setHighlightCourseId(task.training_course_id || null);
                                  setActiveTab('learning');
                                }}
                                className="px-3.5 py-2 rounded-lg bg-[#302044] hover:bg-[#3d2857] text-[#a98ae8] border border-[#a98ae8]/40 text-xs font-bold inline-flex items-center gap-1.5 transition"
                              >
                                <GraduationCap className="w-3.5 h-3.5" />
                                <span>Watch Training</span>
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() =>
                                navigate(
                                  `/projects/${task.project_id}/work-orders/${task.work_order_id}?tab=engineering`
                                )
                              }
                              className="px-4 py-2 rounded-lg bg-[#ef4444] hover:bg-[#f87171] text-white text-xs font-extrabold shrink-0 transition shadow"
                            >
                              Fix Now &rarr;
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* ═══ TAB 2: MY DAY (TASKS & OPTIMISTIC TIMERS) ═══ */}
            {activeTab === 'my_day' && (
              <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden shadow-xl">
                <div className="px-5 py-4 bg-[#181926] border-b border-[#25273a] flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-bold text-white">
                      My Day &middot; Assigned WBS Micro-Tasks ({myDayTasks.length})
                    </h2>
                    <p className="text-[11px] text-[#8c8d9e]">
                      Start or stop timers directly on any breakdown task; Actual Hours update
                      instantly.
                    </p>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#10111a] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                      <tr>
                        <th className="py-3.5 px-4">Task Name</th>
                        <th className="py-3.5 px-4">Work Order (Code)</th>
                        <th className="py-3.5 px-4 text-right">Est. Hours</th>
                        <th className="py-3.5 px-4 text-right">Actual Hours</th>
                        <th className="py-3.5 px-4">Status</th>
                        <th className="py-3.5 px-4 text-right">Timer</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#202130]">
                      {myDayTasks.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="py-10 text-center text-[#8c8d9e]">
                            No WBS tasks due today.
                          </td>
                        </tr>
                      ) : (
                        myDayTasks.map((t) => (
                          <tr key={t.id} className="hover:bg-[#191a29] transition">
                            <td className="py-3.5 px-4">
                              <div className="font-bold text-white">{t.task_name}</div>
                              {t.room_name && (
                                <div className="text-[11px] text-[#8c8d9e]">{t.room_name}</div>
                              )}
                            </td>
                            <td className="py-3.5 px-4">
                              <button
                                type="button"
                                onClick={() =>
                                  navigate(
                                    `/projects/${t.project_id}/work-orders/${t.work_order_id}?tab=engineering`
                                  )
                                }
                                className="font-mono font-bold text-[#a98ae8] hover:underline"
                              >
                                {t.work_order_code}
                              </button>
                            </td>
                            <td className="py-3.5 px-4 text-right font-mono text-[#a5a3b2]">
                              {t.estimated_hours.toFixed(2)}h
                            </td>
                            <td className="py-3.5 px-4 text-right font-mono font-bold text-[#36c9c0]">
                              <div>{t.actual_hours.toFixed(2)}h</div>
                              {t.is_timer_running && (
                                <div className="text-[10.5px] font-mono font-extrabold text-[#f0b45a] animate-pulse">
                                  ● {formatElapsed(elapsedSeconds)}
                                </div>
                              )}
                            </td>
                            <td className="py-3.5 px-4">
                              <span
                                className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold ${
                                  t.is_timer_running || t.status === 'In Progress'
                                    ? 'bg-[#2d2212] text-[#f0b45a]'
                                    : ['done', 'completed', 'approved'].includes(
                                        t.status.toLowerCase()
                                      )
                                    ? 'bg-[#102926] text-[#36c9c0]'
                                    : 'bg-[#202130] text-[#a5a3b2]'
                                }`}
                              >
                                {t.is_timer_running ? 'Running' : t.status}
                              </span>
                            </td>
                            <td className="py-3.5 px-4 text-right">
                              <button
                                type="button"
                                disabled={busyTimerId === t.id}
                                onClick={() => void handleToggleMyDayTimer(t)}
                                className={`px-3 py-1.5 rounded-lg text-[11px] font-bold inline-flex items-center gap-1.5 transition ${
                                  t.is_timer_running
                                    ? 'bg-[#ef4444] hover:bg-[#f87171] text-white'
                                    : 'bg-[#10b981]/15 hover:bg-[#10b981]/25 text-[#34d399] border border-[#10b981]/40'
                                }`}
                              >
                                {t.is_timer_running ? (
                                  <>
                                    <Square className="w-3 h-3 fill-current" />
                                    <span>Stop</span>
                                  </>
                                ) : (
                                  <>
                                    <Play className="w-3 h-3 fill-current" />
                                    <span>Start</span>
                                  </>
                                )}
                              </button>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* ═══ TAB 3: MY QUESTIONS (TECHNICAL DOUBT TICKETS) ═══ */}
            {activeTab === 'questions' && (
              <div className="space-y-4">
                <div className="bg-[#141520] border border-[#25273a] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-bold text-white">
                      Technical Questions &amp; Doubt Tickets ({questions.length})
                    </h2>
                    <p className="text-xs text-[#8c8d9e]">
                      Raise RFI / joinery / dimension clarifications and collaborate with your PM or
                      Product Engineer.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowAskModal(true)}
                    className="px-4 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] text-xs font-extrabold inline-flex items-center gap-1.5 transition shadow"
                  >
                    <Plus className="w-4 h-4" />
                    <span>Ask a Question</span>
                  </button>
                </div>

                <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden shadow-xl">
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-[#10111a] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                        <tr>
                          <th className="py-3.5 px-4">Title</th>
                          <th className="py-3.5 px-4">Project / WO</th>
                          <th className="py-3.5 px-4">Status</th>
                          <th className="py-3.5 px-4">Blocking</th>
                          <th className="py-3.5 px-4">Created At</th>
                          <th className="py-3.5 px-4 text-right">Thread</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#202130]">
                        {questions.length === 0 ? (
                          <tr>
                            <td colSpan={6} className="py-10 text-center text-[#8c8d9e]">
                              No technical questions created yet. Click &ldquo;Ask a Question&rdquo;
                              to open a ticket.
                            </td>
                          </tr>
                        ) : (
                          questions.map((q) => (
                            <tr
                              key={q.id}
                              onClick={() => setSelectedQuestion(q)}
                              className="hover:bg-[#191a29] cursor-pointer transition"
                            >
                              <td className="py-3.5 px-4">
                                <div className="font-bold text-white">{q.title}</div>
                                {q.description && (
                                  <div className="text-[11px] text-[#8c8d9e] truncate max-w-md">
                                    {q.description}
                                  </div>
                                )}
                              </td>
                              <td className="py-3.5 px-4 text-[#a5a3b2]">
                                <div>{q.project_name || 'General'}</div>
                                {q.work_order_code && (
                                  <div className="font-mono text-[11px] text-[#a98ae8]">
                                    {q.work_order_code}
                                  </div>
                                )}
                              </td>
                              <td className="py-3.5 px-4">
                                <span
                                  className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold ${
                                    q.status === 'Resolved'
                                      ? 'bg-[#102926] text-[#36c9c0]'
                                      : q.status === 'In Progress'
                                      ? 'bg-[#2d2212] text-[#f0b45a]'
                                      : 'bg-[#221938] text-[#a98ae8]'
                                  }`}
                                >
                                  {q.status}
                                </span>
                              </td>
                              <td className="py-3.5 px-4">
                                {q.is_blocking ? (
                                  <span className="px-2 py-0.5 rounded bg-[#2b1419] text-[#f87171] font-bold text-[10px]">
                                    Yes (Blocking)
                                  </span>
                                ) : (
                                  <span className="text-[#8c8d9e]">No</span>
                                )}
                              </td>
                              <td className="py-3.5 px-4 text-[#8c8d9e]">
                                {new Date(q.created_at).toLocaleString()}
                              </td>
                              <td className="py-3.5 px-4 text-right">
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setSelectedQuestion(q);
                                  }}
                                  className="px-3 py-1 rounded-lg bg-[#221938] hover:bg-[#302044] text-[#a98ae8] font-bold text-[11px]"
                                >
                                  Replies ({q.messages?.length || 0})
                                </button>
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}

            {/* ═══ TAB 4: LEARNING CENTER & SOP ACADEMY ═══ */}
            {activeTab === 'learning' && (
              <LearningCenter highlightCourseId={highlightCourseId} onNotify={notify} />
            )}

            {/* ═══ TAB 5: MULTI-MODEL AI PLATFORM, BGE-M3 RAG & MONITORING ═══ */}
            {activeTab === 'ai_platform' && <AIPlatformHub onNotify={notify} />}
            {activeTab === 'settings' && (
              <div className="max-w-4xl space-y-6">
                <CalendarIntegrationCard />
              </div>
            )}
          </>
        )}
      </main>

      {/* ─── CREATE QUESTION MODAL ─── */}
      {showAskModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#2d2f45] rounded-2xl max-w-lg w-full shadow-2xl overflow-hidden">
            <div className="px-6 py-4 bg-[#101116] border-b border-[#25273a] flex items-center justify-between">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <HelpCircle className="w-4 h-4 text-[#a98ae8]" />
                <span>Ask a Technical Question</span>
              </h3>
              <button
                type="button"
                onClick={() => setShowAskModal(false)}
                className="text-[#8c8d9e] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={(e) => void handleCreateQuestion(e)} className="p-6 space-y-4 text-xs">
              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Title *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g., Clarify countertop overhang support at Reception Desk"
                  value={qTitle}
                  onChange={(e) => setQTitle(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Description
                </label>
                <textarea
                  rows={3}
                  placeholder="Provide sheet reference, dimension details, or architectural discrepancy..."
                  value={qDescription}
                  onChange={(e) => setQDescription(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Project
                  </label>
                  <select
                    value={qProjectId}
                    onChange={(e) => setQProjectId(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                  >
                    <option value="">General / No Project</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.project_number} · {p.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Work Order
                  </label>
                  <select
                    value={qWorkOrderId}
                    onChange={(e) => setQWorkOrderId(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                  >
                    <option value="">Optional Work Order</option>
                    {projectWos.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.code || w.wo_number} · {w.room_name || w.title}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="flex items-center justify-between bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3.5 py-2.5">
                <div>
                  <div className="font-semibold text-white">Is Blocking?</div>
                  <div className="text-[10.5px] text-[#8c8d9e]">
                    Flag if drafting cannot proceed until PM / PE responds
                  </div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={qIsBlocking}
                  onClick={() => setQIsBlocking((v) => !v)}
                  className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors ${
                    qIsBlocking ? 'bg-[#ef4444]' : 'bg-[#2a2c40]'
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition mt-0.5 ${
                      qIsBlocking ? 'translate-x-4.5' : 'translate-x-0.5'
                    }`}
                  />
                </button>
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#25273a]">
                <button
                  type="button"
                  onClick={() => setShowAskModal(false)}
                  className="px-4 py-2 rounded-lg bg-[#1b1c2b] text-[#a5a3b2] hover:text-white font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submittingQuestion}
                  className="px-5 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold"
                >
                  {submittingQuestion ? 'Submitting...' : 'Submit Question'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ─── QUESTION THREAD & REPLY MODAL ─── */}
      {selectedQuestion && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#2d2f45] rounded-2xl max-w-lg w-full shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
            <div className="px-6 py-4 bg-[#101116] border-b border-[#25273a] flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-white">{selectedQuestion.title}</h3>
                <p className="text-[11px] text-[#8c8d9e]">
                  {selectedQuestion.project_name || 'General'}{' '}
                  {selectedQuestion.work_order_code
                    ? `· ${selectedQuestion.work_order_code}`
                    : ''}{' '}
                  &middot; Status: <strong className="text-[#f0b45a]">{selectedQuestion.status}</strong>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedQuestion(null)}
                className="text-[#8c8d9e] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-3 flex-1 text-xs">
              {selectedQuestion.description && (
                <div className="p-3.5 rounded-lg bg-[#10111a] border border-[#25273a]">
                  <div className="text-[10.5px] text-[#a98ae8] font-bold">
                    {selectedQuestion.user_name || 'Author'} &middot; Original Question
                  </div>
                  <p className="text-white mt-1">{selectedQuestion.description}</p>
                </div>
              )}

              {(selectedQuestion.messages || []).map((m) => (
                <div
                  key={m.id}
                  className="p-3 rounded-lg bg-[#181926] border border-[#2a2c40] space-y-1"
                >
                  <div className="flex items-center justify-between text-[10.5px] text-[#8c8d9e]">
                    <span className="font-bold text-[#36c9c0]">
                      {m.user_name || 'Team Member'} ({m.user_role || 'STAFF'})
                    </span>
                    <span>{new Date(m.created_at).toLocaleString()}</span>
                  </div>
                  <p className="text-white">{m.message}</p>
                </div>
              ))}
            </div>

            <form
              onSubmit={(e) => void handleSendReply(e)}
              className="p-4 bg-[#101116] border-t border-[#25273a] flex items-center gap-2 text-xs"
            >
              <input
                type="text"
                placeholder="Write a reply..."
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
                className="flex-1 bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
              />
              <button
                type="submit"
                disabled={sendingReply || !replyText.trim()}
                className="px-4 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold inline-flex items-center gap-1.5 disabled:opacity-40"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Reply</span>
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
