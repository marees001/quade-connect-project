import React, { useState, useEffect, useCallback } from 'react';
import {
  X,
  Play,
  Square,
  CheckCircle2,
  XCircle,
  Clock,
  Layers,
  FileText,
  User as UserIcon,
  AlertTriangle,
  Sparkles,
} from 'lucide-react';
import {
  workOrderAPI,
  engineerWorkOrderAPI,
  qcReviewAPI,
  type WorkOrderRecord,
  type WorkOrderBreakdownItem,
  type ActiveTimerSession,
} from '../lib/api';

interface WorkOrderDetailDrawerProps {
  workOrder: WorkOrderRecord;
  onClose: () => void;
  onUpdated: (updatedWo?: WorkOrderRecord) => void;
  onNotify?: (msg: string) => void;
  userRole: string;
}

type DrawerTabKey = 'info' | 'engineering' | 'qc' | 'time_est';

function formatDuration(totalSeconds: number): string {
  const hrs = Math.floor(totalSeconds / 3600);
  const mins = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  return [hrs, mins, secs].map((v) => String(v).padStart(2, '0')).join(':');
}

export default function WorkOrderDetailDrawer({
  workOrder,
  onClose,
  onUpdated,
  onNotify,
  userRole,
}: WorkOrderDetailDrawerProps) {
  const [activeTab, setActiveTab] = useState<DrawerTabKey>('info');
  const [breakdowns, setBreakdowns] = useState<WorkOrderBreakdownItem[]>(
    workOrder.breakdowns || []
  );
  const [loadingBreakdowns, setLoadingBreakdowns] = useState(false);
  const [activeTimer, setActiveTimer] = useState<ActiveTimerSession | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [qcNotesInput, setQcNotesInput] = useState(workOrder.qc_notes || '');

  const normRole = (userRole || '').toLowerCase();
  const canRunEngTimer = ['admin', 'product_engineer', 'team_lead', 'pm', 'project_manager', 'engineer'].includes(
    normRole
  );
  const canActAsQc = ['admin', 'product_engineer', 'team_lead', 'pm', 'project_manager', 'qc', 'qc_reviewer'].includes(
    normRole
  );

  const loadBreakdownsAndTimer = useCallback(async () => {
    setLoadingBreakdowns(true);
    try {
      const [bList, tRes] = await Promise.all([
        workOrderAPI.listBreakdowns(workOrder.id),
        engineerWorkOrderAPI.getActiveTimer().catch(() => ({ active: null })),
      ]);
      setBreakdowns(bList);
      setActiveTimer(tRes.active);
      if (tRes.active) {
        setElapsedSeconds(tRes.active.elapsed_seconds || 0);
      }
    } catch (err: any) {
      onNotify?.(err?.message || 'Could not load WBS breakdowns.');
    } finally {
      setLoadingBreakdowns(false);
    }
  }, [workOrder.id, onNotify]);

  useEffect(() => {
    void loadBreakdownsAndTimer();
  }, [loadBreakdownsAndTimer]);

  useEffect(() => {
    if (!activeTimer || !activeTimer.is_running) return;
    const interval = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [activeTimer]);

  const handleToggleBreakdownTimer = async (item: WorkOrderBreakdownItem) => {
    setBusyId(item.id);
    try {
      const isRunningOnThis =
        activeTimer?.is_running && activeTimer.breakdown_id === item.id;
      if (isRunningOnThis) {
        const res = await workOrderAPI.stopBreakdownTimer(item.id);
        setActiveTimer(null);
        setElapsedSeconds(0);
        if (res.work_order?.breakdowns) {
          setBreakdowns(res.work_order.breakdowns);
        } else {
          await loadBreakdownsAndTimer();
        }
        onUpdated(res.work_order);
        onNotify?.(
          `Stopped timer on "${item.task_name}" — task actual: ${res.breakdown_actual_hours.toFixed(2)}h (WO total: ${res.work_order_actual_hours.toFixed(2)}h).`
        );
      } else {
        if (activeTimer?.is_running && activeTimer.breakdown_id) {
          await workOrderAPI.stopBreakdownTimer(activeTimer.breakdown_id);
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
        await loadBreakdownsAndTimer();
        onUpdated();
        onNotify?.(`Started timer on WBS task "${item.task_name}".`);
      }
    } catch (err: any) {
      onNotify?.(err?.message || 'Breakdown timer action failed.');
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkBreakdownStatus = async (
    item: WorkOrderBreakdownItem,
    status: string
  ) => {
    setBusyId(item.id);
    try {
      await workOrderAPI.updateBreakdown(item.id, { status });
      await loadBreakdownsAndTimer();
      onUpdated();
      onNotify?.(`Marked "${item.task_name}" as ${status}.`);
    } catch (err: any) {
      onNotify?.(err?.message || 'Failed to update breakdown status.');
    } finally {
      setBusyId(null);
    }
  };

  const handleBreakdownQcDecision = async (
    item: WorkOrderBreakdownItem,
    decision: 'Approved' | 'Rejected'
  ) => {
    if (decision === 'Rejected' && !qcNotesInput.trim()) {
      onNotify?.('Enter QC rejection comments before rejecting a task.');
      return;
    }
    setBusyId(item.id);
    try {
      const updatedWo = await workOrderAPI.submitBreakdownQcDecision(
        item.id,
        decision,
        qcNotesInput.trim() || undefined
      );
      if (updatedWo.breakdowns) {
        setBreakdowns(updatedWo.breakdowns);
      } else {
        await loadBreakdownsAndTimer();
      }
      onUpdated(updatedWo);
      onNotify?.(`QC ${decision}: "${item.task_name}".`);
    } catch (err: any) {
      onNotify?.(err?.message || 'QC decision failed.');
    } finally {
      setBusyId(null);
    }
  };

  const handleWholeWorkOrderQcDecision = async (decision: 'Approved' | 'Rejected') => {
    if (decision === 'Rejected' && !qcNotesInput.trim()) {
      onNotify?.('Please enter QC rejection comments before rejecting this Work Order.');
      return;
    }
    setBusyId('wo-qc');
    try {
      const updatedWo =
        decision === 'Approved'
          ? await qcReviewAPI.approve(workOrder.id, qcNotesInput.trim() || 'QC Approved')
          : await qcReviewAPI.reject(workOrder.id, qcNotesInput.trim());
      onUpdated(updatedWo);
      onNotify?.(
        decision === 'Approved'
          ? `QC Approved Work Order ${workOrder.code || workOrder.wo_number}!`
          : `QC Rejected Work Order ${workOrder.code || workOrder.wo_number} — Engineer notified.`
      );
    } catch (err: any) {
      onNotify?.(err?.message || 'QC review failed.');
    } finally {
      setBusyId(null);
    }
  };

  const engBreakdowns = breakdowns.filter((b) => b.category === 'engineering');
  const qcBreakdowns = breakdowns.filter((b) => b.category === 'qc');

  const engEstTotal =
    workOrder.eng_estimated_hours ||
    engBreakdowns.reduce((acc, b) => acc + (b.estimated_hours || 0), 0);
  const qcEstTotal =
    workOrder.qc_estimated_hours ||
    qcBreakdowns.reduce((acc, b) => acc + (b.estimated_hours || 0), 0);
  const engActTotal = engBreakdowns.reduce((acc, b) => acc + (b.actual_hours || 0), 0);
  const qcActTotal = qcBreakdowns.reduce((acc, b) => acc + (b.actual_hours || 0), 0);

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex justify-end">
      <div className="bg-[#141520] border-l border-[#343440] w-full max-w-4xl h-full flex flex-col shadow-2xl overflow-hidden">
        {/* Drawer Header */}
        <div className="p-5 bg-[#101116] border-b border-[#25273a] flex items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-bold text-[#a98ae8]">
                {workOrder.code || workOrder.wo_number}
              </span>
              <span className="px-2 py-0.5 rounded bg-[#202130] text-[#36c9c0] text-[10.5px] font-bold">
                {workOrder.work_type || '3D & 2D'}
              </span>
              <span className="px-2 py-0.5 rounded bg-[#221938] text-[#a98ae8] text-[10.5px] font-bold">
                {workOrder.product_type || 'Casework'}
              </span>
              {workOrder.is_mockup && (
                <span className="px-2.5 py-0.5 rounded-full bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/40 text-[10.5px] font-extrabold">
                  ★ MOCKUP REQUIRED
                </span>
              )}
            </div>
            <h3 className="text-base font-bold text-white">
              {workOrder.room_name || workOrder.title} &middot; Level {workOrder.level || 'L1'} (
              {workOrder.mod_number || 'MOD-01'})
            </h3>
            <div className="flex flex-wrap items-center gap-4 text-[11px] text-[#8c8d9e]">
              <span>
                Eng Status:{' '}
                <strong className="text-[#f0b45a]">
                  {workOrder.eng_status || workOrder.status || 'Pending'}
                </strong>
              </span>
              <span>
                QC Status:{' '}
                <strong className="text-[#36c9c0]">
                  {workOrder.qc_status || 'Pending'}
                </strong>
              </span>
              <span>
                Sheet ID:{' '}
                <strong className="font-mono text-white">
                  {workOrder.sheet_id || 'A-101'}
                </strong>
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-2 rounded-[8px] bg-[#181820] hover:bg-[#25273a] text-[#a5a3b2] hover:text-white"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 4-Tab Bar */}
        <div className="px-5 pt-3 bg-[#101116] border-b border-[#25273a] flex items-center gap-2 overflow-x-auto text-xs">
          {[
            { key: 'info' as DrawerTabKey, label: '1. Info & References' },
            {
              key: 'engineering' as DrawerTabKey,
              label: `2. Engineering WBS (${engBreakdowns.length})`,
            },
            {
              key: 'qc' as DrawerTabKey,
              label: `3. QC Breakdown (${qcBreakdowns.length})`,
            },
            { key: 'time_est' as DrawerTabKey, label: '4. Time & Estimation Snapshot' },
          ].map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveTab(tab.key)}
              className={`px-4 py-2 rounded-t-[8px] font-bold transition whitespace-nowrap ${
                activeTab === tab.key
                  ? 'bg-[#302044] text-white border-b-2 border-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Drawer Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-5 text-xs">
          {/* TAB 1: INFO & ARCHITECTURAL REFERENCES */}
          {activeTab === 'info' && (
            <div className="space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="p-3.5 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                  <div className="text-[#8c8d9e]">Room Name &amp; Number</div>
                  <div className="text-sm font-bold text-white mt-0.5">
                    {workOrder.room_name || workOrder.title}{' '}
                    {workOrder.room_number ? `(#${workOrder.room_number})` : ''}
                  </div>
                </div>
                <div className="p-3.5 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                  <div className="text-[#8c8d9e]">MOD Number &amp; Level</div>
                  <div className="text-sm font-mono font-bold text-[#a98ae8] mt-0.5">
                    {workOrder.mod_number || 'MOD-L1'} &middot; {workOrder.level || 'L1'}
                  </div>
                </div>
                <div className="p-3.5 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                  <div className="text-[#8c8d9e]">Quantity / Elevations</div>
                  <div className="text-sm font-mono font-bold text-[#36c9c0] mt-0.5">
                    {workOrder.quantity ?? workOrder.elevation_count ?? 1} Unit(s) &middot;{' '}
                    {workOrder.is_mockup ? 'Mockup Required' : 'Standard Production'}
                  </div>
                </div>
              </div>

              <div className="bg-[#10111a] border border-[#25273a] rounded-[10px] p-4 space-y-3">
                <div className="font-bold text-white uppercase tracking-wider text-[11px]">
                  Architectural &amp; RFI References
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div>
                    <div className="text-[#8c8d9e]">RFI Reference</div>
                    <div className="font-mono text-white font-semibold mt-0.5">
                      {workOrder.rfi_ref || 'None'}
                    </div>
                  </div>
                  <div>
                    <div className="text-[#8c8d9e]">Arch Plan Ref</div>
                    <div className="font-mono text-white font-semibold mt-0.5">
                      {workOrder.arch_plan_ref || 'A1.01'}
                    </div>
                  </div>
                  <div>
                    <div className="text-[#8c8d9e]">Arch Elevation Ref</div>
                    <div className="font-mono text-white font-semibold mt-0.5">
                      {workOrder.arch_elevation_ref || workOrder.sheet_id || 'A-101'}
                    </div>
                  </div>
                  <div>
                    <div className="text-[#8c8d9e]">Similar Elevation Ref</div>
                    <div className="font-mono text-[#36c9c0] font-semibold mt-0.5">
                      {workOrder.similar_elevation_ref || 'Unique Elevation'}
                    </div>
                  </div>
                </div>
              </div>

              <div className="bg-[#10111a] border border-[#25273a] rounded-[10px] p-4 space-y-3">
                <div className="font-bold text-white uppercase tracking-wider text-[11px]">
                  Separate Engineering &amp; QC Assignments &amp; Planned Dates
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="p-3 rounded bg-[#141520] border border-[#25273a]">
                    <div className="text-[#8c8d9e]">3D / Lead Engineer</div>
                    <div className="font-bold text-white mt-0.5">
                      {workOrder.engineer_name || 'Unassigned'}
                    </div>
                    <div className="text-[10.5px] text-[#a98ae8] mt-1">
                      Planned: {workOrder.eng_planned_date || workOrder.due_date || '—'}
                    </div>
                  </div>
                  <div className="p-3 rounded bg-[#141520] border border-[#25273a]">
                    <div className="text-[#8c8d9e]">2D Drafting Engineer</div>
                    <div className="font-bold text-white mt-0.5">
                      {workOrder.assigned_2d_engineer_name ||
                        workOrder.engineer_name ||
                        'Unassigned'}
                    </div>
                    <div className="text-[10.5px] text-[#a98ae8] mt-1">
                      Work Type: {workOrder.work_type || '3D & 2D'}
                    </div>
                  </div>
                  <div className="p-3 rounded bg-[#141520] border border-[#25273a]">
                    <div className="text-[#8c8d9e]">Assigned QC Reviewer</div>
                    <div className="font-bold text-[#36c9c0] mt-0.5">
                      {workOrder.qc_name || 'Unassigned'}
                    </div>
                    <div className="text-[10.5px] text-[#36c9c0] mt-1">
                      Planned: {workOrder.qc_planned_date || workOrder.due_date || '—'}
                    </div>
                  </div>
                </div>
              </div>

              {(workOrder.remarks || workOrder.description) && (
                <div className="bg-[#10111a] border border-[#25273a] rounded-[10px] p-4 space-y-1">
                  <div className="font-bold text-white">Engineering Remarks &amp; Scope</div>
                  <p className="text-[#a5a3b2]">{workOrder.remarks || workOrder.description}</p>
                </div>
              )}
            </div>
          )}

          {/* TAB 2: ENGINEERING WBS BREAKDOWN TASKS & TIMERS */}
          {activeTab === 'engineering' && (
            <div className="space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 bg-[#10111a] border border-[#25273a] rounded-[10px] p-4">
                <div>
                  <div className="text-sm font-bold text-white">
                    Engineering Micro-Tasks ({engBreakdowns.length})
                  </div>
                  <div className="text-[11px] text-[#8c8d9e]">
                    Start/Stop Timer runs on each individual breakdown item and rolls up to Total
                    Engineering Actual Hours.
                  </div>
                </div>
                <div className="font-mono text-xs font-bold text-[#36c9c0]">
                  Eng Actual: {engActTotal.toFixed(2)}h / Est: {engEstTotal.toFixed(2)}h
                </div>
              </div>

              {loadingBreakdowns ? (
                <div className="py-10 text-center text-[#8c8d9e]">
                  Loading engineering WBS tasks...
                </div>
              ) : (
                <div className="bg-[#10111a] border border-[#25273a] rounded-[10px] overflow-hidden">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#181926] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                      <tr>
                        <th className="py-3 px-4">#</th>
                        <th className="py-3 px-4">WBS Breakdown Task</th>
                        <th className="py-3 px-4">Engineer</th>
                        <th className="py-3 px-3 text-right">Est. Hrs</th>
                        <th className="py-3 px-3 text-right">Actual Hrs</th>
                        <th className="py-3 px-4">Status</th>
                        <th className="py-3 px-4 text-right">Breakdown Timer / Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#202130]">
                      {engBreakdowns.map((item, idx) => {
                        const isRunningHere =
                          activeTimer?.is_running && activeTimer.breakdown_id === item.id;
                        const isDone = ['done', 'completed', 'submitted'].includes(
                          (item.status || '').toLowerCase()
                        );

                        return (
                          <tr key={item.id} className="hover:bg-[#161724]">
                            <td className="py-3 px-4 font-mono text-[#8c8d9e]">{idx + 1}</td>
                            <td className="py-3 px-4 font-bold text-white">{item.task_name}</td>
                            <td className="py-3 px-4 text-[#a5a3b2]">
                              {item.assigned_engineer_name ||
                                workOrder.engineer_name ||
                                'Assigned Engineer'}
                            </td>
                            <td className="py-3 px-3 text-right font-mono text-[#a5a3b2]">
                              {item.estimated_hours.toFixed(2)}h
                            </td>
                            <td className="py-3 px-3 text-right font-mono font-bold text-[#36c9c0]">
                              {item.actual_hours.toFixed(2)}h
                              {isRunningHere && (
                                <span className="block text-[10px] text-[#f0b45a]">
                                  ● {formatDuration(elapsedSeconds)}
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
                              <div className="flex items-center justify-end gap-1.5">
                                {canRunEngTimer && (
                                  <button
                                    type="button"
                                    disabled={busyId === item.id}
                                    onClick={() => void handleToggleBreakdownTimer(item)}
                                    className={`px-2.5 py-1 rounded-[6px] text-[11px] font-bold flex items-center gap-1 transition ${
                                      isRunningHere
                                        ? 'bg-[#ef4444] text-white'
                                        : 'bg-[#102926] text-[#36c9c0] border border-[#36c9c0]/40'
                                    }`}
                                  >
                                    {isRunningHere ? (
                                      <>
                                        <Square className="w-3 h-3 fill-current" />
                                        <span>Stop Timer</span>
                                      </>
                                    ) : (
                                      <>
                                        <Play className="w-3 h-3 fill-current" />
                                        <span>Start Timer</span>
                                      </>
                                    )}
                                  </button>
                                )}

                                {canRunEngTimer && !isDone && (
                                  <button
                                    type="button"
                                    disabled={busyId === item.id}
                                    onClick={() => void handleMarkBreakdownStatus(item, 'Done')}
                                    className="px-2 py-1 rounded bg-[#221938] hover:bg-[#302044] text-[#a98ae8] text-[10.5px] font-bold"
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
              )}
            </div>
          )}

          {/* TAB 3: QC WBS BREAKDOWN & INDEPENDENT QC APPROVAL / REJECTION */}
          {activeTab === 'qc' && (
            <div className="space-y-4">
              <div className="bg-[#10111a] border border-[#25273a] rounded-[10px] p-4 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-bold text-white">
                      QC Verification Tasks ({qcBreakdowns.length})
                    </div>
                    <div className="text-[11px] text-[#8c8d9e]">
                      Completing Engineering work never auto-completes QC. Approve or Reject QC
                      tasks independently below.
                    </div>
                  </div>
                  <div className="font-mono text-xs font-bold text-[#a98ae8]">
                    QC Actual: {qcActTotal.toFixed(2)}h / Est: {qcEstTotal.toFixed(2)}h
                  </div>
                </div>

                {canActAsQc && (
                  <div className="pt-2 border-t border-[#25273a] space-y-2.5">
                    <textarea
                      rows={2}
                      placeholder="QC inspection comments or redline rejection notes..."
                      value={qcNotesInput}
                      onChange={(e) => setQcNotesInput(e.target.value)}
                      className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-[6px] px-3 py-2 text-white"
                    />
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        disabled={busyId === 'wo-qc'}
                        onClick={() => void handleWholeWorkOrderQcDecision('Rejected')}
                        className="px-4 py-1.5 rounded-[6px] bg-[#ef4444] hover:bg-[#f87171] text-white font-bold flex items-center gap-1"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>Reject Work Order</span>
                      </button>
                      <button
                        type="button"
                        disabled={busyId === 'wo-qc'}
                        onClick={() => void handleWholeWorkOrderQcDecision('Approved')}
                        className="px-4 py-1.5 rounded-[6px] bg-[#10b981] hover:bg-[#34d399] text-[#091510] font-bold flex items-center gap-1"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Approve All QC</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <div className="bg-[#10111a] border border-[#25273a] rounded-[10px] overflow-hidden">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#181926] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                    <tr>
                      <th className="py-3 px-4">QC Check Item</th>
                      <th className="py-3 px-4">Assigned QC</th>
                      <th className="py-3 px-3 text-right">Est. Hrs</th>
                      <th className="py-3 px-3 text-right">Actual Hrs</th>
                      <th className="py-3 px-4">Status</th>
                      <th className="py-3 px-4 text-right">QC Timer &amp; Decision</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#202130]">
                    {qcBreakdowns.map((item) => {
                      const isRunningHere =
                        activeTimer?.is_running && activeTimer.breakdown_id === item.id;
                      return (
                        <tr key={item.id} className="hover:bg-[#161724]">
                          <td className="py-3 px-4 font-bold text-white">{item.task_name}</td>
                          <td className="py-3 px-4 text-[#a5a3b2]">
                            {item.assigned_qc_name || workOrder.qc_name || 'QC Team'}
                          </td>
                          <td className="py-3 px-3 text-right font-mono text-[#a5a3b2]">
                            {item.estimated_hours.toFixed(2)}h
                          </td>
                          <td className="py-3 px-3 text-right font-mono font-bold text-[#36c9c0]">
                            {item.actual_hours.toFixed(2)}h
                          </td>
                          <td className="py-3 px-4">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                                item.status === 'Approved'
                                  ? 'bg-[#102926] text-[#36c9c0]'
                                  : item.status === 'Rejected'
                                  ? 'bg-[#2b1419] text-[#f87171]'
                                  : 'bg-[#202130] text-[#a5a3b2]'
                              }`}
                            >
                              {item.status}
                            </span>
                          </td>
                          <td className="py-3 px-4 text-right">
                            {canActAsQc && (
                              <div className="flex items-center justify-end gap-1.5">
                                <button
                                  type="button"
                                  disabled={busyId === item.id}
                                  onClick={() => void handleToggleBreakdownTimer(item)}
                                  className={`px-2 py-1 rounded text-[10.5px] font-bold ${
                                    isRunningHere
                                      ? 'bg-[#ef4444] text-white'
                                      : 'bg-[#202130] text-[#36c9c0]'
                                  }`}
                                >
                                  {isRunningHere ? 'Stop' : 'Timer'}
                                </button>
                                <button
                                  type="button"
                                  disabled={busyId === item.id}
                                  onClick={() => void handleBreakdownQcDecision(item, 'Approved')}
                                  className="px-2 py-1 rounded bg-[#102926] text-[#36c9c0] font-bold text-[10.5px]"
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  disabled={busyId === item.id}
                                  onClick={() => void handleBreakdownQcDecision(item, 'Rejected')}
                                  className="px-2 py-1 rounded bg-[#2b1419] text-[#f87171] font-bold text-[10.5px]"
                                >
                                  Reject
                                </button>
                              </div>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* TAB 4: TIME & ESTIMATION SNAPSHOT SUMMARY */}
          {activeTab === 'time_est' && (
            <div className="space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="p-4 rounded-[10px] bg-[#10111a] border border-[#25273a]">
                  <div className="text-[#8c8d9e]">Engineering (Actual / Est.)</div>
                  <div className="text-xl font-mono font-extrabold text-[#a98ae8] mt-1">
                    {engActTotal.toFixed(2)}h / {engEstTotal.toFixed(2)}h
                  </div>
                </div>
                <div className="p-4 rounded-[10px] bg-[#10111a] border border-[#25273a]">
                  <div className="text-[#8c8d9e]">QC Review (Actual / Est.)</div>
                  <div className="text-xl font-mono font-extrabold text-[#36c9c0] mt-1">
                    {qcActTotal.toFixed(2)}h / {qcEstTotal.toFixed(2)}h
                  </div>
                </div>
                <div className="p-4 rounded-[10px] bg-[#10111a] border border-[#25273a]">
                  <div className="text-[#8c8d9e]">Combined Work Order Total</div>
                  <div className="text-xl font-mono font-extrabold text-white mt-1">
                    {(engActTotal + qcActTotal).toFixed(2)}h /{' '}
                    {(engEstTotal + qcEstTotal).toFixed(2)}h
                  </div>
                </div>
              </div>

              {workOrder.estimation_snapshot && (
                <div className="bg-[#10111a] border border-[#a98ae8]/40 rounded-[10px] p-4 space-y-3">
                  <div className="flex items-center justify-between border-b border-[#25273a] pb-2">
                    <span className="font-bold text-white flex items-center gap-1.5">
                      <Sparkles className="w-4 h-4 text-[#a98ae8]" />
                      <span>Immutable Estimation Engine Snapshot</span>
                    </span>
                    <span className="font-mono text-[11px] text-[#36c9c0]">
                      Rule Version: {workOrder.estimation_snapshot.rule_version}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                    <div>
                      <div className="text-[#8c8d9e]">Product Classification</div>
                      <div className="font-bold text-white">
                        {workOrder.estimation_snapshot.inputs.product_type} (
                        {workOrder.estimation_snapshot.inputs.classification})
                      </div>
                    </div>
                    <div>
                      <div className="text-[#8c8d9e]">Work Type &amp; Qty</div>
                      <div className="font-bold text-white">
                        {workOrder.estimation_snapshot.inputs.work_type} &times;{' '}
                        {workOrder.estimation_snapshot.inputs.quantity}
                      </div>
                    </div>
                    <div>
                      <div className="text-[#8c8d9e]">Mockup Factor</div>
                      <div className="font-bold text-[#f0b45a]">
                        {workOrder.estimation_snapshot.inputs.is_mockup
                          ? 'Applied (+35% Eng / +25% QC)'
                          : 'Standard (1.0x)'}
                      </div>
                    </div>
                    <div>
                      <div className="text-[#8c8d9e]">Calculated Timestamp</div>
                      <div className="font-mono text-[11px] text-white">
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
        </div>
      </div>
    </div>
  );
}
