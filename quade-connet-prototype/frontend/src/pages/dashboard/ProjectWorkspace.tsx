import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Folder,
  FolderPlus,
  Layers,
  FileText,
  FileSpreadsheet,
  FileCode,
  Image as ImageIcon,
  BookOpen,
  CheckSquare,
  MessageSquare,
  RefreshCw,
  ArrowLeft,
  Plus,
  Play,
  Square,
  Upload,
  CheckCircle2,
  XCircle,
  Eye,
  Download,
  Clock,
  Users,
  AlertTriangle,
  Trash2,
  GripVertical,
  StickyNote,
  Send,
  ShieldCheck,
  X,
} from 'lucide-react';
import {
  authAPI,
  projectAPI,
  workOrderAPI,
  engineerWorkOrderAPI,
  engineerPhase5API,
  qcReviewAPI,
  reviewWorkflowAPI,
  adminUsersAPI,
  projectWorkspaceAPI,
  notificationAPI,
  tokenManager,
  type ProjectRecord,
  type WorkOrderRecord,
  type AssignableUser,
  type TeamMemberRecord,
  type ProjectWorkspaceFileItem,
  type ProjectWorkspaceFilesResponse,
  type StickyNoteItem,
  type ActiveTimerSession,
  type NotificationItem,
  type WorkOrderDrawingDocument,
} from '../../lib/api';
import { resolveHomeRouteForRole } from '../../App';
import CanvasPdfViewer from '../../components/CanvasPdfViewer';
import ImportExcelModal from '../../components/ImportExcelModal';

type WorkspaceTabKey = 'details' | 'work-orders' | 'shop-drawings' | 'files' | 'notes';

function normalizeTabParam(raw?: string | null): WorkspaceTabKey {
  const val = (raw || '').toLowerCase();
  if (val === 'work-orders' || val === 'workorders') return 'work-orders';
  if (val === 'shop-drawings' || val === 'shop_drawings' || val === 'drawings')
    return 'shop-drawings';
  if (val === 'files' || val === 'input') return 'files';
  if (val === 'notes') return 'notes';
  return 'details';
}

function getStatusBadge(raw?: string): { label: string; className: string; dotClass: string } {
  const s = (raw || 'Pending').trim().toLowerCase();
  if (s in { approved: 1, 'qc approved': 1, qc_approved: 1, done: 1, completed: 1 }) {
    return {
      label: raw || 'Approved',
      className: 'bg-emerald-500/10 text-emerald-300 border border-emerald-500/25',
      dotClass: 'bg-emerald-400',
    };
  }
  if (s in { rejected: 1, qc_rejected: 1 }) {
    return {
      label: 'Rejected',
      className: 'bg-red-500/10 text-red-300 border border-red-500/25',
      dotClass: 'bg-red-400',
    };
  }
  if (s in { 'ready for qc': 1, ready_for_qc: 1, 'submitted for qc': 1, qc_review: 1 }) {
    return {
      label: 'Ready for QC',
      className: 'bg-indigo-500/10 text-indigo-300 border border-indigo-500/25',
      dotClass: 'bg-indigo-400',
    };
  }
  if (s in { 'in progress': 1, in_progress: 1 }) {
    return {
      label: 'In Progress',
      className: 'bg-amber-500/10 text-amber-300 border border-amber-500/25',
      dotClass: 'bg-amber-400',
    };
  }
  return {
    label: raw || 'Pending',
    className: 'bg-slate-800/80 text-slate-300 border border-slate-700/80',
    dotClass: 'bg-slate-400',
  };
}

const WORKFLOW_PIPELINE_STAGES = [
  { key: 'pending_review', label: 'Intake' },
  { key: 'approved', label: 'Approved' },
  { key: 'team_assigned', label: 'Team Assigned' },
  { key: 'in_progress', label: 'Engineering' },
  { key: 'qc_review', label: 'QC Review' },
  { key: 'client_review', label: 'Client Sign-Off' },
  { key: 'approved_released', label: 'Released' },
];

function getWorkflowStageIndex(state?: string | null): number {
  const s = (state || 'pending_review').toLowerCase();
  const idx = WORKFLOW_PIPELINE_STAGES.findIndex((st) => st.key === s);
  if (idx >= 0) return idx;
  if (s === 'production_field' || s === 'closeout' || s === 'archived') return WORKFLOW_PIPELINE_STAGES.length - 1;
  return 0;
}

function formatDuration(totalSeconds: number): string {
  const hrs = Math.floor(totalSeconds / 3600);
  const mins = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  return [hrs, mins, secs].map((v) => String(v).padStart(2, '0')).join(':');
}

function getFileFormatIcon(fileName: string) {
  const lower = (fileName || '').toLowerCase();
  if (lower.endsWith('.pdf')) {
    return <FileText className="w-4 h-4 text-rose-400 shrink-0" />;
  }
  if (lower.endsWith('.xlsx') || lower.endsWith('.xls') || lower.endsWith('.csv')) {
    return <FileSpreadsheet className="w-4 h-4 text-emerald-400 shrink-0" />;
  }
  if (lower.endsWith('.dwg') || lower.endsWith('.dxf') || lower.endsWith('.cad')) {
    return <FileCode className="w-4 h-4 text-amber-400 shrink-0" />;
  }
  if (/\.(png|jpg|jpeg|webp|gif)$/i.test(lower)) {
    return <ImageIcon className="w-4 h-4 text-sky-400 shrink-0" />;
  }
  return <FileText className="w-4 h-4 text-indigo-400 shrink-0" />;
}

const STICKY_COLORS: Record<'yellow' | 'pink' | 'blue', { card: string; swatch: string; label: string }> = {
  yellow: {
    card: 'bg-yellow-200/10 border border-yellow-500/30 text-yellow-100',
    swatch: 'bg-yellow-400',
    label: 'Yellow',
  },
  pink: {
    card: 'bg-pink-200/10 border border-pink-500/30 text-pink-100',
    swatch: 'bg-pink-400',
    label: 'Pink',
  },
  blue: {
    card: 'bg-blue-200/10 border border-blue-500/30 text-blue-100',
    swatch: 'bg-blue-400',
    label: 'Blue',
  },
};

