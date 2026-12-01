import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertOctagon,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  Info,
  Layers,
  Loader2,
  Play,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Upload,
  X,
  XCircle,
} from 'lucide-react';
import DashboardLayout from '../../layouts/DashboardLayout';
import CanvasPdfViewer from '../../components/CanvasPdfViewer';
import {
  engineerPhase5API,
  projectWorkspaceAPI,
  type EngineerWorkOrderDetailResponse,
  type WorkOrderDrawingDocument,
} from '../../lib/api';

type EngineerTabKey = 'info' | 'wbs' | 'sheets' | 'internal-qc' | 'time-est' | 'uploads' | 'qc-feedback';

const SIX_TABS: Array<{ key: EngineerTabKey; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { key: 'info', label: '1. Info', icon: Info },
  { key: 'wbs', label: '2. Engineering Steps (WBS)', icon: Layers },
  { key: 'sheets', label: '3. Sheets', icon: FileSpreadsheet },
  { key: 'internal-qc', label: '4. Internal QC', icon: ClipboardCheck },
  { key: 'time-est', label: '5. Time & Est', icon: Clock },
  { key: 'uploads', label: '6. Uploads & Drawings', icon: Upload },
  { key: 'qc-feedback', label: 'QC Feedback & Redlines', icon: AlertOctagon },
];

function formatHHMMSS(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const hrs = Math.floor(safe / 3600);
  const mins = Math.floor((safe % 3600) / 60);
  const secs = safe % 60;
  return [hrs, mins, secs].map((v) => String(v).padStart(2, '0')).join(':');
}

