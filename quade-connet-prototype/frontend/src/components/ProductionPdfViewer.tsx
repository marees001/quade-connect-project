import React, { useEffect, useRef, useState } from 'react';
import {
  ZoomIn,
  ZoomOut,
  RotateCw,
  Maximize,
  Minimize2,
  ChevronLeft,
  ChevronRight,
  Move,
  FileText,
  Printer,
  Download,
  Ruler,
  Pencil,
  Trash2,
  ExternalLink,
} from 'lucide-react';
import { engagementAPI, type WorkOrderDrawingDocument } from '../lib/api';

declare global {
  interface Window {
    pdfjsLib?: any;
  }
}

interface ProductionPdfViewerProps {
  drawing: WorkOrderDrawingDocument | null;
  allDrawings: WorkOrderDrawingDocument[];
  onSelectDrawing: (doc: WorkOrderDrawingDocument) => void;
  blobUrl: string | null;
  arrayBuffer: ArrayBuffer | null;
  mimeType: string;
  projectTitle: string;
  workOrderNumber: string;
  roomName: string;
  workType: string;
}

const PDFJS_CDN = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js';
const PDFJS_WORKER_CDN =
  'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';

const ICON_BTN_CLS =
  'p-2 rounded-full text-slate-200 hover:bg-slate-700/70 hover:text-white transition-all duration-200 focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 focus:ring-offset-[#0a0a0a] focus:outline-none disabled:opacity-30';

function loadPdfJsWorker(): Promise<any> {
  if (typeof window === 'undefined') return Promise.reject(new Error('No window'));
  if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);

  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${PDFJS_CDN}"]`);
    if (existing) {
      existing.addEventListener('load', () => resolve(window.pdfjsLib));
      existing.addEventListener('error', () => reject(new Error('pdf.js failed to load')));
      return;
    }
    const script = document.createElement('script');
    script.src = PDFJS_CDN;
    script.async = true;
    script.onload = () => {
      if (window.pdfjsLib) {
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS_WORKER_CDN;
        resolve(window.pdfjsLib);
      } else {
        reject(new Error('pdfjsLib unavailable'));
      }
    };
    script.onerror = () => reject(new Error('Could not load pdf.js worker'));
    document.head.appendChild(script);
  });
}