export default function ProjectWorkspace() {
  const { projectId } = useParams<{ projectId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const drawingInputRef = useRef<HTMLInputElement | null>(null);

  const activeTab = normalizeTabParam(searchParams.get('tab'));
  const focusedWorkOrderId = searchParams.get('workOrderId') || '';
  const focusedSheetId = searchParams.get('sheetId') || '';

  // Permanent single-role identity from JWT / login response (no role switching allowed)
  const userName = tokenManager.getUserName() || 'Team Member';
  const userRole = (tokenManager.getUserRole() || 'USER').toUpperCase();
  const isAdmin = userRole === 'ADMIN' || userRole === 'FINANCE';
  const isProductEngineer =
    userRole === 'PRODUCT_ENGINEER' ||
    userRole === 'TEAM_LEAD' ||
    userRole === 'PROJECT_MANAGER';
  const isEngineer = userRole === 'ENGINEER';
  const isQC = userRole === 'QC' || userRole === 'QC_REVIEWER';
  const isClient = userRole === 'CLIENT';
  const canManageWorkOrders = isAdmin || isProductEngineer;
  const canUploadDrawings = isAdmin || isProductEngineer || isEngineer;

  // Sticky Notes composer state
  const [newStickyText, setNewStickyText] = useState('');
  const [newStickyColor, setNewStickyColor] = useState<'yellow' | 'pink' | 'blue'>('yellow');
  const [savingSticky, setSavingSticky] = useState(false);

  // Drag-and-drop File Manager state
  const [draggedFileId, setDraggedFileId] = useState<string | null>(null);
  const [dropTargetKey, setDropTargetKey] = useState<string | null>(null);
  const [newSheetFolderName, setNewSheetFolderName] = useState('');
  const [customSheetFolders, setCustomSheetFolders] = useState<string[]>([]);

  // Import / Export Excel & Work Order status filter
  const [showImportExcelModal, setShowImportExcelModal] = useState(false);
  const [exportingExcel, setExportingExcel] = useState(false);
  const [woStatusFilter, setWoStatusFilter] = useState<string>('all');

  // Client Delivery & Diagram Submittal Modal state (Admin / PE / Team Lead)
  const [showClientSubmitModal, setShowClientSubmitModal] = useState(false);
  const [selectedDiagramIds, setSelectedDiagramIds] = useState<string[]>([]);
  const [clientSubmittalNotes, setClientSubmittalNotes] = useState('');
  const [forceSubmitToClient, setForceSubmitToClient] = useState(false);
  const [submittingToClient, setSubmittingToClient] = useState(false);

  // Notifications & active timer
  const [showNotifMenu, setShowNotifMenu] = useState(false);
  const [activeTimer, setActiveTimer] = useState<ActiveTimerSession | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [timerBusyId, setTimerBusyId] = useState<string | null>(null);

  // Create / Edit Work Order Modal state (Admin / PE / Team Lead)
  const [showWoModal, setShowWoModal] = useState(false);
  const [editingWo, setEditingWo] = useState<WorkOrderRecord | null>(null);
  const [woCode, setWoCode] = useState('');
  const [woDesc, setWoDesc] = useState('');
  const [woSheetId, setWoSheetId] = useState('A-101');
  const [woEstHours, setWoEstHours] = useState('8');
  const [woAssigneeId, setWoAssigneeId] = useState('');
  const [woQcReviewerId, setWoQcReviewerId] = useState('');
  const [woLevel, setWoLevel] = useState('L1');
  const [woElevationCount, setWoElevationCount] = useState('1');
  const [woWorkType, setWoWorkType] = useState('3D & 2D');
  const [woProductType, setWoProductType] = useState('Casework - Mischellaneous Product - Countertops - Type III');
  const [woIsMockup, setWoIsMockup] = useState(false);
  const [savingWo, setSavingWo] = useState(false);

  // Tab 3: Shop Drawings & Canvas PDF Viewer state
  const [selectedSheetId, setSelectedSheetId] = useState<string>('');
  const [selectedDrawingFile, setSelectedDrawingFile] =
    useState<ProjectWorkspaceFileItem | null>(null);
  const [drawingBlobUrl, setDrawingBlobUrl] = useState<string | null>(null);
  const [drawingArrayBuffer, setDrawingArrayBuffer] = useState<ArrayBuffer | null>(null);
  const [drawingMime, setDrawingMime] = useState<string>('application/pdf');
  const [uploadSheetId, setUploadSheetId] = useState<string>('A-101');
  const [uploadingDrawing, setUploadingDrawing] = useState(false);

  // QC Rejection Modal state
  const [showRejectModal, setShowRejectModal] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [qcBusy, setQcBusy] = useState(false);

  // Engineer 7-Item Internal QC & Submit to Formal QC Team state (right inside Shop Drawings)
  const [internalQcItems, setInternalQcItems] = useState<
    Array<{ item_key: string; item_label: string; status: 'Pass' | 'Fail' | 'Pending'; comment: string }>
  >([]);
  const [savingInternalQc, setSavingInternalQc] = useState(false);
  const [submittingToFormalQc, setSubmittingToFormalQc] = useState(false);

  const [toast, setToast] = useState<string | null>(null);

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  };

  const setTab = (tab: WorkspaceTabKey, extra?: Record<string, string>) => {
    const next: Record<string, string> = { tab, ...(extra || {}) };
    setSearchParams(next);
  };

  // Fast React Query workspace loader (instant routing + skeleton)
  const {
    data: workspaceData,
    isLoading: loading,
    error: queryError,
    refetch: refetchWorkspace,
  } = useQuery({
    queryKey: ['projectWorkspace', projectId, isClient],
    enabled: Boolean(projectId),
    staleTime: 15000,
    queryFn: async () => {
      if (!projectId) throw new Error('Missing projectId');
      const [meRes, projRes, filesRes, stickyRes, notifList, unreadRes] = await Promise.all([
        authAPI.me().catch(() => null),
        projectAPI.get(projectId),
        projectWorkspaceAPI.listFiles(projectId),
        projectWorkspaceAPI.listStickyNotes(projectId).catch(() => ({ project_id: projectId, notes: [] })),
        notificationAPI.list().catch(() => []),
        notificationAPI.unreadCount().catch(() => ({ unread: 0 })),
      ]);

      let wos: WorkOrderRecord[] = [];
      let members: TeamMemberRecord[] = [];
      let timer: ActiveTimerSession | null = null;
      let engs: AssignableUser[] = [];
      let qcs: AssignableUser[] = [];

      if (!isClient) {
        const [woRes, teamRes, timerRes, availRes] = await Promise.all([
          workOrderAPI.list(projectId).catch(() => []),
          reviewWorkflowAPI.getTeam(projectId).catch(() => ({ members: [] })),
          engineerWorkOrderAPI.getActiveTimer().catch(() => ({ active: null })),
          reviewWorkflowAPI
            .getAvailableMembers(projectId)
            .catch(async () => {
              const all = await adminUsersAPI.list().catch(() => []);
              return all
                .filter((u) => u.is_active)
                .map((u) => ({
                  id: u.id,
                  name: u.name,
                  email: u.email,
                  role: u.role,
                  role_enum: u.role.toUpperCase(),
                }));
            }),
        ]);
        wos = woRes;
        members = teamRes.members || [];
        timer = timerRes.active;
        engs = availRes.filter((u) => String(u.role || '').toLowerCase() === 'engineer');
        qcs = availRes.filter((u) => ['qc', 'qc_reviewer'].includes(String(u.role || '').toLowerCase()));
      }

      return {
        currentUserId: meRes?.id || '',
        project: projRes,
        filesData: filesRes,
        stickyNotes: stickyRes.notes || [],
        notifications: notifList,
        unreadCount: unreadRes.unread || 0,
        workOrders: wos,
        teamMembers: members,
        activeTimer: timer,
        engineers: engs,
        qcReviewers: qcs,
      };
    },
  });

  const currentUserId = workspaceData?.currentUserId || '';
  const project: ProjectRecord | null = workspaceData?.project || null;
  const filesData: ProjectWorkspaceFilesResponse = workspaceData?.filesData || {
    input: [],
    project_files: {},
  };
  const stickyNotes: StickyNoteItem[] = workspaceData?.stickyNotes || [];
  const notifications: NotificationItem[] = workspaceData?.notifications || [];
  const unreadCount: number = workspaceData?.unreadCount || 0;
  const workOrders: WorkOrderRecord[] = workspaceData?.workOrders || [];
  const teamMembers: TeamMemberRecord[] = workspaceData?.teamMembers || [];
  const engineers: AssignableUser[] = workspaceData?.engineers || [];
  const qcReviewers: AssignableUser[] = workspaceData?.qcReviewers || [];
  const errorMsg = queryError ? (queryError as Error).message : null;

  const loadWorkspace = useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: ['projectWorkspace', projectId] });
    await refetchWorkspace();
  }, [queryClient, projectId, refetchWorkspace]);

  // Sync timer & initial sheet selection when workspaceData loads
  useEffect(() => {
    if (!workspaceData) return;
    if (workspaceData.activeTimer) {
      setActiveTimer(workspaceData.activeTimer);
      setElapsedSeconds(workspaceData.activeTimer.elapsed_seconds || 0);
    } else {
      setActiveTimer(null);
    }
    const sheetsMap = workspaceData.filesData.project_files || {};
    const sheetKeys = Object.keys(sheetsMap);
    const targetSheet =
      (focusedSheetId && sheetsMap[focusedSheetId] ? focusedSheetId : '') ||
      selectedSheetId ||
      sheetKeys[0] ||
      'A-101';
    if (!selectedSheetId) {
      setSelectedSheetId(targetSheet);
      setUploadSheetId(targetSheet);
    }
    const sheetFiles = sheetsMap[targetSheet] || [];
    if (!selectedDrawingFile && sheetFiles.length > 0) {
      setSelectedDrawingFile(sheetFiles[sheetFiles.length - 1]);
    }
  }, [workspaceData, focusedSheetId, selectedSheetId, selectedDrawingFile]);

  // Live timer ticker
  useEffect(() => {
    if (!activeTimer || !activeTimer.is_running) return;
    const interval = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [activeTimer]);

  // Load selected shop drawing file into CanvasPdfViewer
  useEffect(() => {
    let activeBlob: string | null = null;
    setDrawingBlobUrl(null);
    setDrawingArrayBuffer(null);

    if (!selectedDrawingFile) return;

    projectWorkspaceAPI
      .fetchFileBlob(selectedDrawingFile.view_url)
      .then(({ blobUrl, mimeType, arrayBuffer }) => {
        activeBlob = blobUrl;
        setDrawingBlobUrl(blobUrl);
        setDrawingMime(mimeType);
        setDrawingArrayBuffer(arrayBuffer);
      })
      .catch(() => {
        setDrawingBlobUrl(null);
        setDrawingArrayBuffer(null);
      });

    return () => {
      if (activeBlob) URL.revokeObjectURL(activeBlob);
    };
  }, [selectedDrawingFile?.id]);

  const handleOpenWoModal = (wo?: WorkOrderRecord) => {
    if (wo) {
      setEditingWo(wo);
      setWoCode(wo.code || wo.wo_number);
      setWoDesc(wo.description || wo.title || wo.scope);
      setWoSheetId(wo.sheet_id || 'A-101');
      setWoEstHours(String(wo.estimated_hours ?? wo.estimated_engineer_hours ?? wo.budget_hours ?? 8));
      setWoAssigneeId(wo.assigned_engineer_id || wo.engineer_id || '');
      setWoQcReviewerId((wo as any).qc_reviewer_id || '');
      setWoLevel(wo.level || 'L1');
      setWoElevationCount(String(wo.elevation_count ?? 1));
      setWoWorkType(wo.work_type || '3D & 2D');
      setWoProductType(wo.product_type || 'Casework - Mischellaneous Product - Countertops - Type III');
      setWoIsMockup(Boolean(wo.is_mockup));
    } else {
      setEditingWo(null);
      setWoCode(`WO-${workOrders.length + 101}`);
      setWoDesc('');
      setWoSheetId('A-101');
      setWoEstHours('8');
      setWoAssigneeId(engineers[0]?.id || '');
      setWoQcReviewerId(qcReviewers[0]?.id || '');
      setWoLevel('L1');
      setWoElevationCount('1');
      setWoWorkType('3D & 2D');
      setWoProductType('Casework - Mischellaneous Product - Countertops - Type III');
      setWoIsMockup(false);
    }
    setShowWoModal(true);
  };

  const handleSaveWorkOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId) return;
    setSavingWo(true);
    try {
      const hrs = parseFloat(woEstHours) || 8;
      const elevCount = Math.max(1, parseInt(woElevationCount, 10) || 1);
      if (editingWo) {
        await workOrderAPI.update(editingWo.id, {
          title: woDesc.trim(),
          description: woDesc.trim(),
          room_name: woDesc.trim(),
          engineer_id: woAssigneeId || null,
          qc_reviewer_id: woQcReviewerId || null,
          estimated_engineer_hours: hrs,
          ...( {
            code: woCode.trim(),
            sheet_id: woSheetId.trim(),
            assigned_engineer_id: woAssigneeId || null,
            estimated_hours: hrs,
            level: woLevel.trim() || 'L1',
            elevation_count: elevCount,
            work_type: woWorkType,
            product_type: woProductType,
            is_mockup: woIsMockup,
          } as any ),
        });
        notify(`Updated Work Order ${woCode}.`);
      } else {
        await workOrderAPI.create(projectId, {
          title: woDesc.trim(),
          description: woDesc.trim(),
          ...( {
            code: woCode.trim(),
            sheet_id: woSheetId.trim() || 'A-101',
            assigned_engineer_id: woAssigneeId || null,
            engineer_id: woAssigneeId || null,
            qc_reviewer_id: woQcReviewerId || null,
            estimated_hours: hrs,
            estimated_engineer_hours: hrs,
            level: woLevel.trim() || 'L1',
            elevation_count: elevCount,
            work_type: woWorkType,
            product_type: woProductType,
            is_mockup: woIsMockup,
            status: woAssigneeId ? 'Assigned' : 'Pending',
          } as any ),
        });
        notify(`Created Work Order ${woCode}.`);
      }
      setShowWoModal(false);
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Failed to save work order.');
    } finally {
      setSavingWo(false);
    }
  };

  const handleExportWorkOrdersExcel = async () => {
    if (!project) return;
    setExportingExcel(true);
    try {
      await workOrderAPI.exportExcel(project.id, project.project_number);
      notify(`Exported work orders workbook for ${project.project_number}.`);
    } catch (err: any) {
      notify(err?.message || 'Failed to export work orders Excel.');
    } finally {
      setExportingExcel(false);
    }
  };

  const allUploadedDiagrams: ProjectWorkspaceFileItem[] = Object.values(
    filesData.project_files || {}
  ).flat();

  const approvedWoCount = workOrders.filter((w) =>
    ['approved', 'qc approved', 'qc_approved', 'done', 'completed'].includes(
      (w.status || '').toLowerCase()
    ) ||
    ['approved', 'qc approved', 'qc_approved'].includes((w.qc_status || '').toLowerCase())
  ).length;
  const allWorkOrdersQcApproved =
    workOrders.length === 0 || approvedWoCount === workOrders.length;

  const handleOpenClientSubmitModal = () => {
    setSelectedDiagramIds(allUploadedDiagrams.map((d) => d.id));
    setClientSubmittalNotes('');
    setForceSubmitToClient(false);
    setShowClientSubmitModal(true);
  };

  const handleToggleDiagramSelection = (docId: string) => {
    setSelectedDiagramIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const handleSubmitDiagramToClient = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!project) return;
    setSubmittingToClient(true);
    try {
      const res = await projectWorkspaceAPI.submitToClient(project.id, {
        diagram_doc_ids: selectedDiagramIds,
        notes: clientSubmittalNotes.trim() || undefined,
        force: forceSubmitToClient,
      });
      notify(res.message || `Submitted ${res.published_count} diagram(s) to client.`);
      setShowClientSubmitModal(false);
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Could not submit diagram package to client.');
    } finally {
      setSubmittingToClient(false);
    }
  };

  const handleRowTimerToggle = async (wo: WorkOrderRecord) => {
    setTimerBusyId(wo.id);
    try {
      const isRunningOnThis =
        activeTimer?.is_running && activeTimer.work_order_id === wo.id;
      if (isRunningOnThis) {
        const res = await projectWorkspaceAPI.stopWorkOrderTimer(wo.id);
        setActiveTimer(null);
        setElapsedSeconds(0);
        notify(
          `Stopped timer on ${wo.code || wo.wo_number} — logged ${res.duration_minutes.toFixed(1)} min (Actual: ${res.actual_hours.toFixed(2)}h).`
        );
      } else {
        if (activeTimer?.is_running && activeTimer.work_order_id) {
          await projectWorkspaceAPI.stopWorkOrderTimer(activeTimer.work_order_id);
        }
        const res = await projectWorkspaceAPI.startWorkOrderTimer(wo.id);
        setActiveTimer({
          id: res.id,
          project_id: wo.project_id,
          work_order_id: wo.id,
          wo_number: wo.code || wo.wo_number,
          room_name: wo.description || wo.title,
          user_id: '',
          is_running: true,
          started_at: res.start_time,
          hours: 0,
          elapsed_seconds: 0,
          notes: '',
        });
        setElapsedSeconds(0);
        notify(`Timer started on ${wo.code || wo.wo_number}.`);
      }
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Timer update failed.');
    } finally {
      setTimerBusyId(null);
    }
  };

  const handleUploadShopDrawing = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !projectId) return;
    const cleanSheet = uploadSheetId.trim();
    if (!cleanSheet) {
      notify('Sheet ID (e.g., A-101) is required to upload a shop drawing.');
      return;
    }
    setUploadingDrawing(true);
    try {
      const uploaded = await projectWorkspaceAPI.uploadFile(projectId, file, cleanSheet);
      notify(
        `Uploaded "${uploaded.file_name}" to S3 path: ${uploaded.s3_key}`
      );
      await loadWorkspace();
      setSelectedSheetId(cleanSheet);
      setSelectedDrawingFile(uploaded);
    } catch (err: any) {
      notify(err?.message || 'Drawing upload failed.');
    } finally {
      setUploadingDrawing(false);
    }
  };

  const activeWorkOrderForSheet =
    workOrders.find(
      (w) => (w.sheet_id || '').toLowerCase() === (selectedSheetId || '').toLowerCase()
    ) || workOrders[0];

  // Load 7-item Internal QC checklist whenever activeWorkOrderForSheet changes
  useEffect(() => {
    if (!activeWorkOrderForSheet?.id || !canUploadDrawings) {
      setInternalQcItems([]);
      return;
    }
    engineerPhase5API
      .getInternalQC(activeWorkOrderForSheet.id)
      .then((res) => {
        const list = (res?.items || []).map((i: any) => ({
          item_key: i.item_key,
          item_label: i.item_label || i.item_key,
          status: (i.status === 'Pass' ? 'Pass' : i.status === 'Fail' ? 'Fail' : 'Pending') as
            | 'Pass'
            | 'Fail'
            | 'Pending',
          comment: i.comment || '',
        }));
        setInternalQcItems(list);
      })
      .catch(() => setInternalQcItems([]));
  }, [activeWorkOrderForSheet?.id, canUploadDrawings]);

  const internalQcPassedCount = internalQcItems.filter((i) => i.status === 'Pass').length;
  const all7InternalQcPassed = internalQcItems.length === 7 && internalQcPassedCount === 7;

  const handleSaveWorkspaceInternalQc = async (
    overrideItems?: Array<{ item_key: string; item_label: string; status: 'Pass' | 'Fail' | 'Pending'; comment: string }>
  ) => {
    if (!activeWorkOrderForSheet?.id) return;
    const target = overrideItems || internalQcItems;
    setSavingInternalQc(true);
    try {
      await engineerPhase5API.saveInternalQC(
        activeWorkOrderForSheet.id,
        target.map((i) => ({ item_key: i.item_key, status: i.status, comment: i.comment }))
      );
      notify(`Saved Internal QC for ${activeWorkOrderForSheet.code || activeWorkOrderForSheet.wo_number}.`);
    } catch (err: any) {
      notify(err?.message || 'Failed to save Internal QC.');
    } finally {
      setSavingInternalQc(false);
    }
  };

  const handleSubmitWorkspaceToFormalQc = async () => {
    if (!activeWorkOrderForSheet?.id) return;
    setSubmittingToFormalQc(true);
    try {
      await engineerPhase5API.saveInternalQC(
        activeWorkOrderForSheet.id,
        internalQcItems.map((i) => ({ item_key: i.item_key, status: i.status, comment: i.comment }))
      );
      await engineerPhase5API.submitToQC(activeWorkOrderForSheet.id, {
        submission_notes: `Submitted from Shop Drawings tab (${selectedSheetId || activeWorkOrderForSheet.sheet_id})`,
      });
      notify(`Submitted ${activeWorkOrderForSheet.code || activeWorkOrderForSheet.wo_number} to Formal QC Team!`);
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Could not submit to Formal QC Team.');
    } finally {
      setSubmittingToFormalQc(false);
    }
  };

  const handleQcApprove = async () => {
    if (!activeWorkOrderForSheet) {
      notify('No Work Order associated with this sheet to approve.');
      return;
    }
    setQcBusy(true);
    try {
      await qcReviewAPI.approve(
        activeWorkOrderForSheet.id,
        `Approved sheet ${selectedSheetId || activeWorkOrderForSheet.sheet_id}`
      );
      notify(`Approved ${activeWorkOrderForSheet.code || activeWorkOrderForSheet.wo_number}!`);
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Approval failed.');
    } finally {
      setQcBusy(false);
    }
  };

  const handleQcRejectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkOrderForSheet) return;
    if (!rejectReason.trim()) {
      notify('Rejection comment is mandatory.');
      return;
    }
    setQcBusy(true);
    try {
      await qcReviewAPI.reject(activeWorkOrderForSheet.id, rejectReason.trim());
      setShowRejectModal(false);
      setRejectReason('');
      notify(
        `Rejected ${
          activeWorkOrderForSheet.code || activeWorkOrderForSheet.wo_number
        } — Engineer notified.`
      );
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Rejection failed.');
    } finally {
      setQcBusy(false);
    }
  };

  const handleCreateStickyNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId || !newStickyText.trim()) return;
    setSavingSticky(true);
    try {
      await projectWorkspaceAPI.createStickyNote(projectId, newStickyText.trim(), newStickyColor);
      setNewStickyText('');
      notify('Sticky note pinned to project board.');
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Failed to add sticky note.');
    } finally {
      setSavingSticky(false);
    }
  };

  const handleDeleteStickyNote = async (stickyId: string) => {
    if (!projectId) return;
    try {
      await projectWorkspaceAPI.deleteStickyNote(projectId, stickyId);
      notify('Sticky note deleted.');
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Could not delete sticky note.');
    }
  };

  const handleDropFileToFolder = async (
    targetFolderType: 'input' | 'project_files',
    targetSheetId?: string
  ) => {
    setDropTargetKey(null);
    if (!projectId || !draggedFileId) return;
    const movingId = draggedFileId;
    setDraggedFileId(null);
    try {
      const moved = await projectWorkspaceAPI.moveFile(projectId, movingId, {
        target_folder_type: targetFolderType,
        target_sheet_id: targetSheetId,
      });
      notify(`Moved "${moved.file_name}" -> ${moved.s3_key}`);
      await loadWorkspace();
    } catch (err: any) {
      notify(err?.message || 'Failed to move file.');
    }
  };

  const handleViewOrDownloadInputFile = async (
    item: ProjectWorkspaceFileItem,
    disposition: 'inline' | 'attachment'
  ) => {
    try {
      const targetUrl = disposition === 'attachment' ? item.download_url : item.view_url;
      const { blobUrl } = await projectWorkspaceAPI.fetchFileBlob(targetUrl);
      if (disposition === 'attachment') {
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = item.file_name;
        document.body.appendChild(a);
        a.click();
        a.remove();
      } else {
        window.open(blobUrl, '_blank', 'noopener,noreferrer');
      }
    } catch (err: any) {
      notify(err?.message || 'Could not open file.');
    }
  };

  const handleSignOut = async () => {
    try {
      if (tokenManager.get()) await authAPI.logout();
    } catch {
      // ignore
    } finally {
      tokenManager.clearAll();
      navigate('/auth/login');
    }
  };

  const sheetsMap = filesData.project_files || {};
  const sheetIds = Object.keys(sheetsMap);
  const currentSheetFiles = sheetsMap[selectedSheetId] || [];

  const canvasDrawingAdapter: WorkOrderDrawingDocument | null = selectedDrawingFile
    ? {
        id: selectedDrawingFile.id,
        work_order_id: activeWorkOrderForSheet?.id || '',
        file_name: selectedDrawingFile.file_name,
        s3_key: selectedDrawingFile.s3_key,
        file_size: 0,
        mime_type: drawingMime,
        uploaded_by: selectedDrawingFile.uploaded_by,
        uploaded_by_name: selectedDrawingFile.uploaded_by_name,
        version_label: selectedDrawingFile.revision_label || 'Revision 01',
        created_at: selectedDrawingFile.created_at,
        view_url: selectedDrawingFile.view_url,
        presigned_url: selectedDrawingFile.view_url,
      }
    : null;

  return (
    <div className="min-h-screen bg-[#121218] text-[#f3f2f7] flex flex-col font-sans antialiased">
      {toast && (
        <div className="fixed top-14 right-6 z-50 bg-[#1e162b] border border-[#a98ae8] text-white px-4 py-2.5 rounded-[10px] shadow-2xl text-xs font-semibold flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-[#36c9c0]" />
          <span>{toast}</span>
        </div>
      )}

      {/* ─── 1. GLOBAL TOPBAR (Quiet Graphite Chrome) ─── */}
      <header className="h-12 bg-[#101116] border-b border-slate-800 px-4 flex items-center justify-between z-20 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-7 h-7 bg-indigo-600 text-white font-semibold text-xs rounded-md flex items-center justify-center shrink-0">
            Q
          </div>
          <button
            type="button"
            onClick={() => navigate(resolveHomeRouteForRole(userRole))}
            className="flex items-center gap-1.5 text-sm font-medium text-slate-200 hover:text-white transition-colors shrink-0"
          >
            <span>Quade Workspace</span>
          </button>
          {project && (
            <span className="text-xs text-slate-400 truncate">
              / <span className="font-mono text-slate-200 font-medium">{project.project_number}</span> &middot;{' '}
              <span className="text-slate-300">{project.name}</span>
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => void loadWorkspace()}
            className="h-8 px-2.5 rounded-md bg-[#141520] hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-300 hover:text-white flex items-center gap-1.5 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>

          <div className="relative">
            <button
              type="button"
              onClick={() => setShowNotifMenu((v) => !v)}
              className="h-8 px-2.5 rounded-md bg-[#141520] hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-300 hover:text-white flex items-center gap-1.5 transition-colors"
            >
              <MessageSquare className="w-3.5 h-3.5 text-slate-400" />
              <span>Notifications</span>
              {unreadCount > 0 && (
                <span className="px-1.5 py-0.5 rounded bg-indigo-600 text-white text-[10px] font-medium tabular-nums">
                  {unreadCount}
                </span>
              )}
            </button>
            {showNotifMenu && (
              <div className="absolute right-0 mt-2 w-80 bg-[#141520] border border-slate-700 rounded-lg shadow-xl p-3 z-50 space-y-2">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                  <span className="text-xs font-medium text-white">Notifications</span>
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      onClick={() =>
                        void notificationAPI.markAllRead().then(() => loadWorkspace())
                      }
                      className="text-xs text-indigo-400 hover:underline"
                    >
                      Mark all read
                    </button>
                  )}
                </div>
                <div className="max-h-60 overflow-y-auto space-y-1.5">
                  {notifications.length === 0 ? (
                    <div className="text-xs text-slate-500 py-4 text-center">
                      No notifications yet
                    </div>
                  ) : (
                    notifications.slice(0, 10).map((n) => (
                      <div
                        key={n.id}
                        className={`p-2.5 rounded-md border text-xs ${
                          n.is_read
                            ? 'bg-[#0b0d14] border-slate-800 text-slate-400'
                            : 'bg-slate-800/60 border-indigo-500/30 text-slate-100'
                        }`}
                      >
                        <div className="font-medium">{n.title}</div>
                        {n.message && <div className="text-[11px] text-slate-400 mt-0.5">{n.message}</div>}
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="w-px h-5 bg-slate-800 mx-1" />
          <div
            onClick={() => void handleSignOut()}
            className="flex items-center gap-2 cursor-pointer group"
            title="Click to sign out"
          >
            <div className="text-right hidden sm:block">
              <div className="text-xs font-medium text-slate-200 leading-none group-hover:text-white">
                {userName}
              </div>
              <div className="text-[10px] text-slate-500 mt-0.5 leading-none">{userRole}</div>
            </div>
            <div className="w-7 h-7 rounded-md bg-slate-800 border border-slate-700 flex items-center justify-center text-[11px] font-medium text-slate-200">
              {userName.slice(0, 2).toUpperCase()}
            </div>
          </div>
        </div>
      </header>

      {/* ─── 2. MAIN WORKSPACE LAYOUT (Sidebar + Content) ─── */}
      <div className="flex-1 flex overflow-hidden">
        {/* Sidebar (Quiet 240px Rail) */}
        <aside className="w-[240px] bg-[#101116] border-r border-slate-800 p-4 flex flex-col justify-between shrink-0 select-none">
          <div className="space-y-6">
            <button
              type="button"
              onClick={() => navigate(resolveHomeRouteForRole(userRole))}
              className="w-full h-9 px-3 rounded-md bg-[#141520] hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-200 flex items-center gap-2 transition-colors"
            >
              <ArrowLeft className="w-4 h-4 text-slate-400 shrink-0" />
              <span className="truncate">Back to dashboard</span>
            </button>

            <div>
              <div className="text-xs font-medium text-slate-500 mb-2 px-2">
                Workspace
              </div>
              <div className="space-y-1">
                {[
                  {
                    key: 'details' as WorkspaceTabKey,
                    label: 'Details',
                    count: undefined,
                    icon: <Folder className="w-4 h-4" />,
                  },
                  {
                    key: 'work-orders' as WorkspaceTabKey,
                    label: 'Work orders',
                    count: workOrders.length,
                    icon: <Layers className="w-4 h-4" />,
                  },
                  {
                    key: 'shop-drawings' as WorkspaceTabKey,
                    label: 'Shop drawings',
                    count: sheetIds.length,
                    icon: <CheckSquare className="w-4 h-4" />,
                  },
                  {
                    key: 'files' as WorkspaceTabKey,
                    label: 'Files',
                    count: filesData.input.length + Object.values(sheetsMap).reduce((s, a) => s + a.length, 0),
                    icon: <FileText className="w-4 h-4" />,
                  },
                  {
                    key: 'notes' as WorkspaceTabKey,
                    label: 'Notes',
                    count: stickyNotes.length,
                    icon: <BookOpen className="w-4 h-4" />,
                  },
                ].map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => setTab(item.key)}
                    className={`w-full h-9 px-2.5 rounded-md text-xs font-medium flex items-center justify-between transition-colors relative ${
                      activeTab === item.key
                        ? 'bg-slate-800/90 text-white border border-slate-700/80'
                        : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/40'
                    }`}
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span className={activeTab === item.key ? 'text-indigo-400' : 'text-slate-500'}>
                        {item.icon}
                      </span>
                      <span className="truncate">{item.label}</span>
                    </div>
                    {typeof item.count === 'number' && (
                      <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                        {item.count}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="pt-4 border-t border-slate-800 text-[11px] text-slate-500 space-y-0.5">
            <div>
              Role: <span className="text-slate-300 font-medium">{userRole}</span>
            </div>
            <div>Project scope active</div>
          </div>
        </aside>

        {/* Main Content */}
        <main className="flex-1 overflow-y-auto p-6 space-y-5">
          {errorMsg ? (
            <div className="p-6 rounded-[10px] bg-[#2b1419] border border-[#f87171]/40 text-xs text-[#fca5a5] flex items-center justify-between">
              <span>{errorMsg}</span>
              <button
                type="button"
                onClick={() => void loadWorkspace()}
                className="px-3 py-1.5 rounded bg-[#f87171] text-[#101116] font-bold"
              >
                Retry
              </button>
            </div>
          ) : loading && !project ? (
            <div className="max-w-7xl mx-auto space-y-5 animate-pulse">
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
                <div className="h-5 w-64 bg-slate-800 rounded" />
                <div className="h-3 w-96 bg-slate-800/70 rounded" />
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                <div className="lg:col-span-8 h-96 bg-[#141520] border border-[#25273a] rounded-[12px]" />
                <div className="lg:col-span-4 h-96 bg-[#141520] border border-[#25273a] rounded-[12px]" />
              </div>
            </div>
          ) : project ? (
            <div className="max-w-7xl mx-auto space-y-5">
              {/* Project Row / Workspace Header (Exact Phase 4.5 Class + Visual Workflow Pipeline + Single-Line Tabs) */}
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
                {/* Top Row: Project Title + Compact KPI Counters */}
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-2.5 flex-wrap">
                      <span className="font-mono text-xs font-medium text-indigo-400 whitespace-nowrap">
                        {project.project_number}
                      </span>
                      <h1 className="text-lg font-semibold text-white truncate">{project.name}</h1>
                      <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-xs font-medium bg-emerald-500/10 text-emerald-300 border border-emerald-500/25 whitespace-nowrap">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                        {(project.workflow_state || project.status || 'Active').replace(/_/g, ' ')}
                      </span>
                    </div>
                    <p className="text-xs text-slate-400">
                      Client <span className="text-slate-200 font-medium">{project.customer_name || 'Client'}</span>
                      {' '}&middot; {project.site_location || 'Location pending'}
                      {' '}&middot; Due <span className="font-mono text-slate-300">{project.due_date || '—'}</span>
                    </p>
                  </div>

                  {/* Quiet Tabular Metric Strip */}
                  <div className="flex items-center gap-4 text-xs shrink-0">
                    <div className="text-right">
                      <div className="text-[11px] text-slate-500">Work orders</div>
                      <div className="font-mono font-medium text-white tabular-nums">{workOrders.length}</div>
                    </div>
                    <div className="w-px h-7 bg-slate-800" />
                    <div className="text-right">
                      <div className="text-[11px] text-slate-500">Hours logged</div>
                      <div className="font-mono font-medium text-emerald-400 tabular-nums">
                        {workOrders.reduce((s, w) => s + Number(w.actual_hours || 0), 0).toFixed(1)}h
                        <span className="text-slate-500">
                          {' '}/ {workOrders.reduce((s, w) => s + Number(w.estimated_hours ?? w.estimated_engineer_hours ?? 0), 0).toFixed(1)}h
                        </span>
                      </div>
                    </div>
                    <div className="w-px h-7 bg-slate-800" />
                    <div className="text-right">
                      <div className="text-[11px] text-slate-500">Sheets</div>
                      <div className="font-mono font-medium text-white tabular-nums">{sheetIds.length}</div>
                    </div>
                    {canManageWorkOrders && (
                      <>
                        <div className="w-px h-7 bg-slate-800 hidden sm:block" />
                        <button
                          type="button"
                          onClick={handleOpenClientSubmitModal}
                          className="h-8 px-3 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors whitespace-nowrap"
                          title="Verify process completion and submit final diagrams to client"
                        >
                          <Send className="w-3.5 h-3.5" />
                          <span>Submit to client</span>
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {/* Moment 1: Architectural Production Workflow Pipeline */}
                {(() => {
                  const activeIdx = getWorkflowStageIndex(project.workflow_state || project.status);
                  return (
                    <div className="pt-3 border-t border-slate-800/80 overflow-x-auto">
                      <div className="flex items-center min-w-[600px] gap-1">
                        {WORKFLOW_PIPELINE_STAGES.map((stage, idx) => {
                          const isDone = idx < activeIdx;
                          const isCurrent = idx === activeIdx;
                          return (
                            <React.Fragment key={stage.key}>
                              <div
                                className={`flex items-center gap-2 px-2.5 py-1.5 rounded-md text-xs whitespace-nowrap shrink-0 border transition-colors ${
                                  isCurrent
                                    ? 'bg-indigo-600/15 border-indigo-500/50 text-white font-medium'
                                    : isDone
                                    ? 'bg-emerald-500/5 border-emerald-500/20 text-emerald-300'
                                    : 'bg-[#0b0d14] border-slate-800/80 text-slate-500'
                                }`}
                              >
                                <span
                                  className={`w-2 h-2 rounded-full shrink-0 ${
                                    isCurrent
                                      ? 'bg-indigo-400'
                                      : isDone
                                      ? 'bg-emerald-400'
                                      : 'bg-slate-700'
                                  }`}
                                />
                                <span>{stage.label}</span>
                              </div>
                              {idx < WORKFLOW_PIPELINE_STAGES.length - 1 && (
                                <div
                                  className={`flex-1 h-px min-w-[12px] ${
                                    idx < activeIdx ? 'bg-emerald-500/40' : 'bg-slate-800'
                                  }`}
                                />
                              )}
                            </React.Fragment>
                          );
                        })}
                      </div>
                    </div>
                  );
                })()}

                {/* Single-Row Non-Wrapping Workspace Tab Navigation */}
                <div className="flex items-center gap-1 border-t border-slate-800/80 pt-3 overflow-x-auto">
                  {(
                    [
                      ['details', 'Details'],
                      ['work-orders', `Work orders (${workOrders.length})`],
                      ['shop-drawings', `Shop drawings (${sheetIds.length})`],
                      ['files', 'Files'],
                      ['notes', `Notes (${stickyNotes.length})`],
                    ] as Array<[WorkspaceTabKey, string]>
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setTab(key)}
                      className={`px-3.5 py-1.5 rounded-md text-xs font-medium whitespace-nowrap shrink-0 transition-colors ${
                        activeTab === key
                          ? 'bg-indigo-600 text-white'
                          : 'text-slate-400 hover:text-white hover:bg-slate-800/60'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {/* ─── TAB 1: DETAILS ─── */}
              {activeTab === 'details' && (
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                  <div className="lg:col-span-8 bg-[#141520] border border-[#25273a] rounded-[12px] p-5 space-y-4">
                    <h2 className="text-sm font-bold text-white uppercase tracking-wider border-b border-[#25273a] pb-2.5">
                      Project Overview &amp; Schedule
                    </h2>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                      <div className="p-3 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                        <div className="text-[#8c8d9e]">Project Name</div>
                        <div className="text-sm font-bold text-white mt-0.5">{project.name}</div>
                      </div>
                      <div className="p-3 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                        <div className="text-[#8c8d9e]">Project Number</div>
                        <div className="text-sm font-mono font-bold text-[#a98ae8] mt-0.5">
                          {project.project_number}
                        </div>
                      </div>
                      <div className="p-3 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                        <div className="text-[#8c8d9e]">Client</div>
                        <div className="text-sm font-bold text-white mt-0.5">
                          {project.customer_name || 'Client Organization'}
                        </div>
                      </div>
                      <div className="p-3 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                        <div className="text-[#8c8d9e]">Status</div>
                        <div className="text-sm font-bold text-[#36c9c0] mt-0.5">
                          {project.workflow_state || project.status}
                        </div>
                      </div>
                      <div className="p-3 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                        <div className="text-[#8c8d9e]">Start Date</div>
                        <div className="text-sm font-mono text-white mt-0.5">
                          {project.start_date || project.started_at?.slice(0, 10) || '—'}
                        </div>
                      </div>
                      <div className="p-3 rounded-[8px] bg-[#10111a] border border-[#25273a]">
                        <div className="text-[#8c8d9e]">Due Date</div>
                        <div className="text-sm font-mono text-white mt-0.5">
                          {project.due_date || '—'}
                        </div>
                      </div>
                    </div>

                    {project.description && (
                      <div className="p-3.5 rounded-[8px] bg-[#10111a] border border-[#25273a] text-xs space-y-1">
                        <div className="text-[#8c8d9e] font-semibold">Project Summary</div>
                        <p className="text-[#f3f2f7]">{project.description}</p>
                      </div>
                    )}

                    {/* Client Delivery & Process Completion Checklist (Admin / Product Engineer / Team Lead) */}
                    {canManageWorkOrders && (
                      <div className="pt-3 border-t border-slate-800 space-y-3">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <div>
                            <h3 className="text-xs font-semibold text-white flex items-center gap-1.5">
                              <ShieldCheck className="w-4 h-4 text-emerald-400" />
                              <span>Client Submittal &amp; Process Readiness</span>
                            </h3>
                            <p className="text-[11px] text-slate-400 mt-0.5">
                              Verify all engineering and QC processes are complete, then deliver the final shop drawing diagram(s) to the Client Portal.
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={handleOpenClientSubmitModal}
                            className="h-8 px-3.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors whitespace-nowrap shrink-0"
                          >
                            <Send className="w-3.5 h-3.5" />
                            <span>Submit Diagram to Client</span>
                          </button>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                          <div className="p-3 rounded-lg bg-[#0b0d14] border border-slate-800 flex items-center justify-between gap-2">
                            <div>
                              <div className="text-[11px] text-slate-500">1. Client Input Files</div>
                              <div className="font-mono font-medium text-white mt-0.5 tabular-nums">
                                {filesData.input.length} file(s)
                              </div>
                            </div>
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-medium whitespace-nowrap ${
                                filesData.input.length > 0
                                  ? 'bg-emerald-500/10 text-emerald-300 border border-emerald-500/25'
                                  : 'bg-amber-500/10 text-amber-300 border border-amber-500/25'
                              }`}
                            >
                              {filesData.input.length > 0 ? 'Verified' : 'Pending'}
                            </span>
                          </div>

                          <div className="p-3 rounded-lg bg-[#0b0d14] border border-slate-800 flex items-center justify-between gap-2">
                            <div>
                              <div className="text-[11px] text-slate-500">2. Work Orders QC</div>
                              <div className="font-mono font-medium text-white mt-0.5 tabular-nums">
                                {approvedWoCount} / {workOrders.length} approved
                              </div>
                            </div>
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-medium whitespace-nowrap ${
                                allWorkOrdersQcApproved && workOrders.length > 0
                                  ? 'bg-emerald-500/10 text-emerald-300 border border-emerald-500/25'
                                  : 'bg-amber-500/10 text-amber-300 border border-amber-500/25'
                              }`}
                            >
                              {allWorkOrdersQcApproved && workOrders.length > 0 ? 'Complete' : 'In Progress'}
                            </span>
                          </div>

                          <div className="p-3 rounded-lg bg-[#0b0d14] border border-slate-800 flex items-center justify-between gap-2">
                            <div>
                              <div className="text-[11px] text-slate-500">3. Final Diagrams</div>
                              <div className="font-mono font-medium text-white mt-0.5 tabular-nums">
                                {allUploadedDiagrams.length} ready
                              </div>
                            </div>
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-medium whitespace-nowrap ${
                                allUploadedDiagrams.length > 0
                                  ? 'bg-emerald-500/10 text-emerald-300 border border-emerald-500/25'
                                  : 'bg-amber-500/10 text-amber-300 border border-amber-500/25'
                              }`}
                            >
                              {allUploadedDiagrams.length > 0 ? 'Uploaded' : 'Upload needed'}
                            </span>
                          </div>
                        </div>
                      </div>
                    )}

                    {/* Financials Section: ONLY visible to Admin (and stripped from backend JSON for PE/Engineer/QC/Client) */}
                    {isAdmin && (
                      <div className="pt-3 border-t border-[#25273a] space-y-3">
                        <h3 className="text-xs font-bold text-[#36c9c0] uppercase tracking-wider">
                          Financials (Admin Only)
                        </h3>
                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                          <div className="p-3 rounded-[8px] bg-[#102926]/40 border border-[#36c9c0]/30">
                            <div className="text-[#8c8d9e]">Contract Value</div>
                            <div className="text-sm font-mono font-bold text-white mt-0.5">
                              ${Number(project.contract_value || 0).toLocaleString()}
                            </div>
                          </div>
                          <div className="p-3 rounded-[8px] bg-[#102926]/40 border border-[#36c9c0]/30">
                            <div className="text-[#8c8d9e]">Budget</div>
                            <div className="text-sm font-mono font-bold text-white mt-0.5">
                              ${Number(project.budget || 0).toLocaleString()}
                            </div>
                          </div>
                          <div className="p-3 rounded-[8px] bg-[#102926]/40 border border-[#36c9c0]/30">
                            <div className="text-[#8c8d9e]">Turnover</div>
                            <div className="text-sm font-mono font-bold text-[#36c9c0] mt-0.5">
                              ${Number(project.turnover ?? project.contract_value ?? 0).toLocaleString()}
                            </div>
                          </div>
                          <div className="p-3 rounded-[8px] bg-[#102926]/40 border border-[#36c9c0]/30">
                            <div className="text-[#8c8d9e]">Profit Margin</div>
                            <div className="text-sm font-mono font-bold text-[#a98ae8] mt-0.5">
                              {project.profit_margin !== undefined && project.profit_margin !== null
                                ? `${project.profit_margin}%`
                                : '—'}
                            </div>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Assigned Project Team */}
                  <div className="lg:col-span-4 bg-[#141520] border border-[#25273a] rounded-[12px] p-5 space-y-3">
                    <div className="flex items-center justify-between border-b border-[#25273a] pb-2.5">
                      <h2 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
                        <Users className="w-4 h-4 text-[#a98ae8]" />
                        <span>Assigned Team ({teamMembers.length})</span>
                      </h2>
                    </div>

                    {teamMembers.length === 0 ? (
                      <div className="py-8 text-center text-xs text-[#8c8d9e]">
                        No team members assigned yet.
                      </div>
                    ) : (
                      <div className="space-y-2">
                        {teamMembers.map((m) => (
                          <div
                            key={m.user_id}
                            className="p-3 rounded-[8px] bg-[#10111a] border border-[#25273a] flex items-center justify-between text-xs"
                          >
                            <div>
                              <div className="font-bold text-white">{m.name || m.email}</div>
                              <div className="text-[11px] text-[#8c8d9e]">{m.email}</div>
                            </div>
                            <span className="px-2 py-0.5 rounded bg-[#302044] text-[#a98ae8] text-[10px] font-bold uppercase">
                              {m.project_role}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* ─── TAB 2: WORK ORDERS (Structured, Non-Wrapping, Zero-Overflow Table) ─── */}
              {activeTab === 'work-orders' && (() => {
                const statusCounts = {
                  all: workOrders.length,
                  in_progress: workOrders.filter((w) => ['in progress', 'in_progress', 'assigned', 'pending', 'draft'].includes((w.status || '').toLowerCase())).length,
                  ready_for_qc: workOrders.filter((w) => ['ready for qc', 'ready_for_qc', 'submitted for qc', 'qc_review'].includes((w.status || '').toLowerCase())).length,
                  approved: workOrders.filter((w) => ['approved', 'qc approved', 'done', 'completed'].includes((w.status || '').toLowerCase())).length,
                  rejected: workOrders.filter((w) => ['rejected', 'qc_rejected'].includes((w.status || '').toLowerCase())).length,
                };
                const filteredWos = workOrders.filter((w) => {
                  if (woStatusFilter === 'all') return true;
                  const s = (w.status || '').toLowerCase();
                  if (woStatusFilter === 'in_progress') return ['in progress', 'in_progress', 'assigned', 'pending', 'draft'].includes(s);
                  if (woStatusFilter === 'ready_for_qc') return ['ready for qc', 'ready_for_qc', 'submitted for qc', 'qc_review'].includes(s);
                  if (woStatusFilter === 'approved') return ['approved', 'qc approved', 'done', 'completed'].includes(s);
                  if (woStatusFilter === 'rejected') return ['rejected', 'qc_rejected'].includes(s);
                  return true;
                });

                return (
                <div className="bg-[#141520] border border-slate-800 rounded-lg overflow-hidden shadow-sm">
                  {/* Toolbar */}
                  <div className="p-4 bg-[#101116] border-b border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-semibold text-white">
                        Work orders
                      </h2>
                      <p className="text-xs text-slate-400 mt-0.5">
                        {isEngineer
                          ? 'Assigned work orders with live time tracking'
                          : isQC
                          ? 'Select any sheet reference to inspect drawings in Shop drawings'
                          : 'Track room packages, drafting hours, and QC status'}
                      </p>
                    </div>

                    {canManageWorkOrders && (
                      <div className="flex items-center gap-2 shrink-0 flex-wrap">
                        <button
                          type="button"
                          disabled={exportingExcel}
                          onClick={() => void handleExportWorkOrdersExcel()}
                          className="h-8 px-3 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-medium inline-flex items-center gap-1.5 transition-colors whitespace-nowrap disabled:opacity-50"
                        >
                          <Download className="w-3.5 h-3.5 text-indigo-400" />
                          <span>{exportingExcel ? 'Exporting...' : 'Export Excel'}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setShowImportExcelModal(true)}
                          className="h-8 px-3 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-medium inline-flex items-center gap-1.5 transition-colors whitespace-nowrap"
                        >
                          <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-400" />
                          <span>Import Excel</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => handleOpenWoModal()}
                          className="h-8 px-3.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors whitespace-nowrap"
                        >
                          <Plus className="w-3.5 h-3.5" />
                          <span>Create work order</span>
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Interactive Workflow Filter Bar */}
                  <div className="px-4 py-2.5 bg-[#0b0d14] border-b border-slate-800 flex items-center gap-1.5 overflow-x-auto">
                    {[
                      { id: 'all', label: 'All', count: statusCounts.all },
                      { id: 'in_progress', label: 'In progress', count: statusCounts.in_progress },
                      { id: 'ready_for_qc', label: 'Ready for QC', count: statusCounts.ready_for_qc },
                      { id: 'approved', label: 'Approved', count: statusCounts.approved },
                      { id: 'rejected', label: 'Rejected', count: statusCounts.rejected },
                    ].map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => setWoStatusFilter(f.id)}
                        className={`px-2.5 py-1 rounded-md text-xs font-medium inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 transition-colors ${
                          woStatusFilter === f.id
                            ? 'bg-slate-800 text-white border border-slate-700'
                            : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
                        }`}
                      >
                        <span>{f.label}</span>
                        <span className="font-mono text-[11px] text-slate-500 tabular-nums">{f.count}</span>
                      </button>
                    ))}
                  </div>

                  {/* Clean, Zero-Clip Data Table */}
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead className="bg-[#101116] text-slate-400 font-medium border-b border-slate-800">
                        <tr>
                          <th className="py-2.5 px-4 whitespace-nowrap">Code</th>
                          <th className="py-2.5 px-4">Scope</th>
                          <th className="py-2.5 px-4 whitespace-nowrap">Sheet</th>
                          <th className="py-2.5 px-4 whitespace-nowrap">Status</th>
                          <th className="py-2.5 px-4 whitespace-nowrap text-right">Hours (act / est)</th>
                          <th className="py-2.5 px-4 whitespace-nowrap">Engineer</th>
                          <th className="py-2.5 px-4 whitespace-nowrap text-right">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/80">
                        {filteredWos.length === 0 ? (
                          <tr>
                            <td colSpan={7} className="py-10 text-center text-slate-500">
                              No work orders match this filter
                            </td>
                          </tr>
                        ) : (
                          filteredWos.map((wo) => {
                            const badge = getStatusBadge(wo.status);
                            const isFocused = focusedWorkOrderId === wo.id;
                            const isRunningHere =
                              activeTimer?.is_running && activeTimer.work_order_id === wo.id;
                            const estHrs = Number(
                              wo.estimated_hours ?? wo.estimated_engineer_hours ?? wo.budget_hours ?? 0
                            );
                            const actHrs = Number(wo.actual_hours ?? 0);
                            const pct = estHrs > 0 ? Math.min(100, Math.round((actHrs / estHrs) * 100)) : 0;
                            const overBudget = estHrs > 0 && actHrs > estHrs;

                            return (
                              <tr
                                key={wo.id}
                                className={`hover:bg-slate-800/35 transition-colors ${
                                  isFocused ? 'bg-indigo-500/10' : ''
                                }`}
                              >
                                <td className="py-3 px-4 font-mono text-xs font-medium text-slate-200 whitespace-nowrap">
                                  {wo.code || wo.wo_number}
                                </td>
                                <td className="py-3 px-4 max-w-[260px]">
                                  <div className="font-medium text-white truncate" title={wo.description || wo.room_name || wo.title}>
                                    {wo.description || wo.room_name || wo.title}
                                  </div>
                                  {wo.qc_notes && (
                                    <div
                                      className="text-[11px] text-red-400/90 mt-0.5 flex items-center gap-1 truncate"
                                      title={wo.qc_notes}
                                    >
                                      <AlertTriangle className="w-3 h-3 shrink-0" />
                                      <span className="truncate">{wo.qc_notes}</span>
                                    </div>
                                  )}
                                </td>
                                <td className="py-3 px-4 whitespace-nowrap">
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setSelectedSheetId(wo.sheet_id || 'A-101');
                                      setTab('shop-drawings', {
                                        sheetId: wo.sheet_id || 'A-101',
                                      });
                                    }}
                                    className="px-2 py-0.5 rounded bg-slate-800/90 hover:bg-slate-700 border border-slate-700 text-slate-200 font-mono text-[11px] transition-colors max-w-[130px] truncate block"
                                    title={`Open sheet ${wo.sheet_id || 'A-101'}`}
                                  >
                                    {wo.sheet_id || 'A-101'}
                                  </button>
                                </td>
                                <td className="py-3 px-4 whitespace-nowrap">
                                  <span
                                    className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md text-[11px] font-medium whitespace-nowrap ${badge.className}`}
                                  >
                                    <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${badge.dotClass}`} />
                                    {badge.label}
                                  </span>
                                </td>
                                <td className="py-3 px-4 whitespace-nowrap text-right">
                                  <div className="font-mono text-xs tabular-nums">
                                    <span className={overBudget ? 'text-red-400 font-medium' : 'text-slate-100 font-medium'}>
                                      {actHrs.toFixed(1)}h
                                    </span>
                                    <span className="text-slate-500"> / {estHrs.toFixed(1)}h</span>
                                  </div>
                                  <div className="w-24 h-1 bg-slate-800 rounded-full overflow-hidden ml-auto mt-1">
                                    <div
                                      className={`h-full ${overBudget ? 'bg-red-500' : 'bg-indigo-500'}`}
                                      style={{ width: `${pct}%` }}
                                    />
                                  </div>
                                </td>
                                <td className="py-3 px-4 whitespace-nowrap text-slate-300">
                                  {wo.engineer_name ? (
                                    <div className="inline-flex items-center gap-2">
                                      <span className="w-5 h-5 rounded bg-slate-800 border border-slate-700 text-[10px] font-medium text-slate-300 inline-flex items-center justify-center shrink-0">
                                        {wo.engineer_name.slice(0, 2).toUpperCase()}
                                      </span>
                                      <span className="text-xs">{wo.engineer_name}</span>
                                    </div>
                                  ) : (
                                    <span className="text-slate-500">Unassigned</span>
                                  )}
                                </td>
                                <td className="py-3 px-4 whitespace-nowrap text-right">
                                  <div className="inline-flex items-center justify-end gap-1.5">
                                    {(isEngineer || canManageWorkOrders) && (
                                      <button
                                        type="button"
                                        disabled={timerBusyId === wo.id}
                                        onClick={() => void handleRowTimerToggle(wo)}
                                        className={`h-7 px-2.5 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors whitespace-nowrap ${
                                          isRunningHere
                                            ? 'bg-red-600 hover:bg-red-500 text-white'
                                            : 'bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700'
                                        }`}
                                      >
                                        {isRunningHere ? (
                                          <>
                                            <Square className="w-3 h-3 fill-current" />
                                            <span className="font-mono tabular-nums">{formatDuration(elapsedSeconds)}</span>
                                          </>
                                        ) : (
                                          <>
                                            <Play className="w-3 h-3 fill-current text-emerald-400" />
                                            <span>Timer</span>
                                          </>
                                        )}
                                      </button>
                                    )}

                                    {canManageWorkOrders && (
                                      <button
                                        type="button"
                                        onClick={() => handleOpenWoModal(wo)}
                                        className="h-7 px-2.5 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white border border-slate-700 text-[11px] font-medium transition-colors"
                                      >
                                        Edit
                                      </button>
                                    )}

                                    <button
                                      type="button"
                                      onClick={() => {
                                        setSelectedSheetId(wo.sheet_id || 'A-101');
                                        setTab('shop-drawings', {
                                          sheetId: wo.sheet_id || 'A-101',
                                        });
                                      }}
                                      className="h-7 px-2.5 rounded-md bg-indigo-600/15 hover:bg-indigo-600 text-indigo-300 hover:text-white border border-indigo-500/30 text-[11px] font-medium transition-colors"
                                    >
                                      Sheet
                                    </button>
                                  </div>
                                </td>
                              </tr>
                            );
                          })
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
                );
              })()}

              {/* ─── TAB 3: SHOP DRAWINGS (Exact Phase 4.5 grid-cols-12 PDF + Details/Time Logs Layout) ─── */}
              {activeTab === 'shop-drawings' && (
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
                  {/* PDF Section: lg:col-span-8 with exact container & non-cropped flex-1 w-full h-full */}
                  <div className="lg:col-span-8 bg-[#141520] border border-[#25273a] rounded-[12px] overflow-hidden shadow-xl flex flex-col min-h-[620px]">
                    {(isQC || isAdmin) && activeWorkOrderForSheet && (
                      <div className="px-4 py-3 bg-[#101116] border-b border-[#25273a] flex flex-col sm:flex-row sm:items-center justify-between gap-3 shrink-0">
                        <div className="text-xs">
                          <div className="font-semibold text-white">
                            QC Review Controls &middot; Sheet {selectedSheetId || 'A-101'} (
                            {activeWorkOrderForSheet.code || activeWorkOrderForSheet.wo_number})
                          </div>
                          <div className="text-slate-400">
                            Current Status:{' '}
                            <strong className="text-emerald-400">
                              {activeWorkOrderForSheet.status}
                            </strong>
                          </div>
                        </div>

                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={qcBusy}
                            onClick={() => setShowRejectModal(true)}
                            className="px-3.5 py-1.5 rounded-md bg-red-600 hover:bg-red-500 text-white text-xs font-medium flex items-center gap-1.5 transition-colors"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                            <span>Reject</span>
                          </button>
                          <button
                            type="button"
                            disabled={qcBusy}
                            onClick={() => void handleQcApprove()}
                            className="px-3.5 py-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium flex items-center gap-1.5 transition-colors"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Approve</span>
                          </button>
                        </div>
                      </div>
                    )}

                    <div className="flex-1 w-full h-full flex flex-col">
                      <CanvasPdfViewer
                        drawing={canvasDrawingAdapter}
                        allDrawings={currentSheetFiles.map((f) => ({
                          id: f.id,
                          work_order_id: activeWorkOrderForSheet?.id || '',
                          file_name: f.file_name,
                          s3_key: f.s3_key,
                          file_size: 0,
                          mime_type: 'application/pdf',
                          uploaded_by_name: f.uploaded_by_name,
                          version_label: f.revision_label || 'Revision',
                          created_at: f.created_at,
                          view_url: f.view_url,
                          presigned_url: f.view_url,
                        }))}
                        onSelectDrawing={(doc) => {
                          const found = currentSheetFiles.find((f) => f.id === doc.id);
                          if (found) setSelectedDrawingFile(found);
                        }}
                        blobUrl={drawingBlobUrl}
                        arrayBuffer={drawingArrayBuffer}
                        mimeType={drawingMime}
                        projectTitle={project.name}
                        workOrderNumber={
                          activeWorkOrderForSheet?.code ||
                          activeWorkOrderForSheet?.wo_number ||
                          selectedSheetId ||
                          'A-101'
                        }
                        roomName={
                          activeWorkOrderForSheet?.description ||
                          activeWorkOrderForSheet?.room_name ||
                          `Sheet ${selectedSheetId || 'A-101'}`
                        }
                        workType={activeWorkOrderForSheet?.work_type || 'Shop Drawing'}
                      />
                    </div>
                  </div>

                  {/* Details / Time Logs Section: lg:col-span-4 with exact container class */}
                  <div className="lg:col-span-4 bg-[#141520] border border-[#25273a] rounded-[12px] p-5 space-y-4 shadow-xl">
                    {canUploadDrawings && (
                      <div className="space-y-2.5 pb-4 border-b border-slate-800 text-xs">
                        <div className="font-semibold text-white uppercase tracking-wider text-[11px]">
                          Upload Shop Drawing
                        </div>
                        <div className="flex items-center gap-2">
                          <input
                            type="text"
                            required
                            placeholder="Sheet ID (e.g., A-101)"
                            value={uploadSheetId}
                            onChange={(e) => setUploadSheetId(e.target.value)}
                            className="flex-1 bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-1.5 text-white font-mono text-xs"
                          />
                          <input
                            ref={drawingInputRef}
                            type="file"
                            accept=".pdf,.dwg,.dxf,.png,.jpg,.jpeg"
                            className="hidden"
                            onChange={(e) => void handleUploadShopDrawing(e)}
                          />
                          <button
                            type="button"
                            disabled={uploadingDrawing}
                            onClick={() => drawingInputRef.current?.click()}
                            className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-3 py-1.5 rounded-md text-xs inline-flex items-center gap-1.5 shrink-0"
                          >
                            <Upload className="w-3.5 h-3.5" />
                            <span>{uploadingDrawing ? 'Uploading...' : 'Upload'}</span>
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Sheets & Revisions Selector */}
                    <div className="space-y-2 pb-4 border-b border-slate-800">
                      <div className="text-[11px] font-semibold text-slate-300 uppercase tracking-wider">
                        Sheets &amp; Revisions ({sheetIds.length})
                      </div>
                      {sheetIds.length === 0 ? (
                        <div className="py-4 text-center text-xs text-slate-500">
                          No shop drawings uploaded yet.
                        </div>
                      ) : (
                        <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                          {sheetIds.map((sid) => {
                            const revs = sheetsMap[sid] || [];
                            const isSheetActive = selectedSheetId === sid;
                            return (
                              <div
                                key={sid}
                                className={`rounded-md border p-2.5 space-y-1.5 ${
                                  isSheetActive
                                    ? 'bg-indigo-600/10 border-indigo-500'
                                    : 'bg-[#0b0d14] border-slate-800'
                                }`}
                              >
                                <div
                                  onClick={() => {
                                    setSelectedSheetId(sid);
                                    setUploadSheetId(sid);
                                    if (revs.length > 0) setSelectedDrawingFile(revs[revs.length - 1]);
                                  }}
                                  className="flex items-center justify-between cursor-pointer text-xs"
                                >
                                  <span className="font-mono font-semibold text-indigo-300">Sheet {sid}</span>
                                  <span className="text-[11px] text-slate-400">{revs.length} rev</span>
                                </div>
                                <div className="space-y-1 pl-2 border-l border-slate-700">
                                  {revs.map((rev) => (
                                    <button
                                      key={rev.id}
                                      type="button"
                                      onClick={() => {
                                        setSelectedSheetId(sid);
                                        setSelectedDrawingFile(rev);
                                      }}
                                      className={`w-full text-left px-2 py-1 rounded text-[11px] flex items-center justify-between ${
                                        selectedDrawingFile?.id === rev.id
                                          ? 'bg-indigo-600 text-white font-medium'
                                          : 'text-slate-300 hover:bg-slate-800'
                                      }`}
                                    >
                                      <span className="truncate inline-flex items-center gap-1.5">
                                        {getFileFormatIcon(rev.file_name)}
                                        <span className="truncate">{rev.file_name}</span>
                                      </span>
                                    </button>
                                  ))}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    {/* Engineer Internal QC (7-Item Pre-Submission Checklist) & Submit to Formal QC Team */}
                    {canUploadDrawings && activeWorkOrderForSheet && (
                      <div className="space-y-2.5 pb-4 border-b border-slate-800 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <div className="font-semibold text-white uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                            <span>Internal QC &amp; Send to QC Team</span>
                          </div>
                          <span
                            className={`font-mono text-[10px] px-1.5 py-0.5 rounded border ${
                              all7InternalQcPassed
                                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                                : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                            }`}
                          >
                            {internalQcPassedCount}/7 Pass
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-400 flex items-center justify-between">
                          <span>
                            WO: <strong className="text-indigo-300 font-mono">{activeWorkOrderForSheet.code || activeWorkOrderForSheet.wo_number}</strong>
                          </span>
                          <button
                            type="button"
                            onClick={() => navigate(`/engineer/work-orders/${activeWorkOrderForSheet.id}`)}
                            className="text-indigo-400 hover:underline text-[11px]"
                          >
                            Full 6-Tab View →
                          </button>
                        </div>

                        <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                          {internalQcItems.map((item) => (
                            <div
                              key={item.item_key}
                              className="p-2 rounded bg-[#0b0d14] border border-slate-800 flex items-center justify-between gap-2"
                            >
                              <span className="text-[11px] text-slate-200 capitalize truncate" title={item.item_label}>
                                {item.item_key}
                              </span>
                              <div className="flex items-center gap-1 shrink-0">
                                <button
                                  type="button"
                                  onClick={() => {
                                    const next = internalQcItems.map((x) =>
                                      x.item_key === item.item_key ? { ...x, status: 'Pass' as const } : x
                                    );
                                    setInternalQcItems(next);
                                  }}
                                  className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                                    item.status === 'Pass'
                                      ? 'bg-emerald-600 text-white'
                                      : 'bg-slate-800 text-slate-400 hover:text-white'
                                  }`}
                                >
                                  Pass
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    const next = internalQcItems.map((x) =>
                                      x.item_key === item.item_key ? { ...x, status: 'Fail' as const } : x
                                    );
                                    setInternalQcItems(next);
                                  }}
                                  className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                                    item.status === 'Fail'
                                      ? 'bg-red-600 text-white'
                                      : 'bg-slate-800 text-slate-400 hover:text-white'
                                  }`}
                                >
                                  Fail
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>

                        <div className="flex items-center gap-2 pt-1">
                          <button
                            type="button"
                            disabled={savingInternalQc}
                            onClick={() => void handleSaveWorkspaceInternalQc()}
                            className="flex-1 py-1.5 px-2.5 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-[11px] font-medium disabled:opacity-50"
                          >
                            {savingInternalQc ? 'Saving...' : 'Save Checks'}
                          </button>
                          <button
                            type="button"
                            disabled={
                              submittingToFormalQc ||
                              !all7InternalQcPassed ||
                              allUploadedDiagrams.length === 0
                            }
                            onClick={() => void handleSubmitWorkspaceToFormalQc()}
                            title={
                              !all7InternalQcPassed
                                ? 'Mark all 7 Internal QC items Pass first'
                                : allUploadedDiagrams.length === 0
                                ? 'Upload at least 1 shop drawing first'
                                : 'Submit Work Order to Formal QC Team'
                            }
                            className="flex-1 py-1.5 px-2.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-medium inline-flex items-center justify-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
                          >
                            <Send className="w-3 h-3" />
                            <span>{submittingToFormalQc ? 'Sending...' : 'Submit to QC'}</span>
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Dense Time Logs & Work Order Hours Summary */}
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between">
                        <span className="text-[11px] font-semibold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
                          <Clock className="w-3.5 h-3.5 text-indigo-400" />
                          <span>Time Logs &amp; Hours</span>
                        </span>
                        <span className="text-[11px] font-mono text-emerald-400">
                          {workOrders.reduce((s, w) => s + Number(w.actual_hours || 0), 0).toFixed(1)}h logged
                        </span>
                      </div>

                      {workOrders.length === 0 ? (
                        <div className="p-3 rounded-md bg-[#0b0d14] border border-slate-800 text-xs text-slate-500">
                          No work order time logs recorded yet.
                        </div>
                      ) : (
                        <div className="border border-slate-800 rounded-md overflow-hidden">
                          <table className="w-full text-left text-[11px]">
                            <thead className="bg-slate-900/70 text-slate-400 border-b border-slate-800">
                              <tr>
                                <th className="p-2">Work Order</th>
                                <th className="p-2 text-right">Est / Act</th>
                                <th className="p-2 text-right">Timer</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800">
                              {workOrders.slice(0, 8).map((wo) => {
                                const running = activeTimer?.is_running && activeTimer.work_order_id === wo.id;
                                return (
                                  <tr key={wo.id} className="hover:bg-slate-800/40">
                                    <td className="p-2">
                                      <div className="font-mono text-indigo-300 font-medium">
                                        {wo.code || wo.wo_number}
                                      </div>
                                      <div className="text-[10px] text-slate-400 truncate max-w-[110px]">
                                        {wo.engineer_name || 'Unassigned'}
                                      </div>
                                    </td>
                                    <td className="p-2 text-right font-mono text-slate-300">
                                      {Number(wo.estimated_hours ?? wo.estimated_engineer_hours ?? 0).toFixed(1)}h /{' '}
                                      <span className="text-emerald-400">{Number(wo.actual_hours || 0).toFixed(1)}h</span>
                                    </td>
                                    <td className="p-2 text-right">
                                      {(isEngineer || canManageWorkOrders) && (
                                        <button
                                          type="button"
                                          disabled={timerBusyId === wo.id}
                                          onClick={() => void handleRowTimerToggle(wo)}
                                          className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                                            running
                                              ? 'bg-red-600 text-white'
                                              : 'bg-slate-800 hover:bg-indigo-600 text-slate-200'
                                          }`}
                                        >
                                          {running ? formatDuration(elapsedSeconds) : 'Start'}
                                        </button>
                                      )}
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* ─── TAB 4: REAL DRAG-AND-DROP FILE MANAGEMENT ─── */}
              {activeTab === 'files' && (
                <div className="bg-[#141520] border border-slate-800 rounded-lg shadow-sm overflow-hidden">
                  <div className="p-4 bg-[#101116] border-b border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-semibold text-white">
                        Project File Manager (Drag &amp; Drop Between Folders)
                      </h2>
                      <p className="text-xs text-slate-400">
                        Drag any file card and drop it into another folder (`input/` or `project_files/{'{sheet_id}'}/`) to update its S3 key.
                      </p>
                    </div>
                    {!isClient && (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          const clean = newSheetFolderName.trim();
                          if (clean && !customSheetFolders.includes(clean) && !sheetIds.includes(clean)) {
                            setCustomSheetFolders((prev) => [...prev, clean]);
                          }
                          setNewSheetFolderName('');
                        }}
                        className="flex items-center gap-2"
                      >
                        <input
                          type="text"
                          value={newSheetFolderName}
                          onChange={(e) => setNewSheetFolderName(e.target.value)}
                          placeholder="New sheet folder (e.g. A102)"
                          className="bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-1.5 text-xs text-white w-44"
                        />
                        <button
                          type="submit"
                          className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-3 py-1.5 rounded-md text-xs inline-flex items-center gap-1"
                        >
                          <FolderPlus className="w-3.5 h-3.5" />
                          <span>Add Folder</span>
                        </button>
                      </form>
                    )}
                  </div>

                  {/* Exact Phase 4.5 File Manager Container: p-4 space-y-3 */}
                  <div className="p-4 space-y-3">
                    {/* Folder 1: input/ */}
                    <div
                      onDragOver={(e) => {
                        if (isClient) return;
                        e.preventDefault();
                        setDropTargetKey('input');
                      }}
                      onDragLeave={() => setDropTargetKey((prev) => (prev === 'input' ? null : prev))}
                      onDrop={(e) => {
                        e.preventDefault();
                        if (!isClient) void handleDropFileToFolder('input');
                      }}
                      className={`rounded-lg border p-4 space-y-3 transition-all ${
                        dropTargetKey === 'input'
                          ? 'border-indigo-500 bg-indigo-500/10 ring-2 ring-indigo-500/40'
                          : 'border-slate-800 bg-[#0b0d14]'
                      }`}
                    >
                      <div className="flex items-center justify-between text-xs">
                        <div className="font-semibold text-white flex items-center gap-2">
                          <Folder className="w-4 h-4 text-indigo-400" />
                          <span>input/ (Client Intake Documents)</span>
                        </div>
                        <span className="font-mono text-slate-400">{filesData.input.length} file(s)</span>
                      </div>

                      {filesData.input.length === 0 ? (
                        <div className="p-4 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-md">
                          Drop a file here to move it into <code>input/</code>.
                        </div>
                      ) : (
                        <div className="divide-y divide-slate-800 border border-slate-800 rounded-md overflow-hidden">
                          {filesData.input.map((item) => (
                            <div
                              key={item.id}
                              draggable={!isClient}
                              onDragStart={() => setDraggedFileId(item.id)}
                              onDragEnd={() => {
                                setDraggedFileId(null);
                                setDropTargetKey(null);
                              }}
                              className="p-3 bg-[#141520] hover:bg-slate-800/40 transition-colors flex flex-col sm:flex-row sm:items-center justify-between gap-2 cursor-grab active:cursor-grabbing"
                            >
                              <div className="flex items-center gap-2.5 min-w-0">
                                {!isClient && <GripVertical className="w-3.5 h-3.5 text-slate-600 shrink-0" />}
                                {getFileFormatIcon(item.file_name)}
                                <div className="min-w-0">
                                  <div className="text-xs font-medium text-white truncate">{item.file_name}</div>
                                  <div className="text-[11px] font-mono text-slate-400 truncate">{item.s3_key}</div>
                                </div>
                              </div>
                              <div className="flex items-center gap-2 shrink-0">
                                <button
                                  type="button"
                                  onClick={() => void handleViewOrDownloadInputFile(item, 'inline')}
                                  className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-indigo-600 text-slate-200 hover:text-white text-xs inline-flex items-center gap-1"
                                >
                                  <Eye className="w-3 h-3" />
                                  <span>View</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void handleViewOrDownloadInputFile(item, 'attachment')}
                                  className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs inline-flex items-center gap-1"
                                >
                                  <Download className="w-3 h-3" />
                                  <span>Download</span>
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Folders 2..N: project_files/{sheet_id}/ */}
                    {!isClient &&
                      Array.from(new Set([...sheetIds, ...customSheetFolders, ...(sheetIds.length === 0 ? ['A-101'] : [])])).map(
                        (sid) => {
                          const folderKey = `project_files:${sid}`;
                          const folderItems = sheetsMap[sid] || [];
                          const isHovering = dropTargetKey === folderKey;
                          return (
                            <div
                              key={sid}
                              onDragOver={(e) => {
                                e.preventDefault();
                                setDropTargetKey(folderKey);
                              }}
                              onDragLeave={() => setDropTargetKey((prev) => (prev === folderKey ? null : prev))}
                              onDrop={(e) => {
                                e.preventDefault();
                                void handleDropFileToFolder('project_files', sid);
                              }}
                              className={`rounded-lg border p-4 space-y-3 transition-all ${
                                isHovering
                                  ? 'border-indigo-500 bg-indigo-500/10 ring-2 ring-indigo-500/40'
                                  : 'border-slate-800 bg-[#0b0d14]'
                              }`}
                            >
                              <div className="flex items-center justify-between text-xs">
                                <div className="font-semibold text-white flex items-center gap-2">
                                  <Folder className="w-4 h-4 text-emerald-400" />
                                  <span>project_files/{sid}/</span>
                                </div>
                                <span className="font-mono text-slate-400">{folderItems.length} file(s)</span>
                              </div>

                              {folderItems.length === 0 ? (
                                <div className="p-4 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-md">
                                  Drop a file here to move it into <code>project_files/{sid}/</code>.
                                </div>
                              ) : (
                                <div className="divide-y divide-slate-800 border border-slate-800 rounded-md overflow-hidden">
                                  {folderItems.map((item) => (
                                    <div
                                      key={item.id}
                                      draggable
                                      onDragStart={() => setDraggedFileId(item.id)}
                                      onDragEnd={() => {
                                        setDraggedFileId(null);
                                        setDropTargetKey(null);
                                      }}
                                      className="p-3 bg-[#141520] hover:bg-slate-800/40 transition-colors flex flex-col sm:flex-row sm:items-center justify-between gap-2 cursor-grab active:cursor-grabbing"
                                    >
                                      <div className="flex items-center gap-2.5 min-w-0">
                                        <GripVertical className="w-3.5 h-3.5 text-slate-600 shrink-0" />
                                        {getFileFormatIcon(item.file_name)}
                                        <div className="min-w-0">
                                          <div className="text-xs font-medium text-white truncate">{item.file_name}</div>
                                          <div className="text-[11px] font-mono text-slate-400 truncate">{item.s3_key}</div>
                                        </div>
                                      </div>
                                      <div className="flex items-center gap-2 shrink-0">
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setSelectedSheetId(sid);
                                            setSelectedDrawingFile(item);
                                            setTab('shop-drawings', { sheetId: sid });
                                          }}
                                          className="px-2.5 py-1 rounded-md bg-indigo-600/20 hover:bg-indigo-600 text-indigo-300 hover:text-white text-xs inline-flex items-center gap-1"
                                        >
                                          <Eye className="w-3 h-3" />
                                          <span>Inspect</span>
                                        </button>
                                        <button
                                          type="button"
                                          onClick={() => void handleViewOrDownloadInputFile(item, 'attachment')}
                                          className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs inline-flex items-center gap-1"
                                        >
                                          <Download className="w-3 h-3" />
                                          <span>Download</span>
                                        </button>
                                      </div>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          );
                        }
                      )}
                  </div>
                </div>
              )}

              {/* ─── TAB 5: STICKY NOTES (Exact Phase 4.5 Masonry Sticky-Note Board) ─── */}
              {activeTab === 'notes' && (
                <div className="bg-[#141520] border border-[#25273a] rounded-[12px] p-5 space-y-4 shadow-xl">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-800 pb-3">
                    <div>
                      <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                        <StickyNote className="w-4 h-4 text-yellow-400" />
                        <span>Project Sticky Notes ({stickyNotes.length})</span>
                      </h2>
                      <p className="text-xs text-slate-400">
                        Pin field dimensions, millwork finishes, QC reminders, and client callouts.
                      </p>
                    </div>
                  </div>

                  {/* Sticky Note Composer */}
                  <form
                    onSubmit={(e) => void handleCreateStickyNote(e)}
                    className="p-4 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-3"
                  >
                    <textarea
                      rows={3}
                      value={newStickyText}
                      onChange={(e) => setNewStickyText(e.target.value)}
                      placeholder="Write a sticky note for this project..."
                      className="w-full bg-[#141520] border border-slate-800 rounded-md p-3 text-xs text-white focus:outline-none focus:border-indigo-500"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-2 text-xs">
                        <span className="text-slate-400">Color:</span>
                        {(['yellow', 'pink', 'blue'] as const).map((color) => (
                          <button
                            key={color}
                            type="button"
                            onClick={() => setNewStickyColor(color)}
                            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs transition-colors ${
                              newStickyColor === color
                                ? 'border-white text-white bg-slate-800'
                                : 'border-slate-800 text-slate-400 hover:text-white'
                            }`}
                          >
                            <span className={`w-2.5 h-2.5 rounded-full ${STICKY_COLORS[color].swatch}`} />
                            <span>{STICKY_COLORS[color].label}</span>
                          </button>
                        ))}
                      </div>
                      <button
                        type="submit"
                        disabled={savingSticky || !newStickyText.trim()}
                        className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 disabled:opacity-50"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>{savingSticky ? 'Pinning...' : 'Pin Sticky Note'}</span>
                      </button>
                    </div>
                  </form>

                  {/* Masonry Sticky Notes Grid */}
                  {stickyNotes.length === 0 ? (
                    <div className="p-8 text-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
                      No sticky notes pinned yet. Add your first note above!
                    </div>
                  ) : (
                    <div className="columns-1 md:columns-2 lg:columns-3 gap-4 space-y-4">
                      {stickyNotes.map((note) => {
                        const palette =
                          STICKY_COLORS[(note.color as 'yellow' | 'pink' | 'blue') || 'yellow'] ||
                          STICKY_COLORS.yellow;
                        const canDelete = isAdmin || (currentUserId && note.author_id === currentUserId);
                        return (
                          <div
                            key={note.id}
                            className={`break-inside-avoid rounded-lg p-4 space-y-3 shadow-sm ${palette.card}`}
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="text-[11px] font-semibold opacity-90">
                                {note.author_name || 'Team Member'}
                              </div>
                              {canDelete && (
                                <button
                                  type="button"
                                  onClick={() => void handleDeleteStickyNote(note.id)}
                                  title="Delete sticky note"
                                  className="p-1 rounded hover:bg-black/20 text-current opacity-75 hover:opacity-100 transition-opacity"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              )}
                            </div>
                            <p className="text-xs whitespace-pre-wrap leading-relaxed">{note.content}</p>
                            <div className="text-[10px] opacity-70 pt-2 border-t border-current/15">
                              {note.created_at ? new Date(note.created_at).toLocaleString() : 'Just now'}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : null}
        </main>
      </div>

      {/* Phase 4.5 Import Excel Work Orders Modal */}
      {project && (
        <ImportExcelModal
          isOpen={showImportExcelModal}
          projectId={project.id}
          projectNumber={project.project_number}
          onClose={() => setShowImportExcelModal(false)}
          onImported={() => void loadWorkspace()}
          onNotify={notify}
        />
      )}

      {/* Create / Edit Work Order Modal */}
      {showWoModal && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-slate-700 rounded-lg max-w-lg w-full p-6 space-y-4 shadow-2xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-sm font-semibold text-white">
                {editingWo ? `Edit Work Order ${editingWo.code || editingWo.wo_number}` : 'Create Work Order'}
              </h3>
              <button
                type="button"
                onClick={() => setShowWoModal(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={(e) => void handleSaveWorkOrder(e)} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Code *</label>
                  <input
                    type="text"
                    required
                    value={woCode}
                    onChange={(e) => setWoCode(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Arch. Sheet / Plan Ref *</label>
                  <input
                    type="text"
                    required
                    placeholder="A-101"
                    value={woSheetId}
                    onChange={(e) => setWoSheetId(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white font-mono"
                  />
                </div>
              </div>

              <div>
                <label className="block text-slate-300 font-medium mb-1">Room Name / Scope *</label>
                <input
                  type="text"
                  required
                  placeholder="Reception Desk Millwork & Elevations"
                  value={woDesc}
                  onChange={(e) => setWoDesc(e.target.value)}
                  className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                />
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Level</label>
                  <input
                    type="text"
                    placeholder="L1"
                    value={woLevel}
                    onChange={(e) => setWoLevel(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Elevations</label>
                  <input
                    type="number"
                    min="1"
                    value={woElevationCount}
                    onChange={(e) => setWoElevationCount(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Work Type</label>
                  <select
                    value={woWorkType}
                    onChange={(e) => setWoWorkType(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  >
                    <option value="3D & 2D">3D &amp; 2D</option>
                    <option value="3D">3D Only</option>
                    <option value="2D">2D Only</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-slate-300 font-medium mb-1">Product &amp; Elevation Type</label>
                <select
                  value={woProductType}
                  onChange={(e) => setWoProductType(e.target.value)}
                  className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                >
                  <option value="Casework - Mischellaneous Product - Countertops - Type I">Casework / Countertops - Type I</option>
                  <option value="Casework - Mischellaneous Product - Countertops - Type II">Casework / Countertops - Type II</option>
                  <option value="Casework - Mischellaneous Product - Countertops - Type III">Casework / Countertops - Type III</option>
                  <option value="Casework - Mischellaneous Product - Countertops - Type IV">Casework / Countertops - Type IV</option>
                  <option value="Casework - Mischellaneous Product - Countertops - Type V">Casework / Countertops - Type V</option>
                  <option value="Paneling - Trim - Sill - Custom Cabinetry - Type I">Paneling / Custom Cabinetry - Type I</option>
                  <option value="Paneling - Trim - Sill - Custom Cabinetry - Type II">Paneling / Custom Cabinetry - Type II</option>
                  <option value="Paneling - Trim - Sill - Custom Cabinetry - Type III">Paneling / Custom Cabinetry - Type III</option>
                  <option value="Paneling - Trim - Sill - Custom Cabinetry - Type IV">Paneling / Custom Cabinetry - Type IV</option>
                  <option value="Reception - Diewall - Bench - Displaycase - Type I">Reception / Bench / Displaycase - Type I</option>
                  <option value="Reception - Diewall - Bench - Displaycase - Type II">Reception / Bench / Displaycase - Type II</option>
                  <option value="Reception - Diewall - Bench - Displaycase - Type III">Reception / Bench / Displaycase - Type III</option>
                  <option value="Reception - Diewall - Bench - Displaycase - Type IV">Reception / Bench / Displaycase - Type IV</option>
                  <option value="Staircase - Complex Product - Type I">Staircase / Complex Product - Type I</option>
                  <option value="Staircase - Complex Product - Type II">Staircase / Complex Product - Type II</option>
                  <option value="Staircase - Complex Product - Type III">Staircase / Complex Product - Type III</option>
                </select>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Est. Hours</label>
                  <input
                    type="number"
                    step="0.5"
                    min="0.5"
                    value={woEstHours}
                    onChange={(e) => setWoEstHours(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Assigned Engineer</label>
                  <select
                    value={woAssigneeId}
                    onChange={(e) => setWoAssigneeId(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  >
                    <option value="">Unassigned</option>
                    {engineers.map((eng) => (
                      <option key={eng.id} value={eng.id}>
                        {eng.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-300 font-medium mb-1">QC Reviewer</label>
                  <select
                    value={woQcReviewerId}
                    onChange={(e) => setWoQcReviewerId(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  >
                    <option value="">Auto / Any QC</option>
                    {qcReviewers.map((qc) => (
                      <option key={qc.id} value={qc.id}>
                        {qc.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer pt-1">
                <input
                  type="checkbox"
                  checked={woIsMockup}
                  onChange={(e) => setWoIsMockup(e.target.checked)}
                  className="rounded border-slate-700 bg-[#0b0d14] text-indigo-600"
                />
                <span>Mockup required (adds 1.5x estimation buffer)</span>
              </label>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setShowWoModal(false)}
                  className="px-4 py-2 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingWo}
                  className="px-5 py-2 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium"
                >
                  {savingWo ? 'Saving...' : 'Save Work Order'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Submit Completed Diagram to Client Modal (Admin / Product Engineer / Team Lead) */}
      {showClientSubmitModal && project && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-slate-700 rounded-lg max-w-lg w-full p-6 space-y-4 shadow-2xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                  <Send className="w-4 h-4 text-emerald-400" />
                  <span>Submit Completed Diagram to Client</span>
                </h3>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Publishes selected shop drawings directly to the Client Portal&apos;s Returned by Product Engineering section.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowClientSubmitModal(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={(e) => void handleSubmitDiagramToClient(e)} className="space-y-4 text-xs">
              {/* Readiness Summary */}
              <div className="p-3 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-slate-400">Work Orders QC Approved</span>
                  <span className={`font-mono font-medium ${allWorkOrdersQcApproved ? 'text-emerald-400' : 'text-amber-400'}`}>
                    {approvedWoCount} / {workOrders.length}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-400">Shop Drawing Diagrams Available</span>
                  <span className="font-mono font-medium text-white">{allUploadedDiagrams.length}</span>
                </div>
              </div>

              {!allWorkOrdersQcApproved && (
                <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-200 space-y-2">
                  <div className="flex items-center gap-1.5 font-medium">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                    <span>{workOrders.length - approvedWoCount} work order(s) are not yet QC Approved.</span>
                  </div>
                  <label className="inline-flex items-center gap-2 text-[11px] text-amber-100 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={forceSubmitToClient}
                      onChange={(e) => setForceSubmitToClient(e.target.checked)}
                      className="rounded border-amber-500/50 bg-[#0b0d14]"
                    />
                    <span>Override QC gate and submit partial/interim diagram package to client</span>
                  </label>
                </div>
              )}

              {/* Diagram Selection */}
              <div className="space-y-2">
                <div className="font-medium text-slate-300">
                  Select Final Shop Drawing Diagram(s) to Deliver
                </div>
                {allUploadedDiagrams.length === 0 ? (
                  <div className="p-4 rounded-lg border border-dashed border-slate-700 text-center text-slate-400">
                    No shop drawings uploaded yet. Go to the <strong className="text-white">Shop drawings</strong> tab to upload a PDF/CAD diagram first.
                  </div>
                ) : (
                  <div className="max-h-44 overflow-y-auto space-y-1.5 pr-1">
                    {allUploadedDiagrams.map((doc) => {
                      const checked = selectedDiagramIds.includes(doc.id);
                      return (
                        <label
                          key={doc.id}
                          className={`flex items-center justify-between gap-2 p-2.5 rounded-md border cursor-pointer transition-colors ${
                            checked
                              ? 'bg-indigo-600/15 border-indigo-500/40 text-white'
                              : 'bg-[#0b0d14] border-slate-800 text-slate-300 hover:border-slate-700'
                          }`}
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => handleToggleDiagramSelection(doc.id)}
                              className="rounded border-slate-700 bg-[#0b0d14]"
                            />
                            {getFileFormatIcon(doc.file_name)}
                            <div className="min-w-0">
                              <div className="font-medium truncate">{doc.file_name}</div>
                              <div className="text-[10px] text-slate-400 font-mono">
                                Sheet {doc.sheet_id || 'A-101'} &middot; {doc.revision_label || 'Rev 01'}
                              </div>
                            </div>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                )}
              </div>

              <div>
                <label className="block text-slate-300 font-medium mb-1">
                  Client Transmittal / Submittal Notes (Optional)
                </label>
                <textarea
                  rows={3}
                  placeholder="e.g., All room elevations verified and QC-approved. Ready for client sign-off and fabrication release."
                  value={clientSubmittalNotes}
                  onChange={(e) => setClientSubmittalNotes(e.target.value)}
                  className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setShowClientSubmitModal(false)}
                  className="px-4 py-2 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={
                    submittingToClient ||
                    allUploadedDiagrams.length === 0 ||
                    selectedDiagramIds.length === 0 ||
                    (!allWorkOrdersQcApproved && !forceSubmitToClient)
                  }
                  className="px-5 py-2 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>{submittingToClient ? 'Submitting...' : 'Deliver to Client Portal'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Mandatory QC Rejection Comment Modal */}
      {showRejectModal && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#f87171]/50 rounded-[12px] max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#25273a] pb-3">
              <h3 className="text-sm font-bold text-[#f87171]">
                Reject Shop Drawing &middot; Sheet {selectedSheetId}
              </h3>
              <button
                type="button"
                onClick={() => setShowRejectModal(false)}
                className="text-[#8c8d9e] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={(e) => void handleQcRejectSubmit(e)} className="space-y-3 text-xs">
              <div>
                <label className="block text-[#a5a3b2] font-semibold mb-1">
                  Mandatory Rejection Reason / Redline Notes *
                </label>
                <textarea
                  rows={4}
                  required
                  placeholder="Describe the required corrections for the assigned Engineer..."
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-[6px] px-3 py-2 text-white"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowRejectModal(false)}
                  className="px-4 py-2 rounded-[6px] bg-[#202130] text-[#a5a3b2]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={qcBusy}
                  className="px-5 py-2 rounded-[6px] bg-[#ef4444] text-white font-bold"
                >
                  {qcBusy ? 'Rejecting...' : 'Confirm Rejection'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
