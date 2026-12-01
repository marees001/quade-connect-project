import React, { useEffect, useState } from 'react';
import {
  ExternalLink,
  Layers,
  Loader2,
  Maximize2,
  Minimize2,
  Move,
  Pencil,
  RotateCcw,
  Ruler,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { engagementAPI, qcAutomationAPI, type QCAutomationReportResponse } from '../lib/api';

export const RULE_COLORS: Record<string, { hex: string; bg: string; border: string; text: string; label: string }> = {
  ALL: { hex: '#6366f1', bg: 'bg-indigo-500/15', border: 'border-indigo-500/40', text: 'text-indigo-300', label: 'All Overlays' },
  R1: { hex: '#38bdf8', bg: 'bg-sky-500/15', border: 'border-sky-500/40', text: 'text-sky-300', label: 'R1 Title Block' },
  R2: { hex: '#a855f7', bg: 'bg-purple-500/15', border: 'border-purple-500/40', text: 'text-purple-300', label: 'R2 Cross-Sheet' },
  R3: { hex: '#06b6d4', bg: 'bg-cyan-500/15', border: 'border-cyan-500/40', text: 'text-cyan-300', label: 'R3 Sheet Seq' },
  R4: { hex: '#10b981', bg: 'bg-emerald-500/15', border: 'border-emerald-500/40', text: 'text-emerald-300', label: 'R4 View IDs' },
  R5: { hex: '#f59e0b', bg: 'bg-amber-500/15', border: 'border-amber-500/40', text: 'text-amber-300', label: 'R5 Scales' },
  R6: { hex: '#0ea5e9', bg: 'bg-sky-500/15', border: 'border-sky-500/40', text: 'text-sky-300', label: 'R6 Arch Refs' },
  B1: { hex: '#ec4899', bg: 'bg-pink-500/15', border: 'border-pink-500/40', text: 'text-pink-300', label: 'B1 Material/HW' },
};

const LEGEND_ITEMS = [
  { label: 'Project Name', color: '#38bdf8' },
  { label: 'Room Name', color: '#a855f7' },
  { label: 'Job #', color: '#3b82f6' },
  { label: 'Mod #', color: '#ec4899' },
  { label: 'Street / Issue', color: '#f59e0b' },
  { label: 'Sheet # (R3)', color: '#06b6d4' },
  { label: 'Views / Scale / Ref', color: '#10b981' },
  { label: 'Material & HW (B1)', color: '#ec4899' },
  { label: 'Violation / Fail', color: '#dc2626' },
];

interface TooltipInfo {
  x: number;
  y: number;
  title: string;
  subtitle: string;
  status?: string;
}

interface QCInteractiveDiagramViewerProps {
  reportId: string;
  fileName: string;
  pages: QCAutomationReportResponse['report']['pages'];
  selectedPage: number;
  onSelectPage: (page: number) => void;
  activeRule: string;
  onSelectRule: (rule: string) => void;
  focusedBbox: [number, number, number, number] | null;
  pdfBlobUrl: string | null;
}

export default function QCInteractiveDiagramViewer({
  reportId,
  fileName,
  pages,
  selectedPage,
  onSelectPage,
  activeRule,
  onSelectRule,
  focusedBbox,
  pdfBlobUrl,
}: QCInteractiveDiagramViewerProps) {
  const [pageImgUrl, setPageImgUrl] = useState<string | null>(null);
  const [loadingPageImg, setLoadingPageImg] = useState(false);
  const [zoom, setZoom] = useState<number>(100);
  const [showOverlays, setShowOverlays] = useState<boolean>(true);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [tooltip, setTooltip] = useState<TooltipInfo | null>(null);
  const [kitMode, setKitMode] = useState<'view' | 'measure' | 'markup'>('view');
  const [bluebeamMsg, setBluebeamMsg] = useState<string | null>(null);

  const handleOpenBluebeam = async () => {
    try {
      const res = await engagementAPI.getBluebeamDeepLink({
        file_url: pdfBlobUrl || undefined,
      });
      window.location.href = res.deep_link;
      setBluebeamMsg('Launching Bluebeam Studio... Download PDF locally if not installed.');
      setTimeout(() => setBluebeamMsg(null), 4500);
    } catch {
      setBluebeamMsg('Please download the file to open in Bluebeam.');
      setTimeout(() => setBluebeamMsg(null), 4500);
    }
  };

  const currentPageReport = pages.find((p) => p.page === selectedPage) || pages[0] || null;
  const pageWidth = currentPageReport?.width || 1224;
  const pageHeight = currentPageReport?.height || 792;

  // Fetch crisp PyMuPDF-rendered PNG image for the active page (100% immune to pdf.js canvas issues)
  useEffect(() => {
    if (!reportId) return;
    let cancelled = false;
    let activeUrl: string | null = null;
    setLoadingPageImg(true);
    setPageImgUrl(null);

    qcAutomationAPI
      .fetchPageImage(reportId, selectedPage, 150)
      .then((url) => {
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        activeUrl = url;
        setPageImgUrl(url);
      })
      .catch(() => {
        if (!cancelled) setPageImgUrl(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingPageImg(false);
      });

    return () => {
      cancelled = true;
      if (activeUrl) URL.revokeObjectURL(activeUrl);
    };
  }, [reportId, selectedPage]);

  // Escape key exits full screen
  useEffect(() => {
    if (!isFullscreen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsFullscreen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isFullscreen]);

  const toSvgCoords = (bbox: [number, number, number, number]) => {
    const [x0, y0, x1, y1] = bbox;
    return {
      x: x0,
      y: y0,
      width: Math.max(8, x1 - x0),
      height: Math.max(8, y1 - y0),
    };
  };

  const isRuleActive = (rule: string) => activeRule === 'ALL' || activeRule === rule;
  const tb = currentPageReport?.title_block as Record<string, any> | null | undefined;
  const tbFields = tb
    ? [
        { label: 'Project Name', field: tb.project_name, color: '#38bdf8' },
        { label: 'Room Name', field: tb.room_name, color: '#a855f7' },
        { label: 'Job Number', field: tb.job_number, color: '#3b82f6' },
        { label: 'Module Number', field: tb.module_number, color: '#ec4899' },
        { label: 'Street / Site Address', field: tb.site_address, color: '#10b981' },
        { label: 'Issue Table / Date', field: tb.issue_date, color: '#f59e0b' },
        { label: 'Sheet Number', field: tb.sheet_number, color: '#06b6d4' },
      ].filter((f) => f.field && f.field.bbox)
    : [];

  // B1 Material & Hardware Tag condition boxes on this page
  const b1ConditionBoxes = (currentPageReport?.checks || [])
    .filter((c) => c.rule_id === 'B1')
    .flatMap((c) => c.conditions || [])
    .filter((cond) => cond.bbox);

  return (
    <div
      className={
        isFullscreen
          ? 'fixed inset-0 z-50 bg-[#0b0d14] flex flex-col'
          : 'bg-[#141520] border border-slate-800 rounded-lg overflow-hidden flex flex-col'
      }
    >
      {/* Top Toolbar: Sheets + Color-Coded Rule Overlay Filters + Zoom + Full Screen */}
      <div className="px-4 py-2.5 bg-[#101116] border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-semibold text-white truncate max-w-[180px]" title={fileName}>
            Sheet: <span className="font-mono text-sky-300">{currentPageReport?.sheet_number || `P${selectedPage}`}</span>
          </span>
          <div className="h-4 w-px bg-slate-800" />
          {/* Multi-Sheet Selector Chips */}
          <div className="flex items-center gap-1 flex-wrap">
            {pages.map((p) => {
              const hasFail = p.checks.some((c) => c.status === 'FAIL');
              const active = selectedPage === p.page;
              return (
                <button
                  key={p.page}
                  type="button"
                  onClick={() => onSelectPage(p.page)}
                  className={`px-2 py-1 rounded font-mono text-[11px] inline-flex items-center gap-1.5 transition-colors ${
                    active
                      ? 'bg-sky-600 text-white font-semibold'
                      : 'bg-[#141520] border border-slate-800 text-slate-300 hover:text-white'
                  }`}
                >
                  <span>{p.sheet_number || `P${p.page}`}</span>
                  {hasFail && <span className="w-1.5 h-1.5 rounded-full bg-red-400" />}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          {['ALL', 'R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'B1'].map((r) => {
            const meta = RULE_COLORS[r];
            const active = activeRule === r;
            return (
              <button
                key={r}
                type="button"
                onClick={() => onSelectRule(r)}
                className={`px-2 py-1 rounded text-[11px] font-mono font-semibold border transition-colors ${
                  active
                    ? `${meta.bg} ${meta.border} ${meta.text}`
                    : 'bg-[#141520] border-slate-800 text-slate-400 hover:text-white'
                }`}
              >
                {r}
              </button>
            );
          })}

          <div className="h-4 w-px bg-slate-800 mx-1" />

          <button
            type="button"
            onClick={() => setShowOverlays((v) => !v)}
            className={`px-2.5 py-1 rounded text-[11px] font-medium inline-flex items-center gap-1 border ${
              showOverlays
                ? 'bg-sky-600/20 border-sky-500/40 text-sky-300'
                : 'bg-[#141520] border-slate-800 text-slate-400'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>{showOverlays ? 'Overlays On' : 'Overlays Off'}</span>
          </button>

          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(50, z - 20))}
            className="p-1.5 rounded bg-[#141520] border border-slate-800 text-slate-300 hover:text-white"
            title="Zoom Out"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="font-mono text-[11px] text-slate-200 min-w-[40px] text-center">
            {zoom}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(250, z + 20))}
            className="p-1.5 rounded bg-[#141520] border border-slate-800 text-slate-300 hover:text-white"
            title="Zoom In"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom(100)}
            className="p-1.5 rounded bg-[#141520] border border-slate-800 text-slate-300 hover:text-white"
            title="Reset Zoom"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>

          <div className="h-4 w-px bg-slate-800 mx-1" />

          {/* Phase 9.3 View Kit Modes */}
          {(['view', 'measure', 'markup'] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => setKitMode(mode)}
              className={`px-2 py-1 rounded text-[11px] font-medium inline-flex items-center gap-1 border transition-colors ${
                kitMode === mode
                  ? 'bg-[#36c9c0]/15 border-[#36c9c0]/40 text-[#36c9c0]'
                  : 'bg-[#141520] border-slate-800 text-slate-400 hover:text-white'
              }`}
            >
              {mode === 'view' && <Move className="w-3 h-3" />}
              {mode === 'measure' && <Ruler className="w-3 h-3" />}
              {mode === 'markup' && <Pencil className="w-3 h-3" />}
              <span className="capitalize">{mode}</span>
            </button>
          ))}

          <button
            type="button"
            onClick={() => void handleOpenBluebeam()}
            className="px-2 py-1 rounded bg-[#a98ae8]/15 border border-[#a98ae8]/40 text-[#a98ae8] hover:bg-[#a98ae8]/25 text-[11px] font-medium inline-flex items-center gap-1"
            title="Open in Bluebeam Studio"
          >
            <ExternalLink className="w-3 h-3" />
            <span>Bluebeam</span>
          </button>

          {bluebeamMsg && (
            <span className="text-[10px] text-[#36c9c0] px-2 py-0.5 rounded bg-[#141520] border border-[#36c9c0]/30">
              {bluebeamMsg}
            </span>
          )}

          <button
            type="button"
            onClick={() => setIsFullscreen((f) => !f)}
            className="px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-500 text-white text-[11px] font-medium inline-flex items-center gap-1"
            title={isFullscreen ? 'Exit Full Screen (Esc)' : 'Full Screen Diagram View'}
          >
            {isFullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
            <span>{isFullscreen ? 'Exit Full Screen' : 'Full Screen'}</span>
          </button>
        </div>
      </div>

      {/* Color-Coded Identification Legend Strip */}
      <div className="px-4 py-1.5 bg-[#0b0d14] border-b border-slate-800 flex items-center gap-3 overflow-x-auto text-[11px] text-slate-400 shrink-0">
        <span className="font-semibold text-slate-300 shrink-0">Color Key:</span>
        {LEGEND_ITEMS.map((item) => (
          <span key={item.label} className="inline-flex items-center gap-1.5 whitespace-nowrap shrink-0">
            <span
              className="w-2.5 h-2.5 rounded-sm shrink-0"
              style={{ backgroundColor: item.color }}
            />
            <span>{item.label}</span>
          </span>
        ))}
      </div>

      {/* Full-Width Interactive Diagram Stage */}
      <div
        className={`relative flex-1 overflow-auto bg-[#090b10] flex items-center justify-center p-4 ${
          isFullscreen ? 'h-full' : 'min-h-[580px] max-h-[76vh]'
        }`}
      >
        {loadingPageImg ? (
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Loader2 className="w-4 h-4 animate-spin text-sky-400" />
            <span>Rendering high-resolution drawing sheet (Page {selectedPage})...</span>
          </div>
        ) : pageImgUrl ? (
          <div
            className="relative inline-block shadow-2xl rounded overflow-hidden bg-white"
            style={{
              width: `${zoom}%`,
              maxWidth: zoom <= 100 ? '100%' : 'none',
            }}
          >
            <img
              src={pageImgUrl}
              alt={`${fileName} — Page ${selectedPage}`}
              className="block w-full h-auto select-none"
              draggable={false}
            />

            {/* 1:1 Native PDF Coordinate SVG Overlay Layer */}
            {showOverlays && currentPageReport && (
              <svg
                className="absolute inset-0 w-full h-full pointer-events-auto"
                viewBox={`0 0 ${pageWidth} ${pageHeight}`}
                preserveAspectRatio="none"
              >
                {/* 1. Title Block Outer Region */}
                {isRuleActive('R1') && tb?.bbox && (
                  <rect
                    {...toSvgCoords(tb.bbox)}
                    stroke="#38bdf8"
                    strokeWidth={2}
                    strokeDasharray="6,4"
                    fill="rgba(56, 189, 248, 0.06)"
                    onMouseEnter={(e) => {
                      const r = e.currentTarget.getBoundingClientRect();
                      setTooltip({
                        x: r.left,
                        y: r.top - 48,
                        title: 'Title Block Region (R1)',
                        subtitle: `Job: ${tb?.job_number?.value || 'N/A'} | Mod: ${tb?.module_number?.value || 'N/A'} | Sheet: ${tb?.sheet_number?.value || 'N/A'}`,
                      });
                    }}
                    onMouseLeave={() => setTooltip(null)}
                  />
                )}

                {/* 2. Individual Color-Coded Title Block Fields (Project, Room, Job#, Mod#, Street, Issue, Sheet#) */}
                {(isRuleActive('R1') || isRuleActive('R2')) &&
                  tbFields.map((tf, idx) => {
                    const coords = toSvgCoords(tf.field.bbox);
                    const isFail =
                      tf.field.status === 'FAIL' || tf.field.value === '-' || !tf.field.value;
                    return (
                      <rect
                        key={`tf-${idx}`}
                        {...coords}
                        stroke={isFail ? '#dc2626' : tf.color}
                        strokeWidth={2}
                        strokeDasharray={isFail ? '4,3' : undefined}
                        fill={isFail ? 'rgba(220, 38, 38, 0.22)' : `${tf.color}26`}
                        className="cursor-pointer"
                        onMouseEnter={(e) => {
                          const r = e.currentTarget.getBoundingClientRect();
                          setTooltip({
                            x: r.left,
                            y: r.top - 48,
                            title: `${tf.label} (${isFail ? 'FAIL' : 'PASS'})`,
                            subtitle: tf.field.value ? `Value: ${tf.field.value}` : 'MISSING / BLANK',
                            status: isFail ? 'FAIL' : 'PASS',
                          });
                        }}
                        onMouseLeave={() => setTooltip(null)}
                      />
                    );
                  })}

                {/* 3. Sheet Number (R3) */}
                {isRuleActive('R3') && tb?.sheet_number?.bbox && (
                  <rect
                    {...toSvgCoords(tb.sheet_number.bbox)}
                    stroke="#06b6d4"
                    strokeWidth={2.5}
                    fill="rgba(6, 182, 212, 0.24)"
                    className="cursor-pointer"
                    onMouseEnter={(e) => {
                      const r = e.currentTarget.getBoundingClientRect();
                      setTooltip({
                        x: r.left,
                        y: r.top - 48,
                        title: 'Sheet Number (R3)',
                        subtitle: `Sheet: ${tb.sheet_number.value || 'MISSING'}`,
                        status: tb.sheet_number.status,
                      });
                    }}
                    onMouseLeave={() => setTooltip(null)}
                  />
                )}

                {/* 4. Drawing Views (View #, View Name, Scale, Arch Ref — R4 / R5 / R6) */}
                {(isRuleActive('R4') || isRuleActive('R5') || isRuleActive('R6')) &&
                  (currentPageReport.drawing_views || []).map((view: any, idx: number) => {
                    if (!view.bbox) return null;
                    const coords = toSvgCoords(view.bbox);
                    const strokeColor =
                      activeRule === 'R5'
                        ? '#f59e0b'
                        : activeRule === 'R6'
                        ? '#0ea5e9'
                        : '#10b981';
                    return (
                      <rect
                        key={`view-${idx}`}
                        {...coords}
                        stroke={strokeColor}
                        strokeWidth={2}
                        fill={`${strokeColor}18`}
                        className="cursor-pointer"
                        onMouseEnter={(e) => {
                          const r = e.currentTarget.getBoundingClientRect();
                          setTooltip({
                            x: r.left,
                            y: r.top - 48,
                            title: view.drawing_title || `View ${view.drawing_id || idx + 1}`,
                            subtitle: `ID: [${view.drawing_id || '?'}] | Scale: ${view.scale || 'MISSING'} | Arch Ref: ${view.arch_ref || 'None'}`,
                          });
                        }}
                        onMouseLeave={() => setTooltip(null)}
                      />
                    );
                  })}

                {/* 5. Material & Hardware Tag Callouts (B1) */}
                {isRuleActive('B1') &&
                  b1ConditionBoxes.map((cond, idx) => (
                    <rect
                      key={`b1-${idx}`}
                      {...toSvgCoords(cond.bbox!)}
                      stroke={cond.result === 'FALSE' ? '#dc2626' : '#ec4899'}
                      strokeWidth={2}
                      fill={
                        cond.result === 'FALSE'
                          ? 'rgba(220, 38, 38, 0.22)'
                          : 'rgba(236, 72, 153, 0.2)'
                      }
                      className="cursor-pointer"
                      onMouseEnter={(e) => {
                        const r = e.currentTarget.getBoundingClientRect();
                        setTooltip({
                          x: r.left,
                          y: r.top - 48,
                          title: `${cond.condition_name} (${cond.result})`,
                          subtitle: cond.actual || cond.message,
                        });
                      }}
                      onMouseLeave={() => setTooltip(null)}
                    />
                  ))}

                {/* 6. Rule Violation / Failure Highlight Boxes */}
                {(currentPageReport.checks || [])
                  .filter(
                    (c) =>
                      isRuleActive(c.rule_id) &&
                      (c.status === 'FAIL' || c.status === 'WARNING') &&
                      c.bbox
                  )
                  .map((chk, idx) => (
                    <rect
                      key={`fail-${idx}`}
                      {...toSvgCoords(chk.bbox!)}
                      stroke="#dc2626"
                      strokeWidth={2.5}
                      strokeDasharray="5,3"
                      fill="rgba(220, 38, 38, 0.14)"
                      className="cursor-pointer"
                      onMouseEnter={(e) => {
                        const r = e.currentTarget.getBoundingClientRect();
                        setTooltip({
                          x: r.left,
                          y: r.top - 48,
                          title: `Violation: ${chk.rule_id} (${chk.status})`,
                          subtitle: chk.message,
                          status: chk.status,
                        });
                      }}
                      onMouseLeave={() => setTooltip(null)}
                    />
                  ))}

                {/* 7. Active Focused BBox Pulse (from Inspect Callout / Locate click) */}
                {focusedBbox && (
                  <rect
                    {...toSvgCoords(focusedBbox)}
                    stroke="#facc15"
                    strokeWidth={4}
                    fill="rgba(250, 204, 21, 0.28)"
                    className="animate-pulse"
                  />
                )}
              </svg>
            )}
          </div>
        ) : pdfBlobUrl ? (
          <iframe
            title={fileName}
            src={pdfBlobUrl}
            className="w-full h-[560px] bg-white border-0 rounded"
          />
        ) : (
          <div className="text-xs text-slate-400 text-center p-8">
            Source PDF preview unavailable for this archived run. Click &ldquo;Fetch &amp; Run QC&rdquo; to render live overlays.
          </div>
        )}

        {/* Dark Floating Hover Tooltip */}
        {tooltip && (
          <div
            className="fixed z-[60] pointer-events-none px-3 py-2 rounded-md bg-[#141520]/95 border border-slate-700 shadow-xl text-xs max-w-xs"
            style={{
              left: Math.max(12, Math.min(tooltip.x, window.innerWidth - 280)),
              top: Math.max(12, tooltip.y),
            }}
          >
            <div className="font-semibold text-white">{tooltip.title}</div>
            <div className="text-[11px] text-slate-300 mt-0.5">{tooltip.subtitle}</div>
          </div>
        )}
      </div>
    </div>
  );
}
