import React, { useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  XCircle,
  ClipboardCheck,
  AlertTriangle,
} from 'lucide-react';
import {
  qcReviewAPI,
  employeeAPI,
  type QCChecklistCategoryRecord,
  type WorkOrderRecord,
  type LearningCourseRecord,
} from '../lib/api';

interface QC101ChecklistPanelProps {
  workOrder: WorkOrderRecord;
  canActAsQc: boolean;
  onSubmitted: (updatedWo: WorkOrderRecord) => void;
  onNotify?: (msg: string) => void;
}

type CheckStatus = 'Pass' | 'Fail' | 'N/A';

const FOCUS_RING =
  'focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 focus:ring-offset-[#0a0a0a] focus:outline-none transition-all duration-200';

export default function QC101ChecklistPanel({
  workOrder,
  canActAsQc,
  onSubmitted,
  onNotify,
}: QC101ChecklistPanelProps) {
  const [categories, setCategories] = useState<QCChecklistCategoryRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [expandedCatIds, setExpandedCatIds] = useState<Record<string, boolean>>({});
  const [statuses, setStatuses] = useState<Record<string, CheckStatus>>({});
  const [itemNotes, setItemNotes] = useState<Record<string, string>>({});
  const [generalNotes, setGeneralNotes] = useState(workOrder.qc_notes || '');
  const [courses, setCourses] = useState<LearningCourseRecord[]>([]);
  const [selectedTrainingCourseId, setSelectedTrainingCourseId] = useState<string>('');
  const [submitting, setSubmitting] = useState<'Approved' | 'Rejected' | null>(null);

  useEffect(() => {
    employeeAPI
      .listCourses()
      .then((list) => setCourses(list))
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    qcReviewAPI
      .getChecklist(workOrder.id)
      .then((res) => {
        if (!active) return;
        setCategories(res.categories);
        const initialExpanded: Record<string, boolean> = {};
        const initialStatuses: Record<string, CheckStatus> = {};
        const initialNotes: Record<string, string> = {};

        res.categories.forEach((cat, idx) => {
          initialExpanded[cat.id] = idx < 2;
          cat.items.forEach((it) => {
            if (it.saved_response?.status) {
              initialStatuses[it.id] = it.saved_response.status;
              if (it.saved_response.notes) {
                initialNotes[it.id] = it.saved_response.notes;
              }
            }
          });
        });

        setExpandedCatIds(initialExpanded);
        setStatuses(initialStatuses);
        setItemNotes(initialNotes);
      })
      .catch((err) => {
        onNotify?.(err?.message || 'Could not load 101 QC Checklist.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [workOrder.id]);

  const toggleCategory = (catId: string) => {
    setExpandedCatIds((prev) => ({ ...prev, [catId]: !prev[catId] }));
  };

  const setItemStatus = (itemId: string, st: CheckStatus) => {
    setStatuses((prev) => ({ ...prev, [itemId]: st }));
  };

  const allItems = categories.flatMap((c) => c.items);
  const failCount = Object.values(statuses).filter((s) => s === 'Fail').length;
  const passCount = Object.values(statuses).filter((s) => s === 'Pass').length;
  const naCount = Object.values(statuses).filter((s) => s === 'N/A').length;

  const handleSubmit = async (overallStatus: 'Approved' | 'Rejected') => {
    if (overallStatus === 'Rejected' && failCount === 0) {
      onNotify?.('Mark at least one 101 Checklist item as Fail before rejecting.');
      return;
    }
    if (overallStatus === 'Approved' && failCount > 0) {
      onNotify?.('Resolve or clear all Failed items before approving.');
      return;
    }

    const responsesPayload = allItems.map((it) => ({
      checklist_item_id: it.id,
      status: (statuses[it.id] || (overallStatus === 'Approved' ? 'Pass' : 'N/A')) as CheckStatus,
      notes: (itemNotes[it.id] || '').trim() || undefined,
    }));

    setSubmitting(overallStatus);
    try {
      const res = await qcReviewAPI.submit101Review(workOrder.id, {
        responses: responsesPayload,
        overall_status: overallStatus,
        general_notes: generalNotes.trim() || undefined,
        training_course_id:
          overallStatus === 'Rejected' && selectedTrainingCourseId
            ? selectedTrainingCourseId
            : null,
      });
      onSubmitted(res.work_order);
      onNotify?.(
        overallStatus === 'Rejected'
          ? 'Work Order rejected via 101 Checklist and sent back to Engineer.'
          : 'Work Order approved via 101 Checklist and marked Completed!'
      );
    } catch (err: any) {
      onNotify?.(err?.message || 'Failed to submit 101 QC review.');
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <div className="bg-[#141520] border border-slate-800 rounded-lg flex flex-col h-full overflow-hidden font-sans">
      {/* Header */}
      <div className="px-4 py-4 bg-[#141520] border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold tracking-tight text-slate-100 flex items-center gap-2">
            <ClipboardCheck className="w-4 h-4 text-indigo-400" />
            <span>101 QC Checklist</span>
          </h3>
          <p className="text-xs text-slate-400">
            {categories.length} categories &middot; {allItems.length} check items
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs font-medium">
          <span className="px-2 py-0.5 rounded-md bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
            Pass: {passCount}
          </span>
          <span className="px-2 py-0.5 rounded-md bg-red-500/10 text-red-400 border border-red-500/20">
            Fail: {failCount}
          </span>
          <span className="px-2 py-0.5 rounded-md bg-slate-500/10 text-slate-400 border border-slate-500/20">
            N/A: {naCount}
          </span>
        </div>
      </div>

      {/* Scrollable Accordion Categories */}
      <div className="flex-1 overflow-y-auto p-4 space-y-2 max-h-[480px]">
        {loading ? (
          <div className="space-y-2 py-2" aria-label="Loading checklist">
            {[0, 1, 2, 3, 4].map((idx) => (
              <div key={idx} className="animate-pulse bg-slate-800 h-4 rounded w-full mb-2" />
            ))}
          </div>
        ) : (
          categories.map((cat) => {
            const isOpen = !!expandedCatIds[cat.id];
            const catFails = cat.items.filter((i) => statuses[i.id] === 'Fail').length;
            const catPasses = cat.items.filter((i) => statuses[i.id] === 'Pass').length;

            return (
              <div
                key={cat.id}
                className="border border-slate-800 rounded-lg bg-[#101116] overflow-hidden"
              >
                <button
                  type="button"
                  onClick={() => toggleCategory(cat.id)}
                  aria-expanded={isOpen}
                  className={`sticky top-0 z-10 w-full px-4 py-2 bg-[#141520] border-b border-slate-800/80 flex items-center justify-between text-left hover:bg-slate-800/60 ${FOCUS_RING}`}
                >
                  <div className="flex items-center gap-2">
                    {isOpen ? (
                      <ChevronDown className="w-4 h-4 text-indigo-400" />
                    ) : (
                      <ChevronRight className="w-4 h-4 text-slate-400" />
                    )}
                    <span className="text-xs font-semibold tracking-tight text-slate-100">
                      {cat.name}
                    </span>
                    <span className="text-xs text-slate-400">({cat.items.length})</span>
                  </div>
                  <div className="flex items-center gap-2 text-[11px] font-medium">
                    {catFails > 0 && (
                      <span className="px-2 py-0.5 rounded bg-red-500/10 text-red-400 border border-red-500/20">
                        {catFails} Fail
                      </span>
                    )}
                    {catPasses > 0 && (
                      <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                        {catPasses} Pass
                      </span>
                    )}
                  </div>
                </button>

                {isOpen && (
                  <div className="divide-y divide-slate-800/70">
                    {cat.items.map((item) => {
                      const currentSt = statuses[item.id];
                      const isFail = currentSt === 'Fail';

                      return (
                        <div key={item.id} className="p-4 space-y-2 text-xs">
                          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                            <span className="text-slate-100 leading-snug">{item.item_text}</span>
                            <div className="flex items-center gap-1.5 shrink-0">
                              {(['Pass', 'Fail', 'N/A'] as CheckStatus[]).map((st) => {
                                const active = currentSt === st;
                                const pillClass =
                                  st === 'Pass'
                                    ? active
                                      ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/50 font-semibold'
                                      : 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 hover:bg-emerald-500/20'
                                    : st === 'Fail'
                                      ? active
                                        ? 'bg-red-500/20 text-red-300 border border-red-500/50 font-semibold'
                                        : 'bg-red-500/10 text-red-400 border border-red-500/20 hover:bg-red-500/20'
                                      : active
                                        ? 'bg-slate-500/25 text-slate-100 border border-slate-400/50 font-semibold'
                                        : 'bg-slate-500/10 text-slate-400 border border-slate-500/20 hover:bg-slate-500/20';
                                return (
                                  <button
                                    key={st}
                                    type="button"
                                    disabled={!canActAsQc}
                                    onClick={() => setItemStatus(item.id, st)}
                                    aria-label={`Mark ${item.item_text} as ${st}`}
                                    className={`px-2.5 py-1 rounded-md text-[11px] ${pillClass} ${FOCUS_RING} disabled:opacity-40`}
                                  >
                                    {st}
                                  </button>
                                );
                              })}
                            </div>
                          </div>

                          {isFail && (
                            <div className="pt-1">
                              <input
                                type="text"
                                placeholder="Explain what failed on this item (required for redline clarity)..."
                                value={itemNotes[item.id] || ''}
                                onChange={(e) =>
                                  setItemNotes((prev) => ({
                                    ...prev,
                                    [item.id]: e.target.value,
                                  }))
                                }
                                className={`w-full bg-slate-900 border border-red-500/30 rounded-md px-3 py-1.5 text-xs text-slate-100 placeholder-red-400/60 ${FOCUS_RING}`}
                              />
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Action Bar */}
      <div className="p-4 bg-[#101116] border-t border-slate-800 space-y-3">
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-1">Reviewer Notes</label>
          <textarea
            rows={2}
            placeholder="General QC review notes or summary instructions for Engineering..."
            value={generalNotes}
            onChange={(e) => setGeneralNotes(e.target.value)}
            disabled={!canActAsQc}
            className={`w-full bg-slate-900 border border-slate-800 rounded-md px-3 py-2 text-xs text-slate-100 placeholder-slate-500 ${FOCUS_RING}`}
          />
        </div>

        {failCount > 0 && (
          <div className="space-y-2">
            <div className="text-xs text-red-400 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>
                {failCount} item(s) marked Fail — Approve All is disabled until all fails are
                cleared.
              </span>
            </div>

            {canActAsQc && courses.length > 0 && (
              <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5">
                <label className="block text-xs font-medium text-indigo-400">
                  Assign follow-up training module to Engineer (optional)
                </label>
                <select
                  value={selectedTrainingCourseId}
                  onChange={(e) => setSelectedTrainingCourseId(e.target.value)}
                  className={`w-full bg-[#101116] border border-slate-800 rounded-md px-2.5 py-1.5 text-xs text-slate-100 ${FOCUS_RING}`}
                >
                  <option value="">No training module needed</option>
                  {courses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title} ({c.category})
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        )}

        {canActAsQc && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <button
              type="button"
              disabled={failCount > 0 || submitting !== null}
              onClick={() => void handleSubmit('Approved')}
              className={`px-4 py-2 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/30 text-xs font-semibold flex items-center justify-center gap-2 ${FOCUS_RING} disabled:opacity-40 disabled:cursor-not-allowed`}
            >
              <CheckCircle2 className="w-4 h-4" />
              <span>{submitting === 'Approved' ? 'Approving...' : 'Approve All'}</span>
            </button>

            <button
              type="button"
              disabled={failCount === 0 || submitting !== null}
              onClick={() => void handleSubmit('Rejected')}
              className={`px-4 py-2 rounded-md bg-red-500/15 hover:bg-red-500/25 text-red-300 border border-red-500/30 text-xs font-semibold flex items-center justify-center gap-2 ${FOCUS_RING} disabled:opacity-40 disabled:cursor-not-allowed`}
            >
              <XCircle className="w-4 h-4" />
              <span>
                {submitting === 'Rejected' ? 'Rejecting...' : 'Reject & Send to Engineer'}
              </span>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
