import React, { useEffect, useRef, useState } from 'react';
import {
  ZoomIn,
  ZoomOut,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
  Maximize2,
  FileText,
  Upload,
} from 'lucide-react';
import type { WorkOrderDrawingDocument } from '../lib/api';

declare global {
  interface Window {
    pdfjsLib?: any;
  }
}

interface CanvasPdfViewerProps {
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

function loadPdfJsFromCdn(): Promise<any> {
  if (typeof window === 'undefined') return Promise.reject(new Error('No window'));
  if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);

  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${PDFJS_CDN}"]`);
    if (existing) {
      existing.addEventListener('load', () => resolve(window.pdfjsLib));
      existing.addEventListener('error', () => reject(new Error('pdfjs load error')));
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
    script.onerror = () => reject(new Error('Could not load pdf.js CDN'));
    document.head.appendChild(script);
  });
}

export default function CanvasPdfViewer({
  drawing,
  allDrawings,
  onSelectDrawing,
  blobUrl,
  arrayBuffer,
  mimeType,
}: CanvasPdfViewerProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [zoom, setZoom] = useState<number>(100);
  const [pageNumber, setPageNumber] = useState<number>(1);
  const [totalPages, setTotalPages] = useState<number>(1);
  const [pdfDoc, setPdfDoc] = useState<any>(null);
  const [renderedViaPdfJs, setRenderedViaPdfJs] = useState<boolean>(false);
  const [pdfLoadFailed, setPdfLoadFailed] = useState<boolean>(false);

  const currentIdx = drawing
    ? allDrawings.findIndex((d) => d.id === drawing.id)
    : -1;
  const prevDrawing = currentIdx > 0 ? allDrawings[currentIdx - 1] : null;
  const nextDrawing =
    currentIdx >= 0 && currentIdx < allDrawings.length - 1
      ? allDrawings[currentIdx + 1]
      : null;

  const isPdf = Boolean(
    drawing &&
      (mimeType.includes('pdf') ||
        (drawing.file_name || '').toLowerCase().endsWith('.pdf'))
  );

  const isImage = Boolean(
    drawing &&
      (mimeType.startsWith('image/') ||
        /\.(png|jpg|jpeg|webp|gif)$/i.test(drawing.file_name || ''))
  );

  // Load real PDF document via pdf.js when arrayBuffer changes
  useEffect(() => {
    let cancelled = false;
    setPageNumber(1);
    setTotalPages(1);
    setPdfDoc(null);
    setRenderedViaPdfJs(false);
    setPdfLoadFailed(false);

    if (!drawing || !arrayBuffer || !isPdf) {
      return;
    }

    loadPdfJsFromCdn()
      .then(async (pdfjsLib) => {
        if (cancelled) return;
        const copy = arrayBuffer.slice(0);
        const loadingTask = pdfjsLib.getDocument({ data: copy });
        const doc = await loadingTask.promise;
        if (cancelled) return;
        setPdfDoc(doc);
        setTotalPages(doc.numPages || 1);
      })
      .catch(() => {
        if (!cancelled) {
          setPdfDoc(null);
          setRenderedViaPdfJs(false);
          setPdfLoadFailed(true);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [arrayBuffer, isPdf, drawing?.id]);

  // Render real PDF page onto <canvas>
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !pdfDoc) return;
    const scaleFactor = zoom / 100;
    let cancelled = false;

    pdfDoc
      .getPage(pageNumber)
      .then((page: any) => {
        if (cancelled) return;
        const viewport = page.getViewport({ scale: 1.35 * scaleFactor });
        canvas.width = viewport.width;
        canvas.height = viewport.height;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        return page.render({ canvasContext: ctx, viewport }).promise;
      })
      .then(() => {
        if (!cancelled) setRenderedViaPdfJs(true);
      })
      .catch(() => {
        if (!cancelled) setPdfLoadFailed(true);
      });

    return () => {
      cancelled = true;
    };
  }, [pdfDoc, pageNumber, zoom]);

  return (
    <div className="flex flex-col flex-1 w-full h-full bg-[#12131e] border border-slate-800 rounded-lg overflow-hidden">
      {/* Top Viewer Toolbar */}
      <div className="h-11 bg-[#141520] border-b border-slate-800 px-4 flex items-center justify-between text-xs shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <span className="font-semibold text-white flex items-center gap-1.5 truncate">
            <FileText className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
            <span className="truncate">{drawing ? drawing.file_name : 'No drawing selected'}</span>
          </span>
          {drawing && (
            <span className="px-2 py-0.5 rounded bg-slate-800 text-emerald-300 font-mono text-[10px] font-medium shrink-0">
              {renderedViaPdfJs ? 'PDF Canvas' : isImage ? 'Image View' : 'Document View'}
            </span>
          )}
        </div>

        {/* Zoom & Page Navigation Controls */}
        {drawing && (
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(50, z - 25))}
              className="p-1.5 rounded bg-[#1b1c2b] hover:bg-slate-800 text-slate-400 hover:text-white transition"
              title="Zoom Out"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <span className="font-mono text-[11px] text-white min-w-[44px] text-center">
              {zoom}%
            </span>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(200, z + 25))}
              className="p-1.5 rounded bg-[#1b1c2b] hover:bg-slate-800 text-slate-400 hover:text-white transition"
              title="Zoom In"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setZoom(100)}
              className="p-1.5 rounded bg-[#1b1c2b] hover:bg-slate-800 text-slate-400 hover:text-white transition"
              title="Reset Zoom"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>

            {isPdf && (
              <>
                <div className="h-4 w-px bg-slate-800 mx-1" />
                <button
                  type="button"
                  disabled={pageNumber <= 1}
                  onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
                  className="p-1.5 rounded bg-[#1b1c2b] hover:bg-slate-800 text-slate-400 hover:text-white disabled:opacity-40 transition"
                  title="Previous Page"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                </button>
                <span className="font-mono text-[11px] text-slate-200">
                  Page {pageNumber} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={pageNumber >= totalPages}
                  onClick={() => setPageNumber((p) => Math.min(totalPages, p + 1))}
                  className="p-1.5 rounded bg-[#1b1c2b] hover:bg-slate-800 text-slate-400 hover:text-white disabled:opacity-40 transition"
                  title="Next Page"
                >
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </>
            )}
          </div>
        )}
      </div>

      {/* Main Sheet Stage — NO fake/default blueprint image */}
      <div className="flex-1 w-full h-full relative flex items-center justify-center p-4 overflow-auto bg-[#0b0d14]">
        {!drawing ? (
          <div className="text-center max-w-sm space-y-2.5 p-6 rounded-lg border border-dashed border-slate-800 bg-[#141520]/60">
            <Upload className="w-7 h-7 text-slate-500 mx-auto" />
            <div className="text-sm font-medium text-slate-200">No Shop Drawing Uploaded</div>
            <p className="text-xs text-slate-400 leading-relaxed">
              Upload a real PDF or image shop drawing from the panel on the right, or select an existing uploaded revision to inspect it here.
            </p>
          </div>
        ) : (
          <>
            {allDrawings.length > 1 && (
              <button
                type="button"
                disabled={!prevDrawing}
                onClick={() => prevDrawing && onSelectDrawing(prevDrawing)}
                className="hidden xl:flex items-center gap-1.5 absolute left-3 z-10 p-2 rounded-md bg-[#181926]/90 hover:bg-slate-800 border border-slate-700 text-slate-300 hover:text-white disabled:opacity-30 transition shadow-lg"
                title={prevDrawing ? `Previous: ${prevDrawing.file_name}` : 'First sheet'}
              >
                <ChevronLeft className="w-4 h-4 text-indigo-400" />
              </button>
            )}

            <div className="flex-1 w-full h-full flex items-center justify-center overflow-auto">
              {isImage && blobUrl ? (
                <img
                  src={blobUrl}
                  alt={drawing.file_name}
                  className="block mx-auto max-w-full max-h-full object-contain rounded shadow-xl bg-white"
                  style={{ transform: `scale(${zoom / 100})`, transformOrigin: 'center center' }}
                />
              ) : isPdf && pdfDoc ? (
                <canvas
                  ref={canvasRef}
                  className={
                    zoom <= 100
                      ? 'block bg-white mx-auto w-full h-full max-w-full max-h-full object-contain rounded shadow-xl'
                      : 'block bg-white mx-auto rounded shadow-xl'
                  }
                  style={
                    zoom <= 100
                      ? { width: `${zoom}%`, height: 'auto', maxHeight: '100%' }
                      : undefined
                  }
                />
              ) : blobUrl && (pdfLoadFailed || isPdf) ? (
                <iframe
                  title={drawing.file_name}
                  src={blobUrl}
                  className="w-full h-full min-h-[480px] bg-white border-0 rounded"
                />
              ) : (
                <div className="text-xs text-slate-400 text-center space-y-2">
                  <div>Loading {drawing.file_name}...</div>
                  {blobUrl && (
                    <a
                      href={blobUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-indigo-400 hover:underline inline-block"
                    >
                      Open file in new tab
                    </a>
                  )}
                </div>
              )}
            </div>

            {allDrawings.length > 1 && (
              <button
                type="button"
                disabled={!nextDrawing}
                onClick={() => nextDrawing && onSelectDrawing(nextDrawing)}
                className="hidden xl:flex items-center gap-1.5 absolute right-3 z-10 p-2 rounded-md bg-[#181926]/90 hover:bg-slate-800 border border-slate-700 text-slate-300 hover:text-white disabled:opacity-30 transition shadow-lg"
                title={nextDrawing ? `Next: ${nextDrawing.file_name}` : 'Last sheet'}
              >
                <ChevronRight className="w-4 h-4 text-indigo-400" />
              </button>
            )}
          </>
        )}
      </div>

      {/* Bottom S3 Key & Sheet Strip */}
      <div className="px-4 py-2 bg-[#141520] border-t border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <div className="font-mono truncate">
          {drawing ? (
            <>
              S3 Path: <span className="text-emerald-300">{drawing.s3_key}</span>
            </>
          ) : (
            <span>Awaiting drawing upload</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span>Sheets Uploaded: {allDrawings.length}</span>
          {drawing && blobUrl && (
            <a
              href={blobUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="text-indigo-400 hover:underline flex items-center gap-1 font-semibold"
            >
              <Maximize2 className="w-3 h-3" />
              <span>Full Tab</span>
            </a>
          )}
        </div>
      </div>
    </div>
  );
}
