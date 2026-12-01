import React, { useState, useEffect } from 'react';
import { X, Users, AlertCircle, CheckCircle2, UserPlus } from 'lucide-react';
import {
  reviewWorkflowAPI,
  type AssignableUser,
} from '../lib/api';

interface AssignTeamModalProps {
  projectId: string;
  projectNumber?: string;
  projectName?: string;
  isOpen: boolean;
  onClose: () => void;
  onAssigned: (assignedCount: number) => void;
  onOpenTeamManagement?: () => void;
}

export default function AssignTeamModal({
  projectId,
  projectNumber,
  projectName,
  isOpen,
  onClose,
  onAssigned,
  onOpenTeamManagement,
}: AssignTeamModalProps) {
  const [availableMembers, setAvailableMembers] = useState<AssignableUser[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [pmId, setPmId] = useState<string>('');
  const [engineerIds, setEngineerIds] = useState<string[]>([]);
  const [qcIds, setQcIds] = useState<string[]>([]);
  const [fieldIds, setFieldIds] = useState<string[]>([]);

  useEffect(() => {
    if (!isOpen || !projectId) return;
    setLoading(true);
    setError(null);
    Promise.all([
      reviewWorkflowAPI.getAvailableMembers(projectId),
      reviewWorkflowAPI.getTeam(projectId).catch(() => null),
    ])
      .then(([members, currentTeam]) => {
        setAvailableMembers(members);
        if (currentTeam && currentTeam.members.length > 0) {
          const existingPm =
            currentTeam.manager_id ||
            currentTeam.members.find((m) => m.project_role === 'MANAGER')?.user_id ||
            '';
          setPmId(existingPm);
          setEngineerIds(
            currentTeam.members
              .filter((m) => m.project_role === 'ENGINEER')
              .map((m) => m.user_id)
          );
          setQcIds(
            currentTeam.members
              .filter((m) => m.project_role === 'QC')
              .map((m) => m.user_id)
          );
          setFieldIds(
            currentTeam.members
              .filter((m) => m.project_role === 'FIELD')
              .map((m) => m.user_id)
          );
        } else {
          const defaultPm = members.find((m) => m.role === 'pm')?.id || '';
          setPmId(defaultPm);
          setEngineerIds([]);
          setQcIds([]);
          setFieldIds([]);
        }
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'Failed to load available members.');
      })
      .finally(() => {
        setLoading(false);
      });
  }, [isOpen, projectId]);

  if (!isOpen) return null;

  const pmCandidates = availableMembers.filter((m) => m.role === 'pm');
  const engineerCandidates = availableMembers.filter((m) => m.role === 'engineer');
  const qcCandidates = availableMembers.filter((m) => m.role === 'qc');
  const fieldCandidates = availableMembers.filter((m) => m.role === 'field');

  const toggleSelection = (
    uid: string,
    selected: string[],
    setSelected: React.Dispatch<React.SetStateAction<string[]>>
  ) => {
    if (selected.includes(uid)) {
      setSelected(selected.filter((id) => id !== uid));
    } else {
      setSelected([...selected, uid]);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!pmId) {
      setError('Project Manager (PM) is required.');
      return;
    }
    if (engineerIds.length === 0) {
      setError('Please select at least 1 Engineer.');
      return;
    }
    if (qcIds.length === 0) {
      setError('Please select at least 1 QC Reviewer.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await reviewWorkflowAPI.assignMembers(projectId, {
        pm_id: pmId,
        engineer_ids: engineerIds,
        qc_ids: qcIds,
        field_ids: fieldIds,
      });
      onAssigned(res.assigned_count);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to assign team members.');
    } finally {
      setSubmitting(false);
    }
  };

  const renderMultiSelectGroup = (
    title: string,
    required: boolean,
    candidates: AssignableUser[],
    selected: string[],
    setSelected: React.Dispatch<React.SetStateAction<string[]>>,
    emptyHint: string
  ) => (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <label className="text-xs font-bold text-[#f3f2f7]">
          {title}{' '}
          {required ? (
            <span className="text-red-400 text-[10px]">*Required (&ge;1)</span>
          ) : (
            <span className="text-[#8c8d9e] text-[10px]">(Optional)</span>
          )}
        </label>
        <span className="text-[10px] font-mono text-[#a98ae8]">{selected.length} selected</span>
      </div>
      {candidates.length === 0 ? (
        <div className="p-2.5 rounded-[8px] bg-[#0d0e15] border border-[#25273a] text-[11px] text-[#8c8d9e]">
          {emptyHint}
        </div>
      ) : (
        <div className="max-h-32 overflow-y-auto rounded-[8px] bg-[#0d0e15] border border-[#25273a] divide-y divide-[#1e1f2e]">
          {candidates.map((u) => {
            const checked = selected.includes(u.id);
            return (
              <label
                key={u.id}
                className={`flex items-center justify-between px-3 py-2 text-xs cursor-pointer transition ${
                  checked ? 'bg-[#302044]/60 text-white' : 'text-[#a5a3b2] hover:bg-[#181926]'
                }`}
              >
                <div className="flex items-center gap-2.5">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleSelection(u.id, selected, setSelected)}
                    className="rounded border-[#343440] text-[#a98ae8] focus:ring-0"
                  />
                  <div>
                    <div className="font-semibold text-white">{u.name}</div>
                    <div className="text-[10px] text-[#8c8d9e]">{u.email}</div>
                  </div>
                </div>
                <span className="px-2 py-0.5 rounded bg-[#181820] text-[#a98ae8] font-mono text-[10px] uppercase">
                  {u.role}
                </span>
              </label>
            );
          })}
        </div>
      )}
    </div>
  );

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-[#141520] border border-[#a98ae8]/40 rounded-[14px] w-full max-w-lg shadow-2xl overflow-hidden">
        <div className="px-6 py-4 bg-[#181825] border-b border-[#25273a] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-[8px] bg-[#302044] border border-[#a98ae8]/40 flex items-center justify-center text-[#a98ae8]">
              <Users className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-white">Assign Build Team (Stage 6)</h3>
              <p className="text-[11px] text-[#8c8d9e]">
                {projectNumber ? `${projectNumber} · ` : ''}
                {projectName || 'Approved Project'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-[#8c8d9e] hover:text-white transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="p-6 space-y-4">
          {error && (
            <div className="p-3 rounded-[8px] bg-red-500/10 border border-red-500/30 text-red-300 text-xs flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <div className="py-8 text-center text-xs text-[#8c8d9e]">
              Loading available team members...
            </div>
          ) : (
            <>
              {/* PM Dropdown */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-bold text-[#f3f2f7]">
                    Project Manager (PM) <span className="text-red-400 text-[10px]">*Required</span>
                  </label>
                  {onOpenTeamManagement && (
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        onOpenTeamManagement();
                      }}
                      className="text-[11px] text-[#a98ae8] hover:underline flex items-center gap-1"
                    >
                      <UserPlus className="w-3 h-3" />
                      <span>+ Add Employees</span>
                    </button>
                  )}
                </div>
                <select
                  value={pmId}
                  onChange={(e) => setPmId(e.target.value)}
                  className="w-full bg-[#0d0e15] border border-[#25273a] rounded-[8px] px-3 py-2 text-xs text-white focus:outline-none focus:border-[#a98ae8]"
                >
                  <option value="">-- Select Project Manager (PM) --</option>
                  {pmCandidates.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.email})
                    </option>
                  ))}
                </select>
                {pmCandidates.length === 0 && (
                  <p className="text-[11px] text-amber-300">
                    No active PM employees found. Add a user with role &ldquo;PM&rdquo; in Team Management.
                  </p>
                )}
              </div>

              {/* Engineers Multi-Select */}
              {renderMultiSelectGroup(
                'Engineers',
                true,
                engineerCandidates,
                engineerIds,
                setEngineerIds,
                'No active Engineers found. Add a user with role "Engineer" in Team Management.'
              )}

              {/* QC Multi-Select */}
              {renderMultiSelectGroup(
                'QC Reviewers',
                true,
                qcCandidates,
                qcIds,
                setQcIds,
                'No active QC Reviewers found. Add a user with role "QC" in Team Management.'
              )}

              {/* Field Multi-Select */}
              {renderMultiSelectGroup(
                'Field Installers',
                false,
                fieldCandidates,
                fieldIds,
                setFieldIds,
                'No Field employees registered yet (optional).'
              )}
            </>
          )}

          <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#25273a]">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-[8px] bg-[#1e1e28] text-xs text-[#8c8d9e] hover:text-white"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || loading}
              className="px-4 py-2 rounded-[8px] bg-[#a98ae8] hover:bg-[#b89dee] disabled:opacity-50 text-[#101116] text-xs font-extrabold flex items-center gap-1.5"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>{submitting ? 'Assigning Team...' : 'Save & Assign Team'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
