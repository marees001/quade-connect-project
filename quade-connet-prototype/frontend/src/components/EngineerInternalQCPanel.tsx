import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, AlertTriangle, Save, ShieldCheck } from 'lucide-react';
import { internalQcAPI, type InternalQCItemRecord, type InternalQCResponse } from '../lib/api';

interface EngineerInternalQCPanelProps {
  workOrderId: string;
  onStatusChange?: (data: InternalQCResponse) => void;
  onNotify?: (msg: string) => void;
}

export default function EngineerInternalQCPanel({
  workOrderId,
  onStatusChange,
  onNotify,
}: EngineerInternalQCPanelProps) {
  const [items, setItems] = useState<InternalQCItemRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [isReady, setIsReady] = useState(false);

  const loadInternalQc = useCallback(async () => {
    setLoading(true);
    try {
      const res = await internalQcAPI.get(workOrderId);
      setItems(res.items);
      setIsReady(res.is_ready_for_qc_submission);
      onStatusChange?.(res);
    } catch (err: any) {
      onNotify?.(err?.message || 'Could not load Internal QC checklist.');
    } finally {
      setLoading(false);
    }
  }, [workOrderId, onNotify, onStatusChange]);

  useEffect(() => {
    void loadInternalQc();
  }, [loadInternalQc]);

  const updateItem = (
    key: string,
    patch: Partial<Pick<InternalQCItemRecord, 'status' | 'comment' | 'evidence'>>
  ) => {
    setItems((prev) => prev.map((it) => (it.item_key === key ? { ...it, ...patch } : it)));
  };

  const handleSave = async () => {
    const missingFailComment = items.find((i) => i.status === 'Fail' && !(i.comment || '').trim());
    if (missingFailComment) {
      onNotify?.(`Enter a failure comment for "${missingFailComment.item_key}" before saving.`);
      return;
    }
    setSaving(true);
    try {
      const saved = await internalQcAPI.save(
        workOrderId,
        items.map((i) => ({
          item_key: i.item_key,
          status: i.status,
          comment: i.comment,
          evidence: i.evidence,
        }))
      );
      setItems(saved.items);
      setIsReady(saved.is_ready_for_qc_submission);
      onStatusChange?.(saved);
      onNotify?.(
        saved.is_ready_for_qc_submission
          ? 'All 7 Internal QC checks passed! Work Order is ready to Submit to QC.'
          : 'Saved Engineer Internal QC checklist progress.'
      );
    } catch (err: any) {
      onNotify?.(err?.message || 'Failed to save Internal QC checklist.');
    } finally {
      setSaving(false);
    }
  };

  const passAllQuick = () => {
    setItems((prev) => prev.map((it) => ({ ...it, status: 'Pass' })));
  };

  const completedCount = items.filter((i) => i.status === 'Pass' || i.status === 'N/A').length;
  const failCount = items.filter((i) => i.status === 'Fail').length;

  return (
    <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden shadow-lg text-xs">
      <div className="px-5 py-4 bg-[#181926] border-b border-[#25273a] flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-white flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-[#a98ae8]" />
            <span>Engineer Internal QC Checklist (7 Pre-Submission Checks)</span>
          </h2>
          <p className="text-[11px] text-[#8c8d9e] mt-0.5">
            Required self-check before submitting drawings to Formal 101 QC. Failures require a
            comment.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`px-2.5 py-1 rounded-full text-[10.5px] font-bold ${
              isReady
                ? 'bg-[#102926] text-[#36c9c0] border border-[#36c9c0]/30'
                : 'bg-[#2d2212] text-[#f0b45a] border border-[#f0b45a]/30'
            }`}
          >
            {completedCount} / {items.length} Ready
          </span>
          <button
            type="button"
            onClick={passAllQuick}
            className="px-3 py-1.5 rounded-lg bg-[#1b1c2b] hover:bg-[#25273a] text-[#36c9c0] font-bold"
          >
            Mark All Pass
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSave()}
            className="px-4 py-1.5 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold inline-flex items-center gap-1.5"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{saving ? 'Saving...' : 'Save Internal QC'}</span>
          </button>
        </div>
      </div>

      {loading ? (
        <div className="p-8 text-center text-[#8c8d9e]">Loading Internal QC checks...</div>
      ) : (
        <div className="divide-y divide-[#202130]">
          {items.map((item, idx) => (
            <div key={item.item_key} className="p-4 space-y-2.5 hover:bg-[#181926]/60 transition">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="font-mono text-[10.5px] font-bold text-[#a98ae8] w-5">
                    0{idx + 1}
                  </span>
                  <span className="font-bold text-white">{item.item_label}</span>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  {(['Pass', 'Fail', 'N/A'] as const).map((st) => {
                    const active = item.status === st;
                    const cls =
                      st === 'Pass'
                        ? 'bg-[#10b981] text-[#081510] border-[#10b981]'
                        : st === 'Fail'
                        ? 'bg-[#ef4444] text-white border-[#ef4444]'
                        : 'bg-[#475569] text-white border-[#475569]';
                    return (
                      <button
                        key={st}
                        type="button"
                        onClick={() => updateItem(item.item_key, { status: st })}
                        className={`px-2.5 py-1 rounded text-[11px] font-bold border transition ${
                          active
                            ? cls
                            : 'bg-[#10111a] text-[#8c8d9e] border-[#2a2c40] hover:text-white'
                        }`}
                      >
                        {st}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="pl-7 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <input
                  type="text"
                  placeholder={
                    item.status === 'Fail'
                      ? 'Required failure comment...'
                      : 'Optional verification note...'
                  }
                  value={item.comment || ''}
                  onChange={(e) => updateItem(item.item_key, { comment: e.target.value })}
                  className={`bg-[#10111a] border rounded-lg px-3 py-1.5 text-white ${
                    item.status === 'Fail'
                      ? 'border-[#ef4444]/60 placeholder-[#f87171]/60'
                      : 'border-[#25273a]'
                  }`}
                />
                <input
                  type="text"
                  placeholder="Evidence / Sheet reference (e.g., Sheet A-101)"
                  value={item.evidence || ''}
                  onChange={(e) => updateItem(item.item_key, { evidence: e.target.value })}
                  className="bg-[#10111a] border border-[#25273a] rounded-lg px-3 py-1.5 text-white font-mono"
                />
              </div>
            </div>
          ))}
        </div>
      )}

      {failCount > 0 && (
        <div className="px-5 py-3 bg-[#2b1419]/60 border-t border-[#ef4444]/40 text-[#f87171] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>
            {failCount} Internal QC check(s) failed — resolve and mark Pass before submitting to
            Formal QC.
          </span>
        </div>
      )}

      {isReady && (
        <div className="px-5 py-3 bg-[#102926]/60 border-t border-[#36c9c0]/30 text-[#36c9c0] flex items-center gap-2 font-semibold">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>
            Internal QC complete! Go to Uploads &amp; Drawings and click &ldquo;Submit to QC&rdquo;.
          </span>
        </div>
      )}
    </div>
  );
}
