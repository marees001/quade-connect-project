import React, { useState } from 'react';
import { Play, AlertCircle } from 'lucide-react';
import { reviewWorkflowAPI } from '../lib/api';

interface StartBuildButtonProps {
  projectId: string;
  projectNumber?: string;
  workflowState?: string | null;
  status?: string | null;
  onBuildStarted: () => void;
  onError?: (message: string) => void;
}

export default function StartBuildButton({
  projectId,
  projectNumber,
  workflowState,
  status,
  onBuildStarted,
  onError,
}: StartBuildButtonProps) {
  const [confirming, setConfirming] = useState(false);
  const [loading, setLoading] = useState(false);
  const [inlineError, setInlineError] = useState<string | null>(null);

  const normalizedState = (workflowState || status || '').toLowerCase();
  const isTeamAssigned =
    normalizedState === 'team_assigned' || status === 'Team_Assigned';

  if (!isTeamAssigned) {
    return null;
  }

  const handleConfirmStart = async () => {
    setLoading(true);
    setInlineError(null);
    try {
      await reviewWorkflowAPI.startBuild(projectId);
      setConfirming(false);
      onBuildStarted();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to start build.';
      setInlineError(msg);
      onError?.(msg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="inline-flex flex-col gap-1.5">
      {!confirming ? (
        <button
          type="button"
          onClick={() => {
            setInlineError(null);
            setConfirming(true);
          }}
          className="px-3.5 py-1.5 rounded-[6px] bg-[#36c9c0] hover:brightness-110 text-[#101116] font-extrabold text-xs flex items-center gap-1.5 shadow-md shadow-[#36c9c0]/20 transition"
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          <span>Start Build</span>
        </button>
      ) : (
        <div className="flex items-center gap-2 bg-[#141520] border border-[#36c9c0]/50 rounded-[8px] px-3 py-1.5 text-xs">
          <span className="text-[#f3f2f7] font-semibold">
            Start build for {projectNumber || 'project'}?
          </span>
          <button
            type="button"
            disabled={loading}
            onClick={() => void handleConfirmStart()}
            className="px-2.5 py-1 rounded bg-[#36c9c0] text-[#101116] font-extrabold text-[11px] hover:brightness-110"
          >
            {loading ? 'Starting...' : 'Confirm'}
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => setConfirming(false)}
            className="px-2 py-1 rounded bg-[#1e1e28] text-[#8c8d9e] hover:text-white text-[11px]"
          >
            Cancel
          </button>
        </div>
      )}
      {inlineError && (
        <div className="text-[11px] text-red-400 flex items-center gap-1">
          <AlertCircle className="w-3 h-3 shrink-0" />
          <span>{inlineError}</span>
        </div>
      )}
    </div>
  );
}
