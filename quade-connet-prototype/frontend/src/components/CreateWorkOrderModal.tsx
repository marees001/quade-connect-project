import React, { useEffect, useState } from 'react';
import { X, Zap, Sparkles } from 'lucide-react';
import { workOrderAPI, type WorkOrderRecord } from '../lib/api';

export interface MemberOption {
  id: string;
  name: string;
  email: string;
  role: string;
}

interface CreateWorkOrderModalProps {
  isOpen: boolean;
  projectId: string;
  projectNumber: string;
  engineers: MemberOption[];
  qcMembers: MemberOption[];
  onClose: () => void;
  onCreated: (wo: WorkOrderRecord) => void;
  onNotify?: (msg: string) => void;
}

const PRODUCT_TYPES = [
  'Base & Upper Cabinets',
  'Casework',
  'Wall Panelling',
  'Conference Table',
  'Retail Display',
  'Nurse Station',
  'Reception Desk',
  'Custom Millwork',
];

const WORK_TYPES = ['3D & 2D', '3D', '2D'];

export default function CreateWorkOrderModal({
  isOpen,
  projectId,
  projectNumber,
  engineers,
  qcMembers,
  onClose,
  onCreated,
  onNotify,
}: CreateWorkOrderModalProps) {
  const [roomName, setRoomName] = useState('');
  const [roomNumber, setRoomNumber] = useState('101');
  const [modNumber, setModNumber] = useState('MOD-01');
  const [level, setLevel] = useState('L1');
  const [workType, setWorkType] = useState('3D & 2D');
  const [productType, setProductType] = useState('Reception Desk');
  const [quantity, setQuantity] = useState(1);
  const [isMockup, setIsMockup] = useState(false);

  const [rfiRef, setRfiRef] = useState('');
  const [archPlanRef, setArchPlanRef] = useState('A1.01');
  const [archElevationRef, setArchElevationRef] = useState('A-101');
  const [similarElevationRef, setSimilarElevationRef] = useState('');

  const [assignedEngId, setAssignedEngId] = useState('');
  const [assignedQcId, setAssignedQcId] = useState('');
  const [engPlannedDate, setEngPlannedDate] = useState('');
  const [qcPlannedDate, setQcPlannedDate] = useState('');
  const [priority, setPriority] = useState('MEDIUM');
  const [remarks, setRemarks] = useState('');

  const [estEngHours, setEstEngHours] = useState(10);
  const [estQcHours, setEstQcHours] = useState(3.1);
  const [previewTasksCount, setPreviewTasksCount] = useState(18);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    workOrderAPI
      .previewEstimate({
        product_type: productType,
        quantity,
        work_type: workType,
        is_mockup: isMockup,
        similar_elevation_ref: similarElevationRef || undefined,
      })
      .then((res) => {
        setEstEngHours(res.eng_estimated_hours);
        setEstQcHours(res.qc_estimated_hours);
        setPreviewTasksCount(res.breakdowns.length);
      })
      .catch(() => {
        // Keep last preview if offline
      });
  }, [isOpen, productType, quantity, workType, isMockup, similarElevationRef]);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!roomName.trim()) {
      onNotify?.('Room Name is required.');
      return;
    }
    setSaving(true);
    try {
      const created = await workOrderAPI.createManual(projectId, {
        room_name: roomName.trim(),
        room_number: roomNumber.trim(),
        mod_number: modNumber.trim(),
        level: level.trim() || 'L1',
        work_type: workType,
        product_type: productType,
        elevation_count: quantity,
        quantity,
        is_mockup: isMockup,
        rfi_ref: rfiRef.trim() || undefined,
        arch_plan_ref: archPlanRef.trim() || undefined,
        arch_elevation_ref: archElevationRef.trim() || undefined,
        similar_elevation_ref: similarElevationRef.trim() || undefined,
        sheet_id: archElevationRef.trim() || 'A-101',
        assigned_engineer_id: assignedEngId || null,
        assigned_2d_engineer_id: assignedEngId || null,
        assigned_qc_id: assignedQcId || null,
        engineer_id: assignedEngId || null,
        qc_id: assignedQcId || null,
        eng_planned_date: engPlannedDate || undefined,
        qc_planned_date: qcPlannedDate || undefined,
        eng_estimated_hours: estEngHours,
        qc_estimated_hours: estQcHours,
        priority,
        remarks: remarks.trim() || undefined,
      });
      setRoomName('');
      setRfiRef('');
      setRemarks('');
      onNotify?.(
        `Created WBS Work Order ${created.code || created.wo_number} with ${
          created.breakdowns?.length || previewTasksCount
        } micro-tasks.`
      );
      onCreated(created);
      onClose();
    } catch (err: any) {
      onNotify?.(err?.message || 'Failed to create work order.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-[#141520] border border-[#2d2f45] rounded-2xl max-w-3xl w-full shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
        {/* Header */}
        <div className="px-6 py-4 bg-[#101116] border-b border-[#25273a] flex items-center justify-between">
          <div>
            <h3 className="text-base font-bold text-white flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-[#a98ae8]" />
              <span>Create Work Order &middot; {projectNumber}</span>
            </h3>
            <p className="text-xs text-[#8c8d9e] mt-0.5">
              Auto-calculates Millwork WBS micro-tasks, Engineering hours, and QC hours.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-[#8c8d9e] hover:text-white hover:bg-[#1e1f30] transition"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Form Body — Clean 2-Column Grid */}
        <form onSubmit={(e) => void handleSubmit(e)} className="p-6 overflow-y-auto space-y-5 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* LEFT COLUMN: Room Name, Work Type, Product Type, Assignments */}
            <div className="space-y-4">
              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] uppercase tracking-wider mb-1.5">
                  Room Name *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g., Main Lobby Reception"
                  value={roomName}
                  onChange={(e) => setRoomName(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] focus:border-[#a98ae8] focus:outline-none rounded-lg px-3 py-2 text-white transition"
                />
              </div>

              <div className="grid grid-cols-3 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Room #
                  </label>
                  <input
                    type="text"
                    value={roomNumber}
                    onChange={(e) => setRoomNumber(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2.5 py-2 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    MOD #
                  </label>
                  <input
                    type="text"
                    value={modNumber}
                    onChange={(e) => setModNumber(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2.5 py-2 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Level
                  </label>
                  <input
                    type="text"
                    value={level}
                    onChange={(e) => setLevel(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2.5 py-2 text-white font-mono"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] uppercase tracking-wider mb-1.5">
                  Work Type
                </label>
                <select
                  value={workType}
                  onChange={(e) => setWorkType(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] focus:border-[#a98ae8] focus:outline-none rounded-lg px-3 py-2 text-white"
                >
                  {WORK_TYPES.map((wt) => (
                    <option key={wt} value={wt}>
                      {wt} Work
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] uppercase tracking-wider mb-1.5">
                  Product Type (Type I–V)
                </label>
                <select
                  value={productType}
                  onChange={(e) => setProductType(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] focus:border-[#a98ae8] focus:outline-none rounded-lg px-3 py-2 text-white"
                >
                  {PRODUCT_TYPES.map((pt) => (
                    <option key={pt} value={pt}>
                      {pt}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Assigned Engineer
                  </label>
                  <select
                    value={assignedEngId}
                    onChange={(e) => setAssignedEngId(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2.5 py-2 text-white"
                  >
                    <option value="">Unassigned</option>
                    {engineers.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Assigned QC
                  </label>
                  <select
                    value={assignedQcId}
                    onChange={(e) => setAssignedQcId(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2.5 py-2 text-white"
                  >
                    <option value="">Unassigned</option>
                    {qcMembers.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            {/* RIGHT COLUMN: Quantity, Mockup Toggle, RFI/Arch Refs, Dates */}
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 items-end">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] uppercase tracking-wider mb-1.5">
                    Quantity / Elevations
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={quantity}
                    onChange={(e) => setQuantity(Math.max(1, parseInt(e.target.value, 10) || 1))}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] focus:border-[#a98ae8] focus:outline-none rounded-lg px-3 py-2 text-white font-mono"
                  />
                </div>

                {/* Mockup Toggle Switch */}
                <div className="flex items-center justify-between bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2">
                  <div>
                    <div className="font-semibold text-white">Mockup</div>
                    <div className="text-[10px] text-[#f0b45a]">+35% Eng / +25% QC</div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={isMockup}
                    onClick={() => setIsMockup((v) => !v)}
                    className={`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full transition-colors duration-200 ${
                      isMockup ? 'bg-[#f0b45a]' : 'bg-[#2a2c40]'
                    }`}
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition duration-200 mt-0.5 ${
                        isMockup ? 'translate-x-4.5' : 'translate-x-0.5'
                      }`}
                    />
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    RFI Reference
                  </label>
                  <input
                    type="text"
                    placeholder="e.g., RFI-014"
                    value={rfiRef}
                    onChange={(e) => setRfiRef(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Arch Plan Ref
                  </label>
                  <input
                    type="text"
                    placeholder="A1.01"
                    value={archPlanRef}
                    onChange={(e) => setArchPlanRef(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white font-mono"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Arch Elevation / Sheet
                  </label>
                  <input
                    type="text"
                    placeholder="A-101"
                    value={archElevationRef}
                    onChange={(e) => setArchElevationRef(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Similar Elevation Ref
                  </label>
                  <input
                    type="text"
                    placeholder="Optional (-30%)"
                    value={similarElevationRef}
                    onChange={(e) => setSimilarElevationRef(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white font-mono"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Eng Due Date
                  </label>
                  <input
                    type="date"
                    value={engPlannedDate}
                    onChange={(e) => setEngPlannedDate(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    QC Due Date
                  </label>
                  <input
                    type="date"
                    value={qcPlannedDate}
                    onChange={(e) => setQcPlannedDate(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Priority
                  </label>
                  <select
                    value={priority}
                    onChange={(e) => setPriority(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-2 py-2 text-white"
                  >
                    <option value="LOW">Low</option>
                    <option value="MEDIUM">Medium</option>
                    <option value="HIGH">High</option>
                    <option value="CRITICAL">Critical</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Engineering Remarks
                </label>
                <input
                  type="text"
                  placeholder="Veneer finish, hardware notes, or special instructions..."
                  value={remarks}
                  onChange={(e) => setRemarks(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                />
              </div>
            </div>
          </div>

          {/* BOTTOM: Distinct Live Estimation Preview Highlight Box */}
          <div className="rounded-xl bg-gradient-to-r from-[#0e2a2f] via-[#102926] to-[#132238] border border-[#36c9c0]/40 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-[#36c9c0]/15 border border-[#36c9c0]/40 flex items-center justify-center shrink-0">
                <Zap className="w-4 h-4 text-[#36c9c0]" />
              </div>
              <div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#36c9c0]">
                  Live Estimation Preview
                </div>
                <div className="text-sm font-extrabold text-white mt-0.5">
                  ⚡ Estimated: <span className="text-[#a98ae8]">{estEngHours.toFixed(1)} Eng Hours</span>{' '}
                  / <span className="text-[#36c9c0]">{estQcHours.toFixed(1)} QC Hours</span>
                </div>
              </div>
            </div>
            <div className="text-right font-mono text-[11px] text-[#a5a3b2]">
              <div className="text-white font-bold">{previewTasksCount} WBS Micro-Tasks</div>
              <div>Total: {(estEngHours + estQcHours).toFixed(1)} hrs</div>
            </div>
          </div>

          {/* Footer Buttons: Right-aligned & nicely spaced */}
          <div className="flex items-center justify-end gap-3 pt-2 border-t border-[#25273a]">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] text-[#a5a3b2] hover:text-white font-semibold transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-5 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold transition shadow-lg shadow-[#a98ae8]/20 disabled:opacity-50"
            >
              {saving ? 'Creating...' : 'Create Work Order'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
