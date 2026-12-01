import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Box,
  Building2,
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  Eye,
  FileCheck2,
  FileText,
  FolderKanban,
  GitBranch,
  Grid,
  HelpCircle,
  Layers,
  LayoutDashboard,
  Loader2,
  LogOut,
  MapPin,
  MessageSquare,
  Plus,
  RefreshCw,
  Send,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react';
import { ClientSubmitProjectModal } from '../../components/ClientSubmitProjectModal';
import CanvasPdfViewer from '../../components/CanvasPdfViewer';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  authAPI,
  clientPortalAPI,
  knowledgeBaseAPI,
  notificationAPI,
  projectWorkspaceAPI,
  tokenManager,
  apiFetch,
  type ClientApprovalHistoryItem,
  type ClientBlockItem,
  type ClientDashboardData,
  type ClientDocumentItem,
  type ClientOverviewData,
  type ClientRFIItem,
  type ClientRoomItem,
  type NotificationItem,
  type WorkOrderDrawingDocument,
} from '../../lib/api';

interface ClientProjectFile {
  documentId?: string;
  folderType?: 'input' | 'project_files';
  category: string;
  fileType: string;
  fileName: string;
  s3Key: string;
  viewUrl?: string;
  downloadUrl: string;
  presignedUrl?: string;
  returnedBy?: string;
  returnedAt?: string | null;
}

interface ClientProjectRecord {
  id: string;
  projectNumber: string;
  name: string;
  clientCompany: string;
  contactPerson: string;
  siteLocation: string;
  description: string;
  status: string;
  reviewStatus: string;
  workflowState: string;
  rejectionReason?: string | null;
  submittedAt: string;
  files: ClientProjectFile[];
  completedDiagrams: ClientProjectFile[];
}

const CLIENT_FLOW_STAGES = [
  { key: 'pending_review', label: '1. Client Intake', short: 'Intake', pct: 10 },
  { key: 'approved', label: '2. Admin Review', short: 'Reviewed', pct: 25 },
  { key: 'team_assigned', label: '3. Team Assigned', short: 'Assigned', pct: 40 },
  { key: 'in_progress', label: '4. Engineering', short: 'Drafting', pct: 60 },
  { key: 'qc_review', label: '5. QC Check', short: 'QC Check', pct: 80 },
  { key: 'client_review', label: '6. Diagram Returned', short: 'Returned', pct: 92 },
  { key: 'approved_released', label: '7. Client Sign-Off', short: 'Released', pct: 100 },
];

function resolveFlowStageIndex(workflowState?: string | null, reviewStatus?: string | null): number {
  const s = (workflowState || '').toLowerCase();
  if (s === 'approved_released' || s === 'production_field' || s === 'closeout' || s === 'archived') return 6;
  if (s === 'client_review') return 5;
  if (s === 'qc_review') return 4;
  if (s === 'in_progress') return 3;
  if (s === 'team_assigned') return 2;
  if (s === 'approved' || (reviewStatus || '').toLowerCase() === 'approved') return 1;
  return 0;
}

type ClientNavSection = 'dashboard' | 'my-projects' | 'uploads' | 'support';
type ProjectDetailSubTab = 'files' | 'returned' | 'rooms' | 'blocks' | 'reviews' | 'rfis';

