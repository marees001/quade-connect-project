import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  Bell,
  ChevronRight,
  Printer,
  Play,
  Square,
  CheckCircle2,
  XCircle,
  Upload,
  FileText,
  Eye,
  Clock,
  Sparkles,
  Layers,
  ShieldCheck,
  Info,
  X,
  Send,
  ClipboardCheck,
  FileSpreadsheet,
  Cpu,
} from 'lucide-react';
import {
  projectAPI,
  workOrderAPI,
  engineerWorkOrderAPI,
  qcReviewAPI,
  internalQcAPI,
  employeeAPI,
  aiPlatformAPI,
  notificationAPI,
  tokenManager,
  type ProjectRecord,
  type WorkOrderRecord,
  type WorkOrderBreakdownItem,
  type WorkOrderDrawingDocument,
  type ActiveTimerSession,
  type NotificationItem,
  type LearningCourseRecord,
  type AIDrawingInspectionRecord,
} from '../../lib/api';
import ProductionPdfViewer from '../../components/ProductionPdfViewer';
import EngineerInternalQCPanel from '../../components/EngineerInternalQCPanel';
import QC101ChecklistPanel from '../../components/QC101ChecklistPanel';

type WorkspaceMode = 'engineer' | 'qc';
type DetailTabKey =
  | 'info'
  | 'engineering'
  | 'sheets'
  | 'internal_qc'
  | 'time_est'
  | 'uploads'
  | 'formal_qc'
  | 'drawings'
  | 'ai_precheck';