export default function ProductionPdfViewer({
  drawing,
  allDrawings,
  onSelectDrawing,
  blobUrl,
  arrayBuffer,
  mimeType,
  projectTitle,
  workOrderNumber,
  roomName,
  workType,
}: ProductionPdfViewerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const renderTaskRef = useRef<any>(null);

  const [pdfDoc, setPdfDoc] = useState<any>(null);
  const [pageNumber, setPageNumber] = useState<number>(1);
  const [totalPages, setTotalPages] = useState<number>(1);
  const [zoom, setZoom] = useState<number>(1.0);
  const [rotation, setRotation] = useState<number>(0);
  const [fitMode, setFitMode] = useState<'page' | 'width' | 'custom'>('width');
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [rendering, setRendering] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const dragStartRef = useRef<{ x: number; y: number }>({ x: 0, y: 0 });

  // Phase 9.3: PDF View Kits (View | Measure | Markup) + Bluebeam Deep Link
  const [kitMode, setKitMode] = useState<'view' | 'measure' | 'markup'>('view');
  const [activeViewportScale, setActiveViewportScale] = useState<number>(1.0);
  const [measureLines, setMeasureLines] = useState<
    Array<{ x1: number; y1: number; x2: number; y2: number; inches: number }>
  >([]);
  const [draftMeasure, setDraftMeasure] = useState<{
    x1: number;
    y1: number;
    x2: number;
    y2: number;
  } | null>(null);
  const [markupBoxes, setMarkupBoxes] = useState<
    Array<{ x: number; y: number; w: number; h: number }>
  >([]);
  const [draftBox, setDraftBox] = useState<{
    x1: number;
    y1: number;
    x2: number;
    y2: number;
  } | null>(null);
  const [bluebeamToast, setBluebeamToast] = useState<string | null>(null);
  const overlayRef = useRef<SVGSVGElement | null>(null);

  const getLocalSvgPoint = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = overlayRef.current?.getBoundingClientRect();
    if (!rect) return { x: 0, y: 0 };
    return { x: e.clientX - rect.left, y: e.clientY - rect.top };
  };

  const handleOpenInBluebeam = async () => {
    try {
      const res = await engagementAPI.getBluebeamDeepLink({
        doc_id: drawing?.id,
        s3_key: drawing?.s3_key || undefined,
      });
      window.location.href = res.deep_link;
      setBluebeamToast('Launching Bluebeam Studio... If it does not open, download the PDF locally.');
      setTimeout(() => setBluebeamToast(null), 5000);
    } catch {
      setBluebeamToast('Please download the file to open in Bluebeam.');
      setTimeout(() => setBluebeamToast(null), 5000);
    }
  };

  useEffect(() => {
    let cancelled = false;
    setErrorMsg(null);
    setPageNumber(1);
    setPan({ x: 0, y: 0 });

    if (!arrayBuffer || !mimeType.toLowerCase().includes('pdf')) {
      setPdfDoc(null);
      setTotalPages(1);
      return;
    }

    setRendering(true);
    loadPdfJsWorker()
      .then((pdfjsLib) => {
        const loadingTask = pdfjsLib.getDocument({ data: arrayBuffer.slice(0) });
        return loadingTask.promise;
      })
      .then((doc) => {
        if (cancelled) return;
        setPdfDoc(doc);
        setTotalPages(doc.numPages || 1);
      })
      .catch(() => {
        if (cancelled) return;
        setPdfDoc(null);
        setTotalPages(1);
      })
      .finally(() => {
        if (!cancelled) setRendering(false);
      });

    return () => {
      cancelled = true;
    };
  }, [arrayBuffer, mimeType]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    if (renderTaskRef.current) {
      try {
        renderTaskRef.current.cancel();
      } catch {
        // ignore cancel error
      }
      renderTaskRef.current = null;
    }

    if (pdfDoc) {
      setRendering(true);
      pdfDoc
        .getPage(pageNumber)
        .then((page: any) => {
          const baseViewport = page.getViewport({ scale: 1.0, rotation });
          const containerW = containerRef.current?.clientWidth || 860;
          const containerH = containerRef.current?.clientHeight || 540;
          let targetScale = zoom;
          if (fitMode === 'width') {
            targetScale = Math.max(0.5, (containerW - 48) / baseViewport.width);
          } else if (fitMode === 'page') {
            targetScale = Math.max(
              0.5,
              Math.min(
                (containerW - 48) / baseViewport.width,
                (containerH - 48) / baseViewport.height
              )
            );
          }
          const viewport = page.getViewport({ scale: targetScale, rotation });
          setActiveViewportScale(targetScale);
          canvas.width = Math.floor(viewport.width);
          canvas.height = Math.floor(viewport.height);
          const ctx = canvas.getContext('2d');
          if (!ctx) return;

          const task = page.render({ canvasContext: ctx, viewport });
          renderTaskRef.current = task;
          return task.promise;
        })
        .catch((err: any) => {
          if (err?.name !== 'RenderingCancelledException') {
            setErrorMsg('Unable to render PDF page. Showing sheet blueprint preview.');
          }
        })
        .finally(() => {
          setRendering(false);
        });
      return;
    }

    const baseW = 960;
    const baseH = 540;
    const scale = fitMode === 'custom' ? zoom : 1.0;
    canvas.width = Math.round(baseW * scale);
    canvas.height = Math.round(baseH * scale);
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const drawFallback = (img?: HTMLImageElement) => {
      ctx.save();
      ctx.scale(scale, scale);
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, baseW, baseH);
      ctx.strokeStyle = '#0f172a';
      ctx.lineWidth = 2;
      ctx.strokeRect(14, 14, baseW - 28, baseH - 28);
      const tbX = baseW - 165;
      ctx.lineWidth = 1.2;
      ctx.strokeRect(20, 20, baseW - 40, baseH - 40);
      ctx.beginPath();
      ctx.moveTo(tbX, 20);
      ctx.lineTo(tbX, baseH - 20);
      ctx.stroke();

      if (img) {
        const aw = tbX - 42;
        const ah = baseH - 56;
        const r = Math.min(aw / img.width, ah / img.height);
        ctx.drawImage(
          img,
          28 + (aw - img.width * r) / 2,
          28 + (ah - img.height * r) / 2,
          img.width * r,
          img.height * r
        );
      } else {
        ctx.fillStyle = '#f8fafc';
        ctx.fillRect(36, 36, 420, 290);
        ctx.strokeStyle = '#334155';
        ctx.strokeRect(36, 36, 420, 290);
        ctx.strokeStyle = '#0284c7';
        ctx.beginPath();
        ctx.moveTo(64, 72);
        ctx.lineTo(428, 72);
        ctx.stroke();
        ctx.fillStyle = '#0284c7';
        ctx.font = 'bold 10px monospace';
        ctx.fillText("12'-6\" [3810mm] OVERALL ELEVATION (V.I.F.)", 120, 65);
        ctx.strokeStyle = '#0f172a';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(64, 92, 364, 175);
        for (let i = 1; i < 4; i++) {
          ctx.beginPath();
          ctx.moveTo(64 + i * 91, 92);
          ctx.lineTo(64 + i * 91, 267);
          ctx.stroke();
        }
        ctx.fillStyle = '#0f172a';
        ctx.font = 'bold 11px monospace';
        ctx.fillText(`1 · 2D FRONT ELEVATION — ${roomName.toUpperCase()}`, 44, 314);

        ctx.fillStyle = '#f8fafc';
        ctx.fillRect(474, 36, 305, 290);
        ctx.strokeStyle = '#334155';
        ctx.strokeRect(474, 36, 305, 290);
        ctx.strokeStyle = '#0f172a';
        ctx.strokeRect(500, 92, 250, 120);
        ctx.fillStyle = '#0f172a';
        ctx.font = 'bold 11px monospace';
        ctx.fillText(`2 · PLAN & SECTION (${workType.toUpperCase()})`, 484, 314);

        ctx.fillStyle = '#334155';
        ctx.font = 'bold 9.5px sans-serif';
        ctx.fillText('GENERAL MILLWORK NOTES (AWI PREMIUM GRADE):', 38, 366);
        ctx.font = '9px monospace';
        ctx.fillText('1. ALL FIELD DIMENSIONS TO BE VERIFIED (V.I.F.) PRIOR TO FABRICATION.', 38, 384);
        ctx.fillText('2. PROVIDE 19mm (3/4") SCRIBE FILLERS AT ALL ADJACENT WALL PARTITIONS.', 38, 400);
        ctx.fillText(
          `3. ACTIVE SHEET: ${drawing?.file_name || `${workOrderNumber}_SHOP_DRAWING.PDF`} (PAGE ${pageNumber}/${totalPages})`,
          38,
          416
        );
      }

      ctx.fillStyle = '#0f172a';
      ctx.fillRect(tbX + 8, 30, 136, 26);
      ctx.fillStyle = '#ffffff';
      ctx.font = 'bold 11px sans-serif';
      ctx.fillText('QUADE CONNECT', tbX + 20, 47);

      ctx.fillStyle = '#0f172a';
      ctx.font = 'bold 9px monospace';
      ctx.fillText('PROJECT:', tbX + 10, 82);
      ctx.font = '9px sans-serif';
      ctx.fillText(projectTitle.slice(0, 22), tbX + 10, 96);

      ctx.font = 'bold 9px monospace';
      ctx.fillText('WORK ORDER:', tbX + 10, 130);
      ctx.font = 'bold 10px monospace';
      ctx.fillText(workOrderNumber, tbX + 10, 145);

      ctx.font = 'bold 9px monospace';
      ctx.fillText('ROOM / SCOPE:', tbX + 10, 180);
      ctx.font = '9px sans-serif';
      ctx.fillText(roomName.slice(0, 22), tbX + 10, 195);

      ctx.font = 'bold 9px monospace';
      ctx.fillText('SCALE: 3/4" = 1\'-0"', tbX + 10, 480);
      ctx.fillText(`SHEET: ${drawing?.version_label || 'REV 01'}`, tbX + 10, 500);
      ctx.restore();
    };

    if (blobUrl && mimeType.startsWith('image/')) {
      const img = new Image();
      img.onload = () => drawFallback(img);
      img.src = blobUrl;
    } else {
      drawFallback();
    }
  }, [
    pdfDoc,
    pageNumber,
    zoom,
    rotation,
    fitMode,
    blobUrl,
    mimeType,
    drawing,
    projectTitle,
    workOrderNumber,
    roomName,
    workType,
    totalPages,
  ]);

  const toggleFullscreen = () => {
    const el = containerRef.current;
    if (!el) return;
    if (!document.fullscreenElement) {
      el.requestFullscreen?.().then(() => setIsFullscreen(true)).catch(() => setIsFullscreen(true));
    } else {
      document.exitFullscreen?.().then(() => setIsFullscreen(false)).catch(() => setIsFullscreen(false));
    }
  };

  return (
    <div
      ref={containerRef}
      className={`bg-[#0a0a0a] border border-slate-800 rounded-lg flex flex-col overflow-hidden relative font-sans ${
        isFullscreen ? 'fixed inset-0 z-50 rounded-none' : 'h-full'
      }`}
    >
      {/* Top Sheet Header */}
      <div className="px-4 py-2 bg-[#141520] border-b border-slate-800 flex items-center justify-between gap-2 text-xs">
        <span className="inline-flex items-center gap-2 text-slate-100 font-medium truncate">
          <FileText className="w-4 h-4 text-indigo-400 shrink-0" />
          <span className="truncate">{drawing?.file_name || `${workOrderNumber} · Sheet`}</span>
        </span>
        <div className="flex items-center gap-2 shrink-0">
          {allDrawings.length > 1 && (
            <select
              value={drawing?.id || ''}
              aria-label="Select drawing sheet"
              onChange={(e) => {
                const found = allDrawings.find((d) => d.id === e.target.value);
                if (found) onSelectDrawing(found);
              }}
              className="bg-slate-900 border border-slate-800 rounded-md px-2 py-1 text-xs text-slate-100 max-w-[180px] focus:ring-2 focus:ring-indigo-500 focus:outline-none"
            >
              {allDrawings.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.file_name}
                </option>
              ))}
            </select>
          )}
          <span className="font-mono text-xs text-slate-400">
            {pageNumber}/{totalPages} &middot; {fitMode === 'custom' ? `${Math.round(zoom * 100)}%` : fitMode.toUpperCase()}
          </span>
        </div>
      </div>

      {/* Interactive Pan/Zoom + Measure/Markup Canvas Viewport */}
      <div
        onMouseDown={(e) => {
          if (kitMode !== 'view') return;
          setIsDragging(true);
          dragStartRef.current = { x: e.clientX - pan.x, y: e.clientY - pan.y };
        }}
        onMouseMove={(e) => {
          if (kitMode !== 'view' || !isDragging) return;
          setPan({
            x: e.clientX - dragStartRef.current.x,
            y: e.clientY - dragStartRef.current.y,
          });
        }}
        onMouseUp={() => setIsDragging(false)}
        onMouseLeave={() => setIsDragging(false)}
        onWheel={(e) => {
          if (e.ctrlKey) {
            e.preventDefault();
            setFitMode('custom');
            setZoom((z) =>
              Math.max(0.5, Math.min(3.0, Number((z + (e.deltaY < 0 ? 0.1 : -0.1)).toFixed(2))))
            );
          }
        }}
        className={`flex-1 bg-[#0a0a0a] overflow-auto flex items-center justify-center p-4 pb-20 relative min-h-[460px] ${
          kitMode === 'view' ? 'cursor-grab active:cursor-grabbing' : 'cursor-crosshair'
        }`}
      >
        {rendering && (
          <div className="absolute top-3 left-3 z-20 px-3 py-1 rounded-md bg-slate-900/90 border border-slate-800 text-xs text-indigo-400">
            Rendering page {pageNumber}...
          </div>
        )}
        {errorMsg && (
          <div className="absolute top-3 right-3 z-20 px-3 py-1 rounded-md bg-amber-500/10 border border-amber-500/20 text-amber-400 text-xs">
            {errorMsg}
          </div>
        )}
        {bluebeamToast && (
          <div className="absolute top-3 left-1/2 -translate-x-1/2 z-30 px-4 py-2 rounded-lg bg-[#141520] border border-[#36c9c0]/50 text-xs text-[#36c9c0] shadow-xl">
            {bluebeamToast}
          </div>
        )}
        <div
          className="relative inline-block"
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) rotate(${pdfDoc ? 0 : rotation}deg)`,
            transition: isDragging ? 'none' : 'transform 120ms ease-out',
          }}
        >
          <canvas ref={canvasRef} className="max-w-full rounded-[2px] bg-white block" />

          {/* Phase 9.3 Measure & Redline Markup SVG Overlay */}
          <svg
            ref={overlayRef}
            onMouseDown={(e) => {
              if (kitMode === 'view') return;
              e.stopPropagation();
              const pt = getLocalSvgPoint(e);
              if (kitMode === 'measure') {
                setDraftMeasure({ x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y });
              } else if (kitMode === 'markup') {
                setDraftBox({ x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y });
              }
            }}
            onMouseMove={(e) => {
              if (kitMode === 'measure' && draftMeasure) {
                const pt = getLocalSvgPoint(e);
                setDraftMeasure({ ...draftMeasure, x2: pt.x, y2: pt.y });
              } else if (kitMode === 'markup' && draftBox) {
                const pt = getLocalSvgPoint(e);
                setDraftBox({ ...draftBox, x2: pt.x, y2: pt.y });
              }
            }}
            onMouseUp={() => {
              if (kitMode === 'measure' && draftMeasure) {
                const dx = draftMeasure.x2 - draftMeasure.x1;
                const dy = draftMeasure.y2 - draftMeasure.y1;
                const pxDist = Math.hypot(dx, dy);
                if (pxDist > 4) {
                  // PDF default user space: 72 pt = 1 inch, scaled by activeViewportScale
                  const inches = Number((pxDist / (72 * Math.max(0.25, activeViewportScale))).toFixed(2));
                  setMeasureLines((prev) => [...prev, { ...draftMeasure, inches }]);
                }
                setDraftMeasure(null);
              } else if (kitMode === 'markup' && draftBox) {
                const x = Math.min(draftBox.x1, draftBox.x2);
                const y = Math.min(draftBox.y1, draftBox.y2);
                const w = Math.abs(draftBox.x2 - draftBox.x1);
                const h = Math.abs(draftBox.y2 - draftBox.y1);
                if (w > 4 && h > 4) {
                  setMarkupBoxes((prev) => [...prev, { x, y, w, h }]);
                }
                setDraftBox(null);
              }
            }}
            className={`absolute inset-0 w-full h-full ${
              kitMode === 'view' ? 'pointer-events-none' : 'pointer-events-auto'
            }`}
          >
            {measureLines.map((m, i) => (
              <g key={`m-${i}`}>
                <line x1={m.x1} y1={m.y1} x2={m.x2} y2={m.y2} stroke="#36c9c0" strokeWidth={2} />
                <circle cx={m.x1} cy={m.y1} r={3.5} fill="#36c9c0" />
                <circle cx={m.x2} cy={m.y2} r={3.5} fill="#36c9c0" />
                <rect
                  x={(m.x1 + m.x2) / 2 - 34}
                  y={(m.y1 + m.y2) / 2 - 12}
                  width={68}
                  height={18}
                  rx={4}
                  fill="#141520"
                  stroke="#36c9c0"
                />
                <text
                  x={(m.x1 + m.x2) / 2}
                  y={(m.y1 + m.y2) / 2 + 1}
                  textAnchor="middle"
                  fill="#36c9c0"
                  fontSize="10"
                  fontFamily="monospace"
                >
                  {m.inches}&quot;
                </text>
              </g>
            ))}
            {draftMeasure && (
              <line
                x1={draftMeasure.x1}
                y1={draftMeasure.y1}
                x2={draftMeasure.x2}
                y2={draftMeasure.y2}
                stroke="#36c9c0"
                strokeWidth={2}
                strokeDasharray="4 3"
              />
            )}
            {markupBoxes.map((b, i) => (
              <rect
                key={`b-${i}`}
                x={b.x}
                y={b.y}
                width={b.w}
                height={b.h}
                fill="rgba(244,63,94,0.12)"
                stroke="#f43f5e"
                strokeWidth={2}
              />
            ))}
            {draftBox && (
              <rect
                x={Math.min(draftBox.x1, draftBox.x2)}
                y={Math.min(draftBox.y1, draftBox.y2)}
                width={Math.abs(draftBox.x2 - draftBox.x1)}
                height={Math.abs(draftBox.y2 - draftBox.y1)}
                fill="rgba(244,63,94,0.12)"
                stroke="#f43f5e"
                strokeWidth={2}
                strokeDasharray="4 3"
              />
            )}
          </svg>
        </div>

        {/* Floating Bottom Glassmorphism View Kit Toolbar */}
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-[#141520]/90 backdrop-blur-md rounded-full shadow-2xl px-3 py-1.5 flex items-center gap-1.5 z-30 border border-[#25273a]">
          {/* 3 View Kit Modes: View | Measure | Markup */}
          <button
            type="button"
            onClick={() => setKitMode('view')}
            title="View Mode (Pan & Zoom)"
            className={`px-2.5 py-1.5 rounded-full text-xs font-medium inline-flex items-center gap-1 transition-colors ${
              kitMode === 'view'
                ? 'bg-[#36c9c0]/15 text-[#36c9c0] border border-[#36c9c0]/40'
                : 'text-slate-300 hover:text-white'
            }`}
          >
            <Move className="w-3.5 h-3.5" />
            <span>View</span>
          </button>
          <button
            type="button"
            onClick={() => setKitMode('measure')}
            title="Measure Kit (Draw line to measure distance)"
            className={`px-2.5 py-1.5 rounded-full text-xs font-medium inline-flex items-center gap-1 transition-colors ${
              kitMode === 'measure'
                ? 'bg-[#36c9c0]/15 text-[#36c9c0] border border-[#36c9c0]/40'
                : 'text-slate-300 hover:text-white'
            }`}
          >
            <Ruler className="w-3.5 h-3.5" />
            <span>Measure</span>
          </button>
          <button
            type="button"
            onClick={() => setKitMode('markup')}
            title="Markup Kit (Draw redline boxes)"
            className={`px-2.5 py-1.5 rounded-full text-xs font-medium inline-flex items-center gap-1 transition-colors ${
              kitMode === 'markup'
                ? 'bg-[#36c9c0]/15 text-[#36c9c0] border border-[#36c9c0]/40'
                : 'text-slate-300 hover:text-white'
            }`}
          >
            <Pencil className="w-3.5 h-3.5" />
            <span>Markup</span>
          </button>
          {(measureLines.length > 0 || markupBoxes.length > 0) && (
            <button
              type="button"
              onClick={() => {
                setMeasureLines([]);
                setMarkupBoxes([]);
              }}
              title="Clear measurements & redlines"
              className="p-1.5 rounded-full text-rose-400 hover:bg-rose-500/15"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          <div className="w-px h-5 bg-[#25273a] mx-1" />
          <button
            type="button"
            onClick={() => {
              setFitMode('custom');
              setZoom((z) => Math.max(0.5, Number((z - 0.2).toFixed(2))));
            }}
            aria-label="Zoom out"
            title="Zoom out"
            className={ICON_BTN_CLS}
          >
            <ZoomOut className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => {
              setFitMode('custom');
              setZoom((z) => Math.min(3.0, Number((z + 0.2).toFixed(2))));
            }}
            aria-label="Zoom in"
            title="Zoom in"
            className={ICON_BTN_CLS}
          >
            <ZoomIn className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setRotation((r) => (r + 90) % 360)}
            aria-label="Rotate 90 degrees"
            title="Rotate 90 degrees"
            className={ICON_BTN_CLS}
          >
            <RotateCw className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
            disabled={pageNumber <= 1}
            aria-label="Previous page"
            title="Previous page"
            className={ICON_BTN_CLS}
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => setPageNumber((p) => Math.min(totalPages, p + 1))}
            disabled={pageNumber >= totalPages}
            aria-label="Next page"
            title="Next page"
            className={ICON_BTN_CLS}
          >
            <ChevronRight className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => void handleOpenInBluebeam()}
            title="Open in Bluebeam Studio Desktop"
            className="px-2.5 py-1.5 rounded-full bg-[#a98ae8]/15 border border-[#a98ae8]/40 text-[#a98ae8] hover:bg-[#a98ae8]/25 text-xs font-medium inline-flex items-center gap-1"
          >
            <ExternalLink className="w-3.5 h-3.5" />
            <span>Bluebeam</span>
          </button>
          {blobUrl && (
            <a
              href={blobUrl}
              download={drawing?.file_name || `${workOrderNumber}.pdf`}
              aria-label="Download PDF"
              title="Download PDF"
              className={ICON_BTN_CLS}
            >
              <Download className="w-4 h-4" />
            </a>
          )}
          <button
            type="button"
            onClick={() => window.print()}
            aria-label="Print sheet"
            title="Print sheet"
            className={ICON_BTN_CLS}
          >
            <Printer className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={toggleFullscreen}
            aria-label="Toggle fullscreen"
            title="Toggle fullscreen"
            className={ICON_BTN_CLS}
          >
            {isFullscreen ? <Minimize2 className="w-4 h-4" /> : <Maximize className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {/* Status Strip */}
      <div className="px-4 py-2 bg-[#141520] border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
        <span className="truncate">{drawing?.file_name || `${workOrderNumber} · Blueprint`}</span>
        <span className="inline-flex items-center gap-1.5">
          <Move className="w-3.5 h-3.5 text-indigo-400" />
          <span>Drag to pan</span>
        </span>
      </div>
    </div>
  );
}
