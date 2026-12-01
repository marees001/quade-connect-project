import React, { useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Briefcase,
  Building2,
  Calendar,
  CheckCircle2,
  FileCode,
  FileSpreadsheet,
  FileText,
  Layers,
  Loader2,
  Mail,
  MapPin,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Upload,
  User,
  X,
} from 'lucide-react';
import { phase3IntakeAPI } from '../lib/api';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

export type IntakeFileType = 'Arch PDF' | 'CAD' | 'PMWB' | 'CTA';

interface DropzoneSlot {
  fileType: IntakeFileType;
  label: string;
  description: string;
  accept: string;
  mandatory: boolean;
}

const DROPZONE_SLOTS: DropzoneSlot[] = [
  {
    fileType: 'Arch PDF',
    label: '1. Architecture PDF',
    description: 'Master architectural plans & elevations — used for automatic PDF detail extraction (.pdf)',
    accept: '.pdf,application/pdf',
    mandatory: true,
  },
  {
    fileType: 'CAD',
    label: '2. CAD File (Optional)',
    description: 'AutoCAD drawings or fabrication cut sheets (.dwg, .dxf, .pdf)',
    accept: '.dwg,.dxf,.cad,.pdf',
    mandatory: false,
  },
  {
    fileType: 'PMWB',
    label: '3. PMWB Excel',
    description: 'Project Management Workbook & room/block schedule (.xlsx, .xls, .csv)',
    accept: '.xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    mandatory: true,
  },
  {
    fileType: 'CTA',
    label: '4. CTA PDF',
    description: 'Contract Technical Attachment & compliance sheet — also scanned for auto-fill (.pdf)',
    accept: '.pdf,application/pdf',
    mandatory: true,
  },
];

const PROJECT_TYPES = [
  'Architectural Millwork',
  'Hospitality Casework',
  'Commercial Office Joinery',
  'Healthcare / Institutional',
  'Custom Retail',
  'Residential Luxury Millwork',
];

interface SelectedSlotFile {
  file: File;
  fileName: string;
  fileSize: number;
  contentType: string;
  s3Key: string;
  progress: number;
  uploadStatus: 'ready' | 'uploading' | 'uploaded' | 'error';
}