function formatDuration(totalSeconds: number): string {
  const hrs = Math.floor(totalSeconds / 3600);
  const mins = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  return [hrs, mins, secs].map((v) => String(v).padStart(2, '0')).join(':');
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function WorkOrderDetailPage() {
  const { projectId = '', workOrderId = '' } = useParams<{
    projectId: string;
    workOrderId: string;
  }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [project, setProject] = useState<ProjectRecord | null>(null);
  const [workOrder, setWorkOrder] = useState<WorkOrderRecord | null>(null);
  const [breakdowns, setBreakdowns] = useState<WorkOrderBreakdownItem[]>([]);
  const [drawings, setDrawings] = useState<WorkOrderDrawingDocument[]>([]);
  const [activeTimer, setActiveTimer] = useState<ActiveTimerSession | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const userRole = (tokenManager.getUserRole() || 'ADMIN').toLowerCase();
  const isPureQcRole = userRole === 'qc' || userRole === 'qc_reviewer';

  const resolveInitialModeAndTab = (): { mode: WorkspaceMode; tab: DetailTabKey } => {
    const t = (searchParams.get('tab') || '').toLowerCase();
    if (t === 'qc' || t === 'formal_qc') return { mode: 'qc', tab: 'formal_qc' };
    if (t === 'drawings') return { mode: 'qc', tab: 'drawings' };
    if (t === 'ai_precheck') return { mode: 'qc', tab: 'ai_precheck' };
    if (
      t === 'info' ||
      t === 'engineering' ||
      t === 'sheets' ||
      t === 'internal_qc' ||
      t === 'time_est' ||
      t === 'uploads'
    ) {
      return { mode: 'engineer', tab: t };
    }
    return isPureQcRole
      ? { mode: 'qc', tab: 'formal_qc' }
      : { mode: 'engineer', tab: 'engineering' };
  };

  const initialState = resolveInitialModeAndTab();
  const [workspaceMode, setWorkspaceMode] = useState<WorkspaceMode>(initialState.mode);
  const [activeTab, setActiveTab] = useState<DetailTabKey>(initialState.tab);
  const [submittingToQc, setSubmittingToQc] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Notifications Bell state
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [showNotifMenu, setShowNotifMenu] = useState(false);
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  // QC per-task notes, global notes & Reject Modal state
  const [taskNotes, setTaskNotes] = useState<Record<string, string>>({});
  const [qcSummaryNotes, setQcSummaryNotes] = useState('');
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [rejectSheetId, setRejectSheetId] = useState('');
  const [learningCourses, setLearningCourses] = useState<LearningCourseRecord[]>([]);
  const [rejectTrainingCourseId, setRejectTrainingCourseId] = useState<string>('');

  useEffect(() => {
    const t = (searchParams.get('tab') || '').toLowerCase();
    if (!t) return;
    if (t === 'qc' || t === 'formal_qc') {
      setWorkspaceMode('qc');
      setActiveTab('formal_qc');
    } else if (t === 'drawings' || t === 'ai_precheck') {
      setWorkspaceMode('qc');
      setActiveTab(t);
    } else if (
      t === 'info' ||
      t === 'engineering' ||
      t === 'sheets' ||
      t === 'internal_qc' ||
      t === 'time_est' ||
      t === 'uploads'
    ) {
      setWorkspaceMode('engineer');
      setActiveTab(t);
    }
  }, [searchParams]);

  // Drawing Upload & Canvas Viewer State
  const uploadInputRef = useRef<HTMLInputElement | null>(null);
  const [isDraggingFile, setIsDraggingFile] = useState(false);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [viewingDrawing, setViewingDrawing] = useState<WorkOrderDrawingDocument | null>(null);
  const [drawingBlobUrl, setDrawingBlobUrl] = useState<string | null>(null);
  const [drawingBuffer, setDrawingBuffer] = useState<ArrayBuffer | null>(null);
  const [drawingMime, setDrawingMime] = useState<string>('application/pdf');

  // QUADE Drawing Intelligence (Qwen2.5-VL) Pre-Check State
  const [aiInspection, setAiInspection] = useState<AIDrawingInspectionRecord | null>(null);
  const [runningAiPrecheck, setRunningAiPrecheck] = useState(false);

  const canRunEngTimer = [
    'admin',
    'product_engineer',
    'team_lead',
    'pm',
    'project_manager',
    'engineer',
  ].includes(userRole);
  const canActAsQc = [
    'admin',
    'product_engineer',
    'team_lead',
    'pm',
    'project_manager',
    'qc',
    'qc_reviewer',
  ].includes(userRole);

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3500);
  };

  const loadAll = useCallback(async () => {
    if (!projectId || !workOrderId) return;
    setLoading(true);
    try {
      const [projRes, woList, bdList, dwgList, timerRes, notifRes, coursesRes] = await Promise.all([
        projectAPI.get(projectId).catch(() => null),
        workOrderAPI.list(projectId),
        workOrderAPI.listBreakdowns(workOrderId).catch(() => []),
        engineerWorkOrderAPI.listDrawings(workOrderId).catch(() => []),
        engineerWorkOrderAPI.getActiveTimer().catch(() => ({ active: null })),
        notificationAPI.list().catch(() => []),
        employeeAPI.listCourses().catch(() => []),
      ]);

      setLearningCourses(coursesRes);
      aiPlatformAPI
        .getLatestDrawingInspection(workOrderId)
        .then((r) => setAiInspection(r.inspection))
        .catch(() => {});

      setProject(projRes);
      const found = woList.find((w) => w.id === workOrderId) || null;
      setWorkOrder(found);
      if (found) {
        setQcSummaryNotes(found.qc_notes || '');
        setRejectSheetId(found.sheet_id || 'A-101');
      }
      const resolvedBreakdowns = bdList.length > 0 ? bdList : found?.breakdowns || [];
      setBreakdowns(resolvedBreakdowns);
      setTaskNotes((prev) => {
        const next = { ...prev };
        resolvedBreakdowns.forEach((b) => {
          if (next[b.id] === undefined) next[b.id] = b.comments || '';
        });
        return next;
      });
      setDrawings(dwgList);
      setNotifications(notifRes);
      setActiveTimer(timerRes.active);
      if (timerRes.active) {
        setElapsedSeconds(timerRes.active.elapsed_seconds || 0);
      }
    } catch (err: any) {
      notify(err?.message || 'Could not load Work Order details.');
    } finally {
      setLoading(false);
    }
  }, [projectId, workOrderId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!activeTimer || !activeTimer.is_running) return;
    const interval = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [activeTimer]);

  const handleToggleBreakdownTimer = async (item: WorkOrderBreakdownItem) => {
    if (!workOrder) return;
    setBusyId(item.id);
    try {
      const isRunningHere = activeTimer?.is_running && activeTimer.breakdown_id === item.id;
      if (isRunningHere) {
        const res = await workOrderAPI.stopBreakdownTimer(item.id);
        setActiveTimer(null);
        setElapsedSeconds(0);
        // Optimistic immediate UI update for Actual Hours without page refresh
        setBreakdowns((prev) =>
          prev.map((b) =>
            b.id === item.id ? { ...b, actual_hours: res.breakdown_actual_hours } : b
          )
        );
        if (res.work_order) {
          setWorkOrder(res.work_order);
          if (res.work_order.breakdowns && res.work_order.breakdowns.length > 0) {
            setBreakdowns(res.work_order.breakdowns);
          }
        } else {
          setWorkOrder((prev) =>
            prev
              ? {
                  ...prev,
                  eng_actual_hours: res.eng_actual_hours,
                  qc_actual_hours: res.qc_actual_hours,
                  actual_hours: res.work_order_actual_hours,
                }
              : prev
          );
        }
        notify(
          `Stopped timer on "${item.task_name}" — Actual Hours: ${res.breakdown_actual_hours.toFixed(
            2
          )}h (WO total: ${res.work_order_actual_hours.toFixed(2)}h).`
        );
      } else {
        if (activeTimer?.is_running && activeTimer.breakdown_id) {
          const stoppedPrev = await workOrderAPI.stopBreakdownTimer(activeTimer.breakdown_id);
          setBreakdowns((prev) =>
            prev.map((b) =>
              b.id === stoppedPrev.breakdown_id
                ? { ...b, actual_hours: stoppedPrev.breakdown_actual_hours }
                : b
            )
          );
        }
        const res = await workOrderAPI.startBreakdownTimer(item.id);
        setActiveTimer({
          id: res.id,
          project_id: workOrder.project_id,
          work_order_id: workOrder.id,
          breakdown_id: item.id,
          wo_number: workOrder.code || workOrder.wo_number,
          room_name: item.task_name,
          user_id: '',
          is_running: true,
          started_at: res.start_time,
          hours: 0,
          elapsed_seconds: 0,
          notes: '',
        });
        setElapsedSeconds(0);
        setBreakdowns((prev) =>
          prev.map((b) => (b.id === item.id ? { ...b, status: 'In Progress' } : b))
        );
        notify(`Timer started on "${item.task_name}".`);
      }
    } catch (err: any) {
      notify(err?.message || 'Timer action failed.');
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkBreakdownStatus = async (item: WorkOrderBreakdownItem, status: string) => {
    setBusyId(item.id);
    try {
      await workOrderAPI.updateBreakdown(item.id, { status });
      await loadAll();
      notify(`Marked "${item.task_name}" as ${status}.`);
    } catch (err: any) {
      notify(err?.message || 'Could not update task status.');
    } finally {
      setBusyId(null);
    }
  };

  const handleQcTaskDecision = async (
    item: WorkOrderBreakdownItem,
    decision: 'Approved' | 'Rejected'
  ) => {
    const note = (taskNotes[item.id] || qcSummaryNotes || '').trim();
    if (decision === 'Rejected' && !note) {
      notify('Enter a note explaining why this QC item failed before marking Fail.');
      return;
    }
    setBusyId(item.id);
    try {
      const updatedWo = await workOrderAPI.submitBreakdownQcDecision(
        item.id,
        decision,
        note || undefined
      );
      setWorkOrder(updatedWo);
      if (updatedWo.breakdowns) {
        setBreakdowns(updatedWo.breakdowns);
      } else {
        await loadAll();
      }
      notify(`QC ${decision === 'Approved' ? 'Passed' : 'Failed'}: "${item.task_name}".`);
    } catch (err: any) {
      notify(err?.message || 'QC decision failed.');
    } finally {
      setBusyId(null);
    }
  };

  const handleSubmitRejectModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workOrder) return;
    const reason = rejectReason.trim();
    if (!reason) {
      notify('A rejection reason is required.');
      return;
    }
    setBusyId('wo-qc');
    try {
      const updated = await qcReviewAPI.reject(
        workOrder.id,
        reason,
        rejectSheetId.trim() || workOrder.sheet_id || undefined,
        rejectTrainingCourseId || null
      );
      setWorkOrder(updated);
      if (updated.breakdowns && updated.breakdowns.length > 0) {
        setBreakdowns(updated.breakdowns);
      } else {
        await loadAll();
      }
      setShowRejectModal(false);
      setRejectReason('');
      setRejectTrainingCourseId('');
      notify(
        rejectTrainingCourseId
          ? 'Work Order rejected, sent back to Engineer, and training module assigned!'
          : 'Work Order rejected and sent back to Engineer.'
      );
    } catch (err: any) {
      notify(err?.message || 'QC rejection failed.');
    } finally {
      setBusyId(null);
    }
  };

  const handleWholeWorkOrderQc = async (decision: 'Approved' | 'Rejected') => {
    if (!workOrder) return;
    if (decision === 'Rejected') {
      setRejectReason(qcSummaryNotes.trim());
      setRejectSheetId(workOrder.sheet_id || 'A-101');
      setShowRejectModal(true);
      return;
    }
    setBusyId('wo-qc');
    try {
      const updated = await qcReviewAPI.approve(
        workOrder.id,
        qcSummaryNotes.trim() || 'QC Approved'
      );
      setWorkOrder(updated);
      if (updated.breakdowns && updated.breakdowns.length > 0) {
        setBreakdowns(updated.breakdowns);
      } else {
        await loadAll();
      }
      notify(`Work Order ${workOrder.code || workOrder.wo_number} QC Approved & Completed!`);
    } catch (err: any) {
      notify(err?.message || 'QC approval failed.');
    } finally {
      setBusyId(null);
    }
  };

  const handleUploadDrawing = async (file: File | null) => {
    if (!file || !workOrder) return;
    setUploadingFile(true);
    try {
      await engineerWorkOrderAPI.uploadDrawing(workOrder.id, file);
      notify(`Uploaded drawing "${file.name}" to S3.`);
      await loadAll();
    } catch (err: any) {
      notify(err?.message || 'Drawing upload failed.');
    } finally {
      setUploadingFile(false);
    }
  };

  const handleSubmitToQc = async () => {
    if (!workOrder) return;
    setSubmittingToQc(true);
    try {
      await internalQcAPI.submitToQc(workOrder.id);
      notify('Work Order submitted to Formal QC!');
      await loadAll();
    } catch (err: any) {
      notify(err?.message || 'Complete the 7-item Internal QC checklist before submitting to QC.');
    } finally {
      setSubmittingToQc(false);
    }
  };

  const handleRunQwenVlPrecheck = async (useAdvanced72b = false) => {
    if (!workOrder) return;
    setRunningAiPrecheck(true);
    try {
      const report = await aiPlatformAPI.analyzeDrawing(workOrder.id, useAdvanced72b);
      setAiInspection(report);
      notify(
        `Qwen2.5-VL (${useAdvanced72b ? '72B' : '7B'}) preliminary drawing pre-check completed: ${report.readiness_score}% readiness.`
      );
    } catch (err: any) {
      notify(err?.message || 'Qwen2.5-VL drawing pre-check failed.');
    } finally {
      setRunningAiPrecheck(false);
    }
  };

  const handleVerifyAiInspection = async () => {
    if (!aiInspection) return;
    try {
      const verified = await aiPlatformAPI.verifyDrawingInspection(aiInspection.id);
      setAiInspection(verified);
      notify('Engineer verified preliminary Qwen2.5-VL drawing pre-check findings.');
    } catch (err: any) {
      notify(err?.message || 'Could not verify drawing inspection.');
    }
  };

  const handleViewCanvas = async (doc: WorkOrderDrawingDocument) => {
    if (!workOrder) return;
    setViewingDrawing(doc);
    setDrawingBlobUrl(null);
    setDrawingBuffer(null);
    try {
      const res = await engineerWorkOrderAPI.fetchDrawingBlobUrl(workOrder.id, doc.id);
      setDrawingBlobUrl(res.blobUrl);
      setDrawingBuffer(res.arrayBuffer);
      setDrawingMime(res.mimeType);
    } catch {
      // CanvasPdfViewer gracefully renders the architectural sheet fallback
    }
  };

  const engBreakdowns = breakdowns.filter((b) => b.category === 'engineering');
  const qcBreakdowns = breakdowns.filter((b) => b.category === 'qc');

  const engEstTotal =
    workOrder?.eng_estimated_hours ||
    workOrder?.estimated_hours ||
    engBreakdowns.reduce((acc, b) => acc + (b.estimated_hours || 0), 0);
  const qcEstTotal =
    workOrder?.qc_estimated_hours ||
    workOrder?.estimated_qc_hours ||
    qcBreakdowns.reduce((acc, b) => acc + (b.estimated_hours || 0), 0);
  const totalEstHours = engEstTotal + qcEstTotal;

  const engActTotal =
    workOrder?.eng_actual_hours ??
    engBreakdowns.reduce((acc, b) => acc + (b.actual_hours || 0), 0);
  const qcActTotal =
    workOrder?.qc_actual_hours ??
    qcBreakdowns.reduce((acc, b) => acc + (b.actual_hours || 0), 0);
  const totalActHours = engActTotal + qcActTotal;
  const utilizationPct =
    totalEstHours > 0 ? Math.min(Math.round((totalActHours / totalEstHours) * 100), 150) : 0;

  if (loading && !workOrder) {
    return (
      <div className="min-h-screen bg-[#0d0e15] text-[#f3f2f7] flex items-center justify-center text-sm">
        Loading Work Order workspace...
      </div>
    );
  }

  if (!workOrder) {
    return (
      <div className="min-h-screen bg-[#0d0e15] text-[#f3f2f7] flex flex-col items-center justify-center gap-4 p-6">
        <div className="text-base font-bold text-white">Work Order not found</div>
        <button
          type="button"
          onClick={() => navigate('/dashboard/admin')}
          className="px-4 py-2 rounded-lg bg-[#a98ae8] text-[#101116] text-xs font-bold"
        >
          &larr; Back to Dashboard
        </button>
      </div>
    );
  }

  const woCode = workOrder.code || workOrder.wo_number;
  const roomTitle = workOrder.room_name || workOrder.title || workOrder.scope;

  return (
    <div className="min-h-screen bg-[#0d0e15] text-[#f3f2f7] flex flex-col font-['Inter',sans-serif]">
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-lg bg-[#20182b] border border-[#a98ae8] text-xs font-semibold text-white shadow-2xl">
          {toast}
        </div>
      )}

      {/* ─── A. TOP HEADER (STICKY) ─── */}
      <header className="sticky top-0 z-30 bg-[#101116]/95 backdrop-blur border-b border-[#25273a]">
        <div className="max-w-[1440px] mx-auto px-6 py-4 space-y-3">
          {/* Top Row: Back button + Breadcrumbs (Left) | Status Badges + Print/Export (Right) */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <button
                type="button"
                onClick={() => navigate(-1)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#181926] hover:bg-[#222436] border border-[#2a2c40] text-[#f3f2f7] font-semibold transition"
              >
                <ArrowLeft className="w-3.5 h-3.5 text-[#a98ae8]" />
                <span>Back to Work Orders</span>
              </button>

              <nav className="hidden sm:flex items-center gap-1.5 text-[#8c8d9e]">
                <span
                  onClick={() => navigate('/dashboard/admin')}
                  className="hover:text-white cursor-pointer"
                >
                  Projects
                </span>
                <ChevronRight className="w-3.5 h-3.5" />
                <span
                  onClick={() => navigate(-1)}
                  className="hover:text-white cursor-pointer truncate max-w-[200px]"
                >
                  {project?.name || workOrder.project_name || 'Project'}
                </span>
                <ChevronRight className="w-3.5 h-3.5" />
                <span onClick={() => navigate(-1)} className="hover:text-white cursor-pointer">
                  Work Orders
                </span>
                <ChevronRight className="w-3.5 h-3.5" />
                <span className="font-mono font-semibold text-[#a98ae8]">{woCode}</span>
              </nav>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/30">
                Eng: {workOrder.eng_status || workOrder.status || 'Pending'}
              </span>
              <span
                className={`px-2.5 py-1 rounded-full text-[11px] font-bold border ${
                  (workOrder.qc_status || '').toLowerCase() === 'approved'
                    ? 'bg-[#102926] text-[#36c9c0] border-[#36c9c0]/30'
                    : (workOrder.qc_status || '').toLowerCase() === 'rejected'
                    ? 'bg-[#2b1419] text-[#f87171] border-[#f87171]/30'
                    : 'bg-[#1b1c2b] text-[#a5a3b2] border-[#2a2c40]'
                }`}
              >
                QC: {workOrder.qc_status || 'Pending'}
              </span>

              {/* Notification Bell */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setShowNotifMenu((v) => !v)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] border border-[#2a2c40] text-xs font-semibold text-white transition"
                  title="Notifications"
                >
                  <Bell className="w-3.5 h-3.5 text-[#36c9c0]" />
                  {unreadCount > 0 && (
                    <span className="px-1.5 py-0.2 rounded-full bg-[#ef4444] text-white text-[10px] font-bold">
                      {unreadCount}
                    </span>
                  )}
                </button>

                {showNotifMenu && (
                  <div className="absolute right-0 mt-2 w-80 bg-[#141520] border border-[#a98ae8]/40 rounded-xl shadow-2xl p-3 z-50 space-y-2">
                    <div className="flex items-center justify-between border-b border-[#25273a] pb-2">
                      <span className="text-xs font-bold text-white">Notifications</span>
                      {unreadCount > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            void notificationAPI.markAllRead().then(() => loadAll());
                          }}
                          className="text-[11px] text-[#a98ae8] hover:underline"
                        >
                          Mark all read
                        </button>
                      )}
                    </div>
                    <div className="max-h-64 overflow-y-auto space-y-1.5">
                      {notifications.length === 0 ? (
                        <div className="text-[11px] text-[#8c8d9e] py-3 text-center">
                          No notifications yet.
                        </div>
                      ) : (
                        notifications.slice(0, 12).map((n) => {
                          const isQcRejected = (n.type || '').toUpperCase() === 'QC_REJECTED';
                          return (
                            <div
                              key={n.id}
                              onClick={() => {
                                if (!n.is_read) {
                                  void notificationAPI.markRead(n.id).then(() => loadAll());
                                }
                                setShowNotifMenu(false);
                                if (n.action_url && n.action_url.startsWith('/projects/')) {
                                  const targetUrl =
                                    isQcRejected && !n.action_url.includes('tab=')
                                      ? `${n.action_url}?tab=engineering`
                                      : n.action_url;
                                  navigate(targetUrl);
                                }
                              }}
                              className={`p-2.5 rounded-lg border text-left cursor-pointer transition ${
                                isQcRejected && !n.is_read
                                  ? 'bg-[#2b1419] border-[#ef4444]/60 text-white'
                                  : n.is_read
                                  ? 'bg-[#0d0e15] border-[#25273a] text-[#8c8d9e]'
                                  : 'bg-[#1e162b] border-[#a98ae8]/40 text-white'
                              }`}
                            >
                              <div className="text-xs font-bold">{n.title}</div>
                              {n.message && <div className="text-[11px] mt-0.5">{n.message}</div>}
                            </div>
                          );
                        })
                      )}
                    </div>
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] border border-[#2a2c40] text-xs font-semibold text-white transition"
              >
                <Printer className="w-3.5 h-3.5 text-[#a98ae8]" />
                <span>Print / Export</span>
              </button>
            </div>
          </div>

          {/* Title Row */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h1 className="text-2xl font-extrabold text-white tracking-tight">
              <span className="font-mono text-[#a98ae8]">{woCode}</span> &ndash; {roomTitle}
            </h1>
            {activeTimer?.is_running && activeTimer.work_order_id === workOrder.id && (
              <div className="px-3 py-1 rounded-full bg-[#2d2212] border border-[#f0b45a]/40 text-xs font-mono font-bold text-[#f0b45a] flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-[#f0b45a] animate-pulse" />
                <span>
                  Running: {activeTimer.room_name} ({formatDuration(elapsedSeconds)})
                </span>
              </div>
            )}
          </div>

          {/* ─── C. ROLE-SPECIFIC HORIZONTAL TAB NAVIGATION ─── */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-b border-[#25273a]">
            <div className="flex items-center gap-1.5 overflow-x-auto text-xs">
              {(workspaceMode === 'qc'
                ? ([
                    {
                      key: 'formal_qc',
                      label: 'Formal QC (101)',
                      icon: <ShieldCheck className="w-3.5 h-3.5" />,
                    },
                    {
                      key: 'drawings',
                      label: `Drawings (${drawings.length})`,
                      icon: <FileText className="w-3.5 h-3.5" />,
                    },
                    {
                      key: 'ai_precheck',
                      label: 'AI Pre-Check',
                      icon: <Cpu className="w-3.5 h-3.5" />,
                    },
                  ] as Array<{ key: DetailTabKey; label: string; icon: React.ReactNode }>)
                : ([
                    { key: 'info', label: 'Info', icon: <Info className="w-3.5 h-3.5" /> },
                    {
                      key: 'engineering',
                      label: `Engineering Steps (${engBreakdowns.length})`,
                      icon: <Layers className="w-3.5 h-3.5" />,
                    },
                    {
                      key: 'sheets',
                      label: `Sheets (${drawings.length})`,
                      icon: <FileSpreadsheet className="w-3.5 h-3.5" />,
                    },
                    {
                      key: 'internal_qc',
                      label: 'Internal QC (7)',
                      icon: <ClipboardCheck className="w-3.5 h-3.5" />,
                    },
                    {
                      key: 'time_est',
                      label: 'Time & Est',
                      icon: <Clock className="w-3.5 h-3.5" />,
                    },
                    {
                      key: 'uploads',
                      label: `Uploads & Drawings (${drawings.length})`,
                      icon: <Upload className="w-3.5 h-3.5" />,
                    },
                  ] as Array<{ key: DetailTabKey; label: string; icon: React.ReactNode }>)
              ).map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setActiveTab(tab.key)}
                  className={
                    activeTab === tab.key
                      ? 'px-3.5 py-1.5 rounded-t-[6px] font-medium transition whitespace-nowrap bg-[#302044] text-[#f3f2f7] font-semibold border-b-2 border-[#a98ae8] inline-flex items-center gap-1.5'
                      : 'px-3.5 py-1.5 rounded-t-[6px] font-medium transition whitespace-nowrap text-[#8c8d9e] border-b-2 border-transparent hover:text-white hover:bg-[#181926] inline-flex items-center gap-1.5'
                  }
                >
                  {tab.icon}
                  <span>{tab.label}</span>
                </button>
              ))}
            </div>

            {/* Role Workspace Switcher for multi-role supervisors (Admin / PE / TL / PM) */}
            {canRunEngTimer && canActAsQc && (
              <div className="inline-flex items-center rounded-lg bg-[#181926] border border-[#2a2c40] p-0.5 text-[11px] mb-1">
                <button
                  type="button"
                  onClick={() => {
                    setWorkspaceMode('engineer');
                    if (['formal_qc', 'drawings', 'ai_precheck'].includes(activeTab)) {
                      setActiveTab('engineering');
                    }
                  }}
                  className={`px-2.5 py-1 rounded-md font-semibold transition ${
                    workspaceMode === 'engineer'
                      ? 'bg-[#302044] text-[#f3f2f7]'
                      : 'text-[#8c8d9e] hover:text-white'
                  }`}
                >
                  Engineer View (6)
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setWorkspaceMode('qc');
                    if (!['formal_qc', 'drawings', 'ai_precheck'].includes(activeTab)) {
                      setActiveTab('formal_qc');
                    }
                  }}
                  className={`px-2.5 py-1 rounded-md font-semibold transition ${
                    workspaceMode === 'qc'
                      ? 'bg-[#302044] text-[#36c9c0]'
                      : 'text-[#8c8d9e] hover:text-white'
                  }`}
                >
                  QC View (3)
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* ─── B. 2-COLUMN ENTERPRISE PAGE GRID (OR FULL-WIDTH SPLIT SCREEN FOR QC / DRAWINGS) ─── */}
      <main className="grid grid-cols-1 lg:grid-cols-3 gap-6 p-6 max-w-[1440px] mx-auto w-full flex-1">
        {/* LEFT COLUMN (lg:col-span-2, or full width on Formal QC / Drawings split-screen): MAIN TAB WORKSPACE */}
        <section
          className={
            activeTab === 'formal_qc' || activeTab === 'drawings'
              ? 'lg:col-span-3 space-y-5'
              : 'lg:col-span-2 space-y-5'
          }
        >
          {/* TAB: INFO */}
          {activeTab === 'info' && (
            <div className="space-y-5 text-xs">
              <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-4">
                <h2 className="text-sm font-bold text-white">Architectural &amp; RFI References</h2>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                  <div className="p-3 rounded-lg bg-[#10111a] border border-[#25273a]">
                    <div className="text-[11px] text-[#8c8d9e]">RFI Reference</div>
                    <div className="font-mono font-bold text-white mt-1">
                      {workOrder.rfi_ref || 'None'}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-[#10111a] border border-[#25273a]">
                    <div className="text-[11px] text-[#8c8d9e]">Arch Plan Ref</div>
                    <div className="font-mono font-bold text-white mt-1">
                      {workOrder.arch_plan_ref || 'A1.01'}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-[#10111a] border border-[#25273a]">
                    <div className="text-[11px] text-[#8c8d9e]">Arch Elevation Ref</div>
                    <div className="font-mono font-bold text-white mt-1">
                      {workOrder.arch_elevation_ref || workOrder.sheet_id || 'A-101'}
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-[#10111a] border border-[#25273a]">
                    <div className="text-[11px] text-[#8c8d9e]">Similar Elevation</div>
                    <div className="font-mono font-bold text-[#36c9c0] mt-1">
                      {workOrder.similar_elevation_ref || 'Unique'}
                    </div>
                  </div>
                </div>
              </div>

              <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-4">
                <h2 className="text-sm font-bold text-white">
                  Assigned Engineering &amp; QC Team
                </h2>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="p-4 rounded-lg bg-[#10111a] border border-[#25273a]">
                    <div className="text-[11px] text-[#8c8d9e]">3D / Lead Engineer</div>
                    <div className="font-bold text-white text-sm mt-1">
                      {workOrder.engineer_name || 'Unassigned'}
                    </div>
                    <div className="text-[11px] text-[#a98ae8] mt-1">
                      Due: {workOrder.eng_planned_date || workOrder.due_date || '—'}
                    </div>
                  </div>
                  <div className="p-4 rounded-lg bg-[#10111a] border border-[#25273a]">
                    <div className="text-[11px] text-[#8c8d9e]">2D Drafting Engineer</div>
                    <div className="font-bold text-white text-sm mt-1">
                      {workOrder.assigned_2d_engineer_name ||
                        workOrder.engineer_name ||
                        'Unassigned'}
                    </div>
                    <div className="text-[11px] text-[#a98ae8] mt-1">
                      Scope: {workOrder.work_type || '3D & 2D'}
                    </div>
                  </div>
                  <div className="p-4 rounded-lg bg-[#10111a] border border-[#25273a]">
                    <div className="text-[11px] text-[#8c8d9e]">QC Reviewer</div>
                    <div className="font-bold text-[#36c9c0] text-sm mt-1">
                      {workOrder.qc_name || 'Unassigned'}
                    </div>
                    <div className="text-[11px] text-[#36c9c0] mt-1">
                      Due: {workOrder.qc_planned_date || workOrder.due_date || '—'}
                    </div>
                  </div>
                </div>
              </div>

              <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-2">
                <h2 className="text-sm font-bold text-white">Engineering Remarks &amp; Scope</h2>
                <p className="text-[#a5a3b2] leading-relaxed">
                  {workOrder.remarks || workOrder.description || 'No additional remarks recorded.'}
                </p>
              </div>
            </div>
          )}

          {/* TAB: ENGINEERING (Clean Table with Compact Start/Stop Timer Buttons) */}
          {activeTab === 'engineering' && (
            <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden shadow-lg">
              <div className="px-5 py-4 bg-[#181926] border-b border-[#25273a] flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-bold text-white">
                    Engineering WBS Tasks ({engBreakdowns.length})
                  </h2>
                  <p className="text-[11px] text-[#8c8d9e]">
                    Track time per micro-task; actuals roll up automatically to the Work Order.
                  </p>
                </div>
                <div className="font-mono text-xs font-bold text-[#36c9c0]">
                  {engActTotal.toFixed(2)}h / {engEstTotal.toFixed(2)}h Est.
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#10111a] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                    <tr>
                      <th className="py-3 px-4">Task Name</th>
                      <th className="py-3 px-4">Assigned Engineer</th>
                      <th className="py-3 px-3 text-right">Est. Hours</th>
                      <th className="py-3 px-3 text-right">Actual</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4 text-right">Timer / Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#202130]">
                    {engBreakdowns.map((item) => {
                      const isRunningHere =
                        activeTimer?.is_running && activeTimer.breakdown_id === item.id;
                      const isDone = ['done', 'completed', 'submitted'].includes(
                        (item.status || '').toLowerCase()
                      );

                      return (
                        <tr key={item.id} className="hover:bg-[#191a29] transition">
                          <td className="py-3 px-4 font-semibold text-white">{item.task_name}</td>
                          <td className="py-3 px-4 text-[#a5a3b2]">
                            {item.assigned_engineer_name ||
                              workOrder.engineer_name ||
                              'Unassigned'}
                          </td>
                          <td className="py-3 px-3 text-right font-mono text-[#a5a3b2]">
                            {item.estimated_hours.toFixed(2)}h
                          </td>
                          <td className="py-3 px-3 text-right font-mono font-bold text-[#36c9c0]">
                            {item.actual_hours.toFixed(2)}h
                            {isRunningHere && (
                              <span className="block text-[10px] text-[#f0b45a]">
                                {formatDuration(elapsedSeconds)}
                              </span>
                            )}
                          </td>
                          <td className="py-3 px-4">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                                isDone
                                  ? 'bg-[#102926] text-[#36c9c0]'
                                  : isRunningHere || item.status === 'In Progress'
                                  ? 'bg-[#2d2212] text-[#f0b45a]'
                                  : 'bg-[#202130] text-[#a5a3b2]'
                              }`}
                            >
                              {item.status}
                            </span>
                          </td>
                          <td className="py-3 px-4 text-right">
                            <div className="inline-flex items-center gap-1.5">
                              {canRunEngTimer && (
                                <button
                                  type="button"
                                  disabled={busyId === item.id}
                                  onClick={() => void handleToggleBreakdownTimer(item)}
                                  title={isRunningHere ? 'Stop Timer' : 'Start Timer'}
                                  className={`px-2.5 py-1 rounded-md text-[11px] font-bold inline-flex items-center gap-1 transition ${
                                    isRunningHere
                                      ? 'bg-[#ef4444] hover:bg-[#f87171] text-white'
                                      : 'bg-[#10b981]/15 hover:bg-[#10b981]/25 text-[#34d399] border border-[#10b981]/40'
                                  }`}
                                >
                                  {isRunningHere ? (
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
                              )}
                              {canRunEngTimer && !isDone && (
                                <button
                                  type="button"
                                  disabled={busyId === item.id}
                                  onClick={() => void handleMarkBreakdownStatus(item, 'Done')}
                                  className="px-2 py-1 rounded-md bg-[#221938] hover:bg-[#302044] text-[#a98ae8] text-[10.5px] font-bold transition"
                                >
                                  Done
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* TAB: SHEETS (ENGINEER VIEW — ASSIGNED SHEETS & REVISIONS + VIRTUALIZED PDF VIEWER) */}
          {activeTab === 'sheets' && (
            <div className="space-y-5">
              <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden">
                <div className="px-5 py-3.5 bg-[#181926] border-b border-[#25273a] flex items-center justify-between text-xs">
                  <div>
                    <h2 className="text-sm font-bold text-white">
                      Assigned Sheets &amp; Revisions ({drawings.length})
                    </h2>
                    <p className="text-[11px] text-[#8c8d9e]">
                      Sheet ID: <span className="font-mono text-[#36c9c0]">{workOrder.sheet_id || 'A-101'}</span> &middot; Click any revision to open in the virtualized PDF viewer.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveTab('uploads')}
                    className="px-3 py-1.5 rounded-lg bg-[#302044] hover:bg-[#3d2857] text-[#a98ae8] font-bold"
                  >
                    + Upload Revision
                  </button>
                </div>
                <div className="divide-y divide-[#202130] text-xs">
                  {drawings.length === 0 ? (
                    <div className="p-8 text-center text-[#8c8d9e]">
                      No sheet revisions uploaded yet. Go to <strong>Uploads &amp; Drawings</strong> to upload a shop drawing PDF.
                    </div>
                  ) : (
                    drawings.map((doc) => (
                      <div
                        key={doc.id}
                        className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 hover:bg-[#191a29]"
                      >
                        <div className="flex items-center gap-3">
                          <FileText className="w-4 h-4 text-[#a98ae8]" />
                          <div>
                            <div className="font-bold text-white">{doc.file_name}</div>
                            <div className="text-[11px] text-[#8c8d9e]">
                              {doc.version_label || 'REV0'} &middot; {formatBytes(doc.file_size)} &middot; Uploaded by {doc.uploaded_by_name || 'Engineer'}
                            </div>
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => void handleViewCanvas(doc)}
                          className="px-3 py-1.5 rounded-lg bg-[#302044] hover:bg-[#3d2857] text-[#f3f2f7] font-bold inline-flex items-center gap-1.5"
                        >
                          <Eye className="w-3.5 h-3.5 text-[#a98ae8]" />
                          <span>Inspect Sheet</span>
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {viewingDrawing && (
                <div className="h-[600px]">
                  <ProductionPdfViewer
                    drawing={viewingDrawing}
                    allDrawings={drawings}
                    onSelectDrawing={(d) => void handleViewCanvas(d)}
                    blobUrl={drawingBlobUrl}
                    arrayBuffer={drawingBuffer}
                    mimeType={drawingMime}
                    projectTitle={project?.name || workOrder.project_name || 'Project'}
                    workOrderNumber={woCode}
                    roomName={roomTitle}
                    workType={workOrder.work_type || '3D & 2D'}
                  />
                </div>
              )}
            </div>
          )}

          {/* TAB: INTERNAL QC (ENGINEER VIEW — 7-ITEM PRE-SUBMISSION CHECKLIST) */}
          {activeTab === 'internal_qc' && (
            <EngineerInternalQCPanel
              workOrderId={workOrder.id}
              onNotify={notify}
            />
          )}

          {/* TAB: FORMAL QC (QC VIEW — SPLIT-SCREEN VIRTUALIZED PDF VIEWER + 101 QC CHECKLIST) */}
          {activeTab === 'formal_qc' && (
            <div className="space-y-5">
              {/* Split Screen: Left = Virtualized Production PDF Viewer | Right = 101 QC Checklist Panel */}
              <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-stretch">
                <div className="xl:col-span-7 min-h-[640px] flex flex-col">
                  <ProductionPdfViewer
                    drawing={viewingDrawing || drawings[drawings.length - 1] || null}
                    allDrawings={drawings}
                    onSelectDrawing={(d) => void handleViewCanvas(d)}
                    blobUrl={drawingBlobUrl}
                    arrayBuffer={drawingBuffer}
                    mimeType={drawingMime}
                    projectTitle={project?.name || workOrder.project_name || 'Project'}
                    workOrderNumber={woCode}
                    roomName={roomTitle}
                    workType={workOrder.work_type || '3D & 2D'}
                  />
                </div>

                <div className="xl:col-span-5">
                  <QC101ChecklistPanel
                    workOrder={workOrder}
                    canActAsQc={canActAsQc}
                    onSubmitted={(updatedWo) => {
                      setWorkOrder(updatedWo);
                      if (updatedWo.breakdowns && updatedWo.breakdowns.length > 0) {
                        setBreakdowns(updatedWo.breakdowns);
                      } else {
                        void loadAll();
                      }
                    }}
                    onNotify={notify}
                  />
                </div>
              </div>

              {/* Quick WBS QC Breakdown Controls */}
              <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-bold text-white">
                      QC WBS Breakdown Tasks ({qcBreakdowns.length})
                    </h2>
                    <p className="text-[11px] text-[#8c8d9e]">
                      Track QC review hours or trigger a standalone rejection modal below.
                    </p>
                  </div>
                  <span className="font-mono text-xs font-bold text-[#a98ae8]">
                    QC Actual: {qcActTotal.toFixed(2)}h / {qcEstTotal.toFixed(2)}h Est.
                  </span>
                </div>

                {canActAsQc && (
                  <div className="pt-3 border-t border-[#25273a] flex flex-col sm:flex-row gap-2.5">
                    <input
                      type="text"
                      placeholder="Overall QC sign-off or redline rejection notes..."
                      value={qcSummaryNotes}
                      onChange={(e) => setQcSummaryNotes(e.target.value)}
                      className="flex-1 bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-xs text-white"
                    />
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        type="button"
                        disabled={busyId === 'wo-qc'}
                        onClick={() => void handleWholeWorkOrderQc('Rejected')}
                        className="px-3.5 py-2 rounded-lg bg-[#ef4444] hover:bg-[#f87171] text-white text-xs font-bold inline-flex items-center gap-1"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>Reject WO</span>
                      </button>
                      <button
                        type="button"
                        disabled={busyId === 'wo-qc'}
                        onClick={() => void handleWholeWorkOrderQc('Approved')}
                        className="px-3.5 py-2 rounded-lg bg-[#10b981] hover:bg-[#34d399] text-[#081510] text-xs font-extrabold inline-flex items-center gap-1"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Approve All</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <div className="space-y-2.5">
                {qcBreakdowns.map((item) => {
                  const isPassed = item.status === 'Approved';
                  const isFailed = item.status === 'Rejected';
                  return (
                    <div
                      key={item.id}
                      className="bg-[#141520] border border-[#25273a] rounded-xl p-4 flex flex-col md:flex-row md:items-center justify-between gap-3 text-xs"
                    >
                      <div className="space-y-1 min-w-[200px]">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-white">{item.task_name}</span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                              isPassed
                                ? 'bg-[#102926] text-[#36c9c0]'
                                : isFailed
                                ? 'bg-[#2b1419] text-[#f87171]'
                                : 'bg-[#202130] text-[#a5a3b2]'
                            }`}
                          >
                            {item.status}
                          </span>
                        </div>
                        <div className="text-[11px] text-[#8c8d9e] font-mono">
                          Est: {item.estimated_hours.toFixed(2)}h &middot; Act:{' '}
                          {item.actual_hours.toFixed(2)}h
                        </div>
                      </div>

                      <div className="flex-1 flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
                        <input
                          type="text"
                          placeholder="QC check notes..."
                          value={taskNotes[item.id] ?? ''}
                          onChange={(e) =>
                            setTaskNotes((prev) => ({ ...prev, [item.id]: e.target.value }))
                          }
                          className="flex-1 bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-1.5 text-xs text-white"
                        />

                        {canActAsQc && (
                          <div className="flex items-center gap-2 shrink-0">
                            <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#102926]/60 border border-[#36c9c0]/30 text-[#36c9c0] font-bold cursor-pointer">
                              <input
                                type="checkbox"
                                checked={isPassed}
                                disabled={busyId === item.id}
                                onChange={() => void handleQcTaskDecision(item, 'Approved')}
                                className="accent-[#36c9c0]"
                              />
                              <span>Pass</span>
                            </label>
                            <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#2b1419]/60 border border-[#ef4444]/30 text-[#f87171] font-bold cursor-pointer">
                              <input
                                type="checkbox"
                                checked={isFailed}
                                disabled={busyId === item.id}
                                onChange={() => void handleQcTaskDecision(item, 'Rejected')}
                                className="accent-[#ef4444]"
                              />
                              <span>Fail</span>
                            </label>
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* TAB: TIME & EST (3 KPI Cards + Visual Progress Bar + Estimation Snapshot) */}
          {activeTab === 'time_est' && (
            <div className="space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="p-5 rounded-xl bg-[#141520] border border-[#25273a]">
                  <div className="text-xs text-[#8c8d9e] font-semibold">Total Est. Hours</div>
                  <div className="text-2xl font-mono font-extrabold text-white mt-1.5">
                    {totalEstHours.toFixed(2)}h
                  </div>
                  <div className="text-[11px] text-[#8c8d9e] mt-1">
                    Eng {engEstTotal.toFixed(1)}h + QC {qcEstTotal.toFixed(1)}h
                  </div>
                </div>

                <div className="p-5 rounded-xl bg-[#141520] border border-[#25273a]">
                  <div className="text-xs text-[#8c8d9e] font-semibold">Eng Actual Hours</div>
                  <div className="text-2xl font-mono font-extrabold text-[#a98ae8] mt-1.5">
                    {engActTotal.toFixed(2)}h
                  </div>
                  <div className="text-[11px] text-[#8c8d9e] mt-1">
                    of {engEstTotal.toFixed(1)}h budgeted
                  </div>
                </div>

                <div className="p-5 rounded-xl bg-[#141520] border border-[#25273a]">
                  <div className="text-xs text-[#8c8d9e] font-semibold">QC Actual Hours</div>
                  <div className="text-2xl font-mono font-extrabold text-[#36c9c0] mt-1.5">
                    {qcActTotal.toFixed(2)}h
                  </div>
                  <div className="text-[11px] text-[#8c8d9e] mt-1">
                    of {qcEstTotal.toFixed(1)}h budgeted
                  </div>
                </div>
              </div>

              {/* Visual Progress Bar: Estimated vs Actual */}
              <div className="p-5 rounded-xl bg-[#141520] border border-[#25273a] space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-bold text-white">Estimated vs. Actual Hours</span>
                  <span
                    className={`font-mono font-bold ${
                      utilizationPct > 100 ? 'text-[#f87171]' : 'text-[#36c9c0]'
                    }`}
                  >
                    {totalActHours.toFixed(2)}h / {totalEstHours.toFixed(2)}h ({utilizationPct}%)
                  </span>
                </div>
                <div className="h-3 w-full bg-[#10111a] rounded-full overflow-hidden border border-[#25273a]">
                  <div
                    style={{ width: `${Math.min(utilizationPct, 100)}%` }}
                    className={`h-full rounded-full transition-all duration-300 ${
                      utilizationPct > 100
                        ? 'bg-gradient-to-r from-[#f0b45a] to-[#ef4444]'
                        : 'bg-gradient-to-r from-[#a98ae8] to-[#36c9c0]'
                    }`}
                  />
                </div>
                <div className="flex items-center justify-between text-[11px] text-[#8c8d9e]">
                  <span>0%</span>
                  <span>50%</span>
                  <span>100% Budget Target</span>
                </div>
              </div>

              {/* Immutable Estimation Snapshot */}
              {workOrder.estimation_snapshot && (
                <div className="p-5 rounded-xl bg-[#141520] border border-[#a98ae8]/35 space-y-3 text-xs">
                  <div className="flex items-center justify-between border-b border-[#25273a] pb-2.5">
                    <span className="font-bold text-white flex items-center gap-1.5">
                      <Sparkles className="w-4 h-4 text-[#a98ae8]" />
                      <span>Estimation Engine Snapshot</span>
                    </span>
                    <span className="font-mono text-[11px] text-[#36c9c0]">
                      {workOrder.estimation_snapshot.rule_version}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    <div>
                      <div className="text-[#8c8d9e]">Product</div>
                      <div className="font-bold text-white mt-0.5">
                        {workOrder.estimation_snapshot.inputs.product_type}
                      </div>
                    </div>
                    <div>
                      <div className="text-[#8c8d9e]">Work Type &amp; Qty</div>
                      <div className="font-bold text-white mt-0.5">
                        {workOrder.estimation_snapshot.inputs.work_type} &times;{' '}
                        {workOrder.estimation_snapshot.inputs.quantity}
                      </div>
                    </div>
                    <div>
                      <div className="text-[#8c8d9e]">Mockup Factor</div>
                      <div className="font-bold text-[#f0b45a] mt-0.5">
                        {workOrder.estimation_snapshot.inputs.is_mockup
                          ? 'Mockup (+35% / +25%)'
                          : 'Standard (1.0x)'}
                      </div>
                    </div>
                    <div>
                      <div className="text-[#8c8d9e]">Captured</div>
                      <div className="font-mono text-white mt-0.5">
                        {new Date(
                          workOrder.estimation_snapshot.calculated_at
                        ).toLocaleDateString()}
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB: DRAWINGS (QC VIEW — SIDE-BY-SIDE SUBMITTED PDFS + REVISION SELECTOR) */}
          {activeTab === 'drawings' && (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-stretch">
              <div className="xl:col-span-8 min-h-[680px] flex flex-col">
                <ProductionPdfViewer
                  drawing={viewingDrawing || drawings[drawings.length - 1] || null}
                  allDrawings={drawings}
                  onSelectDrawing={(d) => void handleViewCanvas(d)}
                  blobUrl={drawingBlobUrl}
                  arrayBuffer={drawingBuffer}
                  mimeType={drawingMime}
                  projectTitle={project?.name || workOrder.project_name || 'Project'}
                  workOrderNumber={woCode}
                  roomName={roomTitle}
                  workType={workOrder.work_type || '3D & 2D'}
                />
              </div>
              <div className="xl:col-span-4 bg-[#141520] border border-[#25273a] rounded-xl p-4 flex flex-col gap-3 text-xs">
                <div className="flex items-center justify-between border-b border-[#25273a] pb-2.5">
                  <h3 className="text-sm font-bold text-white">Submitted Shop Drawings ({drawings.length})</h3>
                  <button
                    type="button"
                    onClick={() => setActiveTab('formal_qc')}
                    className="text-[11px] font-bold text-[#a98ae8] hover:underline"
                  >
                    Open 101 Checklist &rarr;
                  </button>
                </div>
                <div className="space-y-2 overflow-y-auto max-h-[580px]">
                  {drawings.length === 0 ? (
                    <div className="text-center text-[#8c8d9e] py-8">No drawings submitted yet.</div>
                  ) : (
                    drawings.map((doc) => {
                      const active = (viewingDrawing?.id || drawings[drawings.length - 1]?.id) === doc.id;
                      return (
                        <button
                          key={doc.id}
                          type="button"
                          onClick={() => void handleViewCanvas(doc)}
                          className={`w-full text-left p-3 rounded-lg border transition ${
                            active
                              ? 'bg-[#302044] border-[#a98ae8] text-white'
                              : 'bg-[#10111a] border-[#25273a] text-[#a5a3b2] hover:border-[#3d3f5c]'
                          }`}
                        >
                          <div className="font-bold text-white truncate">{doc.file_name}</div>
                          <div className="text-[11px] text-[#8c8d9e] mt-0.5">
                            {doc.version_label || 'REV'} &middot; {formatBytes(doc.file_size)}
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            </div>
          )}

          {/* TAB: AI PRE-CHECK (QC VIEW — QWEN2.5-VL-7B SUGGESTED 101 CHECKLIST ITEMS) */}
          {activeTab === 'ai_precheck' && (
            <div className="bg-[#141520] border border-[#a98ae8]/40 rounded-xl p-5 space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <Sparkles className="w-4 h-4 text-[#a98ae8]" />
                    <h2 className="text-sm font-bold text-white">
                      AI Drawing Pre-Check &middot; Qwen2.5-VL-7B
                    </h2>
                    <span className="px-2 py-0.5 rounded bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/40 text-[10px] font-extrabold">
                      NEEDS HUMAN VERIFICATION
                    </span>
                  </div>
                  <p className="text-[11px] text-[#8c8d9e] mt-0.5">
                    Automated preliminary 101 Checklist scan. Every AI finding is flagged &ldquo;Needs Human Verification&rdquo; and never replaces formal QC sign-off.
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={runningAiPrecheck}
                    onClick={() => void handleRunQwenVlPrecheck(false)}
                    className="px-3.5 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold transition"
                  >
                    {runningAiPrecheck ? 'Analyzing...' : '⚡ Run Qwen2.5-VL-7B Pre-Check'}
                  </button>
                  <button
                    type="button"
                    disabled={runningAiPrecheck}
                    onClick={() => void handleRunQwenVlPrecheck(true)}
                    className="px-3 py-2 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] text-[#36c9c0] border border-[#36c9c0]/40 font-bold transition"
                  >
                    72B Deep Scan
                  </button>
                </div>
              </div>

              {!aiInspection ? (
                <div className="p-8 text-center rounded-lg bg-[#10111a] border border-[#25273a] text-[#8c8d9e]">
                  No AI Pre-Check run yet for this Work Order. Click <strong>Run Qwen2.5-VL-7B Pre-Check</strong> to generate suggested 101 Checklist findings.
                </div>
              ) : (
                <div className="space-y-4 pt-3 border-t border-[#25273a]">
                  <div className="flex flex-wrap items-center justify-between gap-2 bg-[#10111a] border border-[#25273a] rounded-lg p-3.5">
                    <div>
                      <div className="text-[10.5px] text-[#8c8d9e]">
                        Model: <strong className="font-mono text-[#a98ae8]">{aiInspection.model_id}</strong>
                      </div>
                      <div className="font-bold text-white mt-0.5">
                        Detected Sheet: {aiInspection.sheet_title_detected}
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="px-3 py-1 rounded-lg bg-[#102926] text-[#36c9c0] font-mono font-extrabold">
                        Readiness: {aiInspection.readiness_score}%
                      </span>
                      {aiInspection.engineer_verified ? (
                        <span className="px-3 py-1 rounded-lg bg-[#10b981]/20 text-[#34d399] font-bold">
                          ✓ Human Verified
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void handleVerifyAiInspection()}
                          className="px-3 py-1.5 rounded-lg bg-[#221938] hover:bg-[#302044] text-[#a98ae8] font-bold"
                        >
                          Verify Findings
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Suggested 101 Checklist Pre-Check Table */}
                  <div className="rounded-lg border border-[#25273a] overflow-hidden">
                    <div className="px-4 py-2.5 bg-[#181926] border-b border-[#25273a] font-bold text-white flex items-center justify-between">
                      <span>Suggested 101 Checklist Items</span>
                      <span className="text-[10px] font-semibold text-[#f0b45a]">
                        All items require human QC verification
                      </span>
                    </div>
                    <div className="divide-y divide-[#202130]">
                      {(aiInspection.qc_101_precheck || []).map((chk: any, idx: number) => (
                        <div key={idx} className="p-3 bg-[#10111a] flex flex-wrap items-center justify-between gap-3">
                          <div className="space-y-0.5">
                            <div className="font-bold text-white">
                              {chk.category} &mdash; {chk.item}
                            </div>
                            <div className="text-[11px] text-[#8c8d9e]">{chk.note}</div>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-extrabold ${
                                chk.status === 'PASS'
                                  ? 'bg-[#102926] text-[#36c9c0]'
                                  : 'bg-[#2b1419] text-[#f87171]'
                              }`}
                            >
                              AI: {chk.status}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/40 text-[10px] font-bold">
                              {chk.verification_status || 'Needs Human Verification'}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="text-[10.5px] text-[#8c8d9e] italic">{aiInspection.disclaimer}</div>
                </div>
              )}
            </div>
          )}

          {/* TAB: UPLOADS / DRAWINGS (Dashed Dropzone + Direct Submit to QC + Uploaded Files Table) */}
          {activeTab === 'uploads' && (
            <div className="space-y-5">
              {/* QUADE Drawing Intelligence (Qwen2.5-VL-7B / 72B) Preliminary Pre-Check Panel */}
              <div className="bg-[#141520] border border-[#a98ae8]/40 rounded-xl p-5 space-y-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <Sparkles className="w-4 h-4 text-[#a98ae8]" />
                      <h3 className="text-sm font-bold text-white">
                        QUADE Drawing Intelligence &middot; Qwen2.5-VL Preliminary Pre-Check
                      </h3>
                      <span className="px-2 py-0.5 rounded bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/40 text-[10px] font-extrabold">
                        PRELIMINARY FINDINGS ONLY
                      </span>
                    </div>
                    <p className="text-[11px] text-[#8c8d9e] mt-0.5">
                      10-step vision + deterministic 101 Checklist pre-check. AI never independently
                      approves drawings or releases manufacturing files.
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={runningAiPrecheck}
                      onClick={() => void handleRunQwenVlPrecheck(false)}
                      className="px-3.5 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold transition"
                    >
                      {runningAiPrecheck ? 'Analyzing...' : '⚡ Run Qwen2.5-VL-7B Pre-Check'}
                    </button>
                    <button
                      type="button"
                      disabled={runningAiPrecheck}
                      onClick={() => void handleRunQwenVlPrecheck(true)}
                      className="px-3 py-2 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] text-[#36c9c0] border border-[#36c9c0]/40 font-bold transition"
                    >
                      72B Deep Scan
                    </button>
                  </div>
                </div>

                {aiInspection && (
                  <div className="space-y-3 pt-3 border-t border-[#25273a]">
                    <div className="flex flex-wrap items-center justify-between gap-2 bg-[#10111a] border border-[#25273a] rounded-lg p-3">
                      <div>
                        <div className="text-[10.5px] text-[#8c8d9e]">
                          Model: <strong className="font-mono text-[#a98ae8]">{aiInspection.model_id}</strong>
                        </div>
                        <div className="font-bold text-white mt-0.5">
                          Detected Sheet: {aiInspection.sheet_title_detected}
                        </div>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className="px-3 py-1 rounded-lg bg-[#102926] text-[#36c9c0] font-mono font-extrabold">
                          Readiness: {aiInspection.readiness_score}%
                        </span>
                        {aiInspection.engineer_verified ? (
                          <span className="px-3 py-1 rounded-lg bg-[#10b981]/20 text-[#34d399] font-bold">
                            ✓ Engineer Verified
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => void handleVerifyAiInspection()}
                            className="px-3 py-1.5 rounded-lg bg-[#221938] hover:bg-[#302044] text-[#a98ae8] font-bold"
                          >
                            Verify Preliminary Findings
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div className="p-3 rounded-lg bg-[#10111a] border border-[#25273a] space-y-1.5">
                        <div className="font-bold text-white">Extracted Dimensions (Preliminary)</div>
                        {aiInspection.dimensions_extracted.map((d, idx) => (
                          <div key={idx} className="flex items-center justify-between text-[11px]">
                            <span className="text-[#8c8d9e]">{d.label}:</span>
                            <span className="font-mono text-white font-semibold">
                              {d.value} ({d.source})
                            </span>
                          </div>
                        ))}
                      </div>

                      <div className="p-3 rounded-lg bg-[#10111a] border border-[#25273a] space-y-1.5">
                        <div className="font-bold text-white">Materials &amp; Missing Annotations</div>
                        {aiInspection.materials_detected.map((m, idx) => (
                          <div key={idx} className="text-[11px] text-[#36c9c0]">
                            <strong className="font-mono">{m.tag}:</strong> {m.description}
                          </div>
                        ))}
                        {aiInspection.missing_annotations.map((warn, idx) => (
                          <div key={idx} className="text-[11px] text-[#f0b45a]">
                            ⚠️ {warn}
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="text-[10.5px] text-[#8c8d9e] italic">
                      {aiInspection.disclaimer}
                    </div>
                  </div>
                )}
              </div>
              {/* Dashed Dropzone */}
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDraggingFile(true);
                }}
                onDragLeave={() => setIsDraggingFile(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setIsDraggingFile(false);
                  void handleUploadDrawing(e.dataTransfer.files?.[0] || null);
                }}
                onClick={() => uploadInputRef.current?.click()}
                className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition flex flex-col items-center justify-center gap-2.5 ${
                  isDraggingFile
                    ? 'border-[#36c9c0] bg-[#102926]/40'
                    : 'border-[#2f314a] hover:border-[#a98ae8] bg-[#141520]'
                }`}
              >
                <input
                  ref={uploadInputRef}
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.dwg,.dxf"
                  className="hidden"
                  onChange={(e) => void handleUploadDrawing(e.target.files?.[0] || null)}
                />
                <div className="w-11 h-11 rounded-xl bg-[#221938] border border-[#a98ae8]/40 flex items-center justify-center">
                  <Upload className="w-5 h-5 text-[#a98ae8]" />
                </div>
                <div className="text-sm font-bold text-white">
                  {uploadingFile
                    ? 'Uploading drawing to S3...'
                    : 'Drag & drop Shop Drawing PDF or click to upload'}
                </div>
                <div className="text-xs text-[#8c8d9e]">
                  Supports PDF, PNG, JPG, DWG &middot; Stored in versioned S3 drafting folder
                </div>
              </div>

              {/* Inline Virtualized PDF Viewer when a file is selected */}
              {viewingDrawing && (
                <div className="bg-[#141520] border border-[#a98ae8]/40 rounded-xl overflow-hidden">
                  <div className="px-4 py-2.5 bg-[#181926] border-b border-[#25273a] flex items-center justify-between text-xs">
                    <span className="font-bold text-white">
                      Virtualized PDF Preview &middot; {viewingDrawing.file_name}
                    </span>
                    <button
                      type="button"
                      onClick={() => setViewingDrawing(null)}
                      className="text-[#8c8d9e] hover:text-white inline-flex items-center gap-1"
                    >
                      <X className="w-3.5 h-3.5" />
                      <span>Close Viewer</span>
                    </button>
                  </div>
                  <div className="h-[540px]">
                    <ProductionPdfViewer
                      drawing={viewingDrawing}
                      allDrawings={drawings}
                      onSelectDrawing={(d) => void handleViewCanvas(d)}
                      blobUrl={drawingBlobUrl}
                      arrayBuffer={drawingBuffer}
                      mimeType={drawingMime}
                      projectTitle={project?.name || workOrder.project_name || 'Project'}
                      workOrderNumber={woCode}
                      roomName={roomTitle}
                      workType={workOrder.work_type || '3D & 2D'}
                    />
                  </div>
                </div>
              )}

              {/* Uploaded Files Table with Direct "Submit to QC" Action */}
              <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden">
                <div className="px-5 py-3.5 bg-[#181926] border-b border-[#25273a] flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-bold text-white">
                    Uploaded Drawings &amp; Revisions ({drawings.length})
                  </span>
                  {canRunEngTimer && drawings.length > 0 && (
                    <button
                      type="button"
                      disabled={submittingToQc}
                      onClick={() => void handleSubmitToQc()}
                      className="px-3.5 py-1.5 rounded-lg bg-[#10b981] hover:bg-[#34d399] text-[#081510] font-extrabold inline-flex items-center gap-1.5 transition disabled:opacity-50"
                    >
                      <Send className="w-3.5 h-3.5" />
                      <span>{submittingToQc ? 'Submitting...' : 'Submit to QC'}</span>
                    </button>
                  )}
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#10111a] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                      <tr>
                        <th className="py-3 px-4">File Name</th>
                        <th className="py-3 px-4">Size</th>
                        <th className="py-3 px-4">Uploaded By</th>
                        <th className="py-3 px-4 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#202130]">
                      {drawings.length === 0 ? (
                        <tr>
                          <td colSpan={4} className="py-8 text-center text-[#8c8d9e]">
                            No drawings uploaded for this Work Order yet.
                          </td>
                        </tr>
                      ) : (
                        drawings.map((doc) => (
                          <tr key={doc.id} className="hover:bg-[#191a29]">
                            <td className="py-3 px-4 font-semibold text-white flex items-center gap-2">
                              <FileText className="w-4 h-4 text-[#a98ae8] shrink-0" />
                              <span>{doc.file_name}</span>
                            </td>
                            <td className="py-3 px-4 font-mono text-[#a5a3b2]">
                              {formatBytes(doc.file_size)}
                            </td>
                            <td className="py-3 px-4 text-[#a5a3b2]">
                              {doc.uploaded_by_name || 'Engineering Team'}
                            </td>
                            <td className="py-3 px-4 text-right">
                              <div className="inline-flex items-center gap-2">
                                <button
                                  type="button"
                                  onClick={() => void handleViewCanvas(doc)}
                                  className="px-3 py-1.5 rounded-lg bg-[#302044] hover:bg-[#3d2857] text-[#a98ae8] font-bold inline-flex items-center gap-1.5 transition"
                                >
                                  <Eye className="w-3.5 h-3.5" />
                                  <span>View PDF</span>
                                </button>
                                {canRunEngTimer && (
                                  <button
                                    type="button"
                                    disabled={submittingToQc}
                                    onClick={() => void handleSubmitToQc()}
                                    className="px-3 py-1.5 rounded-lg bg-[#10b981]/20 hover:bg-[#10b981]/30 border border-[#10b981]/40 text-[#34d399] font-bold inline-flex items-center gap-1.5 transition disabled:opacity-50"
                                  >
                                    <Send className="w-3 h-3" />
                                    <span>Submit to QC</span>
                                  </button>
                                )}
                              </div>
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
        </section>

        {/* RIGHT COLUMN (lg:col-span-1): STICKY WORK ORDER INFO SIDEBAR (hidden during full-width QC / Drawings split-screen) */}
        {activeTab !== 'formal_qc' && activeTab !== 'drawings' && (
        <aside className="lg:col-span-1">
          <div className="lg:sticky lg:top-[168px] bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-5 text-xs shadow-lg">
            <div className="flex items-center justify-between border-b border-[#25273a] pb-3">
              <h3 className="text-sm font-bold text-white">Work Order Info</h3>
              {workOrder.is_mockup ? (
                <span className="px-2.5 py-0.5 rounded-full bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/40 text-[10px] font-extrabold">
                  ★ MOCKUP
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded bg-[#1b1c2b] text-[#8c8d9e] text-[10px] font-semibold">
                  Standard
                </span>
              )}
            </div>

            <dl className="space-y-3">
              <div className="flex items-center justify-between">
                <dt className="text-[#8c8d9e]">Room</dt>
                <dd className="font-bold text-white text-right">
                  {roomTitle} {workOrder.room_number ? `(#${workOrder.room_number})` : ''}
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-[#8c8d9e]">Level / MOD #</dt>
                <dd className="font-mono font-semibold text-[#a98ae8]">
                  {workOrder.level || 'L1'} &middot; {workOrder.mod_number || 'MOD-01'}
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-[#8c8d9e]">Product Type</dt>
                <dd className="font-semibold text-white">{workOrder.product_type || 'Casework'}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-[#8c8d9e]">Work Type</dt>
                <dd className="font-semibold text-[#36c9c0]">{workOrder.work_type || '3D & 2D'}</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-[#8c8d9e]">Quantity</dt>
                <dd className="font-mono font-bold text-white">
                  {workOrder.quantity ?? workOrder.elevation_count ?? 1} Unit(s)
                </dd>
              </div>
            </dl>

            <div className="pt-4 border-t border-[#25273a] space-y-2.5">
              <div className="text-[10.5px] font-bold uppercase tracking-wider text-[#8c8d9e]">
                References
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="p-2.5 rounded-lg bg-[#10111a] border border-[#25273a]">
                  <div className="text-[10px] text-[#8c8d9e]">RFI Ref</div>
                  <div className="font-mono font-bold text-white mt-0.5">
                    {workOrder.rfi_ref || '—'}
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-[#10111a] border border-[#25273a]">
                  <div className="text-[10px] text-[#8c8d9e]">Sheet ID</div>
                  <div className="font-mono font-bold text-[#36c9c0] mt-0.5">
                    {workOrder.sheet_id || 'A-101'}
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-[#10111a] border border-[#25273a]">
                  <div className="text-[10px] text-[#8c8d9e]">Arch Plan</div>
                  <div className="font-mono font-bold text-white mt-0.5">
                    {workOrder.arch_plan_ref || 'A1.01'}
                  </div>
                </div>
                <div className="p-2.5 rounded-lg bg-[#10111a] border border-[#25273a]">
                  <div className="text-[10px] text-[#8c8d9e]">Arch Elev.</div>
                  <div className="font-mono font-bold text-white mt-0.5">
                    {workOrder.arch_elevation_ref || 'A-101'}
                  </div>
                </div>
              </div>
            </div>

            <div className="pt-4 border-t border-[#25273a] space-y-2">
              <div className="text-[10.5px] font-bold uppercase tracking-wider text-[#8c8d9e]">
                Quick Hours Summary
              </div>
              <div className="flex items-center justify-between font-mono">
                <span className="text-[#8c8d9e]">Engineering</span>
                <span className="text-[#a98ae8] font-bold">
                  {engActTotal.toFixed(1)}h / {engEstTotal.toFixed(1)}h
                </span>
              </div>
              <div className="flex items-center justify-between font-mono">
                <span className="text-[#8c8d9e]">QC Review</span>
                <span className="text-[#36c9c0] font-bold">
                  {qcActTotal.toFixed(1)}h / {qcEstTotal.toFixed(1)}h
                </span>
              </div>
            </div>
          </div>
        </aside>
        )}
      </main>

      {/* QC REJECT MODAL (MANDATORY REASON) */}
      {showRejectModal && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#ef4444]/40 rounded-2xl max-w-md w-full shadow-2xl overflow-hidden">
            <div className="px-5 py-4 bg-[#101116] border-b border-[#25273a] flex items-center justify-between">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <XCircle className="w-4 h-4 text-[#ef4444]" />
                <span>Reject Work Order &middot; {woCode}</span>
              </h3>
              <button
                type="button"
                onClick={() => setShowRejectModal(false)}
                className="text-[#8c8d9e] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={(e) => void handleSubmitRejectModal(e)} className="p-5 space-y-4 text-xs">
              <p className="text-[#a5a3b2]">
                Rejecting sends this Work Order back to Engineering (<strong className="text-white">In Progress</strong>) and immediately alerts the assigned Engineer.
              </p>

              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Sheet ID
                </label>
                <input
                  type="text"
                  value={rejectSheetId}
                  onChange={(e) => setRejectSheetId(e.target.value)}
                  placeholder="A-101"
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white font-mono"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#f87171] mb-1">
                  Rejection Reason (Required) *
                </label>
                <textarea
                  rows={4}
                  required
                  autoFocus
                  placeholder="Specify redline corrections, missing dimensions, or finish callouts..."
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] focus:border-[#ef4444] focus:outline-none rounded-lg px-3 py-2 text-white"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#a98ae8] mb-1">
                  Would you like to assign a training module to this Engineer?
                </label>
                <select
                  value={rejectTrainingCourseId}
                  onChange={(e) => setRejectTrainingCourseId(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                >
                  <option value="">No training module needed</option>
                  {learningCourses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title} ({c.category})
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#25273a]">
                <button
                  type="button"
                  onClick={() => setShowRejectModal(false)}
                  className="px-4 py-2 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] text-[#a5a3b2] hover:text-white font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!rejectReason.trim() || busyId === 'wo-qc'}
                  className="px-4 py-2 rounded-lg bg-[#ef4444] hover:bg-[#f87171] text-white font-bold disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  {busyId === 'wo-qc' ? 'Rejecting...' : 'Confirm Reject & Notify Engineer'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
