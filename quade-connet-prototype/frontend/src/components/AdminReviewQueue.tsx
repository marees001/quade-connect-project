import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Box,
  CheckCircle2,
  ClipboardCheck,
  ExternalLink,
  Eye,
  FileText,
  Grid,
  HelpCircle,
  Loader2,
  MapPin,
  Plus,
  RefreshCw,
  Send,
  User,
  X,
  XCircle,
} from 'lucide-react';
import {
  clientPortalAPI,
  phase3IntakeAPI,
  type Phase3ReviewQueueFile,
  type Phase3ReviewQueueItem,
} from '../lib/api';

interface AdminReviewQueueProps {
  onActionSuccess?: (message: string) => void;
}

export const AdminReviewQueue: React.FC<AdminReviewQueueProps> = ({ onActionSuccess }) => {
  const queryClient = useQueryClient();

  const {
    data: queue = [],
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery<Phase3ReviewQueueItem[]>({
    queryKey: ['phase3AdminReviewQueue'],
    queryFn: () => phase3IntakeAPI.getAdminReviewQueue(),
    staleTime: 15000,
  });

  // Review Modal state
  const [selectedProject, setSelectedProject] = useState<Phase3ReviewQueueItem | null>(null);
  const [activeFile, setActiveFile] = useState<Phase3ReviewQueueFile | null>(null);
  const [approvalNotes, setApprovalNotes] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Reject Sub-Modal state
  const [isRejectModalOpen, setIsRejectModalOpen] = useState(false);
  const [rejectionReason, setRejectionReason] = useState('');

  // Project Scope & Operations Review Drawer (Assign Rooms, Blocks, Raise RFI, Complete Project)
  const [activeModalTab, setActiveModalTab] = useState<'files' | 'scope'>('files');
  const [roomName, setRoomName] = useState('');
  const [roomNumber, setRoomNumber] = useState('');
  const [roomLevel, setRoomLevel] = useState('Level 01');
  const [roomElevations, setRoomElevations] = useState(2);

  const [blockArchRef, setBlockArchRef] = useState('');
  const [blockMod, setBlockMod] = useState('');
  const [blockQty, setBlockQty] = useState(4);

  const [rfiRoomElev, setRfiRoomElev] = useState('');
  const [rfiQuestion, setRfiQuestion] = useState('');

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
    onActionSuccess?.(msg);
  };

  const openReviewModal = (item: Phase3ReviewQueueItem) => {
    setSelectedProject(item);
    setActiveFile(item.files?.[0] || null);
    setApprovalNotes('');
    setRejectionReason('');
    setIsRejectModalOpen(false);
    setActionError(null);
    setActiveModalTab('files');
  };

  const closeReviewModal = () => {
    setSelectedProject(null);
    setActiveFile(null);
    setIsRejectModalOpen(false);
    setRejectionReason('');
    setActionError(null);
  };

  const refreshQueue = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['phase3AdminReviewQueue'] }),
      queryClient.invalidateQueries({ queryKey: ['adminPendingReviews'] }),
      queryClient.invalidateQueries({ queryKey: ['adminProjects'] }),
      queryClient.invalidateQueries({ queryKey: ['adminDashboard'] }),
    ]);
  };

  const handleApproveProject = async () => {
    if (!selectedProject) return;
    setIsSubmitting(true);
    setActionError(null);
    try {
      await phase3IntakeAPI.approveProject(
        selectedProject.id,
        approvalNotes.trim() || 'All mandatory S3 intake documents verified and approved.'
      );
      await refreshQueue();
      notify(`Approved project "${selectedProject.name}" (${selectedProject.project_number}).`);
      closeReviewModal();
    } catch (err: any) {
      setActionError(err?.message || 'Failed to approve project.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleConfirmRejectProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProject) return;
    if (!rejectionReason.trim()) {
      setActionError('A rejection reason is required.');
      return;
    }
    setIsSubmitting(true);
    setActionError(null);
    try {
      await phase3IntakeAPI.rejectProject(selectedProject.id, rejectionReason.trim());
      await refreshQueue();
      notify(`Rejected project "${selectedProject.name}". Client has been notified.`);
      closeReviewModal();
    } catch (err: any) {
      setActionError(err?.message || 'Failed to reject project.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAddRoom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProject || !roomName.trim() || !roomNumber.trim()) return;
    setIsSubmitting(true);
    try {
      await clientPortalAPI.createRoom(selectedProject.id, {
        room_name: roomName.trim(),
        room_number: roomNumber.trim(),
        level: roomLevel.trim() || 'Level 01',
        elevation_count: Number(roomElevations) || 1,
      });
      setRoomName('');
      setRoomNumber('');
      notify(`Added Room ${roomNumber} (${roomName}) to ${selectedProject.name}.`);
    } catch (err: any) {
      setActionError(err?.message || 'Failed to add room.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAddBlock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProject || !blockArchRef.trim() || !blockMod.trim()) return;
    setIsSubmitting(true);
    try {
      await clientPortalAPI.createBlock(selectedProject.id, {
        arch_ref_name: blockArchRef.trim(),
        mod: blockMod.trim(),
        quantity: Number(blockQty) || 1,
      });
      setBlockArchRef('');
      setBlockMod('');
      notify(`Added Block ${blockMod} to ${selectedProject.name}.`);
    } catch (err: any) {
      setActionError(err?.message || 'Failed to add block.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRaiseRFI = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProject || !rfiRoomElev.trim() || !rfiQuestion.trim()) return;
    setIsSubmitting(true);
    try {
      await clientPortalAPI.createRFI(selectedProject.id, {
        affected_room_elevation: rfiRoomElev.trim(),
        remark: rfiQuestion.trim(),
        client_action_required: true,
      });
      setRfiRoomElev('');
      setRfiQuestion('');
      notify(`Raised RFI clarification request to client for ${selectedProject.name}.`);
    } catch (err: any) {
      setActionError(err?.message || 'Failed to raise RFI.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleNotifyClientCompleted = async () => {
    if (!selectedProject) return;
    setIsSubmitting(true);
    try {
      await phase3IntakeAPI.completeProjectForClientVerification(
        selectedProject.id,
        'Operations review, rooms, blocks, and QC submittals completed. Ready for client verification.'
      );
      await refreshQueue();
      notify(`Notified client that "${selectedProject.name}" is complete and ready for verification.`);
    } catch (err: any) {
      setActionError(err?.message || 'Failed to send completion notification.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      {toast && (
        <div className="p-3 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{toast}</span>
          </div>
          <button type="button" onClick={() => setToast(null)} className="text-slate-400 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Queue Data Table Card */}
      <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <ClipboardCheck className="w-4 h-4 text-indigo-400" />
              <span>Client Project Review Queue</span>
              <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-400 border border-amber-500/30 text-xs font-medium">
                {queue.length} Pending_Review
              </span>
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Inspect presigned S3 intake packages (Arch PDF, CAD, PMWB, CTA), approve or reject submissions, and manage project rooms, blocks, and RFIs.
            </p>
          </div>
          <button
            type="button"
            onClick={() => refetch()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-slate-700 text-xs text-slate-300 hover:bg-slate-800 transition-colors self-start"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh Queue</span>
          </button>
        </div>

        {isError && (
          <div className="p-3 rounded-md bg-red-500/10 border border-red-500/30 text-red-400 text-xs">
            Failed to load Review Queue: {(error as Error)?.message || 'Unknown error'}
          </div>
        )}

        {isLoading ? (
          <div className="space-y-2 animate-pulse">
            {Array.from({ length: 3 }).map((_, idx) => (
              <div key={idx} className="h-10 bg-slate-800/60 rounded-md" />
            ))}
          </div>
        ) : queue.length === 0 ? (
          <div className="p-6 text-center border border-dashed border-slate-800 rounded-lg text-xs text-slate-400">
            No client projects are currently in <span className="text-amber-400 font-mono">Pending_Review</span>.
          </div>
        ) : (
          <div className="overflow-x-auto border border-slate-800 rounded-lg">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/70 text-slate-400 uppercase border-b border-slate-800">
                <tr>
                  <th className="p-3">Project Name</th>
                  <th className="p-3">Client</th>
                  <th className="p-3">Submitted Date</th>
                  <th className="p-3">File Count</th>
                  <th className="p-3">Status</th>
                  <th className="p-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {queue.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-800/40 transition-colors">
                    <td className="p-3">
                      <div className="font-medium text-white">{item.name}</div>
                      <div className="text-[11px] text-indigo-400 font-mono">
                        {item.project_number} {item.site_location ? `• ${item.site_location}` : ''}
                      </div>
                    </td>
                    <td className="p-3 text-slate-300">
                      <div className="font-medium">{item.client_name}</div>
                      {item.client_email && <div className="text-[11px] text-slate-500">{item.client_email}</div>}
                    </td>
                    <td className="p-3 text-slate-400">
                      {item.submitted_at ? new Date(item.submitted_at).toLocaleDateString() : 'Today'}
                    </td>
                    <td className="p-3">
                      <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-mono text-[11px]">
                        {item.file_count} files
                      </span>
                    </td>
                    <td className="p-3">
                      <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-400 border border-amber-500/30 text-[11px] font-medium">
                        {item.status || 'Pending_Review'}
                      </span>
                    </td>
                    <td className="p-3 text-right">
                      <button
                        type="button"
                        onClick={() => openReviewModal(item)}
                        className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 transition-colors"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        <span>Review</span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Review Modal */}
      {selectedProject && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
          <div className="bg-[#141520] border border-slate-800 rounded-lg w-full max-w-5xl max-h-[90vh] flex flex-col overflow-hidden shadow-sm">
            {/* Modal Header */}
            <div className="px-4 py-3 border-b border-slate-800 bg-[#0b0d14] flex items-center justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono text-indigo-400">{selectedProject.project_number}</span>
                  <h3 className="text-sm font-semibold text-white">{selectedProject.name}</h3>
                  <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-400 border border-amber-500/30 text-[11px]">
                    Pending_Review
                  </span>
                </div>
                <div className="text-xs text-slate-400 mt-0.5 flex items-center gap-3">
                  <span className="inline-flex items-center gap-1">
                    <User className="w-3.5 h-3.5 text-slate-500" />
                    {selectedProject.client_name}
                  </span>
                  {selectedProject.site_location && (
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="w-3.5 h-3.5 text-slate-500" />
                      {selectedProject.site_location}
                    </span>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setActiveModalTab('files')}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                    activeModalTab === 'files'
                      ? 'bg-indigo-600 text-white'
                      : 'bg-slate-800 text-slate-300 hover:text-white'
                  }`}
                >
                  S3 Intake Files ({selectedProject.files.length})
                </button>
                <button
                  type="button"
                  onClick={() => setActiveModalTab('scope')}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                    activeModalTab === 'scope'
                      ? 'bg-indigo-600 text-white'
                      : 'bg-slate-800 text-slate-300 hover:text-white'
                  }`}
                >
                  Rooms, Blocks &amp; RFI Operations
                </button>
                <button
                  type="button"
                  onClick={closeReviewModal}
                  className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-slate-800"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {actionError && (
              <div className="mx-4 mt-3 p-3 rounded-md bg-red-500/10 border border-red-500/30 text-red-400 text-xs flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{actionError}</span>
              </div>
            )}

            {/* Modal Content */}
            {activeModalTab === 'files' ? (
              <div className="flex-1 overflow-y-auto p-4 grid grid-cols-1 lg:grid-cols-12 gap-4">
                {/* Left Column: Project Details + Uploaded Files List */}
                <div className="lg:col-span-5 space-y-4">
                  <div className="p-3 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-2 text-xs">
                    <div className="font-semibold text-white">Project Scope Summary</div>
                    <p className="text-slate-300 leading-relaxed">
                      {selectedProject.description || 'No additional scope description provided.'}
                    </p>
                  </div>

                  <div className="p-3 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-2">
                    <div className="text-xs font-semibold text-white">
                      Uploaded S3 Documents ({selectedProject.files.length})
                    </div>
                    {selectedProject.files.length === 0 ? (
                      <p className="text-xs text-slate-500">No files attached to this project.</p>
                    ) : (
                      <div className="space-y-1.5">
                        {selectedProject.files.map((file) => {
                          const isSelected = activeFile?.id === file.id;
                          return (
                            <div
                              key={file.id}
                              onClick={() => setActiveFile(file)}
                              className={`p-2.5 rounded-md border cursor-pointer transition-colors flex items-center justify-between ${
                                isSelected
                                  ? 'bg-indigo-600/15 border-indigo-500 text-white'
                                  : 'bg-[#141520] border-slate-800 text-slate-300 hover:border-slate-700'
                              }`}
                            >
                              <div className="min-w-0 pr-2">
                                <div className="text-xs font-medium truncate flex items-center gap-1.5">
                                  <FileText className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
                                  <span>{file.file_name}</span>
                                </div>
                                <div className="text-[10px] text-slate-400 mt-0.5 font-mono truncate">
                                  {file.file_type} • {file.s3_key}
                                </div>
                              </div>
                              {file.download_url && (
                                <a
                                  href={file.download_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  onClick={(e) => e.stopPropagation()}
                                  className="p-1 rounded hover:bg-slate-800 text-indigo-400 shrink-0"
                                  title="Open presigned S3 download URL in new tab"
                                >
                                  <ExternalLink className="w-3.5 h-3.5" />
                                </a>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  <div className="p-3 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-2">
                    <label className="block text-xs font-medium text-slate-300">
                      Reviewer Notes (Optional for Approval)
                    </label>
                    <textarea
                      rows={2}
                      value={approvalNotes}
                      onChange={(e) => setApprovalNotes(e.target.value)}
                      placeholder="Add engineering intake verification notes..."
                      className="w-full bg-[#141520] border border-slate-800 rounded-md p-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                {/* Right Column: Presigned S3 Document Preview Iframe */}
                <div className="lg:col-span-7 bg-[#0b0d14] border border-slate-800 rounded-lg flex flex-col overflow-hidden min-h-[360px]">
                  <div className="px-3 py-2 border-b border-slate-800 flex items-center justify-between text-xs">
                    <span className="font-medium text-white truncate">
                      {activeFile ? `Preview: ${activeFile.file_name} (${activeFile.file_type})` : 'Select a file to preview'}
                    </span>
                    {activeFile?.download_url && (
                      <a
                        href={activeFile.download_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-indigo-400 hover:text-indigo-300 inline-flex items-center gap-1 text-[11px]"
                      >
                        <span>Presigned S3 Link (5m)</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                  {activeFile?.download_url ? (
                    <iframe
                      title={`S3 Preview ${activeFile.file_name}`}
                      src={activeFile.download_url}
                      className="w-full flex-1 bg-slate-950 border-0 min-h-[320px]"
                    />
                  ) : (
                    <div className="flex-1 flex items-center justify-center text-xs text-slate-500 p-6">
                      Select an uploaded file on the left to inspect its presigned S3 document stream.
                    </div>
                  )}
                </div>
              </div>
            ) : (
              /* Operations Tab: Assign Rooms, Blocks, Raise RFI, Notify Client Project Completed */
              <div className="flex-1 overflow-y-auto p-4 grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
                {/* 1. Assign Room & Elevations */}
                <form onSubmit={handleAddRoom} className="p-4 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-3">
                  <div className="font-semibold text-white flex items-center gap-1.5">
                    <Grid className="w-4 h-4 text-indigo-400" />
                    <span>Assign Project Room &amp; Elevations</span>
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Room Number *</label>
                    <input
                      type="text"
                      required
                      value={roomNumber}
                      onChange={(e) => setRoomNumber(e.target.value)}
                      placeholder="e.g., RM-201"
                      className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Room Name *</label>
                    <input
                      type="text"
                      required
                      value={roomName}
                      onChange={(e) => setRoomName(e.target.value)}
                      placeholder="e.g., Main Reception Lobby"
                      className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="block text-slate-400 mb-1">Level</label>
                      <input
                        type="text"
                        value={roomLevel}
                        onChange={(e) => setRoomLevel(e.target.value)}
                        className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                      />
                    </div>
                    <div>
                      <label className="block text-slate-400 mb-1">Elevations</label>
                      <input
                        type="number"
                        min={1}
                        value={roomElevations}
                        onChange={(e) => setRoomElevations(Number(e.target.value))}
                        className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                      />
                    </div>
                  </div>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="w-full bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md inline-flex items-center justify-center gap-1.5"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Room to Project</span>
                  </button>
                </form>

                {/* 2. Assign Millwork Block */}
                <form onSubmit={handleAddBlock} className="p-4 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-3">
                  <div className="font-semibold text-white flex items-center gap-1.5">
                    <Box className="w-4 h-4 text-emerald-400" />
                    <span>Assign Millwork Block</span>
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Module Code (MOD) *</label>
                    <input
                      type="text"
                      required
                      value={blockMod}
                      onChange={(e) => setBlockMod(e.target.value)}
                      placeholder="e.g., MOD-101"
                      className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Architectural Drawing Reference *</label>
                    <input
                      type="text"
                      required
                      value={blockArchRef}
                      onChange={(e) => setBlockArchRef(e.target.value)}
                      placeholder="e.g., DWG-201.01 Walnut Credenza"
                      className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Quantity</label>
                    <input
                      type="number"
                      min={1}
                      value={blockQty}
                      onChange={(e) => setBlockQty(Number(e.target.value))}
                      className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="w-full bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md inline-flex items-center justify-center gap-1.5"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Block to Project</span>
                  </button>
                </form>

                {/* 3. Raise RFI Clarification to Client & Complete Project */}
                <div className="space-y-3">
                  <form onSubmit={handleRaiseRFI} className="p-4 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-2.5">
                    <div className="font-semibold text-white flex items-center gap-1.5">
                      <HelpCircle className="w-4 h-4 text-amber-400" />
                      <span>Request Client RFI Clarification</span>
                    </div>
                    <input
                      type="text"
                      required
                      value={rfiRoomElev}
                      onChange={(e) => setRfiRoomElev(e.target.value)}
                      placeholder="Affected Room / Elevation (e.g., RM-201 / EL-01)"
                      className="w-full bg-[#141520] border border-slate-800 rounded-md px-2.5 py-1.5 text-white"
                    />
                    <textarea
                      rows={2}
                      required
                      value={rfiQuestion}
                      onChange={(e) => setRfiQuestion(e.target.value)}
                      placeholder="Ask client to clarify dimensions, veneer grain, or hardware..."
                      className="w-full bg-[#141520] border border-slate-800 rounded-md p-2 text-white"
                    />
                    <button
                      type="submit"
                      disabled={isSubmitting}
                      className="w-full bg-amber-600 hover:bg-amber-500 text-white font-medium px-4 py-2 rounded-md inline-flex items-center justify-center gap-1.5"
                    >
                      <Send className="w-3.5 h-3.5" />
                      <span>Send RFI to Client</span>
                    </button>
                  </form>

                  <div className="p-4 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-2">
                    <div className="font-semibold text-white">Operations Completion Sign-Off</div>
                    <p className="text-[11px] text-slate-400">
                      Notify the client that project operations review is complete and ready for client verification.
                    </p>
                    <button
                      type="button"
                      disabled={isSubmitting}
                      onClick={handleNotifyClientCompleted}
                      className="w-full bg-emerald-600 hover:bg-emerald-500 text-white font-medium px-4 py-2 rounded-md inline-flex items-center justify-center gap-1.5"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>Notify Client — Project Completed</span>
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Modal Footer: Prominent Approve & Reject Buttons */}
            <div className="px-4 py-3 border-t border-slate-800 bg-[#0b0d14] flex items-center justify-between">
              <button
                type="button"
                onClick={closeReviewModal}
                className="px-4 py-2 rounded-md border border-slate-700 text-xs text-slate-300 hover:bg-slate-800"
              >
                Close
              </button>

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => setIsRejectModalOpen(true)}
                  className="bg-red-600 hover:bg-red-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors"
                >
                  <XCircle className="w-4 h-4" />
                  <span>Reject Project</span>
                </button>

                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={handleApproveProject}
                  className="bg-emerald-600 hover:bg-emerald-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors"
                >
                  {isSubmitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
                  <span>Approve Project</span>
                </button>
              </div>
            </div>
          </div>

          {/* Reject Project Reason Sub-Modal */}
          {isRejectModalOpen && (
            <div className="fixed inset-0 z-60 flex items-center justify-center bg-black/75 p-4">
              <form
                onSubmit={handleConfirmRejectProject}
                className="bg-[#141520] border border-red-500/40 rounded-lg w-full max-w-md p-4 space-y-4 shadow-sm"
              >
                <div className="flex items-center justify-between">
                  <h4 className="text-sm font-semibold text-white flex items-center gap-1.5">
                    <XCircle className="w-4 h-4 text-red-400" />
                    <span>Reject Project Submission</span>
                  </h4>
                  <button
                    type="button"
                    onClick={() => setIsRejectModalOpen(false)}
                    className="text-slate-400 hover:text-white"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <p className="text-xs text-slate-400">
                  Provide a mandatory rejection reason for <span className="text-white font-medium">{selectedProject.name}</span>. This reason will be sent to the client.
                </p>

                <textarea
                  rows={3}
                  required
                  value={rejectionReason}
                  onChange={(e) => setRejectionReason(e.target.value)}
                  placeholder="e.g., Missing signed CTA compliance attachment or incomplete PMWB room schedule..."
                  className="w-full bg-[#0b0d14] border border-slate-800 rounded-md p-2.5 text-xs text-white focus:outline-none focus:border-red-500"
                />

                <div className="flex items-center justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setIsRejectModalOpen(false)}
                    className="px-3 py-1.5 rounded-md border border-slate-700 text-xs text-slate-300 hover:bg-slate-800"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting || !rejectionReason.trim()}
                    className="bg-red-600 hover:bg-red-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 disabled:opacity-50"
                  >
                    {isSubmitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                    <span>Confirm Rejection</span>
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
export default AdminReviewQueue;
