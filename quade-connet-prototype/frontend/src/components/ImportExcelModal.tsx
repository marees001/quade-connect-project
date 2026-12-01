import React, { useRef, useState } from 'react';
import {
  X,
  FileSpreadsheet,
  Upload,
  Download,
  CheckCircle2,
  AlertCircle,
  Loader2,
} from 'lucide-react';
import { workOrderAPI } from '../lib/api';

interface ImportExcelModalProps {
  isOpen: boolean;
  projectId: string;
  projectNumber: string;
  onClose: () => void;
  onImported: () => void;
  onNotify?: (msg: string) => void;
}

export default function ImportExcelModal({
  isOpen,
  projectId,
  projectNumber,
  onClose,
  onImported,
  onNotify,
}: ImportExcelModalProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successInfo, setSuccessInfo] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleFilePick = (file: File | null) => {
    setErrorMsg(null);
    setSuccessInfo(null);
    if (!file) return;
    setSelectedFile(file);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0] || null;
    handleFilePick(file);
  };

  const handleUploadAndImport = async () => {
    if (!selectedFile) return;
    setUploading(true);
    setErrorMsg(null);
    setSuccessInfo(null);
    try {
      const res = await workOrderAPI.importExcelDirect(projectId, selectedFile);
      const msg = `Auto-generated ${res.created_count} Work Order(s) & WBS Breakdowns from ${selectedFile.name}!`;
      setSuccessInfo(msg);
      onNotify?.(msg);
      setSelectedFile(null);
      onImported();
      onClose();
    } catch (err: any) {
      setErrorMsg(err?.message || 'Excel/CSV import failed.');
    } finally {
      setUploading(false);
    }
  };

  const resetAndClose = () => {
    setSelectedFile(null);
    setErrorMsg(null);
    setSuccessInfo(null);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-[#141520] border border-slate-800 rounded-lg max-w-lg w-full shadow-sm overflow-hidden">
        {/* Header */}
        <div className="px-4 py-3 bg-[#101116] border-b border-slate-800 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <FileSpreadsheet className="w-4 h-4 text-emerald-400" />
              <span>Import Work Orders from Excel &middot; {projectNumber}</span>
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Download the `.xlsx` template, fill in rooms &amp; quantities, and upload to auto-generate Work Orders via the Estimation Engine.
            </p>
          </div>
          <button
            type="button"
            onClick={resetAndClose}
            className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-4 space-y-4">
          {/* Download Template Bar */}
          <div className="p-3 rounded-lg bg-[#0b0d14] border border-slate-800 flex items-center justify-between gap-3">
            <div className="text-xs">
              <div className="font-medium text-white">Standard Excel Template (.xlsx)</div>
              <div className="text-[11px] text-slate-400">
                Columns: Room Name, Work Type, Product Type, Quantity, Is Mockup, RFI Ref, Arch Ref
              </div>
            </div>
            <a
              href={workOrderAPI.getXlsxTemplateUrl()}
              download="quade_work_orders_template.xlsx"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 text-indigo-300 hover:text-white text-xs font-medium transition-colors shrink-0"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download Template</span>
            </a>
          </div>

          {/* Drag-and-Drop Zone */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={`border-2 border-dashed rounded-lg p-6 text-center cursor-pointer transition-colors flex flex-col items-center justify-center gap-2.5 ${
              isDragging
                ? 'border-indigo-500 bg-indigo-500/10'
                : selectedFile
                ? 'border-emerald-500/50 bg-emerald-500/5'
                : 'border-slate-700 hover:border-indigo-500 bg-[#0b0d14]'
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xls,.csv"
              className="hidden"
              onChange={(e) => handleFilePick(e.target.files?.[0] || null)}
            />
            <div className="w-10 h-10 rounded-lg bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center">
              <FileSpreadsheet className="w-5 h-5 text-emerald-400" />
            </div>

            {selectedFile ? (
              <div className="space-y-0.5">
                <div className="text-xs font-semibold text-white flex items-center justify-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  <span>{selectedFile.name}</span>
                </div>
                <div className="text-[11px] text-slate-400">
                  {(selectedFile.size / 1024).toFixed(1)} KB &middot; Click to replace file
                </div>
              </div>
            ) : (
              <div className="space-y-0.5">
                <div className="text-xs font-semibold text-white">
                  Drag &amp; drop your completed Excel file here
                </div>
                <div className="text-[11px] text-slate-400">
                  or click to browse (.xlsx, .xls, .csv)
                </div>
              </div>
            )}
          </div>

          {errorMsg && (
            <div className="p-3 rounded-md bg-red-500/10 border border-red-500/30 text-xs text-red-400 flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {successInfo && (
            <div className="p-3 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-400 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{successInfo}</span>
            </div>
          )}

          {/* Footer */}
          <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-800">
            <button
              type="button"
              onClick={resetAndClose}
              className="px-4 py-2 rounded-md border border-slate-700 text-xs text-slate-300 hover:bg-slate-800 transition-colors"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!selectedFile || uploading}
              onClick={() => void handleUploadAndImport()}
              className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 transition-colors disabled:opacity-50"
            >
              {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
              <span>{uploading ? 'Generating Work Orders...' : 'Import & Auto-Generate'}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