export default function EngineerWorkOrderDetail() {
  const { workOrderId } = useParams<{ projectId?: string; workOrderId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const rawTab = (searchParams.get('tab') || 'info').toLowerCase() as EngineerTabKey;
  const activeTab: EngineerTabKey = SIX_TABS.some((t) => t.key === rawTab) ? rawTab : 'info';

  const setActiveTab = (tab: EngineerTabKey) => {
    setSearchParams({ tab });
  };

  // Live timer state
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [timerBusyId, setTimerBusyId] = useState<string | null>(null);

  // Internal QC local state (7 items)
  const [qcDraft, setQcDraft] = useState<
    Record<string, { status: 'Pass' | 'Fail' | 'Pending'; comment: string }>
  >({});
  const [savingQc, setSavingQc] = useState(false);

  // Upload & Drag-and-Drop state
  const [dragActive, setDragActive] = useState(false);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [uploadSheetId, setUploadSheetId] = useState('A-101');
  const [submissionNotes, setSubmissionNotes] = useState('');
  const [submittingQc, setSubmittingQc] = useState(false);

  // Inline Canvas PDF Viewer state
  const [viewingFile, setViewingFile] = useState<
    EngineerWorkOrderDetailResponse['uploaded_files'][number] | null
  >(null);
  const [viewerBlobUrl, setViewerBlobUrl] = useState<string | null>(null);
  const [viewerArrayBuffer, setViewerArrayBuffer] = useState<ArrayBuffer | null>(null);
  const [viewerMime, setViewerMime] = useState<string>('application/pdf');
  const [loadingViewer, setLoadingViewer] = useState(false);

  // Toast
  const [toast, setToast] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const showToast = (text: string, type: 'success' | 'error' = 'success') => {
    setToast({ text, type });
    setTimeout(() => setToast(null), 4500);
  };

  const {
    data,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ['engineerWorkOrderDetail', workOrderId],
    enabled: Boolean(workOrderId),
    queryFn: () => engineerPhase5API.getDetails(workOrderId!),
    staleTime: 10000,
  });

  // Sync draft Internal QC checklist & default sheet ID when data loads
  useEffect(() => {
    if (!data) return;
    const nextDraft: Record<string, { status: 'Pass' | 'Fail' | 'Pending'; comment: string }> = {};
    for (const item of data.internal_qc.items) {
      const normalized: 'Pass' | 'Fail' | 'Pending' =
        item.status === 'Pass' ? 'Pass' : item.status === 'Fail' ? 'Fail' : 'Pending';
      nextDraft[item.item_key] = {
        status: normalized,
        comment: item.comment || '',
      };
    }
    setQcDraft(nextDraft);
    const defaultSheet = data.work_order.sheet_id || data.work_order.arch_plan_ref || 'A-101';
    setUploadSheetId(defaultSheet);
    if (data.active_timer?.is_running) {
      setElapsedSeconds(data.active_timer.elapsed_seconds || 0);
    } else {
      setElapsedSeconds(0);
    }
  }, [data]);

  // Live 1-second ticker when timer is running
  useEffect(() => {
    if (!data?.active_timer?.is_running) return;
    const interval = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [data?.active_timer?.is_running, data?.active_timer?.id]);

  const refreshAll = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['engineerWorkOrderDetail', workOrderId] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'engineer'] }),
      queryClient.invalidateQueries({ queryKey: ['engineer', 'work-orders'] }),
      queryClient.invalidateQueries({ queryKey: ['engineer', 'active-timer'] }),
    ]);
    await refetch();
  }, [queryClient, workOrderId, refetch]);

  // Tab 2: Start / Stop WBS micro-task timer
  const handleStartWbsTimer = async (breakdownId: string) => {
    if (!workOrderId) return;
    setTimerBusyId(breakdownId);
    try {
      await engineerPhase5API.startTimer(workOrderId, breakdownId);
      showToast('Timer started for WBS task.');
      await refreshAll();
    } catch (err: any) {
      showToast(err?.message || 'Could not start timer.', 'error');
    } finally {
      setTimerBusyId(null);
    }
  };

  const handleStopWbsTimer = async (breakdownId: string) => {
    if (!workOrderId) return;
    setTimerBusyId(breakdownId);
    try {
      const res = await engineerPhase5API.stopTimer(workOrderId);
      showToast(
        `Timer stopped — logged ${res.duration_minutes.toFixed(1)} min (Total Actual: ${res.actual_hours.toFixed(2)}h).`
      );
      await refreshAll();
    } catch (err: any) {
      showToast(err?.message || 'Could not stop timer.', 'error');
    } finally {
      setTimerBusyId(null);
    }
  };

  // Tab 4: Save 7-item Internal QC checklist
  const handleSaveInternalQc = async (
    overrideDraft?: Record<string, { status: 'Pass' | 'Fail' | 'Pending'; comment: string }>
  ) => {
    if (!workOrderId || !data) return;
    const source = overrideDraft || qcDraft;
    setSavingQc(true);
    try {
      const itemsPayload = data.internal_qc.items.map((i) => ({
        item_key: i.item_key,
        status: source[i.item_key]?.status || 'Pending',
        comment: source[i.item_key]?.comment || '',
      }));
      await engineerPhase5API.saveInternalQC(workOrderId, itemsPayload);
      showToast('Internal QC checklist saved.');
      await refreshAll();
    } catch (err: any) {
      showToast(err?.message || 'Failed to save Internal QC.', 'error');
    } finally {
      setSavingQc(false);
    }
  };

  // Tab 6: Upload PDF to S3 project_files/{sheet_id}/
  const handleUploadFile = async (file: File) => {
    if (!data?.project.id) return;
    const cleanSheet = uploadSheetId.trim() || data.work_order.sheet_id || 'A-101';
    setUploadingFile(true);
    try {
      const uploaded = await projectWorkspaceAPI.uploadFile(data.project.id, file, cleanSheet);
      showToast(`Uploaded "${uploaded.file_name}" to project_files/${cleanSheet}/`);
      await refreshAll();
    } catch (err: any) {
      showToast(err?.message || 'Upload failed.', 'error');
    } finally {
      setUploadingFile(false);
    }
  };

  const handleViewDrawing = async (
    file: EngineerWorkOrderDetailResponse['uploaded_files'][number]
  ) => {
    setViewingFile(file);
    setLoadingViewer(true);
    setViewerBlobUrl(null);
    setViewerArrayBuffer(null);
    try {
      const { blobUrl, mimeType, arrayBuffer } = await projectWorkspaceAPI.fetchFileBlob(file.view_url);
      setViewerBlobUrl(blobUrl);
      setViewerMime(mimeType);
      setViewerArrayBuffer(arrayBuffer);
    } catch (err: any) {
      showToast(err?.message || 'Could not load PDF preview.', 'error');
    } finally {
      setLoadingViewer(false);
    }
  };

  // Tab 6: Submit to Formal QC (strictly gated by 7/7 Pass + >= 1 uploaded file)
  const handleSubmitToFormalQc = async () => {
    if (!workOrderId) return;
    setSubmittingQc(true);
    try {
      await engineerPhase5API.submitToQC(workOrderId, {
        submission_notes: submissionNotes.trim() || undefined,
      });
      showToast('Work Order submitted to Formal QC Team!');
      setSubmissionNotes('');
      await refreshAll();
    } catch (err: any) {
      showToast(err?.message || 'Submission to QC blocked.', 'error');
    } finally {
      setSubmittingQc(false);
    }
  };

  const wo = data?.work_order;
  const all7Passed = Boolean(data?.internal_qc.all_passed);
  const uploadedCount = data?.uploaded_files.length ?? 0;
  const canSubmitToQc = all7Passed && uploadedCount > 0;
  const isRejected =
    (wo?.status || '').toLowerCase().includes('reject') ||
    (wo?.qc_status || '').toLowerCase().includes('reject');

  const estimatedHours = Number(
    wo?.estimated_hours ?? wo?.estimated_engineer_hours ?? wo?.budget_hours ?? 0
  );
  const actualHours = Number(wo?.actual_hours ?? 0);
  const utilizationPct =
    estimatedHours > 0 ? Math.min(150, Math.round((actualHours / estimatedHours) * 100)) : 0;

  const viewerAdapter: WorkOrderDrawingDocument | null = viewingFile
    ? {
        id: viewingFile.id,
        work_order_id: workOrderId || '',
        file_name: viewingFile.file_name,
        s3_key: viewingFile.s3_key,
        file_size: 0,
        mime_type: viewerMime,
        version_label: viewingFile.version_label || 'Shop Drawing',
        created_at: viewingFile.created_at || new Date().toISOString(),
        view_url: viewingFile.view_url,
        presigned_url: viewingFile.view_url,
      }
    : null;

  return (
    <DashboardLayout title="Engineer Work Order Workspace">
      <div className="space-y-5">
        {toast && (
          <div
            className={`p-3 rounded-lg border text-xs flex items-center justify-between ${
              toast.type === 'error'
                ? 'bg-red-500/10 border-red-500/30 text-red-300'
                : 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
            }`}
          >
            <span>{toast.text}</span>
            <button type="button" onClick={() => setToast(null)}>
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Top Back + Header Card */}
        <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="space-y-1 min-w-0">
              <button
                type="button"
                onClick={() => navigate('/dashboard/engineer')}
                className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-white mb-1"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Back to Engineer Dashboard</span>
              </button>
              {isLoading ? (
                <div className="h-6 w-64 bg-slate-800 rounded animate-pulse" />
              ) : wo ? (
                <div className="flex items-center gap-2.5 flex-wrap">
                  <span className="font-mono text-xs font-semibold text-indigo-400">
                    {wo.code || wo.wo_number}
                  </span>
                  <h1 className="text-base font-semibold text-white truncate">
                    {wo.room_name || wo.description || wo.title || wo.scope}
                  </h1>
                  <span
                    className={`px-2 py-0.5 rounded text-[11px] font-medium border ${
                      isRejected
                        ? 'bg-red-500/15 text-red-300 border-red-500/30'
                        : (wo.status || '').toLowerCase().includes('ready')
                        ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30'
                        : (wo.status || '').toLowerCase().includes('approved')
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                    }`}
                  >
                    {wo.status}
                  </span>
                </div>
              ) : null}
              {data?.project && (
                <div className="text-xs text-slate-400">
                  Project <span className="font-mono text-slate-300">{data.project.project_number}</span> &middot;{' '}
                  {data.project.name}
                </div>
              )}
            </div>

            {/* Live Active Timer Pill */}
            <div className="flex items-center gap-3 shrink-0">
              {data?.active_timer?.is_running && (
                <div className="px-3 py-1.5 rounded-md bg-emerald-500/10 border border-emerald-500/30 flex items-center gap-2 text-xs">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                  <span className="text-emerald-300 font-mono font-semibold tabular-nums">
                    {formatHHMMSS(elapsedSeconds)}
                  </span>
                </div>
              )}
              <div className="text-right text-xs">
                <div className="text-[11px] text-slate-500">Internal QC</div>
                <div className={`font-mono font-semibold ${all7Passed ? 'text-emerald-400' : 'text-amber-400'}`}>
                  {data?.internal_qc.passed_items ?? 0} / 7 Pass
                </div>
              </div>
            </div>
          </div>

          {/* Formal QC Rejection Alert Banner */}
          {isRejected && (
            <div className="p-3.5 rounded-lg bg-red-500/15 border border-red-500/50 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
              <div className="flex items-start gap-2.5">
                <AlertOctagon className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                <div>
                  <div className="font-bold text-red-300 text-sm">❌ Rejected by QC — Action Required</div>
                  <div className="text-red-200/90 mt-0.5">
                    {data?.qc_feedback?.redline_notes ||
                      wo?.qc_notes ||
                      'Please review formal QC feedback, revise the drawing, pass Internal QC, and resubmit.'}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setActiveTab('qc-feedback')}
                className="px-3.5 py-1.5 rounded-md bg-red-600 hover:bg-red-500 text-white font-semibold shrink-0 self-start sm:self-auto"
              >
                View QC Feedback &amp; Redlines →
              </button>
            </div>
          )}

          {/* Exact 6-Tab Navigation */}
          <div className="flex items-center gap-1.5 border-t border-slate-800 pt-3 overflow-x-auto">
            {SIX_TABS.map((t) => {
              const Icon = t.icon;
              const active = activeTab === t.key;
              return (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => setActiveTab(t.key)}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 transition-colors ${
                    active
                      ? 'bg-indigo-600 text-white'
                      : 'bg-[#0b0d14] border border-slate-800 text-slate-400 hover:text-white'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{t.label}</span>
                </button>
              );
            })}
          </div>
        </div>

        {error ? (
          <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs">
            {(error as Error).message}
          </div>
        ) : isLoading || !data || !wo ? (
          <div className="h-64 bg-[#141520] border border-slate-800 rounded-lg animate-pulse" />
        ) : (
          <>
            {/* ══ TAB 1: INFO ══ */}
            {activeTab === 'info' && (
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-5 space-y-5">
                <div>
                  <h2 className="text-sm font-semibold text-white">Work Order Scope &amp; Architectural References</h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Verify all architectural references, room levels, and fabrication instructions before drafting.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                  {[
                    { label: 'Room Name', value: wo.room_name || wo.scope || '—' },
                    { label: 'Level', value: wo.level || 'L1' },
                    { label: 'MOD #', value: (wo as any).mod_number || 'MOD-01' },
                    { label: 'Room #', value: (wo as any).room_number || '—' },
                    { label: 'Arch Plan Ref', value: (wo as any).arch_plan_ref || wo.sheet_id || 'A-101' },
                    { label: 'Arch Elevation Ref', value: (wo as any).arch_elevation_ref || '—' },
                    { label: 'RFI Ref', value: (wo as any).rfi_ref || 'None' },
                    { label: 'Work Type', value: wo.work_type || '3D & 2D' },
                  ].map((field) => (
                    <div key={field.label} className="p-3 rounded-md bg-[#0b0d14] border border-slate-800">
                      <div className="text-[11px] text-slate-500">{field.label}</div>
                      <div className="font-medium text-white mt-0.5 font-mono">{field.value}</div>
                    </div>
                  ))}
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div className="p-4 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-1.5">
                    <div className="font-semibold text-white">Product &amp; Elevation Specification</div>
                    <div className="text-slate-300">{wo.product_type || 'Architectural Millwork Casework'}</div>
                    <div className="text-slate-400">
                      Elevations: <strong className="text-white">{wo.elevation_count ?? 1}</strong> &middot; Mockup:{' '}
                      <strong className={wo.is_mockup ? 'text-amber-400' : 'text-slate-300'}>
                        {wo.is_mockup ? 'Required' : 'No'}
                      </strong>
                    </div>
                  </div>
                  <div className="p-4 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-1.5">
                    <div className="font-semibold text-white">Strict Engineering Instructions &amp; Remarks</div>
                    <p className="text-slate-300 leading-relaxed">
                      {(wo as any).remarks ||
                        wo.description ||
                        'Follow AWI Custom Grade standards, show V.I.F. tolerances, finish tags, and verify all appliance/MEP cutouts before submitting to Internal QC.'}
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* ══ TAB 2: ENGINEERING STEPS (WBS) ══ */}
            {activeTab === 'wbs' && (
              <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
                <div className="p-4 border-b border-slate-800 flex items-center justify-between">
                  <div>
                    <h2 className="text-sm font-semibold text-white">Engineering Steps (WBS Micro-Tasks)</h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      Run timers on each WBS step (Study, 3D Creation, 2D Elevation). Logged hours automatically roll up to Time &amp; Est.
                    </p>
                  </div>
                  <span className="text-xs font-mono text-slate-400">{data.breakdowns.length} steps</span>
                </div>

                <div className="divide-y divide-slate-800">
                  {data.breakdowns.map((bd) => {
                    const isRunningHere =
                      Boolean(data.active_timer?.is_running) &&
                      data.active_timer?.breakdown_id === bd.id;
                    const isBusy = timerBusyId === bd.id;
                    return (
                      <div
                        key={bd.id}
                        className={`p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 transition-colors ${
                          isRunningHere ? 'bg-emerald-500/5' : 'hover:bg-slate-800/30'
                        }`}
                      >
                        <div className="space-y-1 min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="px-2 py-0.5 rounded bg-slate-800 text-indigo-300 font-mono text-[11px]">
                              {bd.task_type}
                            </span>
                            <span className="text-sm font-medium text-white">{bd.task_name}</span>
                            <span className="px-2 py-0.5 rounded bg-slate-800/80 text-slate-300 text-[10px]">
                              {bd.status}
                            </span>
                          </div>
                          <div className="text-xs text-slate-400 font-mono tabular-nums">
                            Est: {bd.estimated_hours.toFixed(1)}h &middot; Actual: {bd.actual_hours.toFixed(2)}h
                          </div>
                        </div>

                        <div className="flex items-center gap-3 shrink-0">
                          {isRunningHere && (
                            <span className="px-2.5 py-1 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 font-mono text-xs font-semibold tabular-nums">
                              {formatHHMMSS(elapsedSeconds)}
                            </span>
                          )}
                          {isRunningHere ? (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleStopWbsTimer(bd.id)}
                              className="px-3.5 py-1.5 rounded-md bg-red-600 hover:bg-red-500 text-white text-xs font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
                            >
                              <Square className="w-3.5 h-3.5 fill-current" />
                              <span>Stop</span>
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={isBusy || Boolean(data.active_timer?.is_running)}
                              onClick={() => void handleStartWbsTimer(bd.id)}
                              className="px-3.5 py-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium inline-flex items-center gap-1.5 disabled:opacity-40"
                              title={
                                data.active_timer?.is_running
                                  ? 'Stop the currently running timer first'
                                  : 'Start timer on this WBS task'
                              }
                            >
                              <Play className="w-3.5 h-3.5 fill-current" />
                              <span>Start</span>
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* ══ TAB 3: SHEETS ══ */}
            {activeTab === 'sheets' && (
              <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
                <div className="p-4 border-b border-slate-800">
                  <h2 className="text-sm font-semibold text-white">Required Drawing Sheets</h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Track upload and formal QC approval status for every sheet required by this Work Order.
                  </p>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#101116] text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="p-3">Sheet ID</th>
                        <th className="p-3">Description</th>
                        <th className="p-3">Uploaded Files</th>
                        <th className="p-3">Status</th>
                        <th className="p-3 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800">
                      {data.sheets.map((s) => (
                        <tr key={s.sheet_id} className="hover:bg-slate-800/30">
                          <td className="p-3 font-mono text-indigo-400 font-semibold">{s.sheet_id}</td>
                          <td className="p-3 text-white">{s.title}</td>
                          <td className="p-3 font-mono text-slate-300">{s.file_count}</td>
                          <td className="p-3">
                            <span
                              className={`px-2 py-0.5 rounded text-[11px] font-medium border ${
                                s.status === 'Approved'
                                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                                  : s.status === 'Uploaded'
                                  ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30'
                                  : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                              }`}
                            >
                              {s.status}
                            </span>
                          </td>
                          <td className="p-3 text-right">
                            <button
                              type="button"
                              onClick={() => {
                                setUploadSheetId(s.sheet_id);
                                setActiveTab('uploads');
                              }}
                              className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium"
                            >
                              {s.file_count > 0 ? 'Manage / View' : 'Upload PDF'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* ══ TAB 4: INTERNAL QC (7-ITEM CHECKLIST) ══ */}
            {activeTab === 'internal-qc' && (
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-5 space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-800 pb-3">
                  <div>
                    <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-emerald-400" />
                      <span>7-Item Engineer Internal QC Checklist</span>
                    </h2>
                    <p className="text-xs text-slate-400 mt-0.5">
                      All 7 items must be marked <strong className="text-emerald-400">Pass</strong> before Submit to QC unlocks.
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={savingQc}
                    onClick={() => void handleSaveInternalQc()}
                    className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
                  >
                    {savingQc && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                    <span>Save Checklist</span>
                  </button>
                </div>

                <div className="space-y-3">
                  {data.internal_qc.items.map((item, idx) => {
                    const current = qcDraft[item.item_key] || { status: 'Pending', comment: '' };
                    return (
                      <div
                        key={item.item_key}
                        className={`p-3.5 rounded-lg border space-y-2.5 ${
                          current.status === 'Pass'
                            ? 'bg-emerald-500/5 border-emerald-500/30'
                            : current.status === 'Fail'
                            ? 'bg-red-500/5 border-red-500/30'
                            : 'bg-[#0b0d14] border-slate-800'
                        }`}
                      >
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <div className="text-xs">
                            <span className="font-mono text-indigo-400 mr-2">0{idx + 1}.</span>
                            <span className="font-semibold text-white capitalize">{item.item_key}</span>
                            <span className="text-slate-400 ml-2">{item.item_label.split('—')[1] || item.item_label}</span>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <button
                              type="button"
                              onClick={() => {
                                const updated = {
                                  ...qcDraft,
                                  [item.item_key]: { ...current, status: 'Pass' as const },
                                };
                                setQcDraft(updated);
                              }}
                              className={`px-3 py-1 rounded text-xs font-medium inline-flex items-center gap-1 transition-colors ${
                                current.status === 'Pass'
                                  ? 'bg-emerald-600 text-white'
                                  : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                              }`}
                            >
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              <span>Pass</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                const updated = {
                                  ...qcDraft,
                                  [item.item_key]: { ...current, status: 'Fail' as const },
                                };
                                setQcDraft(updated);
                              }}
                              className={`px-3 py-1 rounded text-xs font-medium inline-flex items-center gap-1 transition-colors ${
                                current.status === 'Fail'
                                  ? 'bg-red-600 text-white'
                                  : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                              }`}
                            >
                              <XCircle className="w-3.5 h-3.5" />
                              <span>Fail</span>
                            </button>
                          </div>
                        </div>

                        <input
                          type="text"
                          value={current.comment}
                          onChange={(e) =>
                            setQcDraft((prev) => ({
                              ...prev,
                              [item.item_key]: { ...current, comment: e.target.value },
                            }))
                          }
                          placeholder={`Notes / verification details for ${item.item_key}...`}
                          className="w-full bg-[#141520] border border-slate-800 rounded-md px-3 py-1.5 text-xs text-white focus:outline-none focus:border-indigo-500"
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* ══ TAB 5: TIME & EST ══ */}
            {activeTab === 'time-est' && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                    <div className="text-xs text-slate-400 uppercase">Estimated Hours</div>
                    <div className="mt-2 text-2xl font-mono font-semibold text-white">
                      {estimatedHours.toFixed(1)}h
                    </div>
                  </div>
                  <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                    <div className="text-xs text-slate-400 uppercase">Actual Hours Logged</div>
                    <div
                      className={`mt-2 text-2xl font-mono font-semibold ${
                        estimatedHours > 0 && actualHours > estimatedHours ? 'text-red-400' : 'text-emerald-400'
                      }`}
                    >
                      {actualHours.toFixed(2)}h
                    </div>
                  </div>
                  <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                    <div className="text-xs text-slate-400 uppercase">Budget Utilization</div>
                    <div className="mt-2 text-2xl font-mono font-semibold text-indigo-400">
                      {utilizationPct}%
                    </div>
                    <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden mt-2">
                      <div
                        className={`h-full ${utilizationPct > 100 ? 'bg-red-500' : 'bg-indigo-500'}`}
                        style={{ width: `${Math.min(100, utilizationPct)}%` }}
                      />
                    </div>
                  </div>
                </div>

                <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
                  <div className="p-4 border-b border-slate-800">
                    <h3 className="text-sm font-semibold text-white">Recent Timer Sessions ({data.time_logs.length})</h3>
                  </div>
                  {data.time_logs.length === 0 ? (
                    <div className="p-6 text-center text-xs text-slate-400">
                      No timer sessions recorded yet. Start a timer under Tab 2: Engineering Steps (WBS).
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-[#101116] text-slate-400 border-b border-slate-800">
                          <tr>
                            <th className="p-3">Task / Notes</th>
                            <th className="p-3">Started</th>
                            <th className="p-3">Duration</th>
                            <th className="p-3">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {data.time_logs.map((lg) => (
                            <tr key={lg.id}>
                              <td className="p-3 text-white">{lg.notes || 'Work Order Timer'}</td>
                              <td className="p-3 text-slate-400 font-mono">
                                {lg.start_time ? new Date(lg.start_time).toLocaleString() : '—'}
                              </td>
                              <td className="p-3 font-mono text-slate-200">
                                {lg.is_running
                                  ? formatHHMMSS(elapsedSeconds)
                                  : `${(lg.duration_minutes ?? lg.hours * 60).toFixed(1)} min`}
                              </td>
                              <td className="p-3">
                                <span
                                  className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                                    lg.is_running
                                      ? 'bg-emerald-500/15 text-emerald-300'
                                      : 'bg-slate-800 text-slate-300'
                                  }`}
                                >
                                  {lg.is_running ? 'Running' : 'Completed'}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* ══ TAB 6: UPLOADS & DRAWINGS + GATED SUBMIT TO QC ══ */}
            {activeTab === 'uploads' && (
              <div className="space-y-5">
                {/* Drag-and-Drop Upload Zone */}
                <div className="bg-[#141520] border border-slate-800 rounded-lg p-5 space-y-4">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-semibold text-white">Upload Shop Drawings to S3</h2>
                      <p className="text-xs text-slate-400 mt-0.5">
                        Files are stored in <code className="text-indigo-300">project_files/{uploadSheetId || 'A-101'}/</code>.
                      </p>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <span className="text-slate-400">Sheet ID:</span>
                      <input
                        type="text"
                        value={uploadSheetId}
                        onChange={(e) => setUploadSheetId(e.target.value)}
                        className="w-28 bg-[#0b0d14] border border-slate-800 rounded-md px-2.5 py-1.5 text-white font-mono"
                      />
                    </div>
                  </div>

                  <div
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDragActive(true);
                    }}
                    onDragLeave={() => setDragActive(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragActive(false);
                      const dropped = e.dataTransfer.files?.[0];
                      if (dropped) void handleUploadFile(dropped);
                    }}
                    onClick={() => fileInputRef.current?.click()}
                    className={`border-2 border-dashed rounded-lg p-8 text-center cursor-pointer transition-colors ${
                      dragActive
                        ? 'border-indigo-500 bg-indigo-500/10'
                        : 'border-slate-700 hover:border-indigo-500/60 bg-[#0b0d14]'
                    }`}
                  >
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".pdf,.dwg,.dxf,.png,.jpg,.jpeg"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        e.target.value = '';
                        if (f) void handleUploadFile(f);
                      }}
                    />
                    <Upload className="w-7 h-7 text-indigo-400 mx-auto mb-2" />
                    <div className="text-xs font-medium text-white">
                      {uploadingFile
                        ? 'Uploading shop drawing...'
                        : 'Drag & drop a Shop Drawing PDF here, or click to browse'}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-1">
                      PDF, DWG, DXF, PNG, JPG &middot; Target: project_files/{uploadSheetId || 'A-101'}/
                    </div>
                  </div>

                  {/* Uploaded Files List */}
                  {data.uploaded_files.length === 0 ? (
                    <div className="p-4 text-center text-xs text-slate-400 bg-[#0b0d14] border border-slate-800 rounded-md">
                      No drawings uploaded yet. Upload at least one shop drawing PDF to unlock Submit to QC.
                    </div>
                  ) : (
                    <div className="overflow-x-auto border border-slate-800 rounded-lg">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-[#101116] text-slate-400 border-b border-slate-800">
                          <tr>
                            <th className="p-3">File Name</th>
                            <th className="p-3">Sheet</th>
                            <th className="p-3">S3 Path</th>
                            <th className="p-3 text-right">Actions</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {data.uploaded_files.map((f) => (
                            <tr key={f.id} className="hover:bg-slate-800/30">
                              <td className="p-3 font-medium text-white flex items-center gap-2">
                                <FileText className="w-4 h-4 text-indigo-400 shrink-0" />
                                <span>{f.file_name}</span>
                              </td>
                              <td className="p-3 font-mono text-indigo-300">{f.sheet_id}</td>
                              <td className="p-3 font-mono text-[11px] text-slate-400 truncate max-w-xs">
                                {f.s3_key}
                              </td>
                              <td className="p-3 text-right whitespace-nowrap space-x-2">
                                <button
                                  type="button"
                                  onClick={() => void handleViewDrawing(f)}
                                  className="px-2.5 py-1 rounded bg-indigo-600/20 text-indigo-300 hover:bg-indigo-600 hover:text-white font-medium inline-flex items-center gap-1"
                                >
                                  <Eye className="w-3 h-3" />
                                  <span>View</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={async () => {
                                    const { blobUrl } = await projectWorkspaceAPI.fetchFileBlob(f.download_url);
                                    const a = document.createElement('a');
                                    a.href = blobUrl;
                                    a.download = f.file_name;
                                    document.body.appendChild(a);
                                    a.click();
                                    a.remove();
                                  }}
                                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 font-medium inline-flex items-center gap-1"
                                >
                                  <Download className="w-3 h-3" />
                                  <span>Download</span>
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {/* Inline Canvas PDF Viewer */}
                  {viewingFile && (
                    <div className="rounded-lg border border-indigo-500/40 bg-[#0b0d14] overflow-hidden">
                      <div className="px-4 py-2.5 bg-[#101116] border-b border-slate-800 flex items-center justify-between text-xs">
                        <span className="font-semibold text-white">{viewingFile.file_name}</span>
                        <button
                          type="button"
                          onClick={() => setViewingFile(null)}
                          className="text-slate-400 hover:text-white"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>
                      <div className="h-[520px] flex flex-col">
                        {loadingViewer ? (
                          <div className="flex-1 flex items-center justify-center text-xs text-slate-400 gap-2">
                            <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                            <span>Loading Canvas PDF Viewer...</span>
                          </div>
                        ) : (
                          <CanvasPdfViewer
                            drawing={viewerAdapter}
                            allDrawings={viewerAdapter ? [viewerAdapter] : []}
                            onSelectDrawing={() => {}}
                            blobUrl={viewerBlobUrl}
                            arrayBuffer={viewerArrayBuffer}
                            mimeType={viewerMime}
                            projectTitle={data.project.name}
                            workOrderNumber={wo.code || wo.wo_number}
                            roomName={wo.room_name || wo.scope}
                            workType={wo.work_type || 'Shop Drawing'}
                          />
                        )}
                      </div>
                    </div>
                  )}
                </div>

                {/* Gated Submit to Formal QC Card */}
                <div className="bg-[#141520] border border-slate-800 rounded-lg p-5 space-y-4">
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                    <div>
                      <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                        <Send className="w-4 h-4 text-emerald-400" />
                        <span>Submit Work Order to Formal QC Team</span>
                      </h3>
                      <p className="text-xs text-slate-400 mt-0.5">
                        Strictly gated: requires all 7 Internal QC items marked Pass and at least 1 uploaded shop drawing.
                      </p>
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <span
                        className={`px-2.5 py-1 rounded border font-mono ${
                          all7Passed
                            ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                            : 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                        }`}
                      >
                        Internal QC: {data.internal_qc.passed_items}/7 Pass
                      </span>
                      <span
                        className={`px-2.5 py-1 rounded border font-mono ${
                          uploadedCount > 0
                            ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                            : 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                        }`}
                      >
                        Drawings: {uploadedCount}
                      </span>
                    </div>
                  </div>

                  <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
                    <input
                      type="text"
                      value={submissionNotes}
                      onChange={(e) => setSubmissionNotes(e.target.value)}
                      placeholder="Optional submission notes for the Formal QC Reviewer..."
                      className="flex-1 bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-xs text-white"
                    />
                    <button
                      type="button"
                      disabled={!canSubmitToQc || submittingQc}
                      onClick={() => void handleSubmitToFormalQc()}
                      className="px-5 py-2 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 disabled:opacity-40 disabled:cursor-not-allowed shrink-0"
                    >
                      {submittingQc ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Send className="w-3.5 h-3.5" />
                      )}
                      <span>{isRejected ? 'Resubmit to QC' : 'Submit to QC'}</span>
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* ══ TAB 7: QC FEEDBACK & REDLINES (Phase 6 AI Explanation + Failed Rules + Redline Notes) ══ */}
            {activeTab === 'qc-feedback' && (
              <div className="space-y-5 text-xs">
                {!isRejected && !(data.qc_feedback?.failed_rules?.length) && !data.qc_feedback?.redline_notes ? (
                  <div className="bg-[#141520] border border-slate-800 rounded-lg p-8 text-center text-slate-400 space-y-2">
                    <CheckCircle2 className="w-7 h-7 text-emerald-400 mx-auto" />
                    <div className="text-sm font-semibold text-white">No QC Rejections on this Work Order</div>
                    <p>When Formal QC rejects a drawing, AI fix instructions, failed automated rules, and QC redline notes will appear here.</p>
                  </div>
                ) : (
                  <>
                    {/* AI-Generated Step-by-Step Fix Instructions (Llama 3.3) */}
                    {data.qc_feedback?.ai_explanation && (
                      <div className="bg-[#141520] border border-indigo-500/40 rounded-lg p-5 space-y-3">
                        <div className="flex items-center justify-between gap-2">
                          <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                            <Sparkles className="w-4 h-4 text-indigo-400" />
                            <span>AI-Generated Step-by-Step Fix Instructions (Llama 3.3)</span>
                          </h2>
                          <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-mono text-[10px]">
                            QUADE AI QC Assistant
                          </span>
                        </div>
                        <div className="p-4 rounded-md bg-[#0b0d14] border border-slate-800 text-slate-200 whitespace-pre-line leading-relaxed">
                          {data.qc_feedback.ai_explanation}
                        </div>
                      </div>
                    )}

                    {/* Failed Automated Rules List */}
                    <div className="bg-[#141520] border border-red-500/30 rounded-lg overflow-hidden">
                      <div className="p-4 border-b border-slate-800 flex items-center justify-between">
                        <h3 className="text-sm font-semibold text-red-300 flex items-center gap-2">
                          <XCircle className="w-4 h-4" />
                          <span>Failed Automated QC Rules ({data.qc_feedback?.failed_rules?.length ?? 0})</span>
                        </h3>
                        {data.qc_feedback?.rejected_by && (
                          <span className="text-[11px] text-slate-400">
                            Rejected by <strong className="text-slate-200">{data.qc_feedback.rejected_by}</strong>
                            {data.qc_feedback.rejected_at
                              ? ` · ${new Date(data.qc_feedback.rejected_at).toLocaleString()}`
                              : ''}
                          </span>
                        )}
                      </div>

                      {!data.qc_feedback?.failed_rules || data.qc_feedback.failed_rules.length === 0 ? (
                        <div className="p-4 text-slate-400">
                          No individual automated rule failures attached — see QC Redline Notes below.
                        </div>
                      ) : (
                        <div className="divide-y divide-slate-800">
                          {data.qc_feedback.failed_rules.map((r, idx) => (
                            <div key={`${r.rule_id}-${idx}`} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                              <div className="space-y-1">
                                <div className="flex items-center gap-2 flex-wrap">
                                  <span className="px-2 py-0.5 rounded bg-red-500/20 text-red-300 border border-red-500/30 font-mono font-bold text-[11px]">
                                    {r.condition_id || r.rule_id}
                                  </span>
                                  <span className="font-semibold text-white">
                                    {r.rule_id} — {r.condition || 'Automated Rule'} Failed
                                  </span>
                                  {r.page_number && (
                                    <span className="font-mono text-[11px] text-slate-400">Page {r.page_number}</span>
                                  )}
                                </div>
                                <div className="text-slate-300">
                                  {r.expected_value || r.actual_value ? (
                                    <>
                                      Expected <span className="font-mono text-emerald-300">&apos;{r.expected_value || 'Valid value'}&apos;</span>, found{' '}
                                      <span className="font-mono text-red-300">&apos;{r.actual_value || 'Missing'}&apos;</span>
                                    </>
                                  ) : (
                                    r.message || 'Please fix this finding on the drawing.'
                                  )}
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* QC Reviewer Redline Notes & Resubmit CTA */}
                    <div className="bg-[#141520] border border-slate-800 rounded-lg p-5 space-y-4">
                      <div>
                        <h3 className="text-sm font-semibold text-white">QC Reviewer Redline Notes</h3>
                        <div className="mt-2 p-3.5 rounded-md bg-[#0b0d14] border border-slate-800 text-slate-200 whitespace-pre-line font-mono text-xs">
                          {data.qc_feedback?.redline_notes || wo.qc_notes || 'No additional notes.'}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-end gap-3 pt-2 border-t border-slate-800">
                        <button
                          type="button"
                          onClick={() => setActiveTab('uploads')}
                          className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center gap-1.5"
                        >
                          <Upload className="w-3.5 h-3.5" />
                          <span>Upload Revised Drawing &amp; Resubmit to QC</span>
                        </button>
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