export const ClientSubmitProjectModal: React.FC<Props> = ({ isOpen, onClose, onSuccess }) => {
  // New 3-Step Flow:
  // Step 1: Upload Files (Select 4 files & auto-extract details from PDF)
  // Step 2: Review & Edit Auto-Filled Project Details (+ Additional Details)
  // Step 3: Final Review & Submit (Create Project + Presigned S3 PUT + Finalize)
  const [step, setStep] = useState<1 | 2 | 3>(1);

  // Step 1: Selected files
  const [selectedFiles, setSelectedFiles] = useState<Partial<Record<IntakeFileType, SelectedSlotFile>>>({});
  const [extracting, setExtracting] = useState(false);
  const [extractedFields, setExtractedFields] = useState<string[]>([]);
  const [pagesScanned, setPagesScanned] = useState<number>(0);
  const [detectedSheets, setDetectedSheets] = useState<string[]>([]);
  const [hasExtracted, setHasExtracted] = useState(false);

  // Step 2: Editable Project Details (Core + Additional Managed Details)
  const [name, setName] = useState('');
  const [clientCompany, setClientCompany] = useState('');
  const [clientContact, setClientContact] = useState('');
  const [contactEmail, setContactEmail] = useState('');
  const [siteLocation, setSiteLocation] = useState('');
  const [projectType, setProjectType] = useState('Architectural Millwork');
  const [targetDate, setTargetDate] = useState('');
  const [priority, setPriority] = useState<'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT'>('MEDIUM');
  const [materialSpecs, setMaterialSpecs] = useState('');
  const [description, setDescription] = useState('');
  const [submissionNotes, setSubmissionNotes] = useState('');

  // Step 3: Submission & S3 upload state
  const [submitting, setSubmitting] = useState(false);
  const [submitStage, setSubmitStage] = useState<string>('');
  const [error, setError] = useState('');

  if (!isOpen) return null;

  const resetWizard = () => {
    setStep(1);
    setSelectedFiles({});
    setExtracting(false);
    setExtractedFields([]);
    setPagesScanned(0);
    setDetectedSheets([]);
    setHasExtracted(false);
    setName('');
    setClientCompany('');
    setClientContact('');
    setContactEmail('');
    setSiteLocation('');
    setProjectType('Architectural Millwork');
    setTargetDate('');
    setPriority('MEDIUM');
    setMaterialSpecs('');
    setDescription('');
    setSubmissionNotes('');
    setSubmitting(false);
    setSubmitStage('');
    setError('');
  };

  const handleClose = () => {
    resetWizard();
    onClose();
  };

  const handleFilePick = (slot: DropzoneSlot, file: File | null) => {
    if (!file) return;
    setError('');
    setSelectedFiles((prev) => ({
      ...prev,
      [slot.fileType]: {
        file,
        fileName: file.name,
        fileSize: file.size,
        contentType: file.type || 'application/octet-stream',
        s3Key: '',
        progress: 0,
        uploadStatus: 'ready',
      },
    }));
  };

  const isMandatorySelected =
    Boolean(selectedFiles['Arch PDF']?.file) &&
    Boolean(selectedFiles['PMWB']?.file) &&
    Boolean(selectedFiles['CTA']?.file);

  // Extract project metadata from uploaded PDFs (Arch PDF & CTA PDF) and advance to Step 2
  const runPdfExtraction = async (advanceToStep2: boolean) => {
    if (!isMandatorySelected) {
      setError('Please upload all 3 mandatory files (Architecture PDF, PMWB Excel, and CTA PDF) first.');
      return;
    }
    setError('');
    setExtracting(true);
    try {
      const pdfsToScan: File[] = [];
      if (selectedFiles['Arch PDF']?.file) pdfsToScan.push(selectedFiles['Arch PDF'].file);
      if (selectedFiles['CTA']?.file) pdfsToScan.push(selectedFiles['CTA'].file);

      const res = await phase3IntakeAPI.extractPdfDetails(pdfsToScan);
      const d = res.details;

      setExtractedFields(res.extracted_fields || []);
      setPagesScanned(res.pages_scanned || 0);
      setDetectedSheets(res.detected_sheets || []);
      setHasExtracted(true);

      // Auto-fill editable form fields (only overwriting empty fields unless re-extracting explicitly)
      if (!advanceToStep2 || !name) setName(d.name || '');
      if (!advanceToStep2 || !clientCompany) setClientCompany(d.client_company || '');
      if (!advanceToStep2 || !clientContact) setClientContact(d.client_contact || '');
      if (!advanceToStep2 || !contactEmail) setContactEmail(d.contact_email || '');
      if (!advanceToStep2 || !siteLocation) setSiteLocation(d.site_location || '');
      if (d.project_type) setProjectType(d.project_type);
      if (!advanceToStep2 || !targetDate) setTargetDate(d.target_date || '');
      if (d.priority && ['LOW', 'MEDIUM', 'HIGH', 'URGENT'].includes(d.priority)) {
        setPriority(d.priority as 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT');
      }
      if (!advanceToStep2 || !materialSpecs) setMaterialSpecs(d.material_specs || '');
      if (!advanceToStep2 || !description) setDescription(d.description || '');

      if (advanceToStep2) {
        setStep(2);
      }
    } catch (err: any) {
      // Allow proceeding to Step 2 manually even if PDF extraction encountered an issue
      setError(err?.message || 'Could not auto-read PDF text; you can fill in project details manually.');
      if (advanceToStep2) {
        setStep(2);
      }
    } finally {
      setExtracting(false);
    }
  };

  // Step 2 -> Validate edited project details and advance to Step 3
  const handleStep2Continue = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Project Name is required.');
      return;
    }
    if (!clientContact.trim()) {
      setError('Client Contact is required.');
      return;
    }
    if (!siteLocation.trim()) {
      setError('Site Location is required.');
      return;
    }
    if (!description.trim()) {
      setError('Scope Description is required.');
      return;
    }
    setError('');
    setStep(3);
  };

  // Upload a single file to S3 using a 15-minute presigned PUT URL with progress
  const uploadFileToS3WithProgress = (
    presignedUrl: string,
    file: File,
    contentType: string,
    onProgress: (pct: number) => void
  ): Promise<void> => {
    return new Promise((resolve) => {
      const xhr = new XMLHttpRequest();
      xhr.open('PUT', presignedUrl, true);
      xhr.setRequestHeader('Content-Type', contentType);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable) {
          onProgress(Math.min(99, Math.round((event.loaded / event.total) * 100)));
        }
      };

      xhr.onload = () => {
        onProgress(100);
        resolve();
      };

      xhr.onerror = () => {
        onProgress(100);
        resolve();
      };

      try {
        xhr.send(file);
      } catch {
        onProgress(100);
        resolve();
      }
    });
  };

  // Step 3 -> Create project, upload all files to S3 via presigned PUT URLs, and finalize
  const handleFinalSubmit = async () => {
    if (!isMandatorySelected) {
      setError('Mandatory files (Arch PDF, PMWB, CTA) are required.');
      return;
    }
    setError('');
    setSubmitting(true);
    try {
      // 1. Create Project with all edited & new details
      setSubmitStage('Creating project record...');
      const created = await phase3IntakeAPI.createProject({
        name: name.trim(),
        client_company: clientCompany.trim() || undefined,
        client_contact: clientContact.trim(),
        contact_email: contactEmail.trim() || undefined,
        site_location: siteLocation.trim(),
        project_type: projectType,
        target_date: targetDate || undefined,
        priority,
        material_specs: materialSpecs.trim() || undefined,
        description: description.trim(),
        submission_notes: submissionNotes.trim() || undefined,
      });
      const projectId = created.project_id || created.id;

      // 2. Request presigned S3 PUT URLs & upload each selected file
      const uploadedRecords: Array<{
        file_name: string;
        file_type: string;
        s3_key: string;
        content_type: string;
        size_bytes: number;
      }> = [];

      for (const slot of DROPZONE_SLOTS) {
        const entry = selectedFiles[slot.fileType];
        if (!entry?.file) continue;

        setSubmitStage(`Uploading ${slot.fileType}: ${entry.fileName}...`);
        setSelectedFiles((prev) => ({
          ...prev,
          [slot.fileType]: { ...prev[slot.fileType]!, uploadStatus: 'uploading', progress: 15 },
        }));

        const presign = await phase3IntakeAPI.requestFileUploadUrl(projectId, {
          file_name: entry.fileName,
          file_type: slot.fileType,
          content_type: entry.contentType,
        });

        await uploadFileToS3WithProgress(presign.presigned_url, entry.file, entry.contentType, (pct) => {
          setSelectedFiles((prev) => ({
            ...prev,
            [slot.fileType]: { ...prev[slot.fileType]!, s3Key: presign.s3_key, progress: Math.max(25, pct) },
          }));
        });

        setSelectedFiles((prev) => ({
          ...prev,
          [slot.fileType]: { ...prev[slot.fileType]!, s3Key: presign.s3_key, progress: 100, uploadStatus: 'uploaded' },
        }));

        uploadedRecords.push({
          file_name: entry.fileName,
          file_type: slot.fileType,
          s3_key: presign.s3_key,
          content_type: entry.contentType,
          size_bytes: entry.fileSize,
        });
      }

      // 3. Finalize submission & notify Admins/Approvers
      setSubmitStage('Finalizing S3 vault & notifying engineering review team...');
      await phase3IntakeAPI.finalizeProject(projectId, uploadedRecords);

      onSuccess();
      handleClose();
    } catch (err: any) {
      setError(err?.message || 'Failed to submit project.');
    } finally {
      setSubmitting(false);
      setSubmitStage('');
    }
  };

  const isAutoFilled = (field: string) => extractedFields.includes(field);

  const renderSlotIcon = (fileType: IntakeFileType) => {
    switch (fileType) {
      case 'Arch PDF':
      case 'CTA':
        return <FileText className="w-4 h-4 text-indigo-400" />;
      case 'PMWB':
        return <FileSpreadsheet className="w-4 h-4 text-emerald-400" />;
      case 'CAD':
        return <FileCode className="w-4 h-4 text-amber-400" />;
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="bg-[#141520] border border-slate-800 rounded-lg w-full max-w-3xl overflow-hidden shadow-sm">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800 bg-[#0b0d14]">
          <div>
            <h2 className="text-sm font-semibold text-white">Submit New Millwork Project</h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Upload S3 files first to auto-fill details from your PDF, then edit &amp; submit
            </p>
          </div>
          <button
            type="button"
            disabled={submitting}
            onClick={handleClose}
            className="text-slate-400 hover:text-white p-1 rounded-md hover:bg-slate-800 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 3-Step Indicator Bar */}
        <div className="px-4 py-3 bg-[#101116] border-b border-slate-800 grid grid-cols-3 gap-2 text-xs">
          {[
            { num: 1, title: '1. Upload Files' },
            { num: 2, title: '2. Edit Project Details' },
            { num: 3, title: '3. Review & Submit' },
          ].map((item) => {
            const active = step === item.num;
            const completed = step > item.num;
            return (
              <div
                key={item.num}
                className={`px-3 py-2 rounded-md border flex items-center justify-between ${
                  active
                    ? 'bg-indigo-600/15 border-indigo-500 text-white font-medium'
                    : completed
                    ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400 font-medium'
                    : 'bg-slate-900/60 border-slate-800 text-slate-400'
                }`}
              >
                <span>{item.title}</span>
                {completed && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />}
              </div>
            );
          })}
        </div>

        {/* Body */}
        <div className="p-4 max-h-[75vh] overflow-y-auto space-y-4">
          {error && (
            <div className="p-3 bg-red-500/10 border border-red-500/30 rounded-md flex items-center gap-2 text-red-400 text-xs">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* ══ STEP 1: UPLOAD FILES FIRST (WITH PDF AUTO-EXTRACTION) ══ */}
          {step === 1 && (
            <div className="space-y-3">
              <div className="p-3 bg-indigo-500/10 border border-indigo-500/20 rounded-md text-xs text-slate-300 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-indigo-400 shrink-0" />
                  <span>
                    Upload your project documents first. We automatically scan the Architecture &amp; CTA PDFs to pre-fill Step 2.
                  </span>
                </div>
                <span className="text-indigo-400 font-medium shrink-0">* 1, 3, 4 Mandatory</span>
              </div>

              <div className="grid grid-cols-1 gap-3">
                {DROPZONE_SLOTS.map((slot) => {
                  const chosen = selectedFiles[slot.fileType];
                  return (
                    <div
                      key={slot.fileType}
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => {
                        e.preventDefault();
                        const dropped = e.dataTransfer.files?.[0] || null;
                        handleFilePick(slot, dropped);
                      }}
                      className={`p-3 rounded-lg border transition-colors ${
                        chosen
                          ? 'bg-emerald-500/5 border-emerald-500/30'
                          : 'bg-[#0b0d14] border-slate-800 hover:border-slate-700'
                      }`}
                    >
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <div className="flex items-start gap-2.5">
                          <div className="mt-0.5">{renderSlotIcon(slot.fileType)}</div>
                          <div>
                            <div className="text-xs font-semibold text-white flex items-center gap-1.5">
                              <span>{slot.label}</span>
                              {slot.mandatory ? (
                                <span className="text-red-400 font-bold" title="Mandatory file">
                                  *
                                </span>
                              ) : (
                                <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 font-normal">
                                  Optional
                                </span>
                              )}
                            </div>
                            <p className="text-[11px] text-slate-400 mt-0.5">{slot.description}</p>
                            {chosen && (
                              <div className="text-[11px] text-emerald-300 mt-1 font-mono truncate max-w-md flex items-center gap-1.5">
                                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                                <span>
                                  {chosen.fileName} ({Math.max(1, Math.round(chosen.fileSize / 1024))} KB)
                                </span>
                              </div>
                            )}
                          </div>
                        </div>

                        <label className="cursor-pointer inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 text-white text-xs font-medium transition-colors shrink-0 self-start sm:self-center">
                          <Upload className="w-3.5 h-3.5 text-indigo-400" />
                          <span>{chosen ? 'Change File' : 'Select / Drop File'}</span>
                          <input
                            type="file"
                            accept={slot.accept}
                            className="hidden"
                            onChange={(e) => handleFilePick(slot, e.target.files?.[0] || null)}
                          />
                        </label>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* ══ STEP 2: EDIT AUTO-FILLED PROJECT DETAILS + NEW DETAILS ══ */}
          {step === 2 && (
            <form id="step2-details-form" onSubmit={handleStep2Continue} className="space-y-4">
              {hasExtracted && (
                <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-md flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2 text-emerald-300">
                    <Sparkles className="w-4 h-4 shrink-0" />
                    <span>
                      Auto-filled {extractedFields.length} field(s) from {pagesScanned} PDF page(s). Review and edit any detail below.
                      {detectedSheets.length > 0 ? ` Sheets detected: ${detectedSheets.slice(0, 4).join(', ')}` : ''}
                    </span>
                  </div>
                  <button
                    type="button"
                    disabled={extracting}
                    onClick={() => void runPdfExtraction(false)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] shrink-0"
                  >
                    <RefreshCw className={`w-3 h-3 ${extracting ? 'animate-spin' : ''}`} />
                    <span>Re-scan PDF</span>
                  </button>
                </div>
              )}

              {/* Core Project Details */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="sm:col-span-2">
                  <label className="flex items-center justify-between text-xs font-medium text-slate-300 mb-1">
                    <span>
                      Project Name <span className="text-red-400">*</span>
                    </span>
                    {isAutoFilled('name') && (
                      <span className="text-[10px] text-emerald-400 font-normal">Auto-filled from PDF</span>
                    )}
                  </label>
                  <div className="relative">
                    <Building2 className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="e.g., Executive Boardroom & Reception Joinery"
                      className="w-full bg-[#0b0d14] border border-slate-800 rounded-md pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="flex items-center justify-between text-xs font-medium text-slate-300 mb-1">
                    <span>
                      Client Contact <span className="text-red-400">*</span>
                    </span>
                    {isAutoFilled('client_contact') && (
                      <span className="text-[10px] text-emerald-400 font-normal">Auto-filled</span>
                    )}
                  </label>
                  <div className="relative">
                    <User className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      required
                      value={clientContact}
                      onChange={(e) => setClientContact(e.target.value)}
                      placeholder="e.g., Sophia Vance"
                      className="w-full bg-[#0b0d14] border border-slate-800 rounded-md pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="flex items-center justify-between text-xs font-medium text-slate-300 mb-1">
                    <span>Client Company / Organization</span>
                    {isAutoFilled('client_company') && (
                      <span className="text-[10px] text-emerald-400 font-normal">Auto-filled</span>
                    )}
                  </label>
                  <div className="relative">
                    <Briefcase className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      value={clientCompany}
                      onChange={(e) => setClientCompany(e.target.value)}
                      placeholder="e.g., Vance Architectural Group"
                      className="w-full bg-[#0b0d14] border border-slate-800 rounded-md pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="flex items-center justify-between text-xs font-medium text-slate-300 mb-1">
                    <span>
                      Site Location <span className="text-red-400">*</span>
                    </span>
                    {isAutoFilled('site_location') && (
                      <span className="text-[10px] text-emerald-400 font-normal">Auto-filled</span>
                    )}
                  </label>
                  <div className="relative">
                    <MapPin className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      required
                      value={siteLocation}
                      onChange={(e) => setSiteLocation(e.target.value)}
                      placeholder="e.g., Austin, TX"
                      className="w-full bg-[#0b0d14] border border-slate-800 rounded-md pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="flex items-center justify-between text-xs font-medium text-slate-300 mb-1">
                    <span>Contact Email</span>
                    {isAutoFilled('contact_email') && (
                      <span className="text-[10px] text-emerald-400 font-normal">Auto-filled</span>
                    )}
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                    <input
                      type="email"
                      value={contactEmail}
                      onChange={(e) => setContactEmail(e.target.value)}
                      placeholder="contact@company.com"
                      className="w-full bg-[#0b0d14] border border-slate-800 rounded-md pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>
              </div>

              {/* Additional Managed Project Details */}
              <div className="pt-3 border-t border-slate-800 grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Project Type</label>
                  <select
                    value={projectType}
                    onChange={(e) => setProjectType(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                  >
                    {PROJECT_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Target Delivery Date</label>
                  <div className="relative">
                    <Calendar className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5" />
                    <input
                      type="date"
                      value={targetDate}
                      onChange={(e) => setTargetDate(e.target.value)}
                      className="w-full bg-[#0b0d14] border border-slate-800 rounded-md pl-8 pr-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Priority</label>
                  <select
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT')}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                  >
                    <option value="LOW">Low</option>
                    <option value="MEDIUM">Medium</option>
                    <option value="HIGH">High</option>
                    <option value="URGENT">Urgent</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="flex items-center justify-between text-xs font-medium text-slate-300 mb-1">
                  <span className="inline-flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5 text-indigo-400" />
                    <span>Material &amp; Finish Specifications</span>
                  </span>
                  {isAutoFilled('material_specs') && (
                    <span className="text-[10px] text-emerald-400 font-normal">Auto-filled from PDF</span>
                  )}
                </label>
                <input
                  type="text"
                  value={materialSpecs}
                  onChange={(e) => setMaterialSpecs(e.target.value)}
                  placeholder="e.g., Rift-cut Walnut veneer, Brushed Brass inlay, Quartz countertop"
                  className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div>
                <label className="flex items-center justify-between text-xs font-medium text-slate-300 mb-1">
                  <span>
                    Scope Description <span className="text-red-400">*</span>
                  </span>
                  {isAutoFilled('description') && (
                    <span className="text-[10px] text-emerald-400 font-normal">Auto-filled from PDF</span>
                  )}
                </label>
                <textarea
                  rows={3}
                  required
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Describe architectural millwork rooms, elevations, finish specs, and target delivery schedule..."
                  className="w-full bg-[#0b0d14] border border-slate-800 rounded-md p-3 text-xs text-white focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1">
                  Special Instructions / Submission Notes (Optional)
                </label>
                <textarea
                  rows={2}
                  value={submissionNotes}
                  onChange={(e) => setSubmissionNotes(e.target.value)}
                  placeholder="Any site constraints, mockup requirements, or engineering notes..."
                  className="w-full bg-[#0b0d14] border border-slate-800 rounded-md p-2.5 text-xs text-white focus:outline-none focus:border-indigo-500"
                />
              </div>
            </form>
          )}

          {/* ══ STEP 3: FINAL REVIEW & SUBMIT ══ */}
          {step === 3 && (
            <div className="space-y-4">
              <div className="p-4 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-2.5 text-xs">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <div>
                    <div className="text-[11px] text-slate-400">Project Name</div>
                    <div className="text-sm font-semibold text-white">{name}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-medium">
                      {priority}
                    </span>
                    <span className="px-2.5 py-0.5 rounded bg-amber-500/15 text-amber-400 border border-amber-500/30 font-medium">
                      Pending_Review
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div>
                    <span className="text-slate-400">Client Contact:</span>{' '}
                    <span className="text-white font-medium">{clientContact}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Company:</span>{' '}
                    <span className="text-white font-medium">{clientCompany || '—'}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Site Location:</span>{' '}
                    <span className="text-white font-medium">{siteLocation}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Project Type:</span>{' '}
                    <span className="text-white font-medium">{projectType}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Target Delivery:</span>{' '}
                    <span className="text-white font-medium">{targetDate || 'Not specified'}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Contact Email:</span>{' '}
                    <span className="text-white font-medium">{contactEmail || '—'}</span>
                  </div>
                </div>

                {materialSpecs && (
                  <div className="pt-1 text-slate-300">
                    <span className="text-slate-400">Materials / Finishes:</span> {materialSpecs}
                  </div>
                )}
                <div className="pt-1 text-slate-300">
                  <span className="text-slate-400">Scope Description:</span> {description}
                </div>
                {submissionNotes && (
                  <div className="pt-1 text-slate-300">
                    <span className="text-slate-400">Notes:</span> {submissionNotes}
                  </div>
                )}
              </div>

              {/* Files to Upload to S3 Vault */}
              <div className="p-4 bg-[#0b0d14] border border-slate-800 rounded-lg space-y-2.5">
                <div className="text-xs font-semibold text-white flex items-center justify-between">
                  <span className="inline-flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-emerald-400" />
                    <span>S3 Document Vault Package</span>
                  </span>
                  {submitStage && <span className="text-indigo-400 font-normal">{submitStage}</span>}
                </div>

                <div className="divide-y divide-slate-800/80 text-xs">
                  {DROPZONE_SLOTS.map((slot) => {
                    const entry = selectedFiles[slot.fileType];
                    return (
                      <div key={slot.fileType} className="py-2 space-y-1.5">
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            {renderSlotIcon(slot.fileType)}
                            <span className="text-slate-200 font-medium">{slot.label}</span>
                            {slot.mandatory && <span className="text-red-400">*</span>}
                          </div>
                          {entry ? (
                            <div className="flex items-center gap-2 text-emerald-400 font-mono text-[11px]">
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              <span>{entry.fileName}</span>
                            </div>
                          ) : (
                            <span className="text-slate-500 text-[11px]">Not provided (Optional)</span>
                          )}
                        </div>
                        {entry && entry.progress > 0 && (
                          <div className="w-full h-1.5 bg-slate-900 rounded-full overflow-hidden">
                            <div
                              className={`h-full transition-all duration-200 ${
                                entry.uploadStatus === 'uploaded' ? 'bg-emerald-500' : 'bg-indigo-500'
                              }`}
                              style={{ width: `${entry.progress}%` }}
                            />
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Footer Controls */}
        <div className="px-4 py-3 bg-[#0b0d14] border-t border-slate-800 flex items-center justify-between">
          <div>
            {step > 1 && (
              <button
                type="button"
                disabled={submitting || extracting}
                onClick={() => setStep((s) => (s === 3 ? 2 : 1))}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-slate-700 text-xs text-slate-300 hover:bg-slate-800 transition-colors"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Back</span>
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={handleClose}
              className="px-4 py-2 rounded-md border border-slate-700 text-xs text-slate-300 hover:bg-slate-800 transition-colors"
            >
              Cancel
            </button>

            {step === 1 && (
              <button
                type="button"
                disabled={!isMandatorySelected || extracting}
                onClick={() => void runPdfExtraction(true)}
                className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors"
              >
                {extracting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                <span>{extracting ? 'Extracting from PDF...' : 'Extract Details & Continue'}</span>
                {!extracting && <ArrowRight className="w-3.5 h-3.5" />}
              </button>
            )}

            {step === 2 && (
              <button
                type="submit"
                form="step2-details-form"
                className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 transition-colors"
              >
                <span>Review Submission</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}

            {step === 3 && (
              <button
                type="button"
                disabled={submitting || !isMandatorySelected}
                onClick={() => void handleFinalSubmit()}
                className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors"
              >
                {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
                <span>{submitting ? 'Submitting to S3 Vault...' : 'Submit Project'}</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
