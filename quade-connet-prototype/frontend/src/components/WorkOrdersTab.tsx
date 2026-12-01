import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Plus,
  ClipboardList,
  Filter,
  FileSpreadsheet,
  ArrowRight,
  Eye,
  Pencil,
  Trash2,
  FolderOpen,
} from 'lucide-react';
import {
  workOrderAPI,
  reviewWorkflowAPI,
  adminUsersAPI,
  type WorkOrderRecord,
} from '../lib/api';
import CreateWorkOrderModal, { type MemberOption } from './CreateWorkOrderModal';
import ImportExcelModal from './ImportExcelModal';

interface WorkOrdersTabProps {
  projectId: string;
  projectNumber: string;
  canManage: boolean;
  onNotify?: (msg: string) => void;
  onWorkOrdersUpdated?: (list: WorkOrderRecord[]) => void;
}

const WORK_TYPES = ['3D & 2D', '3D', '2D'];

type WbsViewMode = 'table' | 'kanban' | 'breakdown' | 'workload';

const FOCUS_RING =
  'focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 focus:ring-offset-[#0a0a0a] focus:outline-none transition-all duration-200';

export default function WorkOrdersTab({
  projectId,
  projectNumber,
  canManage,
  onNotify,
  onWorkOrdersUpdated,
}: WorkOrdersTabProps) {
  const navigate = useNavigate();

  const [workOrders, setWorkOrders] = useState<WorkOrderRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [viewMode, setViewMode] = useState<WbsViewMode>('table');

  const [engineers, setEngineers] = useState<MemberOption[]>([]);
  const [qcMembers, setQcMembers] = useState<MemberOption[]>([]);

  // Filters
  const [filterRoom, setFilterRoom] = useState('');
  const [filterWorkType, setFilterWorkType] = useState('ALL');
  const [filterStatus, setFilterStatus] = useState('ALL');
  const [filterMockupOnly, setFilterMockupOnly] = useState(false);

  // Modals
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);

  const loadWorkOrders = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    try {
      const list = await workOrderAPI.list(projectId);
      setWorkOrders(list);
      onWorkOrdersUpdated?.(list);
    } catch (err: any) {
      onNotify?.(err?.message || 'Could not load work orders.');
    } finally {
      setLoading(false);
    }
  }, [projectId, onNotify, onWorkOrdersUpdated]);

  const loadTeamOptions = useCallback(async () => {
    if (!projectId) return;
    try {
      const avail = await reviewWorkflowAPI.getAvailableMembers(projectId);
      setEngineers(avail.filter((u) => String(u.role || '').toLowerCase() === 'engineer'));
      setQcMembers(
        avail.filter((u) => ['qc', 'qc_reviewer'].includes(String(u.role || '').toLowerCase()))
      );
    } catch {
      try {
        const all = await adminUsersAPI.list();
        setEngineers(
          all.filter((u) => u.is_active && String(u.role || '').toLowerCase() === 'engineer')
        );
        setQcMembers(
          all.filter(
            (u) =>
              u.is_active && ['qc', 'qc_reviewer'].includes(String(u.role || '').toLowerCase())
          )
        );
      } catch {
        setEngineers([]);
        setQcMembers([]);
      }
    }
  }, [projectId]);

  useEffect(() => {
    void loadWorkOrders();
    void loadTeamOptions();
  }, [loadWorkOrders, loadTeamOptions]);

  const openWorkOrderDetail = (wo: WorkOrderRecord) => {
    navigate(`/projects/${projectId}/work-orders/${wo.id}`);
  };

  const filteredWos = workOrders.filter((w) => {
    if (filterMockupOnly && !w.is_mockup) return false;
    if (filterWorkType !== 'ALL' && (w.work_type || '3D & 2D') !== filterWorkType) return false;
    if (filterStatus !== 'ALL') {
      const st = (w.status || '').toLowerCase();
      if (filterStatus === 'PENDING' && !['pending', 'draft', 'assigned'].includes(st))
        return false;
      if (filterStatus === 'IN_PROGRESS' && st !== 'in progress') return false;
      if (filterStatus === 'READY_FOR_QC' && st !== 'ready for qc') return false;
      if (filterStatus === 'APPROVED' && !['approved', 'qc approved'].includes(st))
        return false;
      if (filterStatus === 'REJECTED' && st !== 'rejected') return false;
    }
    if (filterRoom.trim()) {
      const q = filterRoom.toLowerCase();
      const match =
        (w.room_name || w.title || '').toLowerCase().includes(q) ||
        (w.code || w.wo_number || '').toLowerCase().includes(q) ||
        (w.rfi_ref || '').toLowerCase().includes(q) ||
        (w.product_type || '').toLowerCase().includes(q);
      if (!match) return false;
    }
    return true;
  });

  return (
    <div className="space-y-4 font-sans">
      {/* Top Header + View Switcher + Create & Import Controls */}
      <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h3 className="text-base font-semibold tracking-tight text-slate-100 flex items-center gap-2">
            <ClipboardList className="w-4 h-4 text-indigo-400" />
            <span>Work Orders &amp; WBS &middot; {projectNumber}</span>
          </h3>
          <p className="text-xs text-slate-400 mt-0.5">
            Select any Work Order to open its full-page Engineering WBS, QC checklist, timers, and
            drawing uploads.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center bg-[#101116] p-1 rounded-md border border-slate-800 text-xs">
            {(
              [
                ['table', 'Table'],
                ['kanban', 'Kanban'],
                ['breakdown', 'WBS'],
                ['workload', 'Queue'],
              ] as Array<[WbsViewMode, string]>
            ).map(([mode, label]) => (
              <button
                key={mode}
                type="button"
                onClick={() => setViewMode(mode)}
                className={`px-3 py-1 rounded-md font-medium ${FOCUS_RING} ${
                  viewMode === mode
                    ? 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/30'
                    : 'text-slate-400 hover:text-slate-100'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {canManage && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowImportModal(true)}
                className={`px-3 py-2 rounded-md bg-slate-900 hover:bg-slate-800 text-emerald-400 border border-slate-800 text-xs font-medium inline-flex items-center gap-2 ${FOCUS_RING}`}
              >
                <FileSpreadsheet className="w-4 h-4" />
                <span>Import Excel</span>
              </button>
              <button
                type="button"
                onClick={() => setShowCreateModal(true)}
                className={`px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold inline-flex items-center gap-2 ${FOCUS_RING}`}
              >
                <Plus className="w-4 h-4" />
                <span>Create Work Order</span>
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Filter Bar */}
      <div className="bg-[#141520] border border-slate-800 rounded-lg px-4 py-2 flex flex-wrap items-center gap-2 text-xs">
        <span className="text-slate-400 font-medium flex items-center gap-1.5 mr-1">
          <Filter className="w-3.5 h-3.5 text-indigo-400" />
          <span>Filters:</span>
        </span>
        <input
          type="text"
          placeholder="Search Room, WO Code, RFI, Product..."
          value={filterRoom}
          onChange={(e) => setFilterRoom(e.target.value)}
          className={`bg-slate-900 border border-slate-800 rounded-md px-3 py-1.5 text-slate-100 placeholder-slate-500 min-w-[220px] ${FOCUS_RING}`}
        />
        <select
          value={filterWorkType}
          aria-label="Filter by work type"
          onChange={(e) => setFilterWorkType(e.target.value)}
          className={`bg-slate-900 border border-slate-800 rounded-md px-2.5 py-1.5 text-slate-100 ${FOCUS_RING}`}
        >
          <option value="ALL">All Work Types (3D/2D)</option>
          {WORK_TYPES.map((wt) => (
            <option key={wt} value={wt}>
              {wt}
            </option>
          ))}
        </select>
        <select
          value={filterStatus}
          aria-label="Filter by status"
          onChange={(e) => setFilterStatus(e.target.value)}
          className={`bg-slate-900 border border-slate-800 rounded-md px-2.5 py-1.5 text-slate-100 ${FOCUS_RING}`}
        >
          <option value="ALL">All Statuses</option>
          <option value="PENDING">Pending / Assigned</option>
          <option value="IN_PROGRESS">In Progress</option>
          <option value="READY_FOR_QC">Ready for QC</option>
          <option value="APPROVED">QC Approved</option>
          <option value="REJECTED">Rejected</option>
        </select>
        <label className="flex items-center gap-1.5 text-amber-400 font-medium cursor-pointer ml-1">
          <input
            type="checkbox"
            checked={filterMockupOnly}
            onChange={(e) => setFilterMockupOnly(e.target.checked)}
            className="accent-amber-500"
          />
          <span>Mockup Only</span>
        </label>
      </div>

      {/* VIEW 1: DENSE DATA TABLE WITH STICKY HEADER */}
      {viewMode === 'table' && (
        <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
          <div className="overflow-x-auto max-h-[600px] overflow-y-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="sticky top-0 z-10 bg-[#141520] text-slate-400 uppercase font-semibold text-[11px] tracking-wider border-b border-slate-800">
                <tr>
                  <th className="py-2.5 px-4">WO Code</th>
                  <th className="py-2.5 px-4">Room / Package</th>
                  <th className="py-2.5 px-4">Work Type</th>
                  <th className="py-2.5 px-4 text-right">Eng Est/Act</th>
                  <th className="py-2.5 px-4 text-right">QC Est/Act</th>
                  <th className="py-2.5 px-4">Status</th>
                  <th className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {loading && filteredWos.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="p-4">
                      {[0, 1, 2, 3, 4].map((idx) => (
                        <div
                          key={idx}
                          className="animate-pulse bg-slate-800 h-4 rounded w-full mb-2"
                        />
                      ))}
                    </td>
                  </tr>
                ) : filteredWos.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-12 px-4">
                      <div className="flex flex-col items-center justify-center text-center gap-2">
                        <FolderOpen className="w-12 h-12 text-slate-600" />
                        <div className="text-sm font-semibold text-slate-100">
                          No Work Orders Found
                        </div>
                        <p className="text-xs text-slate-400">
                          Create a work order to get started
                        </p>
                        {canManage && (
                          <button
                            type="button"
                            onClick={() => setShowCreateModal(true)}
                            className={`mt-2 px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium inline-flex items-center gap-1.5 ${FOCUS_RING}`}
                          >
                            <Plus className="w-4 h-4" />
                            <span>Create Work Order</span>
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ) : (
                  filteredWos.map((wo) => {
                    const engEst =
                      wo.eng_estimated_hours ?? wo.estimated_hours ?? wo.budget_hours ?? 0;
                    const qcEst = wo.qc_estimated_hours ?? wo.estimated_qc_hours ?? 0;
                    const engAct = wo.eng_actual_hours ?? wo.actual_hours ?? 0;
                    const qcAct = wo.qc_actual_hours ?? 0;
                    const qcLower = (wo.qc_status || '').toLowerCase();
                    const woName = wo.room_name || wo.title || wo.scope || 'Untitled Package';

                    return (
                      <tr
                        key={wo.id}
                        onClick={() => openWorkOrderDetail(wo)}
                        className="hover:bg-slate-800/50 cursor-pointer transition-colors"
                      >
                        <td className="py-2 px-4 font-mono font-semibold text-indigo-400 whitespace-nowrap">
                          <div className="flex items-center gap-2">
                            <span>{wo.code || wo.wo_number}</span>
                            {wo.is_mockup && (
                              <span className="px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-400 border border-amber-500/20 text-[10px] font-medium">
                                MOCKUP
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-2 px-4">
                          <div
                            className="font-medium text-slate-100 truncate max-w-[200px]"
                            title={woName}
                          >
                            {woName}
                          </div>
                          <div className="text-[11px] text-slate-400 truncate max-w-[200px]">
                            {wo.mod_number || 'MOD-01'} &middot; {wo.level || 'L1'} &middot;{' '}
                            {wo.product_type || 'Casework'} (&times;{wo.quantity ?? 1})
                          </div>
                        </td>
                        <td className="py-2 px-4 whitespace-nowrap">
                          <span className="px-2 py-0.5 rounded-md bg-blue-500/10 text-blue-400 border border-blue-500/20 font-medium text-[11px]">
                            {wo.work_type || '3D & 2D'}
                          </span>
                        </td>
                        <td className="py-2 px-4 text-right font-mono whitespace-nowrap">
                          <span className="text-slate-100 font-medium">{engEst.toFixed(1)}h</span>
                          <span className="text-slate-500"> / </span>
                          <span className="text-indigo-400 font-semibold">{engAct.toFixed(1)}h</span>
                        </td>
                        <td className="py-2 px-4 text-right font-mono whitespace-nowrap">
                          <span className="text-slate-100 font-medium">{qcEst.toFixed(1)}h</span>
                          <span className="text-slate-500"> / </span>
                          <span className="text-emerald-400 font-semibold">{qcAct.toFixed(1)}h</span>
                        </td>
                        <td className="py-2 px-4">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="px-2 py-0.5 rounded bg-amber-500/10 text-amber-400 border border-amber-500/20 text-[10px] font-medium">
                              {wo.eng_status || wo.status || 'Pending'}
                            </span>
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-medium border ${
                                qcLower === 'approved'
                                  ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                                  : qcLower === 'rejected'
                                    ? 'bg-red-500/10 text-red-400 border-red-500/20'
                                    : 'bg-slate-500/10 text-slate-400 border-slate-500/20'
                              }`}
                            >
                              QC: {wo.qc_status || 'Pending'}
                            </span>
                          </div>
                        </td>
                        <td
                          className="py-2 px-4 text-right whitespace-nowrap"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => openWorkOrderDetail(wo)}
                              aria-label={`View work order ${wo.code || wo.wo_number}`}
                              title="View Work Order"
                              className={`p-1.5 rounded-md text-slate-400 hover:text-indigo-400 hover:bg-slate-800 ${FOCUS_RING}`}
                            >
                              <Eye className="w-4 h-4" />
                            </button>
                            <button
                              type="button"
                              onClick={() => openWorkOrderDetail(wo)}
                              aria-label={`Edit work order ${wo.code || wo.wo_number}`}
                              title="Open & Edit WBS"
                              className={`p-1.5 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800 ${FOCUS_RING}`}
                            >
                              <Pencil className="w-4 h-4" />
                            </button>
                            {canManage && (
                              <button
                                type="button"
                                onClick={() =>
                                  onNotify?.(
                                    `Work Order ${wo.code || wo.wo_number} is protected by audit policy; use Status controls inside the Work Order page.`
                                  )
                                }
                                aria-label={`Archive work order ${wo.code || wo.wo_number}`}
                                title="Archive Work Order"
                                className={`p-1.5 rounded-md text-slate-400 hover:text-red-400 hover:bg-red-500/10 ${FOCUS_RING}`}
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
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
      )}

      {/* VIEW 2: KANBAN VIEW */}
      {viewMode === 'kanban' && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {['Pending', 'In Progress', 'Ready for QC', 'Approved'].map((col) => {
            const colWos = filteredWos.filter((w) => {
              const st = (w.status || 'Pending').toLowerCase();
              if (col === 'Pending') return ['pending', 'draft', 'assigned', 'to do'].includes(st);
              if (col === 'In Progress') return st === 'in progress';
              if (col === 'Ready for QC') return st === 'ready for qc';
              return ['approved', 'qc approved', 'done'].includes(st);
            });
            return (
              <div
                key={col}
                className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-3 min-h-[320px]"
              >
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <span className="text-xs font-semibold tracking-tight text-slate-100">{col}</span>
                  <span className="px-2 py-0.5 rounded bg-slate-900 text-indigo-400 text-[11px] font-medium border border-slate-800">
                    {colWos.length}
                  </span>
                </div>
                {colWos.map((wo) => (
                  <div
                    key={wo.id}
                    onClick={() => openWorkOrderDetail(wo)}
                    className="p-3 rounded-lg bg-slate-900 border border-slate-800 hover:border-indigo-500/60 cursor-pointer space-y-1.5 text-xs transition-all duration-200"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-indigo-400">
                        {wo.code || wo.wo_number}
                      </span>
                      <span className="text-[11px] text-blue-400">{wo.work_type || '3D & 2D'}</span>
                    </div>
                    <div className="font-medium text-slate-100 truncate">
                      {wo.room_name || wo.title}
                    </div>
                    <div className="text-[11px] text-slate-400 truncate">
                      Eng: {wo.engineer_name || 'Unassigned'} &middot; QC:{' '}
                      {wo.qc_name || 'Unassigned'}
                    </div>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      )}

      {/* VIEW 3: WORK BREAKDOWN VIEW */}
      {viewMode === 'breakdown' && (
        <div className="space-y-3">
          {filteredWos.map((wo) => (
            <div
              key={wo.id}
              className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-3"
            >
              <div className="flex items-center justify-between">
                <div>
                  <span className="font-mono text-xs font-semibold text-indigo-400">
                    {wo.code || wo.wo_number}
                  </span>{' '}
                  <strong className="text-sm font-semibold text-slate-100">
                    {wo.room_name || wo.title}
                  </strong>{' '}
                  <span className="text-xs text-slate-400">
                    ({wo.work_type || '3D & 2D'} &middot; {wo.product_type || 'Casework'})
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => openWorkOrderDetail(wo)}
                  className={`px-3 py-1.5 rounded-md bg-indigo-500/15 hover:bg-indigo-500/25 text-indigo-300 border border-indigo-500/30 text-xs font-medium inline-flex items-center gap-1.5 ${FOCUS_RING}`}
                >
                  <span>Open Full Page</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2 text-[11px]">
                {(wo.breakdowns || []).map((b) => (
                  <div
                    key={b.id}
                    onClick={() => openWorkOrderDetail(wo)}
                    className="p-2 rounded-md bg-slate-900 border border-slate-800 hover:border-indigo-500/60 cursor-pointer transition-all duration-200"
                  >
                    <div className="font-medium text-slate-100 truncate">{b.task_name}</div>
                    <div className="flex items-center justify-between text-[10px] text-slate-400 mt-1 font-mono">
                      <span>
                        {b.actual_hours.toFixed(1)}/{b.estimated_hours.toFixed(1)}h
                      </span>
                      <span className="text-emerald-400">{b.status}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* VIEW 4: ENGINEERING WORKLOAD & QC QUEUE */}
      {viewMode === 'workload' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-3">
            <div className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
              Engineering Workload Summary
            </div>
            {filteredWos.map((wo) => (
              <div
                key={wo.id}
                onClick={() => openWorkOrderDetail(wo)}
                className="p-3 rounded-md bg-slate-900 border border-slate-800 flex items-center justify-between text-xs cursor-pointer hover:border-indigo-500/60 transition-all duration-200"
              >
                <div>
                  <div className="font-semibold text-slate-100">
                    {wo.engineer_name || 'Unassigned'} &middot; {wo.code || wo.wo_number}
                  </div>
                  <div className="text-[11px] text-slate-400">{wo.room_name || wo.title}</div>
                </div>
                <div className="font-mono text-indigo-400 font-semibold">
                  {(wo.eng_actual_hours ?? 0).toFixed(1)}h /{' '}
                  {(wo.eng_estimated_hours ?? wo.estimated_hours ?? 0).toFixed(1)}h
                </div>
              </div>
            ))}
          </div>

          <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-3">
            <div className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
              QC Inspection Queue
            </div>
            {filteredWos.map((wo) => (
              <div
                key={wo.id}
                onClick={() => openWorkOrderDetail(wo)}
                className="p-3 rounded-md bg-slate-900 border border-slate-800 flex items-center justify-between text-xs cursor-pointer hover:border-emerald-500/60 transition-all duration-200"
              >
                <div>
                  <div className="font-semibold text-slate-100">
                    {wo.qc_name || 'QC Reviewer'} &middot; {wo.code || wo.wo_number}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Eng: {wo.eng_status || wo.status} &middot; QC: {wo.qc_status || 'Pending'}
                  </div>
                </div>
                <div className="font-mono text-emerald-400 font-semibold">
                  {(wo.qc_actual_hours ?? 0).toFixed(1)}h /{' '}
                  {(wo.qc_estimated_hours ?? 0).toFixed(1)}h
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* CREATE WORK ORDER MODAL */}
      <CreateWorkOrderModal
        isOpen={showCreateModal}
        projectId={projectId}
        projectNumber={projectNumber}
        engineers={engineers}
        qcMembers={qcMembers}
        onClose={() => setShowCreateModal(false)}
        onCreated={(created) => {
          void loadWorkOrders();
          openWorkOrderDetail(created);
        }}
        onNotify={onNotify}
      />

      {/* EXCEL IMPORT MODAL */}
      <ImportExcelModal
        isOpen={showImportModal}
        projectId={projectId}
        projectNumber={projectNumber}
        onClose={() => setShowImportModal(false)}
        onImported={() => void loadWorkOrders()}
        onNotify={onNotify}
      />
    </div>
  );
}