function ReturnedFilesTable({
  files,
  emptyText,
  showProject,
  onPreview,
  onDownload,
}: {
  files: Array<{
    id: string;
    project_id?: string;
    project_name?: string;
    file_name: string;
    category: string;
    returned_by?: string;
    returned_at?: string | null;
    s3_key?: string;
    view_url?: string;
    download_url: string;
    presigned_url?: string;
  }>;
  emptyText: string;
  showProject?: boolean;
  onPreview?: (file: { id: string; project_id?: string; file_name: string; category: string; s3_key?: string; view_url?: string; download_url: string; presigned_url?: string }) => void;
  onDownload?: (file: { file_name: string; download_url: string; presigned_url?: string }) => void;
}) {
  if (files.length === 0) {
    return (
      <div className="p-4 text-xs text-slate-400 bg-[#0b0d14] border border-slate-800 rounded-md">{emptyText}</div>
    );
  }
  return (
    <div className="overflow-x-auto border border-slate-800 rounded-lg">
      <table className="w-full text-left text-xs">
        <thead className="bg-slate-900/70 text-slate-400 uppercase border-b border-slate-800">
          <tr>
            <th className="p-3">Diagram / File</th>
            {showProject && <th className="p-3">Project</th>}
            <th className="p-3">Sheet / Category</th>
            <th className="p-3">Returned By</th>
            <th className="p-3">Date</th>
            <th className="p-3 text-right">Action</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {files.map((f) => (
            <tr key={f.id} className="hover:bg-slate-800/40">
              <td className="p-3 text-white font-medium">
                <div className="flex items-center gap-2">
                  <FileCheck2 className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span className="truncate max-w-[240px]" title={f.file_name}>{f.file_name}</span>
                </div>
              </td>
              {showProject && <td className="p-3 text-slate-300">{f.project_name || '—'}</td>}
              <td className="p-3">
                <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/25 font-mono text-[11px]">
                  {f.category}
                </span>
              </td>
              <td className="p-3 text-slate-300">{f.returned_by || 'Product Engineering'}</td>
              <td className="p-3 text-slate-400">
                {f.returned_at ? new Date(f.returned_at).toLocaleDateString() : '—'}
              </td>
              <td className="p-3 text-right whitespace-nowrap space-x-2">
                {onPreview && (
                  <button
                    type="button"
                    onClick={() => onPreview(f)}
                    className="px-2.5 py-1 rounded bg-emerald-600/20 text-emerald-300 hover:bg-emerald-600 hover:text-white font-medium inline-flex items-center gap-1 transition-colors"
                  >
                    <Eye className="w-3 h-3" />
                    <span>View Drawing</span>
                  </button>
                )}
                {onDownload ? (
                  <button
                    type="button"
                    onClick={() => onDownload(f)}
                    className="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center gap-1 transition-colors"
                  >
                    <Download className="w-3 h-3" />
                    <span>Download</span>
                  </button>
                ) : (
                  <a
                    href={f.download_url}
                    target="_blank"
                    rel="noreferrer"
                    className="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center gap-1"
                  >
                    <Download className="w-3 h-3" />
                    <span>Download</span>
                  </a>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function ClientDashboard() {
  const navigate = useNavigate();

  // Identity
  const [userName, setUserName] = useState<string>(tokenManager.getUserName() || 'Client');
  const [userEmail, setUserEmail] = useState<string>('');

  // Primary Client Portal Navigation: Dashboard (landing), My Projects, Uploads, Support
  const [activeNav, setActiveNav] = useState<ClientNavSection>('dashboard');
  const [isSubmitModalOpen, setIsSubmitModalOpen] = useState(false);

  // Common dashboard data (project counts, progress chart, files returned by Product Engineers)
  const [overview, setOverview] = useState<ClientOverviewData | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);

  // Projects State
  const [projects, setProjects] = useState<ClientProjectRecord[]>([]);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [selectedProject, setSelectedProject] = useState<ClientProjectRecord | null>(null);
  const [projectSubTab, setProjectSubTab] = useState<ProjectDetailSubTab>('files');

  // Selected Project Live Operational Data (Rooms, Blocks, Operation Reviews, S3 Files, RFIs)
  const [portalData, setPortalData] = useState<ClientDashboardData | null>(null);
  const [rooms, setRooms] = useState<ClientRoomItem[]>([]);
  const [blocks, setBlocks] = useState<ClientBlockItem[]>([]);
  const [rfis, setRfis] = useState<ClientRFIItem[]>([]);
  const [documents, setDocuments] = useState<ClientDocumentItem[]>([]);
  const [approvalHistory, setApprovalHistory] = useState<ClientApprovalHistoryItem[]>([]);
  const [loadingPortal, setLoadingPortal] = useState(false);

  // Inline Webpage Drawing Viewer state (CanvasPdfViewer + direct download)
  const [activeViewerDoc, setActiveViewerDoc] = useState<{
    id: string;
    fileName: string;
    category: string;
    s3Key: string;
    viewUrl: string;
    downloadUrl: string;
    presignedUrl?: string;
  } | null>(null);
  const [viewerBlobUrl, setViewerBlobUrl] = useState<string | null>(null);
  const [viewerArrayBuffer, setViewerArrayBuffer] = useState<ArrayBuffer | null>(null);
  const [viewerMimeType, setViewerMimeType] = useState<string>('application/pdf');
  const [viewerLoading, setViewerLoading] = useState(false);

  // Fallback Preview Document in Modal (if opened from Dashboard/Uploads)
  const [previewDocUrl, setPreviewDocUrl] = useState<string | null>(null);
  const [previewDocName, setPreviewDocName] = useState<string>('');

  // RFI Clarification Chat input per RFI
  const [rfiClarificationText, setRfiClarificationText] = useState<Record<string, string>>({});
  const [submittingRfiId, setSubmittingRfiId] = useState<string | null>(null);

  // Project Verification Sign-Off
  const [verificationComment, setVerificationComment] = useState('');
  const [verifyingProject, setVerifyingProject] = useState(false);

  // Notifications
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notifOpen, setNotifOpen] = useState(false);

  // Support Ticket Form
  const [supportTopic, setSupportTopic] = useState('Drawing Question');
  const [supportSubject, setSupportSubject] = useState('');
  const [supportDescription, setSupportDescription] = useState('');
  const [submittingSupport, setSubmittingSupport] = useState(false);
  const [myTickets, setMyTickets] = useState<
    Array<{ id: string; ticket_number: string; topic: string; subject: string; project_name: string; status: string; created_at: string }>
  >([]);

  // Toast feedback
  const [toast, setToast] = useState<string | null>(null);
  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 4000);
  };

  // Load Client Projects from PostgreSQL via FastAPI (auto-refreshes expired access tokens)
  const loadOverview = useCallback(async () => {
    setLoadingOverview(true);
    try {
      setOverview(await clientPortalAPI.getOverview());
    } catch (err) {
      console.error('Failed to load client overview:', err);
    } finally {
      setLoadingOverview(false);
    }
  }, []);

  const loadClientProjects = useCallback(async () => {
    if (!tokenManager.get()) {
      navigate('/auth/login');
      return;
    }
    setLoadingProjects(true);
    try {
      const data = await apiFetch<{ projects: any[] }>('/client/projects');
      {
        const rawList = data.projects || [];
        const mapped: ClientProjectRecord[] = rawList.map((p: any) => ({
          id: p.id || p.project_id,
          projectNumber: p.project_number || `QC-${String(p.id).slice(0, 8)}`,
          name: p.name,
          clientCompany: p.client_company || 'Client Organization',
          contactPerson: p.contact_person || userName,
          siteLocation: p.site_location || '',
          description: p.description || '',
          status:
            p.review_status === 'pending'
              ? 'Pending_Review'
              : p.review_status === 'rejected'
              ? 'Rejected'
              : p.workflow_state === 'client_review'
              ? 'Ready_For_Verification'
              : p.workflow_state === 'approved_released'
              ? 'Verified_Completed'
              : p.review_status === 'approved'
              ? 'Approved'
              : p.status || 'Pending_Review',
          reviewStatus: p.review_status || 'pending',
          workflowState: p.workflow_state || 'pending_review',
          rejectionReason: p.rejection_reason || null,
          submittedAt: p.submitted_at || p.created_at || '',
          files: (p.documents || [])
            .filter((d: any) => (d.folder_type || 'input') === 'input' && !String(d.s3_key || '').toLowerCase().includes('/project files/'))
            .map((d: any) => ({
              documentId: d.document_id || d.id,
              folderType: 'input' as const,
              category: d.category || d.file_type || 'Intake File',
              fileType: d.file_type || d.category || 'Arch PDF',
              fileName: d.file_name || 'Document.pdf',
              s3Key: d.s3_key || '',
              viewUrl: d.view_url || d.presigned_url || d.download_url || '',
              downloadUrl: d.download_url || d.presigned_url || '',
              presignedUrl: d.presigned_url || d.download_url || '',
            })),
          completedDiagrams: (p.completed_diagrams || []).map((d: any) => ({
            documentId: d.document_id || d.id,
            folderType: 'project_files' as const,
            category: d.category || d.file_type || 'Shop Drawing',
            fileType: d.file_type || d.category || 'Shop Drawing',
            fileName: d.file_name || 'ShopDrawing.pdf',
            s3Key: d.s3_key || '',
            viewUrl: d.view_url || d.presigned_url || d.download_url || '',
            downloadUrl: d.download_url || d.presigned_url || '',
            presignedUrl: d.presigned_url || d.download_url || '',
            returnedAt: d.created_at || null,
          })),
        }));
        setProjects(mapped);
        setSelectedProject((prev) => {
          if (prev) {
            const refreshed = mapped.find((m) => m.id === prev.id);
            if (refreshed) return refreshed;
          }
          return mapped[0] || null;
        });
      }
    } catch (err) {
      console.error('Failed to load client projects:', err);
    } finally {
      setLoadingProjects(false);
    }
  }, [navigate, userName]);

  // Load Rooms, Elevations, Blocks, Operation Reviews, Documents & RFIs for the selected project
  const loadSelectedProjectDetails = useCallback(async (projectId: string) => {
    setLoadingPortal(true);
    try {
      const [dashRes, roomsRes, blocksRes, rfisRes, docsRes] = await Promise.all([
        clientPortalAPI.getDashboard(projectId).catch(() => null),
        clientPortalAPI.getRooms(projectId).catch(() => null),
        clientPortalAPI.getBlocks(projectId).catch(() => null),
        clientPortalAPI.getRFIs(projectId).catch(() => null),
        clientPortalAPI.getDocuments(projectId).catch(() => null),
      ]);
      setPortalData(dashRes);
      setRooms(roomsRes?.rooms || []);
      setBlocks(blocksRes?.blocks || []);
      setRfis(rfisRes?.rfis || []);
      setDocuments(docsRes?.documents || []);
      setApprovalHistory(docsRes?.approval_history || []);
    } catch (err) {
      console.error('Failed to load project operational details:', err);
    } finally {
      setLoadingPortal(false);
    }
  }, []);

  const loadNotificationsAndSupport = useCallback(async () => {
    try {
      const [me, unread, list, tickets] = await Promise.all([
        authAPI.me().catch(() => null),
        notificationAPI.unreadCount().catch(() => ({ unread: 0 })),
        notificationAPI.list(false).catch(() => []),
        knowledgeBaseAPI.getMyTickets().catch(() => ({ total: 0, tickets: [] })),
      ]);
      if (me) {
        setUserName(me.name || 'Client');
        setUserEmail(me.email || '');
      }
      setUnreadCount(unread.unread ?? 0);
      setNotifications(list);
      setMyTickets(tickets.tickets || []);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    document.title = 'QUADE CONNECT — Client Portal & S3 Document Vault';
    void loadClientProjects();
    void loadOverview();
    void loadNotificationsAndSupport();
  }, [loadClientProjects, loadOverview, loadNotificationsAndSupport]);

  useEffect(() => {
    if (selectedProject?.id) {
      void loadSelectedProjectDetails(selectedProject.id);
    } else {
      setPortalData(null);
      setRooms([]);
      setBlocks([]);
      setRfis([]);
      setDocuments([]);
      setApprovalHistory([]);
    }
  }, [selectedProject?.id, loadSelectedProjectDetails]);

  const handleOpenInlineDrawing = useCallback(
    async (doc: {
      id: string;
      fileName: string;
      category: string;
      s3Key?: string;
      viewUrl?: string;
      downloadUrl: string;
      presignedUrl?: string;
    }) => {
      setActiveViewerDoc({
        id: doc.id,
        fileName: doc.fileName,
        category: doc.category,
        s3Key: doc.s3Key || '',
        viewUrl: doc.viewUrl || doc.downloadUrl,
        downloadUrl: doc.downloadUrl,
        presignedUrl: doc.presignedUrl,
      });
      setViewerLoading(true);
      setViewerBlobUrl(null);
      setViewerArrayBuffer(null);
      const targetUrl = doc.viewUrl || doc.downloadUrl || doc.presignedUrl || '';
      if (!targetUrl) {
        setViewerLoading(false);
        return;
      }
      try {
        if (targetUrl.startsWith('/api/') || targetUrl.includes('/api/v1/')) {
          const { blobUrl, mimeType, arrayBuffer } = await projectWorkspaceAPI.fetchFileBlob(targetUrl);
          setViewerBlobUrl(blobUrl);
          setViewerMimeType(mimeType);
          setViewerArrayBuffer(arrayBuffer);
        } else {
          setViewerBlobUrl(targetUrl);
          setViewerMimeType(
            doc.fileName.toLowerCase().endsWith('.pdf') ? 'application/pdf' : 'image/png'
          );
        }
      } catch {
        // Fallback to presigned URL if direct fetch fails
        if (doc.presignedUrl) {
          setViewerBlobUrl(doc.presignedUrl);
        } else {
          showToast('Could not load inline drawing preview. Use Download instead.');
        }
      } finally {
        setViewerLoading(false);
      }
    },
    []
  );

  const handleDownloadClientFile = useCallback(
    async (file: { file_name: string; download_url: string; presigned_url?: string }) => {
      const targetUrl = file.download_url || file.presigned_url || '';
      if (!targetUrl) return;
      try {
        if (targetUrl.startsWith('/api/') || targetUrl.includes('/api/v1/')) {
          const { blobUrl } = await projectWorkspaceAPI.fetchFileBlob(targetUrl);
          const a = document.createElement('a');
          a.href = blobUrl;
          a.download = file.file_name || 'document.pdf';
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(blobUrl), 15000);
        } else {
          window.open(targetUrl, '_blank', 'noopener,noreferrer');
        }
      } catch {
        if (file.presigned_url) {
          window.open(file.presigned_url, '_blank', 'noopener,noreferrer');
        } else {
          showToast('Could not download file.');
        }
      }
    },
    []
  );

  const handleLogout = async () => {
    try {
      await authAPI.logout();
    } catch {
      // ignore
    } finally {
      tokenManager.clearAll();
      navigate('/auth/login');
    }
  };

  const handleClarifyRfi = async (rfiId: string) => {
    if (!selectedProject) return;
    const text = (rfiClarificationText[rfiId] || '').trim();
    if (!text) return;
    setSubmittingRfiId(rfiId);
    try {
      await clientPortalAPI.clarifyRFI(selectedProject.id, rfiId, text);
      setRfiClarificationText((prev) => ({ ...prev, [rfiId]: '' }));
      showToast('Clarification sent to Engineering & Operations.');
      await loadSelectedProjectDetails(selectedProject.id);
    } catch (err: any) {
      showToast(err?.message || 'Failed to submit RFI clarification.');
    } finally {
      setSubmittingRfiId(null);
    }
  };

  const handleVerifyCompletedProject = async (verified: boolean) => {
    if (!selectedProject) return;
    setVerifyingProject(true);
    try {
      const res = await clientPortalAPI.verifyProject(selectedProject.id, {
        verified,
        comments:
          verificationComment.trim() ||
          (verified
            ? 'Client verified and approved completed project rooms, blocks, and deliverables.'
            : 'Client requested adjustments before final sign-off.'),
      });
      setVerificationComment('');
      showToast(res.message);
      await Promise.all([
        loadClientProjects(),
        loadOverview(),
        loadSelectedProjectDetails(selectedProject.id),
      ]);
    } catch (err: any) {
      showToast(err?.message || 'Failed to record project verification.');
    } finally {
      setVerifyingProject(false);
    }
  };

  const handleSupportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!supportSubject.trim() || !supportDescription.trim()) return;
    setSubmittingSupport(true);
    try {
      const res = await knowledgeBaseAPI.submitSupportTicket({
        project_id: selectedProject?.id,
        project_name: selectedProject?.name || 'General Inquiry',
        topic: supportTopic,
        subject: supportSubject.trim(),
        description: supportDescription.trim(),
      });
      setSupportSubject('');
      setSupportDescription('');
      showToast(`Support ticket ${res.ticket_number} submitted.`);
      await loadNotificationsAndSupport();
    } catch (err: any) {
      showToast(err?.message || 'Failed to submit support ticket.');
    } finally {
      setSubmittingSupport(false);
    }
  };

  const renderStatusBadge = (status: string) => {
    const normalized = (status || '').toLowerCase();
    if (normalized.includes('approved') || normalized.includes('verified')) {
      return (
        <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 text-xs font-medium">
          {status}
        </span>
      );
    }
    if (normalized.includes('reject')) {
      return (
        <span className="px-2 py-0.5 rounded bg-red-500/15 text-red-400 border border-red-500/30 text-xs font-medium">
          {status}
        </span>
      );
    }
    if (normalized.includes('verification')) {
      return (
        <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 text-xs font-medium">
          {status}
        </span>
      );
    }
    return (
      <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-400 border border-amber-500/30 text-xs font-medium">
        {status || 'Pending_Review'}
      </span>
    );
  };

  const awaitingClientRfis = rfis.filter((r) => r.client_action_required && r.status !== 'Closed');

  return (
    <div className="min-h-screen bg-[#0b0d14] text-slate-100 flex">
      {/* Left Sidebar (Limited to 3 core items: My Projects, Uploads, Support) */}
      <aside className="w-60 bg-[#101116] border-r border-slate-800 flex flex-col justify-between shrink-0">
        <div className="p-4 space-y-6">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-md bg-indigo-600 flex items-center justify-center text-white font-bold text-sm">
              Q
            </div>
            <div>
              <div className="text-xs font-bold tracking-wider text-white uppercase">QUADE CONNECT</div>
              <div className="text-[11px] text-slate-400">Client Portal &amp; S3 Vault</div>
            </div>
          </div>

          <nav className="space-y-1">
            {[
              { id: 'dashboard' as const, label: 'Dashboard', icon: LayoutDashboard, badge: undefined as number | undefined },
              { id: 'my-projects' as const, label: 'My Projects', icon: FolderKanban, badge: projects.length },
              {
                id: 'uploads' as const,
                label: 'Uploads',
                icon: Upload,
                badge: selectedProject?.files.length || documents.length,
              },
              {
                id: 'support' as const,
                label: 'Support',
                icon: HelpCircle,
                badge: awaitingClientRfis.length > 0 ? awaitingClientRfis.length : undefined,
              },
            ].map((item) => {
              const Icon = item.icon;
              const active = activeNav === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveNav(item.id)}
                  className={`w-full flex items-center justify-between px-3 py-2 rounded-md text-xs font-medium transition-colors ${
                    active
                      ? 'bg-indigo-600 text-white'
                      : 'text-slate-400 hover:text-white hover:bg-slate-800/60'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <Icon className="w-4 h-4" />
                    <span>{item.label}</span>
                  </div>
                  {typeof item.badge === 'number' && item.badge > 0 && (
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-mono ${
                        active ? 'bg-indigo-800 text-white' : 'bg-slate-800 text-slate-300'
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          {/* Project Selector in Sidebar */}
          {projects.length > 0 && (
            <div className="pt-4 border-t border-slate-800 space-y-2">
              <div className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">
                Active Project Scope
              </div>
              <div className="space-y-1 max-h-60 overflow-y-auto">
                {projects.map((p) => {
                  const isSel = selectedProject?.id === p.id;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => {
                        setSelectedProject(p);
                        setActiveNav('my-projects');
                      }}
                      className={`w-full text-left p-2 rounded-md border text-xs transition-colors ${
                        isSel
                          ? 'bg-indigo-600/15 border-indigo-500 text-white'
                          : 'bg-[#141520] border-slate-800 text-slate-400 hover:text-white'
                      }`}
                    >
                      <div className="font-medium truncate">{p.name}</div>
                      <div className="text-[10px] text-slate-400 flex items-center justify-between mt-0.5 font-mono">
                        <span>{p.projectNumber}</span>
                        <span>{p.status}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        <div className="p-4 border-t border-slate-800 space-y-2">
          <div className="text-xs">
            <div className="font-medium text-white truncate">{userName}</div>
            {userEmail && <div className="text-[11px] text-slate-400 truncate">{userEmail}</div>}
          </div>
          <button
            type="button"
            onClick={() => void handleLogout()}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md border border-slate-800 hover:bg-slate-800 text-xs text-slate-300 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Topbar */}
        <header className="h-14 bg-[#101116] border-b border-slate-800 px-6 flex items-center justify-between shrink-0">
          <div>
            <h1 className="text-sm font-semibold text-white">
              {activeNav === 'dashboard'
                ? 'Project Dashboard'
                : activeNav === 'my-projects'
                ? 'My Projects & Operational Scope'
                : activeNav === 'uploads'
                ? 'AWS S3 Document Vault & Presigned Uploads'
                : 'Client Support & RFI Clarifications'}
            </h1>
          </div>

          <div className="flex items-center gap-3">
            {/* Notification Bell */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((o) => !o)}
                className="px-3 py-1.5 rounded-md border border-slate-800 bg-[#141520] hover:border-slate-700 text-xs text-slate-200 inline-flex items-center gap-1.5"
              >
                <MessageSquare className="w-3.5 h-3.5 text-indigo-400" />
                <span>Notifications</span>
                {unreadCount > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-indigo-600 text-white text-[10px] font-bold">
                    {unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 bg-[#141520] border border-slate-800 rounded-lg shadow-sm z-40 p-3 space-y-2">
                  <div className="flex items-center justify-between border-b border-slate-800 pb-2 text-xs">
                    <span className="font-semibold text-white">Project Alerts &amp; Completions</span>
                    <button
                      type="button"
                      onClick={async () => {
                        await notificationAPI.markAllRead().catch(() => null);
                        await loadNotificationsAndSupport();
                      }}
                      className="text-indigo-400 hover:underline text-[11px]"
                    >
                      Mark all read
                    </button>
                  </div>
                  <div className="max-h-64 overflow-y-auto divide-y divide-slate-800 text-xs">
                    {notifications.length === 0 ? (
                      <div className="py-4 text-center text-slate-500">No notifications yet.</div>
                    ) : (
                      notifications.slice(0, 8).map((n) => (
                        <div key={n.id} className="py-2 space-y-0.5">
                          <div className="font-medium text-white">{n.title}</div>
                          {n.message && <div className="text-[11px] text-slate-400">{n.message}</div>}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => {
                void loadClientProjects();
                if (selectedProject?.id) void loadSelectedProjectDetails(selectedProject.id);
              }}
              className="p-2 rounded-md border border-slate-800 hover:bg-slate-800 text-slate-300"
              title="Refresh live data"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>

            <button
              type="button"
              onClick={() => setIsSubmitModalOpen(true)}
              className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 transition-colors"
            >
              <Plus className="w-4 h-4" />
              <span>Submit New Project</span>
            </button>
          </div>
        </header>

        {/* Main Workspace Body */}
        <main className="flex-1 overflow-y-auto p-6 space-y-6">
          {toast && (
            <div className="p-3 rounded-md bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>{toast}</span>
              </div>
              <button type="button" onClick={() => setToast(null)}>
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {/* ══ SECTION 0: COMMON DASHBOARD (landing) ══ */}
          {activeNav === 'dashboard' && (
            <div className="space-y-6">
              {/* KPI cards */}
              <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
                {[
                  { label: 'Total Projects', value: overview?.total_projects ?? 0, tone: 'text-white' },
                  { label: 'Pending Review', value: overview?.pending_review ?? 0, tone: 'text-amber-400' },
                  { label: 'In Progress', value: overview?.active_projects ?? 0, tone: 'text-indigo-300' },
                  { label: 'Awaiting Your Verification', value: overview?.awaiting_verification ?? 0, tone: 'text-emerald-400' },
                  { label: 'Open RFIs for You', value: overview?.open_rfis ?? 0, tone: 'text-red-400' },
                ].map((k) => (
                  <div key={k.label} className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                    <div className="text-[11px] text-slate-400 uppercase tracking-wider">{k.label}</div>
                    <div className={`mt-2 text-2xl font-semibold ${k.tone}`}>
                      {loadingOverview ? '–' : k.value}
                    </div>
                  </div>
                ))}
              </div>

              {/* Bar chart: progress per project */}
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4">
                <div className="flex items-center justify-between mb-3">
                  <h2 className="text-sm font-semibold text-white">Project Progress</h2>
                  <span className="text-xs text-slate-400">Average {overview?.average_progress ?? 0}%</span>
                </div>
                {!overview || overview.projects.length === 0 ? (
                  <div className="h-48 flex items-center justify-center text-xs text-slate-400">
                    No projects yet. Submit your first project to track its progress here.
                  </div>
                ) : (
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart
                        data={overview.projects.map((p) => ({
                          name: p.name.length > 18 ? `${p.name.slice(0, 18)}…` : p.name,
                          progress: p.progress,
                        }))}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                        <YAxis stroke="#94a3b8" fontSize={11} domain={[0, 100]} unit="%" />
                        <Tooltip
                          contentStyle={{ backgroundColor: '#141520', borderColor: '#1e293b', fontSize: 12, color: '#f8fafc' }}
                          formatter={(v: number) => [`${v}%`, 'Progress']}
                        />
                        <Bar dataKey="progress" radius={[4, 4, 0, 0]}>
                          {overview.projects.map((p) => (
                            <Cell
                              key={p.id}
                              fill={p.progress >= 100 ? '#10b981' : p.status === 'Rejected' ? '#ef4444' : p.progress < 20 ? '#f59e0b' : '#6366f1'}
                            />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              {/* Project grid */}
              <div className="space-y-2">
                <h2 className="text-sm font-semibold text-white">Your Projects</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                  {(overview?.projects || []).map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => {
                        const match = projects.find((x) => x.id === p.id);
                        if (match) setSelectedProject(match);
                        setProjectSubTab(p.needs_verification ? 'reviews' : 'files');
                        setActiveNav('my-projects');
                      }}
                      className="text-left bg-[#141520] border border-slate-800 hover:border-indigo-500 rounded-lg p-4 space-y-3 transition-colors"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="text-[11px] font-mono text-indigo-400">{p.project_number}</div>
                          <div className="text-sm font-semibold text-white truncate">{p.name}</div>
                          {p.site_location && (
                            <div className="text-[11px] text-slate-400 truncate">{p.site_location}</div>
                          )}
                        </div>
                        {renderStatusBadge(p.status)}
                      </div>
                      <div>
                        <div className="flex justify-between text-[11px] text-slate-400 mb-1">
                          <span>Progress</span>
                          <span>{p.progress}%</span>
                        </div>
                        <div className="h-1.5 bg-slate-900 rounded-full overflow-hidden">
                          <div className="h-full bg-indigo-500" style={{ width: `${p.progress}%` }} />
                        </div>
                      </div>
                      <div className="grid grid-cols-3 gap-2 text-center text-[11px]">
                        <div className="bg-[#0b0d14] border border-slate-800 rounded-md py-1.5">
                          <div className="text-slate-400">Rooms</div>
                          <div className="text-white font-semibold">{p.rooms}</div>
                        </div>
                        <div className="bg-[#0b0d14] border border-slate-800 rounded-md py-1.5">
                          <div className="text-slate-400">Blocks</div>
                          <div className="text-white font-semibold">{p.blocks}</div>
                        </div>
                        <div className="bg-[#0b0d14] border border-slate-800 rounded-md py-1.5">
                          <div className="text-slate-400">RFIs</div>
                          <div className={`font-semibold ${p.open_rfis ? 'text-amber-400' : 'text-white'}`}>{p.open_rfis}</div>
                        </div>
                      </div>
                      {p.needs_verification && (
                        <div className="text-[11px] text-emerald-400 font-medium">Ready for your verification →</div>
                      )}
                    </button>
                  ))}
                </div>
              </div>

              {/* Files returned by Product Engineers — separate from client intake uploads */}
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 space-y-3">
                <div>
                  <h2 className="text-sm font-semibold text-white">
                    Returned by Product Engineering ({overview?.returned_files.length ?? 0})
                  </h2>
                  <p className="text-xs text-slate-400">
                    Drawings and deliverables our team has sent back to you. Your own intake uploads are under My Projects.
                  </p>
                </div>
                <ReturnedFilesTable
                  files={overview?.returned_files || []}
                  showProject
                  emptyText="No files have been returned yet. They appear here as soon as engineering publishes them."
                  onPreview={(f) => {
                    const match = projects.find((x) => x.id === f.project_id);
                    if (match) setSelectedProject(match);
                    setProjectSubTab('returned');
                    setActiveNav('my-projects');
                    void handleOpenInlineDrawing({
                      id: f.id,
                      fileName: f.file_name,
                      category: f.category,
                      s3Key: f.s3_key,
                      viewUrl: f.view_url,
                      downloadUrl: f.download_url,
                      presignedUrl: f.presigned_url,
                    });
                  }}
                  onDownload={(f) => void handleDownloadClientFile(f)}
                />
              </div>
            </div>
          )}

          {/* ══ SECTION 1: MY PROJECTS & LIVE PROJECT VIEW ══ */}
          {activeNav === 'my-projects' && (
            <div className="space-y-6">
              {/* Client Projects Table */}
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-3">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-sm font-semibold text-white">Submitted Projects ({projects.length})</h2>
                    <p className="text-xs text-slate-400">
                      Select any project row to view its live Rooms &amp; Elevations, Blocks, Operation Reviews, S3 Files, and RFI Clarifications.
                    </p>
                  </div>
                </div>

                {loadingProjects ? (
                  <div className="space-y-2 animate-pulse">
                    {Array.from({ length: 3 }).map((_, idx) => (
                      <div key={idx} className="h-10 bg-slate-800/60 rounded-md" />
                    ))}
                  </div>
                ) : projects.length === 0 ? (
                  <div className="p-6 text-center border border-dashed border-slate-800 rounded-lg space-y-3">
                    <p className="text-xs text-slate-400">
                      You have not submitted any projects yet. Click &ldquo;Submit New Project&rdquo; to upload your Architecture PDF, PMWB Excel, and CTA PDF to the S3 Document Vault.
                    </p>
                    <button
                      type="button"
                      onClick={() => setIsSubmitModalOpen(true)}
                      className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Submit New Project</span>
                    </button>
                  </div>
                ) : (
                  <div className="overflow-x-auto border border-slate-800 rounded-lg">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-900/70 text-slate-400 uppercase border-b border-slate-800">
                        <tr>
                          <th className="p-3">Project Name</th>
                          <th className="p-3">Status</th>
                          <th className="p-3">Submitted Date</th>
                          <th className="p-3">S3 Files</th>
                          <th className="p-3 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800">
                        {projects.map((proj) => {
                          const isSelected = selectedProject?.id === proj.id;
                          return (
                            <tr
                              key={proj.id}
                              onClick={() => setSelectedProject(proj)}
                              className={`cursor-pointer transition-colors ${
                                isSelected ? 'bg-indigo-600/10' : 'hover:bg-slate-800/40'
                              }`}
                            >
                              <td className="p-3">
                                <div className="font-medium text-white">{proj.name}</div>
                                <div className="text-[11px] text-slate-400 font-mono">
                                  {proj.projectNumber} {proj.siteLocation ? `• ${proj.siteLocation}` : ''}
                                </div>
                                {proj.rejectionReason && (
                                  <div className="text-[11px] text-red-400 mt-1">
                                    Rejection reason: {proj.rejectionReason}
                                  </div>
                                )}
                              </td>
                              <td className="p-3">{renderStatusBadge(proj.status)}</td>
                              <td className="p-3 text-slate-400">
                                {proj.submittedAt ? new Date(proj.submittedAt).toLocaleDateString() : 'Recent'}
                              </td>
                              <td className="p-3 font-mono text-slate-300">{proj.files.length} files</td>
                              <td className="p-3 text-right">
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setSelectedProject(proj);
                                  }}
                                  className="px-3 py-1.5 rounded-md bg-slate-800 hover:bg-slate-700 text-white text-xs font-medium inline-flex items-center gap-1"
                                >
                                  <Eye className="w-3.5 h-3.5 text-indigo-400" />
                                  <span>View Project</span>
                                </button>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Selected Project Deep View: S3 Files, Rooms & Elevations, Blocks, Operation Reviews & Verification, RFI Chat */}
              {selectedProject && (
                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
                  {/* Project Header & Completion Verification Banner */}
                  <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 border-b border-slate-800 pb-4">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono text-indigo-400">{selectedProject.projectNumber}</span>
                        <h3 className="text-base font-semibold text-white">{selectedProject.name}</h3>
                        {renderStatusBadge(selectedProject.status)}
                      </div>
                      <p className="text-xs text-slate-400 mt-1">
                        {selectedProject.description || 'Project workspace for architectural rooms, elevations, millwork blocks, and RFI clarifications.'}
                      </p>
                    </div>

                    <div className="grid grid-cols-4 gap-2 text-center text-xs shrink-0">
                      <div className="px-3 py-2 rounded-md bg-[#0b0d14] border border-slate-800">
                        <div className="text-slate-400 text-[10px]">Rooms</div>
                        <div className="font-semibold text-white">{rooms.length}</div>
                      </div>
                      <div className="px-3 py-2 rounded-md bg-[#0b0d14] border border-slate-800">
                        <div className="text-slate-400 text-[10px]">Blocks</div>
                        <div className="font-semibold text-white">{blocks.length}</div>
                      </div>
                      <div className="px-3 py-2 rounded-md bg-[#0b0d14] border border-slate-800">
                        <div className="text-slate-400 text-[10px]">RFIs</div>
                        <div className="font-semibold text-amber-400">{rfis.length}</div>
                      </div>
                      <div className="px-3 py-2 rounded-md bg-[#0b0d14] border border-slate-800">
                        <div className="text-slate-400 text-[10px]">Completion</div>
                        <div className="font-semibold text-emerald-400">
                          {portalData?.kpis.overall_completion_percentage ?? 0}%
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Client Verification Banner when Project is Completed / Ready for Client Review */}
                  {selectedProject.workflowState === 'client_review' && (
                    <div className="p-4 rounded-lg bg-indigo-500/10 border border-indigo-500/30 flex flex-col md:flex-row md:items-center justify-between gap-3">
                      <div className="space-y-1">
                        <div className="text-xs font-semibold text-white flex items-center gap-1.5">
                          <ShieldCheck className="w-4 h-4 text-emerald-400" />
                          <span>Project Verification &amp; Client Sign-Off</span>
                        </div>
                        <p className="text-xs text-slate-300">
                          Inspect your project&apos;s Rooms &amp; Elevations, Millwork Blocks, and Operation Reviews below, then verify and sign off on the completed deliverables.
                        </p>
                      </div>
                      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 shrink-0">
                        <input
                          type="text"
                          value={verificationComment}
                          onChange={(e) => setVerificationComment(e.target.value)}
                          placeholder="Verification comments (optional)..."
                          className="bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-1.5 text-xs text-white"
                        />
                        <button
                          type="button"
                          disabled={verifyingProject}
                          onClick={() => void handleVerifyCompletedProject(true)}
                          className="bg-emerald-600 hover:bg-emerald-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center justify-center gap-1.5"
                        >
                          {verifyingProject ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <CheckCircle2 className="w-3.5 h-3.5" />
                          )}
                          <span>Verify &amp; Approve Project</span>
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Project View Sub-Tabs (Strictly separated Input Documents vs Completed Diagrams) */}
                  {(() => {
                    const projectInputFiles = selectedProject.files;
                    const returnedFromOverview = (overview?.returned_files || []).filter(
                      (f) => f.project_id === selectedProject.id
                    );
                    const mergedCompletedDiagrams = [...returnedFromOverview];
                    const seenKeys = new Set(
                      mergedCompletedDiagrams.map((d) => d.s3_key || d.id)
                    );
                    for (const cd of selectedProject.completedDiagrams || []) {
                      const k = cd.s3Key || cd.documentId || cd.fileName;
                      if (seenKeys.has(k)) continue;
                      seenKeys.add(k);
                      mergedCompletedDiagrams.push({
                        id: cd.documentId || k,
                        project_id: selectedProject.id,
                        project_name: selectedProject.name,
                        file_name: cd.fileName,
                        category: cd.category || 'Shop Drawing',
                        returned_by: cd.returnedBy || 'Product Engineering',
                        returned_at: cd.returnedAt || null,
                        s3_key: cd.s3Key,
                        view_url: cd.viewUrl,
                        download_url: cd.downloadUrl,
                        presigned_url: cd.presignedUrl,
                      } as any);
                    }

                    const activeFlowIdx = resolveFlowStageIndex(
                      selectedProject.workflowState,
                      selectedProject.reviewStatus
                    );
                    const flowGraphData = CLIENT_FLOW_STAGES.map((stage, idx) => ({
                      stage: stage.short,
                      fullLabel: stage.label,
                      progress:
                        idx < activeFlowIdx
                          ? 100
                          : idx === activeFlowIdx
                          ? Math.max(
                              portalData?.kpis.overall_completion_percentage ?? stage.pct,
                              stage.pct
                            )
                          : 0,
                      target: stage.pct,
                    }));

                    const viewerAdapter: WorkOrderDrawingDocument | null = activeViewerDoc
                      ? {
                          id: activeViewerDoc.id,
                          work_order_id: selectedProject.id,
                          file_name: activeViewerDoc.fileName,
                          s3_key: activeViewerDoc.s3Key,
                          file_size: 0,
                          mime_type: viewerMimeType,
                          uploaded_by_name: 'QUADE Engineering',
                          version_label: activeViewerDoc.category || 'Drawing',
                          created_at: new Date().toISOString(),
                          view_url: activeViewerDoc.viewUrl,
                          presigned_url: activeViewerDoc.presignedUrl || activeViewerDoc.downloadUrl,
                        }
                      : null;

                    return (
                      <>
                        <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3">
                          {[
                            {
                              id: 'files' as const,
                              label: `Input Documents (${projectInputFiles.length})`,
                              icon: FileText,
                            },
                            {
                              id: 'returned' as const,
                              label: `Completed Diagrams (${mergedCompletedDiagrams.length})`,
                              icon: FileCheck2,
                            },
                            { id: 'rooms' as const, label: `Rooms & Elevations (${rooms.length})`, icon: Grid },
                            { id: 'blocks' as const, label: `Millwork Blocks (${blocks.length})`, icon: Box },
                            {
                              id: 'reviews' as const,
                              label: `Operation Reviews (${(portalData?.workstreams.length || 0) + approvalHistory.length})`,
                              icon: Layers,
                            },
                            {
                              id: 'rfis' as const,
                              label: `RFI Clarification Chat (${rfis.length})`,
                              icon: HelpCircle,
                              alertCount: awaitingClientRfis.length,
                            },
                          ].map((tab) => {
                            const Icon = tab.icon;
                            const active = projectSubTab === tab.id;
                            return (
                              <button
                                key={tab.id}
                                type="button"
                                onClick={() => setProjectSubTab(tab.id)}
                                className={`px-3 py-1.5 rounded-md text-xs font-medium inline-flex items-center gap-1.5 transition-colors ${
                                  active
                                    ? 'bg-indigo-600 text-white'
                                    : 'bg-[#0b0d14] border border-slate-800 text-slate-300 hover:text-white'
                                }`}
                              >
                                <Icon className="w-3.5 h-3.5" />
                                <span>{tab.label}</span>
                                {tab.alertCount ? (
                                  <span className="px-1.5 py-0.5 rounded bg-amber-500 text-slate-950 font-bold text-[10px]">
                                    {tab.alertCount} Action
                                  </span>
                                ) : null}
                              </button>
                            );
                          })}
                        </div>

                        {/* SUB-TAB: COMPLETED DIAGRAMS RETURNED BY ENGINEERING */}
                        {projectSubTab === 'returned' && (
                          <div className="space-y-4">
                            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
                              <div>
                                <div className="font-semibold text-white">
                                  Completed Shop Drawing Diagrams ({mergedCompletedDiagrams.length})
                                </div>
                                <p className="text-slate-400 text-[11px]">
                                  Final drawings returned by QUADE Engineering. View any drawing directly in the webpage below or download a copy.
                                </p>
                              </div>
                            </div>
                            <ReturnedFilesTable
                              files={mergedCompletedDiagrams as any}
                              emptyText="Engineering has not returned any completed diagrams for this project yet."
                              onPreview={(f) =>
                                void handleOpenInlineDrawing({
                                  id: f.id,
                                  fileName: f.file_name,
                                  category: f.category,
                                  s3Key: f.s3_key,
                                  viewUrl: f.view_url,
                                  downloadUrl: f.download_url,
                                  presignedUrl: f.presigned_url,
                                })
                              }
                              onDownload={(f) => void handleDownloadClientFile(f)}
                            />
                          </div>
                        )}

                        {/* SUB-TAB 1: CLIENT INPUT DOCUMENTS (strictly separated from completed diagrams) */}
                        {projectSubTab === 'files' && (
                          <div className="space-y-3">
                            <div className="text-xs">
                              <div className="font-semibold text-white">
                                Client Input Documents ({projectInputFiles.length})
                              </div>
                              <p className="text-slate-400 text-[11px]">
                                Your uploaded architectural input package (Arch PDF, PMWB, CTA, CAD). Completed engineering diagrams are kept separately under Completed Diagrams.
                              </p>
                            </div>
                            {projectInputFiles.length === 0 ? (
                              <div className="p-4 text-xs text-slate-400 bg-[#0b0d14] border border-slate-800 rounded-md">
                                No client input files uploaded for this project yet.
                              </div>
                            ) : (
                              <div className="overflow-x-auto border border-slate-800 rounded-lg">
                                <table className="w-full text-left text-xs">
                                  <thead className="bg-slate-900/70 text-slate-400 uppercase border-b border-slate-800">
                                    <tr>
                                      <th className="p-3">Input File Name</th>
                                      <th className="p-3">Document Type</th>
                                      <th className="p-3">Vault Path</th>
                                      <th className="p-3 text-right">Actions</th>
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y divide-slate-800">
                                    {projectInputFiles.map((f, i) => (
                                      <tr key={f.documentId || i} className="hover:bg-slate-800/40">
                                        <td className="p-3 font-medium text-white flex items-center gap-2">
                                          <FileText className="w-4 h-4 text-indigo-400 shrink-0" />
                                          <span className="truncate max-w-[240px]" title={f.fileName}>{f.fileName}</span>
                                        </td>
                                        <td className="p-3">
                                          <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-700 text-[11px]">
                                            {f.fileType}
                                          </span>
                                        </td>
                                        <td className="p-3 font-mono text-[11px] text-slate-400 truncate max-w-xs">
                                          {f.s3Key || 'Stored in input vault'}
                                        </td>
                                        <td className="p-3 text-right whitespace-nowrap space-x-2">
                                          {(f.viewUrl || f.downloadUrl) && (
                                            <>
                                              <button
                                                type="button"
                                                onClick={() =>
                                                  void handleOpenInlineDrawing({
                                                    id: f.documentId || String(i),
                                                    fileName: f.fileName,
                                                    category: f.fileType,
                                                    s3Key: f.s3Key,
                                                    viewUrl: f.viewUrl,
                                                    downloadUrl: f.downloadUrl,
                                                    presignedUrl: f.presignedUrl,
                                                  })
                                                }
                                                className="px-2.5 py-1 rounded bg-indigo-600/20 text-indigo-300 hover:bg-indigo-600 hover:text-white text-xs font-medium inline-flex items-center gap-1 transition-colors"
                                              >
                                                <Eye className="w-3 h-3" />
                                                <span>View</span>
                                              </button>
                                              <button
                                                type="button"
                                                onClick={() =>
                                                  void handleDownloadClientFile({
                                                    file_name: f.fileName,
                                                    download_url: f.downloadUrl,
                                                    presigned_url: f.presignedUrl,
                                                  })
                                                }
                                                className="px-2.5 py-1 rounded bg-slate-800 text-slate-200 hover:bg-slate-700 text-xs font-medium inline-flex items-center gap-1"
                                              >
                                                <Download className="w-3 h-3" />
                                                <span>Download</span>
                                              </button>
                                            </>
                                          )}
                                        </td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </div>
                        )}

                        {/* INLINE WEBPAGE DRAWING VIEWER (Renders right inside the project page with zoom + download) */}
                        {activeViewerDoc && (projectSubTab === 'files' || projectSubTab === 'returned') && (
                          <div className="rounded-lg border border-indigo-500/40 bg-[#0b0d14] overflow-hidden shadow-sm">
                            <div className="px-4 py-2.5 bg-[#101116] border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
                              <div className="flex items-center gap-2 min-w-0">
                                <Eye className="w-4 h-4 text-emerald-400 shrink-0" />
                                <span className="font-semibold text-white truncate">
                                  {activeViewerDoc.fileName}
                                </span>
                                <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 font-mono text-[10px]">
                                  {activeViewerDoc.category}
                                </span>
                              </div>
                              <div className="flex items-center gap-2 shrink-0">
                                <button
                                  type="button"
                                  onClick={() =>
                                    void handleDownloadClientFile({
                                      file_name: activeViewerDoc.fileName,
                                      download_url: activeViewerDoc.downloadUrl,
                                      presigned_url: activeViewerDoc.presignedUrl,
                                    })
                                  }
                                  className="px-3 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium inline-flex items-center gap-1"
                                >
                                  <Download className="w-3.5 h-3.5" />
                                  <span>Download File</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setActiveViewerDoc(null);
                                    setViewerBlobUrl(null);
                                    setViewerArrayBuffer(null);
                                  }}
                                  className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-white"
                                  title="Close drawing viewer"
                                >
                                  <X className="w-4 h-4" />
                                </button>
                              </div>
                            </div>
                            <div className="h-[540px] w-full flex flex-col">
                              {viewerLoading ? (
                                <div className="flex-1 flex items-center justify-center text-xs text-slate-400 gap-2">
                                  <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                                  <span>Loading drawing in webpage viewer...</span>
                                </div>
                              ) : (
                                <CanvasPdfViewer
                                  drawing={viewerAdapter}
                                  allDrawings={viewerAdapter ? [viewerAdapter] : []}
                                  onSelectDrawing={() => {}}
                                  blobUrl={viewerBlobUrl}
                                  arrayBuffer={viewerArrayBuffer}
                                  mimeType={viewerMimeType}
                                  projectTitle={selectedProject.name}
                                  workOrderNumber={selectedProject.projectNumber}
                                  roomName={activeViewerDoc.category}
                                  workType="Client Drawing Preview"
                                />
                              )}
                            </div>
                          </div>
                        )}

                        {/* SUB-TAB 2: ROOMS & ELEVATIONS */}
                        {projectSubTab === 'rooms' && (
                          <div className="space-y-3">
                            {loadingPortal ? (
                              <div className="h-24 bg-slate-800/50 rounded-md animate-pulse" />
                            ) : rooms.length === 0 ? (
                              <div className="p-6 text-center bg-[#0b0d14] border border-slate-800 rounded-lg text-xs text-slate-400">
                                No rooms or elevations have been assigned to <span className="text-white font-medium">{selectedProject.name}</span> yet. Once Engineering assigns rooms for this project, they will appear here automatically.
                              </div>
                            ) : (
                              <div className="overflow-x-auto border border-slate-800 rounded-lg">
                                <table className="w-full text-left text-xs">
                                  <thead className="bg-slate-900/70 text-slate-400 uppercase border-b border-slate-800">
                                    <tr>
                                      <th className="p-3">Room Number</th>
                                      <th className="p-3">Room Name</th>
                                      <th className="p-3">Level</th>
                                      <th className="p-3">Elevations</th>
                                      <th className="p-3">Work &amp; Product Type</th>
                                      <th className="p-3">Status</th>
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y divide-slate-800">
                                    {rooms.map((r) => (
                                      <tr key={r.id} className="hover:bg-slate-800/40">
                                        <td className="p-3 font-mono text-indigo-400 font-medium">{r.room_number}</td>
                                        <td className="p-3 font-medium text-white">{r.room_name}</td>
                                        <td className="p-3 text-slate-300">{r.level}</td>
                                        <td className="p-3 font-mono text-slate-300">{r.elevation_count} elevations</td>
                                        <td className="p-3 text-slate-300">
                                          {r.work_type} • {r.product_type}
                                        </td>
                                        <td className="p-3">{renderStatusBadge(r.status)}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </div>
                        )}

                        {/* SUB-TAB 3: MILLWORK BLOCKS */}
                        {projectSubTab === 'blocks' && (
                          <div className="space-y-3">
                            {loadingPortal ? (
                              <div className="h-24 bg-slate-800/50 rounded-md animate-pulse" />
                            ) : blocks.length === 0 ? (
                              <div className="p-6 text-center bg-[#0b0d14] border border-slate-800 rounded-lg text-xs text-slate-400">
                                No millwork blocks have been created for <span className="text-white font-medium">{selectedProject.name}</span> yet.
                              </div>
                            ) : (
                              <div className="overflow-x-auto border border-slate-800 rounded-lg">
                                <table className="w-full text-left text-xs">
                                  <thead className="bg-slate-900/70 text-slate-400 uppercase border-b border-slate-800">
                                    <tr>
                                      <th className="p-3">Module (MOD)</th>
                                      <th className="p-3">Architectural Reference</th>
                                      <th className="p-3">Product Type</th>
                                      <th className="p-3">Quantity</th>
                                      <th className="p-3">Status</th>
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y divide-slate-800">
                                    {blocks.map((b) => (
                                      <tr key={b.id} className="hover:bg-slate-800/40">
                                        <td className="p-3 font-mono text-indigo-400 font-medium">{b.mod}</td>
                                        <td className="p-3 text-white font-medium">{b.arch_ref_name}</td>
                                        <td className="p-3 text-slate-300">{b.product_type}</td>
                                        <td className="p-3 font-mono text-slate-300">
                                          {b.quantity} {b.quantity_unit}
                                        </td>
                                        <td className="p-3">{renderStatusBadge(b.status)}</td>
                                      </tr>
                                    ))}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </div>
                        )}

                        {/* SUB-TAB 4: OPERATION REVIEWS & APPROVAL HISTORY */}
                        {projectSubTab === 'reviews' && (
                          <div className="space-y-4">
                            {portalData?.workstreams && portalData.workstreams.length > 0 && (
                              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                                {portalData.workstreams.map((ws) => (
                                  <div
                                    key={ws.id}
                                    className="p-3 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-1.5 text-xs"
                                  >
                                    <div className="flex items-center justify-between">
                                      <span className="font-semibold text-white">{ws.workstream}</span>
                                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300">
                                        {ws.status}
                                      </span>
                                    </div>
                                    <div className="text-base font-bold text-white">{ws.completion_percentage}%</div>
                                    <p className="text-[11px] text-slate-400">{ws.client_remarks}</p>
                                  </div>
                                ))}
                              </div>
                            )}

                            <div className="p-4 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-2">
                              <div className="text-xs font-semibold text-white">
                                Operation Review &amp; Client Verification Log ({approvalHistory.length})
                              </div>
                              {approvalHistory.length === 0 ? (
                                <p className="text-xs text-slate-400">
                                  No verification records logged for this project yet.
                                </p>
                              ) : (
                                <div className="divide-y divide-slate-800 text-xs">
                                  {approvalHistory.map((item) => (
                                    <div key={item.id} className="py-2 flex items-center justify-between">
                                      <div>
                                        <div className="font-medium text-white">{item.document_name}</div>
                                        {item.comment && <div className="text-slate-400 text-[11px]">{item.comment}</div>}
                                      </div>
                                      <div className="text-right">
                                        {renderStatusBadge(item.action)}
                                        <div className="text-[10px] text-slate-500 mt-0.5">{item.created_at}</div>
                                      </div>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          </div>
                        )}

                        {/* SUB-TAB 5: RFI CLARIFICATION CHAT */}
                        {projectSubTab === 'rfis' && (
                          <div className="space-y-3">
                            {rfis.length === 0 ? (
                              <div className="p-6 text-center bg-[#0b0d14] border border-slate-800 rounded-lg text-xs text-slate-400">
                                No open RFIs for <span className="text-white font-medium">{selectedProject.name}</span>. When Engineering or QC requests a clarification on this project, you can reply directly here.
                              </div>
                            ) : (
                              <div className="space-y-3">
                                {rfis.map((rfi) => (
                                  <div
                                    key={rfi.id}
                                    className={`p-4 rounded-lg border space-y-3 ${
                                      rfi.client_action_required
                                        ? 'bg-amber-500/5 border-amber-500/40'
                                        : 'bg-[#0b0d14] border-slate-800'
                                    }`}
                                  >
                                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                                      <div className="flex items-center gap-2">
                                        <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 font-mono text-xs font-semibold">
                                          {rfi.rfi_ref}
                                        </span>
                                        <span className="text-xs font-semibold text-white">
                                          {rfi.affected_room_elevation}
                                        </span>
                                        <span className="text-xs text-slate-400">({rfi.change_type})</span>
                                      </div>
                                      <div className="flex items-center gap-2">
                                        {rfi.client_action_required && (
                                          <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[11px] font-medium">
                                            Client Clarification Requested
                                          </span>
                                        )}
                                        {renderStatusBadge(rfi.status)}
                                      </div>
                                    </div>

                                    <div className="p-3 rounded-md bg-[#141520] border border-slate-800 text-xs text-slate-200 whitespace-pre-line font-sans leading-relaxed">
                                      {rfi.remark}
                                    </div>

                                    <div className="flex items-center gap-2">
                                      <input
                                        type="text"
                                        value={rfiClarificationText[rfi.id] || ''}
                                        onChange={(e) =>
                                          setRfiClarificationText((prev) => ({
                                            ...prev,
                                            [rfi.id]: e.target.value,
                                          }))
                                        }
                                        placeholder={`Write your clarification response for ${rfi.rfi_ref}...`}
                                        className="flex-1 bg-[#141520] border border-slate-800 rounded-md px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
                                      />
                                      <button
                                        type="button"
                                        disabled={
                                          submittingRfiId === rfi.id ||
                                          !(rfiClarificationText[rfi.id] || '').trim()
                                        }
                                        onClick={() => void handleClarifyRfi(rfi.id)}
                                        className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 disabled:opacity-50"
                                      >
                                        {submittingRfiId === rfi.id ? (
                                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                        ) : (
                                          <Send className="w-3.5 h-3.5" />
                                        )}
                                        <span>Send Clarification</span>
                                      </button>
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}

                        {/* ══ BOTTOM OF PROJECT SECTION: LIVE PROCESS FLOW DIAGRAM & PROGRESS GRAPH ══ */}
                        <div className="pt-5 border-t border-slate-800 space-y-4">
                          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                            <div>
                              <h4 className="text-xs font-semibold text-white flex items-center gap-1.5">
                                <GitBranch className="w-4 h-4 text-indigo-400" />
                                <span>Live Project Process Tracking &amp; Flow Diagram</span>
                              </h4>
                              <p className="text-[11px] text-slate-400 mt-0.5">
                                Real-time stage progression from initial S3 intake through engineering, QC verification, diagram delivery, and client sign-off.
                              </p>
                            </div>
                            <span className="px-2.5 py-1 rounded-md bg-emerald-500/10 border border-emerald-500/25 text-emerald-300 font-mono text-xs font-medium self-start sm:self-auto">
                              Stage {activeFlowIdx + 1} / {CLIENT_FLOW_STAGES.length} &middot; {CLIENT_FLOW_STAGES[activeFlowIdx]?.short}
                            </span>
                          </div>

                          {/* Connected Flow Diagram Nodes */}
                          <div className="p-4 rounded-lg bg-[#0b0d14] border border-slate-800 overflow-x-auto">
                            <div className="flex items-center justify-between min-w-[740px] gap-1">
                              {CLIENT_FLOW_STAGES.map((stage, idx) => {
                                const isDone = idx < activeFlowIdx;
                                const isCurrent = idx === activeFlowIdx;
                                return (
                                  <React.Fragment key={stage.key}>
                                    <div
                                      className={`flex flex-col items-center text-center px-2.5 py-2.5 rounded-lg border min-w-[96px] transition-colors ${
                                        isCurrent
                                          ? 'bg-indigo-600/15 border-indigo-500 text-white shadow-sm'
                                          : isDone
                                          ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                                          : 'bg-[#141520] border-slate-800 text-slate-500'
                                      }`}
                                    >
                                      <div
                                        className={`w-6 h-6 rounded-full flex items-center justify-center text-[11px] font-bold mb-1.5 ${
                                          isDone
                                            ? 'bg-emerald-500 text-slate-950'
                                            : isCurrent
                                            ? 'bg-indigo-500 text-white ring-4 ring-indigo-500/25'
                                            : 'bg-slate-800 text-slate-400'
                                        }`}
                                      >
                                        {isDone ? <CheckCircle2 className="w-3.5 h-3.5" /> : idx + 1}
                                      </div>
                                      <div className="text-[11px] font-medium leading-tight whitespace-nowrap">
                                        {stage.short}
                                      </div>
                                      <div className="text-[10px] opacity-75 mt-0.5">
                                        {isDone ? 'Completed' : isCurrent ? 'In Progress' : 'Pending'}
                                      </div>
                                    </div>
                                    {idx < CLIENT_FLOW_STAGES.length - 1 && (
                                      <div className="flex items-center flex-1 min-w-[16px]">
                                        <div
                                          className={`h-0.5 flex-1 ${
                                            idx < activeFlowIdx ? 'bg-emerald-500/60' : 'bg-slate-800'
                                          }`}
                                        />
                                        <ArrowRight
                                          className={`w-3.5 h-3.5 -ml-1 shrink-0 ${
                                            idx < activeFlowIdx ? 'text-emerald-400' : 'text-slate-700'
                                          }`}
                                        />
                                      </div>
                                    )}
                                  </React.Fragment>
                                );
                              })}
                            </div>
                          </div>

                          {/* Process Completion Graph */}
                          <div className="p-4 rounded-lg bg-[#0b0d14] border border-slate-800 space-y-2">
                            <div className="flex items-center justify-between text-xs">
                              <span className="font-medium text-slate-200">Stage Completion Curve (%)</span>
                              <span className="text-[11px] text-slate-400">
                                Overall: <strong className="text-emerald-400">{portalData?.kpis.overall_completion_percentage ?? CLIENT_FLOW_STAGES[activeFlowIdx]?.pct ?? 0}%</strong>
                              </span>
                            </div>
                            <div className="h-44 w-full">
                              <ResponsiveContainer width="100%" height="100%">
                                <AreaChart data={flowGraphData} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                                  <defs>
                                    <linearGradient id="clientStageGrad" x1="0" y1="0" x2="0" y2="1">
                                      <stop offset="5%" stopColor="#6366f1" stopOpacity={0.45} />
                                      <stop offset="95%" stopColor="#6366f1" stopOpacity={0.02} />
                                    </linearGradient>
                                  </defs>
                                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                                  <XAxis dataKey="stage" stroke="#94a3b8" fontSize={11} />
                                  <YAxis stroke="#94a3b8" fontSize={11} domain={[0, 100]} unit="%" />
                                  <Tooltip
                                    contentStyle={{
                                      backgroundColor: '#141520',
                                      borderColor: '#334155',
                                      fontSize: 12,
                                      color: '#f8fafc',
                                    }}
                                    formatter={(v: number) => [`${v}%`, 'Stage Completion']}
                                  />
                                  <Area
                                    type="monotone"
                                    dataKey="progress"
                                    stroke="#6366f1"
                                    strokeWidth={2}
                                    fill="url(#clientStageGrad)"
                                  />
                                </AreaChart>
                              </ResponsiveContainer>
                            </div>
                          </div>
                        </div>
                      </>
                    );
                  })()}
                </div>
              )}
            </div>
          )}

          {/* ══ SECTION 2: UPLOADS & SEPARATED DOCUMENT VAULT ══ */}
          {activeNav === 'uploads' && (
            <div className="space-y-6">
              {/* Separated Section A: Client Input Documents */}
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
                <div className="flex items-center justify-between flex-wrap gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-white">Client Input Documents</h2>
                    <p className="text-xs text-slate-400">
                      Your uploaded architectural intake packages (Arch PDF, PMWB Excel, CTA PDF, CAD) across all projects.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setIsSubmitModalOpen(true)}
                    className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5"
                  >
                    <Upload className="w-3.5 h-3.5" />
                    <span>Upload New Project Package</span>
                  </button>
                </div>

                {projects.flatMap((p) => p.files.map((f) => ({ project: p, file: f }))).length === 0 ? (
                  <div className="p-6 text-center border border-dashed border-slate-800 rounded-lg text-xs text-slate-400">
                    No client input files uploaded yet.
                  </div>
                ) : (
                  <div className="overflow-x-auto border border-slate-800 rounded-lg">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-900/70 text-slate-400 uppercase border-b border-slate-800">
                        <tr>
                          <th className="p-3">Project</th>
                          <th className="p-3">Input File Name</th>
                          <th className="p-3">Type</th>
                          <th className="p-3">Vault Key</th>
                          <th className="p-3 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800">
                        {projects.flatMap((p) =>
                          p.files.map((f, idx) => (
                            <tr key={`${p.id}-${idx}`} className="hover:bg-slate-800/40">
                              <td className="p-3 font-medium text-white">{p.name}</td>
                              <td className="p-3 text-slate-200">{f.fileName}</td>
                              <td className="p-3 text-indigo-300">{f.fileType}</td>
                              <td className="p-3 font-mono text-[11px] text-slate-400 truncate max-w-xs">{f.s3Key}</td>
                              <td className="p-3 text-right whitespace-nowrap space-x-2">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setSelectedProject(p);
                                    setProjectSubTab('files');
                                    setActiveNav('my-projects');
                                    void handleOpenInlineDrawing({
                                      id: f.documentId || `${p.id}-${idx}`,
                                      fileName: f.fileName,
                                      category: f.fileType,
                                      s3Key: f.s3Key,
                                      viewUrl: f.viewUrl,
                                      downloadUrl: f.downloadUrl,
                                      presignedUrl: f.presignedUrl,
                                    });
                                  }}
                                  className="px-2.5 py-1 rounded bg-indigo-600/20 text-indigo-300 hover:bg-indigo-600 hover:text-white font-medium inline-flex items-center gap-1"
                                >
                                  <Eye className="w-3 h-3" />
                                  <span>View</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    void handleDownloadClientFile({
                                      file_name: f.fileName,
                                      download_url: f.downloadUrl,
                                      presigned_url: f.presignedUrl,
                                    })
                                  }
                                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 font-medium inline-flex items-center gap-1"
                                >
                                  <Download className="w-3 h-3" />
                                  <span>Download</span>
                                </button>
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Separated Section B: Completed Diagrams Returned by Engineering */}
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
                <div>
                  <h2 className="text-sm font-semibold text-white">
                    Completed Shop Drawing Diagrams ({overview?.returned_files.length ?? 0})
                  </h2>
                  <p className="text-xs text-slate-400">
                    Final engineering diagrams returned to you — kept separate from your intake input files. Click View Drawing to inspect directly in the webpage or Download.
                  </p>
                </div>
                <ReturnedFilesTable
                  files={overview?.returned_files || []}
                  showProject
                  emptyText="No completed diagrams have been returned by engineering yet."
                  onPreview={(f) => {
                    const match = projects.find((x) => x.id === f.project_id);
                    if (match) setSelectedProject(match);
                    setProjectSubTab('returned');
                    setActiveNav('my-projects');
                    void handleOpenInlineDrawing({
                      id: f.id,
                      fileName: f.file_name,
                      category: f.category,
                      s3Key: f.s3_key,
                      viewUrl: f.view_url,
                      downloadUrl: f.download_url,
                      presignedUrl: f.presigned_url,
                    });
                  }}
                  onDownload={(f) => void handleDownloadClientFile(f)}
                />
              </div>
            </div>
          )}

          {/* ══ SECTION 3: SUPPORT & RFI ASSISTANCE ══ */}
          {activeNav === 'support' && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <form
                onSubmit={handleSupportSubmit}
                className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4 text-xs"
              >
                <div>
                  <h2 className="text-sm font-semibold text-white">Submit Engineering Support Inquiry</h2>
                  <p className="text-slate-400 mt-0.5">
                    Ask our Product Engineers or Operations team a direct question about your project submittals.
                  </p>
                </div>

                <div>
                  <label className="block text-slate-300 mb-1">Topic</label>
                  <select
                    value={supportTopic}
                    onChange={(e) => setSupportTopic(e.target.value)}
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  >
                    <option value="Drawing Question">Drawing / Elevation Clarification</option>
                    <option value="S3 Document Upload">S3 Document Vault Upload</option>
                    <option value="Schedule & Delivery">Schedule &amp; Delivery Milestone</option>
                    <option value="RFI Follow-Up">RFI Follow-Up</option>
                  </select>
                </div>

                <div>
                  <label className="block text-slate-300 mb-1">Subject *</label>
                  <input
                    type="text"
                    required
                    value={supportSubject}
                    onChange={(e) => setSupportSubject(e.target.value)}
                    placeholder="e.g., Clarification on Boardroom Elevation EL-02 finish"
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md px-3 py-2 text-white"
                  />
                </div>

                <div>
                  <label className="block text-slate-300 mb-1">Message *</label>
                  <textarea
                    rows={4}
                    required
                    value={supportDescription}
                    onChange={(e) => setSupportDescription(e.target.value)}
                    placeholder="Provide details for the engineering and QC review team..."
                    className="w-full bg-[#0b0d14] border border-slate-800 rounded-md p-3 text-white"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submittingSupport}
                  className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md inline-flex items-center gap-1.5"
                >
                  {submittingSupport ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                  <span>Submit Support Request</span>
                </button>
              </form>

              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-3 text-xs">
                <h2 className="text-sm font-semibold text-white">My Support Tickets ({myTickets.length})</h2>
                {myTickets.length === 0 ? (
                  <p className="text-slate-400">No support tickets submitted yet.</p>
                ) : (
                  <div className="divide-y divide-slate-800">
                    {myTickets.map((t) => (
                      <div key={t.id} className="py-2.5 flex items-center justify-between">
                        <div>
                          <div className="font-medium text-white">
                            {t.ticket_number} • {t.subject}
                          </div>
                          <div className="text-[11px] text-slate-400">
                            {t.project_name} • {t.topic}
                          </div>
                        </div>
                        {renderStatusBadge(t.status)}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </main>
      </div>

      {/* 3-Step S3 Project Submission Wizard Modal */}
      <ClientSubmitProjectModal
        isOpen={isSubmitModalOpen}
        onClose={() => setIsSubmitModalOpen(false)}
        onSuccess={() => {
          showToast('Project submitted to Admin Review Queue with verified S3 documents.');
          void loadClientProjects();
          void loadOverview();
        }}
      />

      {/* Presigned S3 Document Preview Modal */}
      {previewDocUrl && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-slate-800 rounded-lg w-full max-w-4xl h-[80vh] flex flex-col overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 bg-[#0b0d14] flex items-center justify-between text-xs">
              <span className="font-semibold text-white">{previewDocName}</span>
              <button
                type="button"
                onClick={() => setPreviewDocUrl(null)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <iframe title={previewDocName} src={previewDocUrl} className="w-full flex-1 bg-white border-0" />
          </div>
        </div>
      )}
    </div>
  );
}
