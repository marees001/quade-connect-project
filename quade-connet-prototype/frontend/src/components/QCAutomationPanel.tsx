import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  Cloud,
  Cpu,
  Crosshair,
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  HelpCircle,
  Layers,
  Loader2,
  Play,
  Send,
  ShieldCheck,
  Sparkles,
  Upload,
  XCircle,
} from 'lucide-react';
import QCInteractiveDiagramViewer, { RULE_COLORS } from './QCInteractiveDiagramViewer';
import {
  qcAutomationAPI,
  qcReviewAPI,
  type QCAutomationCheck,
  type QCAutomationCondition,
  type QCAutomationReportResponse,
  type QCDashboardData,
} from '../lib/api';

type MainTab = 'inspect' | 'testcases' | 'finalreview';
type InspectSubTab = 'sheet' | 'document' | 'titleblock' | 'views';
type RuleTabKey = 'R1' | 'R2' | 'R3' | 'R4' | 'R5' | 'R6' | 'B1';

const RULE_TITLES: Record<RuleTabKey, string> = {
  R1: 'Title Block Completeness',
  R2: 'Multi-Sheet Consistency & Differences Matrix',
  R3: 'Sheet Numbering & Sequence Integrity',
  R4: 'Drawing View Identification',
  R5: 'Scale Annotation',
  R6: 'Architectural Reference Validation',
  B1: 'Material & Hardware Tag Consistency (Bonus)',
};

