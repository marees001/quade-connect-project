import React, { useState } from 'react';
import { Clock, Moon, Sun, X } from 'lucide-react';
import { dailyLogAPI, type DailyLogRecord } from '../lib/api';

interface MorningCheckInModalProps {
  open: boolean;
  userName: string;
  onSuccess: (log: DailyLogRecord) => void;
  onDismiss?: () => void;
}

export function MorningCheckInModal({
  open,
  userName,
  onSuccess,
  onDismiss,
}: MorningCheckInModalProps) {
  const [plan, setPlan] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (plan.trim().length < 2) {
      setError('Please enter a brief plan for today before starting your shift.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const log = await dailyLogAPI.checkIn(plan.trim());
      onSuccess(log);
    } catch (err) {
      setError((err as Error).message || 'Could not save check-in.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[80] bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-[#141520] border border-slate-800 rounded-lg shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-800 bg-[#141520] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-md bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
              <Sun className="w-4 h-4 text-indigo-400" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Good morning, {userName}!
              </h2>
              <p className="text-[11px] text-slate-400">
                Daily Shift Check-In · Required before starting Work Orders
              </p>
            </div>
          </div>
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              className="p-1 text-slate-500 hover:text-slate-200 rounded"
              title="Dismiss for now"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-200 mb-1.5">
              What is your plan for today?
            </label>
            <textarea
              rows={4}
              value={plan}
              onChange={(e) => setPlan(e.target.value)}
              placeholder="e.g., Complete 3D creation for WO-101 Reception Desk, run Internal QC on A-102, and resolve QC redlines..."
              className="w-full rounded-lg bg-[#101116] border border-[#25273a] px-3 py-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-[#a98ae8]"
              autoFocus
            />
          </div>

          {error && (
            <div className="text-xs text-rose-400 bg-rose-500/10 border border-rose-500/30 rounded-md px-3 py-2">
              {error}
            </div>
          )}

          <div className="flex items-center justify-between pt-1">
            <span className="text-[11px] text-slate-500 flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5 text-[#36c9c0]" />
              Attendance streak increments on daily check-in
            </span>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors disabled:opacity-50"
            >
              {saving ? 'Starting Day...' : 'Start My Day'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

interface EodCheckOutModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess: (log: DailyLogRecord) => void;
}

export function EodCheckOutModal({ open, onClose, onSuccess }: EodCheckOutModalProps) {
  const [summary, setSummary] = useState('');
  const [incompleteReason, setIncompleteReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (summary.trim().length < 2) {
      setError('Please summarize what you completed today.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const log = await dailyLogAPI.checkOut(summary.trim(), incompleteReason || undefined);
      onSuccess(log);
      onClose();
    } catch (err) {
      setError((err as Error).message || 'Could not complete check-out.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[80] bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg bg-[#141520] border border-[#25273a] rounded-xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-[#25273a] bg-[#1a1b26] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-lg bg-[#36c9c0]/15 border border-[#36c9c0]/40 flex items-center justify-center">
              <Moon className="w-4 h-4 text-[#36c9c0]" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-100">End-of-Day Check-Out</h2>
              <p className="text-[11px] text-slate-400">
                Log your completion summary and finalize today&apos;s hours
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-slate-400 hover:text-white rounded"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-200 mb-1.5">
              How did today go?
            </label>
            <textarea
              rows={4}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Summarize completed Work Orders, sheets uploaded, or blockers encountered..."
              className="w-full rounded-lg bg-[#101116] border border-[#25273a] px-3 py-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-[#36c9c0]"
              autoFocus
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-200 mb-1.5">
              If you didn&apos;t complete a task, why?
            </label>
            <select
              value={incompleteReason}
              onChange={(e) => setIncompleteReason(e.target.value)}
              className="w-full rounded-lg bg-[#101116] border border-[#25273a] px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-[#36c9c0]"
            >
              <option value="">All planned tasks completed</option>
              <option value="Client Delay">Client Delay</option>
              <option value="Missing Info">Missing Info</option>
              <option value="Technical Issue">Technical Issue</option>
            </select>
          </div>

          {error && (
            <div className="text-xs text-rose-400 bg-rose-500/10 border border-rose-500/30 rounded-md px-3 py-2">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-lg border border-[#25273a] text-xs text-slate-300 hover:text-white"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors disabled:opacity-50"
            >
              {saving ? 'Ending Day...' : 'End Day'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