function ResultBadge({ result }: { result: 'TRUE' | 'FALSE' | 'REVIEW' }) {
  const cls =
    result === 'TRUE'
      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/35'
      : result === 'FALSE'
      ? 'bg-red-500/20 text-red-300 border-red-500/35'
      : 'bg-amber-500/20 text-amber-300 border-amber-500/35';
  return (
    <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-bold tracking-wide ${cls}`}>
      {result}
    </span>
  );
}

function StatusBadge({ status }: { status: string }) {
  const s = (status || 'REVIEW').toUpperCase();
  const cls =
    s === 'PASS'
      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/35'
      : s === 'FAIL'
      ? 'bg-red-500/20 text-red-300 border-red-500/35'
      : 'bg-amber-500/20 text-amber-300 border-amber-500/35';
  return (
    <span className={`inline-block px-2 py-0.5 rounded border text-[10px] font-bold uppercase ${cls}`}>
      {s}
    </span>
  );
}

/** Expandable RuleCard matching karnesh-CSE/drawing-quality-review screenshots */
function QCRuleCard({
  check,
  onInspectCallout,
}: {
  check: QCAutomationCheck;
  onInspectCallout: (bbox?: [number, number, number, number] | null, ruleId?: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const hasConditions = (check.conditions?.length ?? 0) > 0;
  const trueCount = check.conditions?.filter((c) => c.result === 'TRUE').length ?? 0;
  const falseCount = check.conditions?.filter((c) => c.result === 'FALSE').length ?? 0;
  const reviewCount = check.conditions?.filter((c) => c.result === 'REVIEW').length ?? 0;

  const leftBorder =
    check.status === 'PASS'
      ? 'border-l-emerald-500'
      : check.status === 'FAIL'
      ? 'border-l-red-500'
      : 'border-l-amber-500';

  const statusIcon =
    check.status === 'PASS' ? (
      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
    ) : check.status === 'FAIL' ? (
      <XCircle className="w-4 h-4 text-red-400 shrink-0" />
    ) : check.status === 'WARNING' ? (
      <AlertCircle className="w-4 h-4 text-amber-400 shrink-0" />
    ) : (
      <HelpCircle className="w-4 h-4 text-amber-400 shrink-0" />
    );

  return (
    <div
      className={`rounded-lg bg-[#0b0d14] border border-slate-800 border-l-4 ${leftBorder} p-3 space-y-2 text-xs`}
    >
      <div
        onClick={() => hasConditions && setExpanded((e) => !e)}
        className={`flex items-center justify-between gap-2 ${hasConditions ? 'cursor-pointer' : ''}`}
      >
        <div className="flex items-center gap-1.5 min-w-0">
          {statusIcon}
          <span className="font-mono font-bold text-white">{check.rule_id}</span>
          <span className="text-slate-300 font-medium truncate">
            {check.rule_name || RULE_TITLES[check.rule_id as RuleTabKey] || ''}
          </span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <StatusBadge status={check.status} />
          {hasConditions &&
            (expanded ? (
              <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
            ) : (
              <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
            ))}
        </div>
      </div>

      <p className="text-[11px] text-slate-300 leading-relaxed">{check.message}</p>

      {hasConditions && (
        <div className="flex items-center gap-1.5 flex-wrap">
          {trueCount > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 text-[10px] font-semibold">
              ✓ {trueCount} TRUE
            </span>
          )}
          {falseCount > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-red-500/15 text-red-300 text-[10px] font-semibold">
              ✕ {falseCount} FALSE
            </span>
          )}
          {reviewCount > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 text-[10px] font-semibold">
              ⚠ {reviewCount} REVIEW
            </span>
          )}
        </div>
      )}

      {expanded && hasConditions && (
        <div className="mt-2 pt-2 border-t border-slate-800 space-y-1.5">
          {check.conditions.map((cond, idx) => (
            <div
              key={`${cond.condition_id}-${idx}`}
              className="p-2 rounded bg-[#141520] border border-slate-800/80 flex items-center justify-between gap-2 text-[11px]"
            >
              <div className="flex items-center gap-1.5 min-w-0">
                <ResultBadge result={cond.result} />
                <span className="font-mono text-indigo-300 shrink-0">{cond.condition_id}</span>
                <span className="text-slate-200 truncate">{cond.condition_name}</span>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {cond.actual && (
                  <span className="text-slate-400 font-mono truncate max-w-[110px]" title={cond.actual}>
                    {cond.actual}
                  </span>
                )}
                {cond.bbox && (
                  <button
                    type="button"
                    onClick={() => onInspectCallout(cond.bbox, check.rule_id)}
                    className="p-1 rounded hover:bg-indigo-600 text-sky-400 hover:text-white"
                    title="Inspect on canvas"
                  >
                    <Eye className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="flex items-center justify-between pt-1 text-[11px] text-slate-400">
        <span>Confidence: {Math.round((check.confidence || 0.9) * 100)}%</span>
        <button
          type="button"
          onClick={() => onInspectCallout(check.bbox, check.rule_id)}
          className="text-sky-400 hover:text-sky-300 inline-flex items-center gap-1 font-medium"
        >
          <Crosshair className="w-3 h-3" />
          <span>Inspect Callout</span>
        </button>
      </div>
    </div>
  );
}

export default function QCAutomationPanel({
  queue,
  initialWorkOrderId,
}: {
  queue: QCDashboardData['queue'];
  initialWorkOrderId?: string;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const viewerAnchorRef = useRef<HTMLDivElement | null>(null);

  const [selectedWoId, setSelectedWoId] = useState<string>(initialWorkOrderId || queue[0]?.id || '');
  const [running, setRunning] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [activeReport, setActiveReport] = useState<QCAutomationReportResponse | null>(null);

  // Main 3-tab state matching Drawing Quality Review screenshots
  const [mainTab, setMainTab] = useState<MainTab>('inspect');
  const [inspectSubTab, setInspectSubTab] = useState<InspectSubTab>('sheet');
  const [ruleTab, setRuleTab] = useState<RuleTabKey>('R1');

  // Interactive PDF Viewer state
  const [selectedPage, setSelectedPage] = useState<number>(1);
  const [activeOverlayRule, setActiveOverlayRule] = useState<string>('ALL');
  const [focusedBbox, setFocusedBbox] = useState<[number, number, number, number] | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const [pdfArrayBuffer, setPdfArrayBuffer] = useState<ArrayBuffer | null>(null);
  const [loadingPdf, setLoadingPdf] = useState(false);

  // Final Review QC Decision & Phase 6 AI Redline Explanation state
  const [qcNotes, setQcNotes] = useState('');
  const [aiExplanation, setAiExplanation] = useState('');
  const [aiExplainBusy, setAiExplainBusy] = useState(false);
  const [aiProviderLabel, setAiProviderLabel] = useState<string>('');
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [exportingFmt, setExportingFmt] = useState<string | null>(null);

  const { data: historyRes } = useQuery({
    queryKey: ['qc-automation', 'reports'],
    queryFn: () => qcAutomationAPI.listReports(),
    staleTime: 15000,
  });

  const loadSourcePdfForReport = useCallback(async (reportId: string) => {
    setLoadingPdf(true);
    setPdfBlobUrl(null);
    setPdfArrayBuffer(null);
    try {
      const { blobUrl, arrayBuffer } = await qcAutomationAPI.fetchSourcePdf(reportId);
      setPdfBlobUrl(blobUrl);
      setPdfArrayBuffer(arrayBuffer);
    } catch {
      setPdfBlobUrl(null);
      setPdfArrayBuffer(null);
    } finally {
      setLoadingPdf(false);
    }
  }, []);

  const activateReport = useCallback(
    async (res: QCAutomationReportResponse) => {
      setActiveReport(res);
      setSelectedPage(1);
      setActiveOverlayRule('ALL');
      setMainTab('inspect');
      setInspectSubTab('sheet');
      setFocusedBbox(null);
      if (res.work_order_id) {
        setSelectedWoId(res.work_order_id);
      }
      await loadSourcePdfForReport(res.report_id);
    },
    [loadSourcePdfForReport]
  );

  // Direct auto-fetch when opened from Engineer submission in QC Queue (?workOrderId=...)
  const autoFetchedRef = useRef<string | null>(null);
  useEffect(() => {
    if (!initialWorkOrderId || autoFetchedRef.current === initialWorkOrderId) return;
    autoFetchedRef.current = initialWorkOrderId;
    setSelectedWoId(initialWorkOrderId);
    setErrorMsg(null);
    setRunning(true);
    qcAutomationAPI
      .getLatestForWorkOrder(initialWorkOrderId, true)
      .then(async (res) => {
        await activateReport(res);
        await queryClient.invalidateQueries({ queryKey: ['qc-automation', 'reports'] });
      })
      .catch((err: any) => {
        setErrorMsg(err?.message || 'Could not auto-fetch drawing for this Work Order.');
      })
      .finally(() => setRunning(false));
  }, [initialWorkOrderId, activateReport, queryClient]);

  const handleAnalyzeFile = async (file: File) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    setRunning(true);
    try {
      const res = await qcAutomationAPI.analyzePdf(file, selectedWoId || undefined);
      await activateReport(res);
      await queryClient.invalidateQueries({ queryKey: ['qc-automation', 'reports'] });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Automated QC analysis failed.');
    } finally {
      setRunning(false);
    }
  };

  const handleRunOnWorkOrder = async (woId: string) => {
    if (!woId) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    setRunning(true);
    try {
      const res = await qcAutomationAPI.runForWorkOrder(woId);
      await activateReport(res);
      await queryClient.invalidateQueries({ queryKey: ['qc-automation', 'reports'] });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Could not fetch/run automated QC on this Work Order.');
    } finally {
      setRunning(false);
    }
  };

  const handleLoadHistoryReport = async (reportId: string) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    setRunning(true);
    try {
      const res = await qcAutomationAPI.getReport(reportId);
      await activateReport(res);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Could not load report.');
    } finally {
      setRunning(false);
    }
  };

  const handleFocusOnDiagram = (
    bbox?: [number, number, number, number] | null,
    pageNum?: number | null,
    rulePrefix?: string
  ) => {
    setMainTab('inspect');
    if (pageNum && pageNum > 0) setSelectedPage(pageNum);
    if (rulePrefix && RULE_COLORS[rulePrefix]) setActiveOverlayRule(rulePrefix);
    if (bbox) {
      setFocusedBbox(bbox);
      setTimeout(() => setFocusedBbox(null), 4000);
    }
    setTimeout(() => {
      viewerAnchorRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 50);
  };

  const handleExport = async (fmt: 'pdf' | 'csv' | 'json') => {
    if (!activeReport) return;
    setExportingFmt(fmt);
    try {
      if (fmt === 'json') {
        const blob = new Blob([JSON.stringify(activeReport.report, null, 2)], {
          type: 'application/json',
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `QUADE_QC_Audit_${activeReport.report_id.slice(0, 8)}.json`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
      } else {
        await qcAutomationAPI.downloadReportFile(activeReport.report_id, fmt);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || `Could not export ${fmt.toUpperCase()} report.`);
    } finally {
      setExportingFmt(null);
    }
  };

  const report = activeReport?.report;
  const targetWoId = activeReport?.work_order_id || selectedWoId;

  // Group all_conditions by R1..R6, B1 (matching Screenshot 1)
  const condsByRule = useMemo(() => {
    const map: Record<RuleTabKey, QCAutomationCondition[]> = {
      R1: [],
      R2: [],
      R3: [],
      R4: [],
      R5: [],
      R6: [],
      B1: [],
    };
    (report?.all_conditions || []).forEach((c) => {
      const prefix = c.condition_id.match(/^([RB]\d)/i)?.[1]?.toUpperCase() as RuleTabKey;
      if (prefix && map[prefix]) map[prefix].push(c);
    });
    return map;
  }, [report?.all_conditions]);

  const ruleTabSummary = useMemo(() => {
    const keys: RuleTabKey[] = ['R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'B1'];
    return keys.map((k) => {
      const list = condsByRule[k];
      return {
        key: k,
        pass: list.filter((c) => c.result === 'TRUE').length,
        fail: list.filter((c) => c.result === 'FALSE').length,
        review: list.filter((c) => c.result === 'REVIEW').length,
        isBonus: k === 'B1',
      };
    });
  }, [condsByRule]);

  const failedConditions = useMemo(
    () => (report?.all_conditions || []).filter((c) => c.result === 'FALSE'),
    [report?.all_conditions]
  );

  // R2 Multi-sheet Consistency Matrix
  const consistencyMatrix = useMemo(() => {
    if (!report) return [];
    const fields = [
      { key: 'project_name', label: 'Project Name', cid: 'R2.4' },
      { key: 'room_name', label: 'Room Name', cid: 'R2.5' },
      { key: 'job_number', label: 'Job Number', cid: 'R2.1' },
      { key: 'module_number', label: 'Module Number', cid: 'R2.2' },
      { key: 'site_address', label: 'Site Address', cid: 'R2.3' },
    ];
    return fields.map((f) => {
      const valCounts: Record<string, number> = {};
      report.pages.forEach((p) => {
        const raw = (p.title_block as any)?.[f.key]?.value;
        const clean = raw && raw !== '-' && raw !== '--' ? String(raw).trim() : null;
        if (clean) valCounts[clean] = (valCounts[clean] || 0) + 1;
      });
      let dominant: string | null = null;
      let maxCount = 0;
      Object.entries(valCounts).forEach(([val, count]) => {
        if (count > maxCount) {
          maxCount = count;
          dominant = val;
        }
      });
      const perSheetVals = report.pages.map((p) => {
        const raw = (p.title_block as any)?.[f.key]?.value
          ? String((p.title_block as any)[f.key].value).trim()
          : null;
        const isMismatch = Boolean(
          dominant && (!raw || raw === '-' || raw.toUpperCase() !== dominant.toUpperCase())
        );
        return { page: p.page, sheet: p.sheet_number || `P${p.page}`, val: raw, isMismatch };
      });
      return {
        ...f,
        dominant: dominant || 'Not detected',
        hasMismatch: perSheetVals.some((x) => x.isMismatch),
        perSheetVals,
      };
    });
  }, [report]);

  const currentPageReport =
    report?.pages.find((p) => p.page === selectedPage) || report?.pages[0] || null;

  const buildFailedRulesPayload = () =>
    failedConditions.map((c) => {
      const rulePrefix = c.condition_id.match(/^([RB]\d)/i)?.[1]?.toUpperCase() || 'R1';
      return {
        rule_id: rulePrefix,
        condition: c.condition_name,
        condition_id: c.condition_id,
        bounding_box: c.bbox || null,
        actual_value: c.actual || '',
        expected_value: c.expected || '',
        page_number: c.page_number ?? null,
        message: c.message || '',
      };
    });

  const handleGenerateAiExplanation = async () => {
    if (!targetWoId) {
      setErrorMsg('Select a Work Order first to generate AI Fix Instructions.');
      return;
    }
    setErrorMsg(null);
    setAiExplainBusy(true);
    try {
      const res = await qcAutomationAPI.aiExplain(targetWoId, buildFailedRulesPayload());
      setAiExplanation(res.explanation);
      setAiProviderLabel(res.is_live_llm ? `${res.model_id} (${res.provider})` : 'Structured QC Assistant');
      setQcNotes(res.explanation);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Could not generate AI fix instructions.');
    } finally {
      setAiExplainBusy(false);
    }
  };

  const handleAutoFillFailedNotes = () => {
    if (failedConditions.length === 0) {
      setQcNotes('All automated R1–R6 + B1 quality checks passed. Approved for release.');
      return;
    }
    const lines = failedConditions
      .slice(0, 15)
      .map(
        (c) =>
          `• [${c.condition_id}] ${c.condition_name}${c.page_number ? ` (Page ${c.page_number})` : ''}: ${c.message || `Expected ${c.expected}, got ${c.actual || 'Missing'}`}`
      );
    setQcNotes(`Automated QC found ${failedConditions.length} issue(s) to fix:\n${lines.join('\n')}`);
  };

  const handleApproveWorkOrder = async () => {
    if (!targetWoId) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    setDecisionBusy(true);
    try {
      await qcReviewAPI.approve(
        targetWoId,
        qcNotes.trim() || `Approved via Drawing Quality Review (Score: ${activeReport?.readiness_score ?? 100}%).`
      );
      setSuccessMsg('Work Order APPROVED and Engineer / Product Engineer notified!');
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['dashboard', 'qc'] }),
        queryClient.invalidateQueries({ queryKey: ['qc-automation', 'reports'] }),
      ]);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to approve Work Order.');
    } finally {
      setDecisionBusy(false);
    }
  };

  const handleRejectWorkOrder = async () => {
    if (!targetWoId) return;
    const reason = qcNotes.trim();
    if (!reason && failedConditions.length === 0) {
      setErrorMsg('Please enter rejection notes or click "Generate AI Fix Instructions" before returning to Engineer.');
      return;
    }
    setErrorMsg(null);
    setSuccessMsg(null);
    setDecisionBusy(true);
    try {
      const res = await qcAutomationAPI.rejectWorkOrder(targetWoId, {
        failed_rules: buildFailedRulesPayload(),
        redline_notes:
          reason ||
          `Drawing failed ${failedConditions.length} automated QC check(s). Please review redlines and resubmit.`,
        ai_explanation: aiExplanation.trim() || undefined,
      });
      setSuccessMsg(res.message || 'Work Order rejected and Engineer notified.');
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['dashboard', 'qc'] }),
        queryClient.invalidateQueries({ queryKey: ['qc-automation', 'reports'] }),
      ]);
      setTimeout(() => {
        navigate('/dashboard/qc?tab=queue');
      }, 1200);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to reject Work Order.');
    } finally {
      setDecisionBusy(false);
    }
  };

  const selectedRuleConditions = condsByRule[ruleTab] || [];
  const selectedRulePass = selectedRuleConditions.filter((c) => c.result === 'TRUE').length;
  const selectedRuleFail = selectedRuleConditions.filter((c) => c.result === 'FALSE').length;

  return (
    <div className="space-y-5">
      {/* Top Command Bar: Fetch Engineer Work Order from S3 or Upload PDF Package */}
      <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-md bg-sky-600/20 border border-sky-500/40 flex items-center justify-center text-sky-400">
              <Cpu className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-white">Drawing Quality Review — Architectural &amp; Engineering QA Suite</h2>
              <p className="text-[11px] text-slate-400">
                Fetch Engineer-submitted drawings directly from S3 or upload a PDF set to run R1–R6 + B1 automated inspection.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap text-xs">
            {activeReport && (
              <>
                <span className="font-mono text-slate-400 hidden sm:inline">{activeReport.file_name}</span>
                <button
                  type="button"
                  disabled={exportingFmt === 'pdf'}
                  onClick={() => void handleExport('pdf')}
                  className="px-3 py-1.5 rounded-md bg-sky-600 hover:bg-sky-500 text-white font-medium inline-flex items-center gap-1.5"
                >
                  <FileText className="w-3.5 h-3.5" />
                  <span>{exportingFmt === 'pdf' ? 'Exporting...' : 'Export PDF'}</span>
                </button>
                <button
                  type="button"
                  disabled={exportingFmt === 'csv'}
                  onClick={() => void handleExport('csv')}
                  className="px-2.5 py-1.5 rounded-md bg-[#0b0d14] hover:bg-slate-800 border border-slate-700 text-slate-200 font-medium inline-flex items-center gap-1"
                >
                  <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-400" />
                  <span>Export CSV</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport('json')}
                  className="px-2.5 py-1.5 rounded-md bg-[#0b0d14] hover:bg-slate-800 border border-slate-700 text-slate-200 font-medium inline-flex items-center gap-1"
                >
                  <Download className="w-3.5 h-3.5 text-indigo-400" />
                  <span>Export JSON</span>
                </button>
              </>
            )}
            <span className="inline-flex items-center gap-1 px-2 py-1 rounded bg-indigo-500/10 border border-indigo-500/30 text-indigo-300 text-[11px]">
              <Cloud className="w-3 h-3" />
              <span>S3 Vault</span>
            </span>
          </div>
        </div>

        {errorMsg && (
          <div className="p-3 rounded-md bg-red-500/10 border border-red-500/30 text-red-300 text-xs flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}
        {successMsg && (
          <div className="p-3 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-center text-xs">
          <div className="lg:col-span-7 flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
            <select
              value={selectedWoId}
              onChange={(e) => setSelectedWoId(e.target.value)}
              className="flex-1 bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
            >
              <option value="">-- Select Engineer-Submitted Work Order --</option>
              {queue.map((q) => (
                <option key={q.id} value={q.id}>
                  {q.code || q.wo_number} — {q.room_name} (by {q.engineer_name})
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={running || !selectedWoId}
              onClick={() => void handleRunOnWorkOrder(selectedWoId)}
              className="px-4 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center justify-center gap-1.5 disabled:opacity-40 shrink-0"
            >
              {running ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
              <span>Fetch &amp; Run QC</span>
            </button>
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
              const f = e.dataTransfer.files?.[0];
              if (f) void handleAnalyzeFile(f);
            }}
            onClick={() => fileInputRef.current?.click()}
            className={`lg:col-span-5 px-3 py-2 rounded-md border border-dashed cursor-pointer flex items-center justify-center gap-2 transition-colors ${
              dragActive
                ? 'border-sky-500 bg-sky-500/10 text-white'
                : 'border-slate-700 hover:border-sky-500/60 bg-[#0b0d14] text-slate-300'
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = '';
                if (f) void handleAnalyzeFile(f);
              }}
            />
            <Upload className="w-4 h-4 text-sky-400 shrink-0" />
            <span className="truncate">New Upload — Drag &amp; drop PDF to S3 &amp; Analyze</span>
          </div>
        </div>
      </div>

      {/* ══ ACTIVE REPORT: 5 KPI CARDS + 3-TAB DRAWING QUALITY REVIEW SUITE ══ */}
      {activeReport && report && (
        <div ref={viewerAnchorRef} className="space-y-4">
          {/* 5 Top Executive KPI Cards (Exact match to Screenshots 2 & 3) */}
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 flex items-center justify-between">
              <div>
                <div className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider">Overall Status</div>
                <div className="mt-2">
                  <StatusBadge status={report.overall_status} />
                </div>
              </div>
              {report.overall_status === 'PASS' ? (
                <CheckCircle2 className="w-6 h-6 text-emerald-400" />
              ) : (
                <XCircle className="w-6 h-6 text-red-400" />
              )}
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 flex items-center justify-between">
              <div>
                <div className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider">Total Sheets</div>
                <div className="mt-1 text-2xl font-bold text-white font-mono">
                  {report.summary.total_pages}
                </div>
              </div>
              <FileText className="w-6 h-6 text-slate-500" />
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 flex items-center justify-between">
              <div>
                <div className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider">True Conditions</div>
                <div className="mt-1 text-2xl font-bold text-emerald-400 font-mono">
                  {report.condition_summary.true_count}
                </div>
              </div>
              <CheckCircle2 className="w-6 h-6 text-emerald-400" />
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 flex items-center justify-between">
              <div>
                <div className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider">False Conditions</div>
                <div className="mt-1 text-2xl font-bold text-red-400 font-mono">
                  {report.condition_summary.false_count}
                </div>
              </div>
              <XCircle className="w-6 h-6 text-red-400" />
            </div>

            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 flex items-center justify-between">
              <div>
                <div className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider">Review Conditions</div>
                <div className="mt-1 text-2xl font-bold text-amber-400 font-mono">
                  {report.condition_summary.review_count}
                </div>
              </div>
              <AlertCircle className="w-6 h-6 text-amber-400" />
            </div>
          </div>

          {/* Main 3-Tab Switcher + Export PDF Audit Report CTA */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 flex-wrap">
              <button
                type="button"
                onClick={() => setMainTab('inspect')}
                className={`px-4 py-2 rounded-md text-xs font-semibold inline-flex items-center gap-1.5 transition-colors ${
                  mainTab === 'inspect'
                    ? 'bg-sky-600 text-white shadow-sm'
                    : 'bg-[#141520] border border-slate-800 text-slate-300 hover:text-white'
                }`}
              >
                <Layers className="w-4 h-4" />
                <span>Sheet Inspection</span>
              </button>
              <button
                type="button"
                onClick={() => setMainTab('testcases')}
                className={`px-4 py-2 rounded-md text-xs font-semibold inline-flex items-center gap-1.5 transition-colors ${
                  mainTab === 'testcases'
                    ? 'bg-sky-600 text-white shadow-sm'
                    : 'bg-[#141520] border border-slate-800 text-slate-300 hover:text-white'
                }`}
              >
                <ClipboardList className="w-4 h-4" />
                <span>Test Cases (R1–R6 + B1)</span>
              </button>
              <button
                type="button"
                onClick={() => setMainTab('finalreview')}
                className={`px-4 py-2 rounded-md text-xs font-semibold inline-flex items-center gap-1.5 transition-colors ${
                  mainTab === 'finalreview'
                    ? 'bg-sky-600 text-white shadow-sm'
                    : 'bg-[#141520] border border-slate-800 text-slate-300 hover:text-white'
                }`}
              >
                <ShieldCheck className="w-4 h-4" />
                <span>Final Review &amp; QC Action</span>
              </button>
            </div>

            <button
              type="button"
              disabled={exportingFmt === 'pdf'}
              onClick={() => void handleExport('pdf')}
              className="px-4 py-2 rounded-md bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold inline-flex items-center gap-1.5 shadow-sm"
            >
              <FileText className="w-4 h-4" />
              <span>Export PDF Audit Report</span>
            </button>
          </div>

          {/* ══ TAB 1: SHEET INSPECTION (Left Full-Screen Ready PDF Viewer + Right Rule Cards Pane) ══ */}
          {mainTab === 'inspect' && (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
              {/* Left 8 cols: Interactive 1:1 SVG Overlay PDF Viewer with Full-Screen Toggle */}
              <div className="xl:col-span-8">
                <QCInteractiveDiagramViewer
                  reportId={activeReport.report_id}
                  fileName={activeReport.file_name}
                  pages={report.pages}
                  selectedPage={selectedPage}
                  onSelectPage={setSelectedPage}
                  activeRule={activeOverlayRule}
                  onSelectRule={setActiveOverlayRule}
                  focusedBbox={focusedBbox}
                  pdfBlobUrl={pdfBlobUrl}
                />
              </div>

              {/* Right 4 cols: Scrollable Inspection Pane (Sheet Rules | Document Rules | Title Block | Views) */}
              <div className="xl:col-span-4 bg-[#141520] border border-slate-800 rounded-lg overflow-hidden flex flex-col max-h-[760px]">
                <div className="grid grid-cols-4 border-b border-slate-800 bg-[#101116] text-[11px] font-semibold">
                  {[
                    { id: 'sheet' as const, label: `Sheet Rules (${currentPageReport?.checks.length ?? 0})` },
                    { id: 'document' as const, label: `Document Rules (${report.document_checks.length})` },
                    { id: 'titleblock' as const, label: 'Title Block' },
                    { id: 'views' as const, label: `Views (${currentPageReport?.drawing_views?.length ?? 0})` },
                  ].map((st) => (
                    <button
                      key={st.id}
                      type="button"
                      onClick={() => setInspectSubTab(st.id)}
                      className={`px-2 py-2.5 text-center border-b-2 transition-colors ${
                        inspectSubTab === st.id
                          ? 'border-sky-500 text-white bg-slate-800/40'
                          : 'border-transparent text-slate-400 hover:text-white'
                      }`}
                    >
                      {st.label}
                    </button>
                  ))}
                </div>

                <div className="p-3 overflow-y-auto space-y-2.5 flex-1">
                  {inspectSubTab === 'sheet' &&
                    (currentPageReport?.checks || []).map((chk, idx) => (
                      <QCRuleCard
                        key={`sc-${chk.rule_id}-${idx}`}
                        check={chk}
                        onInspectCallout={(bbox, rId) =>
                          handleFocusOnDiagram(bbox, currentPageReport?.page, rId)
                        }
                      />
                    ))}

                  {inspectSubTab === 'document' &&
                    report.document_checks.map((chk, idx) => (
                      <QCRuleCard
                        key={`dc-${chk.rule_id}-${idx}`}
                        check={chk}
                        onInspectCallout={(bbox, rId) =>
                          handleFocusOnDiagram(bbox, chk.page_number || selectedPage, rId)
                        }
                      />
                    ))}

                  {inspectSubTab === 'titleblock' && currentPageReport && (
                    <div className="space-y-2 text-xs">
                      {[
                        { label: 'Project Name', key: 'project_name', color: '#38bdf8' },
                        { label: 'Room Name', key: 'room_name', color: '#a855f7' },
                        { label: 'Job Number', key: 'job_number', color: '#3b82f6' },
                        { label: 'Module Number', key: 'module_number', color: '#ec4899' },
                        { label: 'Site Address', key: 'site_address', color: '#10b981' },
                        { label: 'Sheet Number', key: 'sheet_number', color: '#06b6d4' },
                        { label: 'Issue Date', key: 'issue_date', color: '#f59e0b' },
                      ].map((f) => {
                        const obj = (currentPageReport.title_block as any)?.[f.key];
                        const val = obj?.value || 'MISSING';
                        const missing = !obj?.value || obj.value === '-';
                        return (
                          <button
                            key={f.key}
                            type="button"
                            onClick={() => handleFocusOnDiagram(obj?.bbox, currentPageReport.page, 'R1')}
                            className="w-full p-2.5 rounded-md border border-slate-800 hover:border-sky-500 bg-[#0b0d14] text-left flex items-center justify-between gap-2"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5 text-[10px] text-slate-400">
                                <span className="w-2 h-2 rounded-full" style={{ backgroundColor: f.color }} />
                                <span>{f.label}</span>
                              </div>
                              <div className={`font-mono mt-0.5 truncate ${missing ? 'text-red-400' : 'text-white'}`}>
                                {val}
                              </div>
                            </div>
                            <Crosshair className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {inspectSubTab === 'views' && currentPageReport && (
                    <div className="space-y-2 text-xs">
                      {!currentPageReport.drawing_views || currentPageReport.drawing_views.length === 0 ? (
                        <div className="text-center text-slate-500 py-6">
                          No drawing view bubbles detected on this page.
                        </div>
                      ) : (
                        currentPageReport.drawing_views.map((v: any, idx: number) => (
                          <button
                            key={idx}
                            type="button"
                            onClick={() => handleFocusOnDiagram(v.bbox, currentPageReport.page, 'R4')}
                            className="w-full p-2.5 rounded-md border border-slate-800 hover:border-emerald-500 bg-[#0b0d14] text-left flex items-center justify-between gap-2"
                          >
                            <div className="min-w-0">
                              <div className="font-medium text-white truncate">
                                [{v.drawing_id || '?'}] {v.drawing_title || 'Untitled View'}
                              </div>
                              <div className="text-[11px] text-slate-400 font-mono">
                                Scale: {v.scale || 'MISSING'} &middot; Arch Ref: {v.arch_ref || 'None'}
                              </div>
                            </div>
                            <Crosshair className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                          </button>
                        ))
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* ══ TAB 2: TEST CASES (R1–R6 + B1 BONUS) — Exact Match to Screenshot 1 ══ */}
          {mainTab === 'testcases' && (
            <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
              {/* 7 Horizontal Rule Tabs with Pass/Fail/Review Pill Counters */}
              <div className="grid grid-cols-4 sm:grid-cols-7 border-b border-slate-800 bg-[#101116]">
                {ruleTabSummary.map((rt) => {
                  const active = ruleTab === rt.key;
                  const accentColor =
                    rt.fail > 0 ? 'text-red-400' : rt.review > 0 ? 'text-amber-400' : 'text-emerald-400';
                  return (
                    <button
                      key={rt.key}
                      type="button"
                      onClick={() => setRuleTab(rt.key)}
                      className={`py-3 px-2 flex flex-col items-center justify-center gap-1.5 border-b-2 transition-colors ${
                        active
                          ? 'border-sky-500 bg-sky-500/10'
                          : 'border-transparent hover:bg-slate-800/40'
                      }`}
                    >
                      <span className={`font-mono text-sm font-bold ${active ? 'text-sky-300' : accentColor}`}>
                        {rt.key}
                      </span>
                      {rt.isBonus && (
                        <span className="px-1.5 py-0.2 rounded bg-amber-500 text-slate-950 text-[9px] font-extrabold uppercase">
                          BONUS
                        </span>
                      )}
                      <div className="flex items-center gap-1 text-[10px] font-mono font-bold">
                        {rt.pass > 0 && (
                          <span className="px-1.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300">
                            {rt.pass}
                          </span>
                        )}
                        {rt.fail > 0 && (
                          <span className="px-1.5 py-0.5 rounded-full bg-red-500/20 text-red-300">
                            {rt.fail}
                          </span>
                        )}
                        {rt.review > 0 && (
                          <span className="px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300">
                            {rt.review}
                          </span>
                        )}
                        {rt.pass === 0 && rt.fail === 0 && rt.review === 0 && (
                          <span className="text-slate-500">0</span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Selected Rule Title + Summary Pill */}
              <div className="p-4 space-y-4">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm font-bold text-sky-400">{ruleTab}</span>
                    <h3 className="text-sm font-semibold text-white">{RULE_TITLES[ruleTab]}</h3>
                  </div>
                  <div className="flex items-center gap-2 text-xs font-mono">
                    {selectedRulePass > 0 && (
                      <span className="px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 font-semibold">
                        ✓ {selectedRulePass} TRUE
                      </span>
                    )}
                    {selectedRuleFail > 0 && (
                      <span className="px-2.5 py-1 rounded-full bg-red-500/15 border border-red-500/30 text-red-300 font-semibold">
                        ✕ {selectedRuleFail} FALSE
                      </span>
                    )}
                  </div>
                </div>

                {/* Condition Table (Exact Columns from Screenshot 1 + Locate on Canvas) */}
                <div className="overflow-x-auto border border-slate-800 rounded-lg">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#0b0d14] text-slate-400 uppercase text-[11px] border-b border-slate-800">
                      <tr>
                        <th className="p-3">Result</th>
                        <th className="p-3">Condition ID</th>
                        <th className="p-3">Condition Name</th>
                        <th className="p-3">Actual Value</th>
                        <th className="p-3">Expected</th>
                        <th className="p-3 text-right">Locate</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800">
                      {selectedRuleConditions.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="p-6 text-center text-slate-500">
                            No conditions recorded for {ruleTab}.
                          </td>
                        </tr>
                      ) : (
                        selectedRuleConditions.map((c, idx) => (
                          <tr key={`${c.condition_id}-${idx}`} className="hover:bg-slate-800/30">
                            <td className="p-3 whitespace-nowrap">
                              <ResultBadge result={c.result} />
                            </td>
                            <td className="p-3 font-mono text-slate-300 whitespace-nowrap">
                              {c.condition_id}
                            </td>
                            <td className="p-3 font-medium text-white">
                              <div>{c.condition_name}</div>
                              {c.message && (
                                <div className="text-[11px] text-slate-400 mt-0.5">{c.message}</div>
                              )}
                            </td>
                            <td className="p-3 text-slate-300 font-mono text-[11px]">
                              {c.actual || '—'}
                            </td>
                            <td className="p-3 text-slate-400 text-[11px]">{c.expected || '—'}</td>
                            <td className="p-3 text-right whitespace-nowrap">
                              <button
                                type="button"
                                onClick={() => handleFocusOnDiagram(c.bbox, c.page_number, ruleTab)}
                                className="px-2 py-1 rounded bg-slate-800 hover:bg-sky-600 text-slate-300 hover:text-white text-[11px] inline-flex items-center gap-1"
                              >
                                <Crosshair className="w-3 h-3" />
                                <span>Inspect</span>
                              </button>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>

                {/* R2 Multi-Sheet Differences Matrix */}
                {ruleTab === 'R2' && consistencyMatrix.length > 0 && (
                  <div className="p-4 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-3 text-xs">
                    <div className="font-semibold text-white">R2 Cross-Sheet Differences Matrix</div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="text-slate-400 border-b border-slate-800">
                          <tr>
                            <th className="p-2">Field</th>
                            <th className="p-2">Dominant Value</th>
                            {report.pages.map((p) => (
                              <th key={p.page} className="p-2 font-mono">
                                {p.sheet_number || `P${p.page}`}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800">
                          {consistencyMatrix.map((row) => (
                            <tr key={row.key}>
                              <td className="p-2 font-medium text-white">{row.label}</td>
                              <td className="p-2 font-mono text-sky-300">{row.dominant}</td>
                              {row.perSheetVals.map((cell) => (
                                <td key={cell.page} className="p-2">
                                  <span
                                    className={`px-2 py-0.5 rounded text-[11px] font-mono ${
                                      cell.isMismatch
                                        ? 'bg-red-500/20 text-red-300 border border-red-500/30'
                                        : 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/25'
                                    }`}
                                  >
                                    {cell.val || 'MISSING'}
                                  </span>
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* ══ TAB 3: FINAL REVIEW & DIRECT QC OPERATION (APPROVE / RETURN TO ENGINEER) ══ */}
          {mainTab === 'finalreview' && (
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-5 space-y-5 text-xs">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-800 pb-4">
                <div>
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 text-emerald-400" />
                    <span>Final QC Review Verdict &amp; Work Order Decision</span>
                  </h3>
                  <p className="text-slate-400 mt-0.5">
                    Approve {activeReport.work_order_code || 'this Work Order'} for Client delivery, or Reject &amp; send automated failure notes directly back to the Engineer to fix.
                  </p>
                </div>
                <div className="flex items-center gap-2 flex-wrap self-start shrink-0">
                  <button
                    type="button"
                    disabled={aiExplainBusy || !targetWoId}
                    onClick={() => void handleGenerateAiExplanation()}
                    className="px-3.5 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center gap-1.5 disabled:opacity-40"
                  >
                    {aiExplainBusy ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="w-3.5 h-3.5" />
                    )}
                    <span>{aiExplainBusy ? 'Generating with Llama 3.3...' : '✨ Generate AI Fix Instructions'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={handleAutoFillFailedNotes}
                    className="px-3 py-2 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 font-medium inline-flex items-center gap-1.5"
                  >
                    <span>Auto-Fill Rules ({failedConditions.length})</span>
                  </button>
                </div>
              </div>

              {aiProviderLabel && (
                <div className="text-[11px] text-indigo-300 font-mono">
                  AI Explanation powered by: {aiProviderLabel}
                </div>
              )}

              {!targetWoId && (
                <div className="p-3 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300">
                  Select a Work Order from the top dropdown to apply an Approve or Reject decision directly to it.
                </div>
              )}

              <textarea
                rows={6}
                value={qcNotes}
                onChange={(e) => setQcNotes(e.target.value)}
                placeholder="Enter QC approval remarks or click Auto-Fill Failed Checks to populate structured redline notes for the Engineer..."
                className="w-full bg-[#0b0d14] border border-slate-800 rounded-md p-3 text-white font-mono text-xs focus:outline-none focus:border-sky-500"
              />

              <div className="flex flex-wrap items-center justify-end gap-3">
                <button
                  type="button"
                  disabled={decisionBusy || !targetWoId}
                  onClick={() => void handleRejectWorkOrder()}
                  className="px-4 py-2 rounded-md bg-red-600 hover:bg-red-500 text-white font-semibold inline-flex items-center gap-1.5 disabled:opacity-40"
                >
                  {decisionBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <XCircle className="w-3.5 h-3.5" />}
                  <span>Reject &amp; Return to Engineer to Fix</span>
                </button>
                <button
                  type="button"
                  disabled={decisionBusy || !targetWoId}
                  onClick={() => void handleApproveWorkOrder()}
                  className="px-5 py-2 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white font-semibold inline-flex items-center gap-1.5 disabled:opacity-40"
                >
                  {decisionBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                  <span>Approve Work Order</span>
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Recent Automated QC History */}
      <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">
            Recent Automated QC Runs ({historyRes?.total ?? 0})
          </h3>
          <span className="text-xs text-slate-400">Stored in S3 &amp; PostgreSQL</span>
        </div>
        {!historyRes || historyRes.items.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400">
            No automated QC runs recorded yet. Select a Work Order or drop a PDF above.
          </div>
        ) : (
          <div className="divide-y divide-slate-800 text-xs">
            {historyRes.items.map((item) => (
              <div
                key={item.report_id}
                className="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 hover:bg-slate-800/30"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-white">{item.file_name}</span>
                    {item.work_order_code && (
                      <span className="font-mono text-sky-400">{item.work_order_code}</span>
                    )}
                    <StatusBadge status={item.overall_status} />
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5 font-mono">
                    Score: {item.readiness_score}% &middot; {item.total_pages} sheet(s) &middot; TRUE: {item.true_count} / FALSE: {item.false_count}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleLoadHistoryReport(item.report_id)}
                  className="px-3 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium self-start sm:self-auto"
                >
                  Open Inspection
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
