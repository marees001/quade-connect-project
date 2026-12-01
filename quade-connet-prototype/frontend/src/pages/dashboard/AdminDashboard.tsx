import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  BarChart,
  Bar,
  CartesianGrid,
  Cell,
  PieChart,
  Pie,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckSquare,
  ClipboardList,
  Clock,
  Cloud,
  Download,
  Eye,
  FileText,
  Folder,
  FolderKanban,
  FolderOpen,
  Lock,
  Plus,
  RefreshCw,
  Search,
  Upload,
  Users,
  X,
} from 'lucide-react';
import DashboardLayout from '../../layouts/DashboardLayout';
import AdminUsersPage from './AdminUsersPage';
import AssignTeamModal from '../../components/AssignTeamModal';
import StartBuildButton from '../../components/StartBuildButton';
import WorkOrdersTab from '../../components/WorkOrdersTab';
import ProjectAnalyticsTab from '../../components/ProjectAnalyticsTab';
import ProjectFoldersPanel from '../../components/ProjectFoldersPanel';
import AdminReviewQueue from '../../components/AdminReviewQueue';
import EmployeeKpiTab from '../../components/EmployeeKpiTab';
import {
  boxOAuthAPI,
  customerAPI,
  dashboardAPI,
  documentAPI,
  operationsAPI,
  projectAPI,
  projectWorkspaceAPI,
  reviewWorkflowAPI,
  tokenManager,
  type CustomerRecord,
  type DocumentMeta,
  type ProjectRecord,
  type ProjectReviewDetail,
  type ProjectStatusType,
  type ReviewQueueProject,
} from '../../lib/api';

const PIE_COLORS = ['#6366f1', '#10b981', '#f59e0b', '#ef4444', '#06b6d4', '#8b5cf6'];

const STAGE_ORDER: ProjectStatusType[] = [
  'REQUESTED',
  'ESTIMATING',
  'AWARDED',
  'PLANNING',
  'ENGINEERING',
  'QC',
  'CLIENT_REVIEW',
  'APPROVED',
  'EXECUTION',
  'CLOSEOUT',
  'ARCHIVED',
];

const VIEW_TITLES: Record<string, string> = {
  overview: 'Admin Overview',
  projects: 'Projects Portfolio',
  'work-orders': 'Work Orders',
  team: 'Team Management',
  'review-queue': 'Intake Review Queue',
  kpi: 'KPI & Performance',
};

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function StatusBadge({ status }: { status: string }) {
  const s = (status || '').toLowerCase();
  if (s.includes('approved') || s.includes('completed') || s.includes('execution')) {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
        {status}
      </span>
    );
  }
  if (s.includes('reject')) {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-red-500/10 text-red-400 border border-red-500/20">
        {status}
      </span>
    );
  }
  if (s.includes('qc') || s.includes('review') || s.includes('pending') || s.includes('info')) {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-amber-500/10 text-amber-400 border border-amber-500/20">
        {status}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
      {status}
    </span>
  );
}

function KpiSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm animate-pulse space-y-3"
        >
          <div className="h-3 w-24 bg-slate-800 rounded" />
          <div className="h-7 w-16 bg-slate-800 rounded" />
        </div>
      ))}
    </div>
  );
}

export default function AdminDashboard() {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const rawView = (searchParams.get('view') || 'overview').toLowerCase();
  const activeView = rawView in VIEW_TITLES ? rawView : 'overview';
  const pageTitle = VIEW_TITLES[activeView] || 'Admin Overview';

  const [selectedProjectId, setSelectedProjectId] = useState<string>('');
  const [workspaceTab, setWorkspaceTab] = useState<'details' | 'workorders' | 'files' | 'analytics' | 'notes'>('workorders');
  const [searchQuery, setSearchQuery] = useState('');
  const [actionToast, setActionToast] = useState<string | null>(null);

  // Create Project Modal State
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [newProjName, setNewProjName] = useState('');
  const [newProjCustomerId, setNewProjCustomerId] = useState('');
  const [newProjCustomerName, setNewProjCustomerName] = useState('');
  const [newProjType, setNewProjType] = useState('Architectural millwork');
  const [newProjLocation, setNewProjLocation] = useState('');
  const [newProjContractValue, setNewProjContractValue] = useState('');
  const [newProjDesc, setNewProjDesc] = useState('');
  const [isCreatingProject, setIsCreatingProject] = useState(false);

  // Review Queue & Team Assignment State
  const [selectedReviewId, setSelectedReviewId] = useState<string | null>(null);
  const [reviewActionNotes, setReviewActionNotes] = useState('');
  const [reviewBusy, setReviewBusy] = useState(false);
  const [teamProjectId, setTeamProjectId] = useState('');
  const [selectedMemberId, setSelectedMemberId] = useState('');
  const [selectedMemberRole, setSelectedMemberRole] = useState('ENGINEER');
  const [isAssignTeamModalOpen, setIsAssignTeamModalOpen] = useState(false);
  const [assignModalProject, setAssignModalProject] = useState<{
    id: string;
    project_number?: string;
    name?: string;
  } | null>(null);

  // Project Workspace Files / Notes / PDF Modal State
  const [projectNotesText, setProjectNotesText] = useState('');
  const [savingNotes, setSavingNotes] = useState(false);
  const [uploadingDoc, setUploadingDoc] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [viewingPdfDoc, setViewingPdfDoc] = useState<DocumentMeta | null>(null);
  const [viewingPdfUrl, setViewingPdfUrl] = useState<string | null>(null);
  const [isPdfModalOpen, setIsPdfModalOpen] = useState(false);

  const storedRole = (tokenManager.getUserRole() || '').toUpperCase();
  const isApprover = ['ADMIN', 'PRODUCT_ENGINEER', 'TEAM_LEAD'].includes(storedRole);
  const canSeeFinance = ['ADMIN', 'FINANCE'].includes(storedRole);

  const notify = (msg: string) => {
    setActionToast(msg);
    setTimeout(() => setActionToast(null), 3500);
  };

  // Core Admin Dashboard Query (Phase 2 real API)
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['adminDashboard'],
    queryFn: dashboardAPI.getAdmin,
    staleTime: 30000,
  });

  // Live Projects List Query
  const { data: projectsRes, isLoading: projectsLoading } = useQuery({
    queryKey: ['adminProjects'],
    queryFn: () => projectAPI.list({ page_size: 100 }),
    staleTime: 30000,
  });
  const projects: ProjectRecord[] = projectsRes?.items ?? [];

  // Live Customers List Query
  const { data: customers = [] } = useQuery<CustomerRecord[]>({
    queryKey: ['adminCustomers'],
    queryFn: () => customerAPI.list(),
    staleTime: 30000,
  });

  // Live Pending Review Queue Query
  const { data: pendingReviews = [] } = useQuery<ReviewQueueProject[]>({
    queryKey: ['adminPendingReviews'],
    queryFn: () => reviewWorkflowAPI.listPending(),
    staleTime: 30000,
  });

  // Live Box OAuth & Assignable Users
  const { data: boxStatus } = useQuery({
    queryKey: ['boxStatus'],
    queryFn: () => boxOAuthAPI.getStatus().catch(() => null),
    staleTime: 30000,
  });

  const { data: assignableUsers = [] } = useQuery({
    queryKey: ['adminAssignableUsers'],
    queryFn: () => reviewWorkflowAPI.listAssignableUsers().catch(() => []),
    enabled: activeView === 'review-queue' || activeView === 'projects',
    staleTime: 30000,
  });

  // Auto-select initial project / customer / review item when lists load
  useEffect(() => {
    if (projects.length > 0 && !selectedProjectId) {
      setSelectedProjectId(projects[0].id);
    }
    if (projects.length > 0 && !teamProjectId) {
      setTeamProjectId(projects[0].id);
    }
  }, [projects, selectedProjectId, teamProjectId]);

  useEffect(() => {
    if (customers.length > 0 && !newProjCustomerId) {
      setNewProjCustomerId(customers[0].id);
    }
  }, [customers, newProjCustomerId]);

  useEffect(() => {
    if (assignableUsers.length > 0 && !selectedMemberId) {
      setSelectedMemberId(assignableUsers[0].id);
    }
  }, [assignableUsers, selectedMemberId]);

  useEffect(() => {
    if (pendingReviews.length > 0 && (!selectedReviewId || !pendingReviews.some((r) => r.id === selectedReviewId))) {
      setSelectedReviewId(pendingReviews[0].id);
    } else if (pendingReviews.length === 0) {
      setSelectedReviewId(null);
    }
  }, [pendingReviews, selectedReviewId]);

  const selectedProject = projects.find((p) => p.id === selectedProjectId) || null;

  // Selected Review Detail Query
  const { data: selectedReviewDetail } = useQuery<ProjectReviewDetail | null>({
    queryKey: ['adminReviewDetail', selectedReviewId],
    queryFn: () => (selectedReviewId ? reviewWorkflowAPI.getReview(selectedReviewId) : Promise.resolve(null)),
    enabled: activeView === 'review-queue' && Boolean(selectedReviewId),
    staleTime: 30000,
  });

  // Selected Team Query
  const activeTeamPid = teamProjectId || selectedProjectId;
  const { data: teamData } = useQuery({
    queryKey: ['projectTeam', activeTeamPid],
    queryFn: () => reviewWorkflowAPI.getTeam(activeTeamPid),
    enabled: Boolean(activeTeamPid) && (activeView === 'review-queue' || activeView === 'projects'),
    staleTime: 30000,
  });

  // Selected Project Workspace Resources Query
  const { data: projectResources, isLoading: loadingResources } = useQuery({
    queryKey: ['projectResources', selectedProjectId],
    queryFn: async () => {
      const [docs, wos, act, notes] = await Promise.all([
        documentAPI.listByProject(selectedProjectId),
        operationsAPI.listWorkOrders(selectedProjectId),
        projectAPI.getActivity(selectedProjectId, 30).catch(() => []),
        projectWorkspaceAPI.getNotes(selectedProjectId).catch(() => null),
      ]);
      return { docs, wos, act, notes };
    },
    enabled: Boolean(selectedProjectId) && activeView === 'projects',
    staleTime: 30000,
  });

  useEffect(() => {
    setProjectNotesText(projectResources?.notes?.content || '');
  }, [projectResources?.notes?.content]);

  const refreshAllAdminQueries = async () => {
    await queryClient.invalidateQueries();
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newProjName.trim()) return;
    setIsCreatingProject(true);
    try {
      let customerId = newProjCustomerId;
      if (!customerId || customerId === '__new__') {
        const createdCust = await customerAPI.create({
          name: newProjCustomerName.trim() || 'New Customer',
        });
        customerId = createdCust.id;
      }
      const created = await projectAPI.create({
        customer_id: customerId,
        name: newProjName.trim(),
        project_type: newProjType.trim() || undefined,
        site_location: newProjLocation.trim() || undefined,
        description: newProjDesc.trim() || undefined,
        contract_value: newProjContractValue ? Number(newProjContractValue) : undefined,
      });
      setIsCreateModalOpen(false);
      setNewProjName('');
      setNewProjCustomerName('');
      setNewProjLocation('');
      setNewProjContractValue('');
      setNewProjDesc('');
      setSelectedProjectId(created.id);
      setSearchParams({ view: 'projects' });
      await refreshAllAdminQueries();
      notify(`Created project ${created.project_number}.`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to create project.');
    } finally {
      setIsCreatingProject(false);
    }
  };

  const handleReviewDecision = async (action: 'approve' | 'reject' | 'request_info') => {
    if (!selectedReviewDetail) return;
    const pid = selectedReviewDetail.project.id;
    const notes = reviewActionNotes.trim();
    if ((action === 'reject' || action === 'request_info') && !notes) {
      notify(
        action === 'reject'
          ? 'Please enter a rejection reason before rejecting.'
          : 'Please enter notes describing what information is needed.'
      );
      return;
    }
    setReviewBusy(true);
    try {
      if (action === 'approve') {
        await reviewWorkflowAPI.approve(pid, notes || 'Approved by Admin / Team Lead');
        setTeamProjectId(pid);
        notify(`Approved ${selectedReviewDetail.project.project_number}.`);
      } else if (action === 'reject') {
        await reviewWorkflowAPI.reject(pid, notes);
        notify(`Rejected ${selectedReviewDetail.project.project_number}.`);
      } else {
        await reviewWorkflowAPI.requestInfo(pid, notes);
        notify(`Requested info on ${selectedReviewDetail.project.project_number}.`);
      }
      setReviewActionNotes('');
      await refreshAllAdminQueries();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Review action failed.');
    } finally {
      setReviewBusy(false);
    }
  };

  const handleAssignMemberToProject = async () => {
    if (!activeTeamPid || !selectedMemberId) return;
    setReviewBusy(true);
    try {
      const res = await reviewWorkflowAPI.assignTeam(activeTeamPid, {
        members: [{ user_id: selectedMemberId, project_role: selectedMemberRole }],
      });
      notify(`Team updated (${res.workflow_state}).`);
      await refreshAllAdminQueries();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to assign team member.');
    } finally {
      setReviewBusy(false);
    }
  };

  const handleRemoveTeamMember = async (memberUserId: string) => {
    if (!activeTeamPid) return;
    setReviewBusy(true);
    try {
      await reviewWorkflowAPI.removeMember(activeTeamPid, memberUserId);
      notify('Removed team member.');
      await refreshAllAdminQueries();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to remove team member.');
    } finally {
      setReviewBusy(false);
    }
  };

  const handleTransitionStage = async (proj: ProjectRecord) => {
    const idx = STAGE_ORDER.indexOf(proj.status);
    if (idx < 0 || idx + 1 >= STAGE_ORDER.length) return;
    const nextStatus = STAGE_ORDER[idx + 1];
    try {
      const updated = await projectAPI.transition(proj.id, nextStatus, proj.version);
      await refreshAllAdminQueries();
      notify(`${updated.project_number} moved to ${updated.status}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Stage transition rejected by backend.');
    }
  };

  const handleOpenDocument = async (
    docId: string,
    fileName: string,
    category: string,
    disposition: 'inline' | 'attachment'
  ) => {
    try {
      const signed = await documentAPI.getDownloadUrl(docId, disposition);
      if (disposition === 'attachment') {
        const a = document.createElement('a');
        a.href = signed.download_url;
        a.download = fileName;
        a.rel = 'noopener noreferrer';
        document.body.appendChild(a);
        a.click();
        a.remove();
        notify(`Generated presigned S3 download URL for ${fileName}.`);
      } else {
        setViewingPdfDoc({
          id: docId,
          project_id: selectedProjectId,
          category,
          title: fileName,
          file_name: fileName,
          current_version: 1,
          is_client_visible: true,
          created_by: '',
          created_at: '',
          updated_at: '',
          versions: [],
        });
        setViewingPdfUrl(signed.download_url);
        setIsPdfModalOpen(true);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Unable to fetch presigned S3 URL.');
    }
  };

  const handleDirectS3Upload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !selectedProject) return;
    e.target.value = '';
    setUploadingDoc(true);
    try {
      const mimeType = file.type || 'application/pdf';
      const init = await documentAPI.uploadInit({
        project_id: selectedProject.id,
        file_name: file.name,
        title: file.name,
        category: 'Project Document',
        mime_type: mimeType,
        size_bytes: file.size || 1,
        is_client_visible: true,
      });
      const putRes = await fetch(init.upload_url, {
        method: init.upload_method || 'PUT',
        headers: init.required_headers || { 'Content-Type': mimeType },
        body: file,
      });
      if (!putRes.ok) throw new Error(`Direct S3 upload failed (${putRes.status})`);
      await documentAPI.uploadComplete(init.document_id, {
        version_id: init.version_id,
        size_bytes: file.size,
      });
      notify(`Uploaded ${file.name} directly to S3.`);
      await queryClient.invalidateQueries({ queryKey: ['projectResources', selectedProject.id] });
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Direct S3 upload failed.');
    } finally {
      setUploadingDoc(false);
    }
  };

  const handleConnectBox = async () => {
    try {
      const auth = await boxOAuthAPI.getAuthUrl();
      window.open(auth.authorize_url, '_blank', 'noopener,noreferrer');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Could not initiate Box OAuth 2.0 flow.');
    }
  };

  const filteredProjects = projects.filter((p) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      p.name.toLowerCase().includes(q) ||
      p.project_number.toLowerCase().includes(q) ||
      (p.customer_name || '').toLowerCase().includes(q) ||
      (p.site_location || '').toLowerCase().includes(q)
    );
  });

  // View: Team Management (delegates cleanly to AdminUsersPage inside shell)
  if (activeView === 'team') {
    return (
      <DashboardLayout title={pageTitle}>
        <AdminUsersPage onEmployeeChange={() => void refreshAllAdminQueries()} />
      </DashboardLayout>
    );
  }

  // Phase 9.2 View: KPI & Performance Leaderboard
  if (activeView === 'kpi') {
    return (
      <DashboardLayout title={pageTitle}>
        <EmployeeKpiTab />
      </DashboardLayout>
    );
  }

  return (
    <DashboardLayout title={pageTitle}>
      <div className="space-y-6">
        {actionToast && (
          <div className="fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-lg bg-[#141520] border border-indigo-500 text-xs font-medium text-white shadow-sm">
            {actionToast}
          </div>
        )}

        {isError && (
          <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 flex items-center gap-2 text-xs text-red-400">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>Failed to load admin metrics: {(error as Error)?.message || 'Backend unavailable'}</span>
          </div>
        )}

        {/* ══ VIEW: OVERVIEW (REAL DASHBOARD API + RECHARTS + RECENT PROJECTS) ══ */}
        {activeView === 'overview' && (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold tracking-tight text-white">
                  Executive Operations Overview
                </h2>
                <p className="text-xs text-slate-400">
                  Real-time metrics, status breakdown, and hours logged from PostgreSQL.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void refreshAllAdminQueries()}
                  className="px-3 py-2 rounded-md border border-slate-800 bg-[#141520] hover:border-slate-700 text-slate-300 hover:text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Refresh
                </button>
                <button
                  type="button"
                  onClick={() => setIsCreateModalOpen(true)}
                  className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 shadow-sm transition-colors"
                >
                  <Plus className="w-4 h-4" />
                  Create Project
                </button>
              </div>
            </div>

            {pendingReviews.length > 0 && (
              <div className="p-4 rounded-lg bg-amber-500/10 border border-amber-500/30 flex flex-wrap items-center justify-between gap-3 shadow-sm">
                <div className="flex items-center gap-3">
                  <CheckSquare className="w-4 h-4 text-amber-400 shrink-0" />
                  <div>
                    <div className="text-xs font-semibold text-amber-300">
                      {pendingReviews.length} Client Project{pendingReviews.length === 1 ? '' : 's'} Pending Review
                    </div>
                    <div className="text-[11px] text-amber-400/80">
                      Review client submission documents and approve or assign engineering teams.
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setSearchParams({ view: 'review-queue' })}
                  className="px-3 py-1.5 rounded-md bg-amber-500 hover:bg-amber-400 text-[#101116] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors"
                >
                  Open Review Queue
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            {/* Row 1: 4 Live KPI Cards */}
            {isLoading || !data ? (
              <KpiSkeleton count={4} />
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                      Total Projects
                    </span>
                    <FolderKanban className="w-4 h-4 text-indigo-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-white">
                    {data.total_projects}
                  </div>
                </div>

                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                      Active Work Orders
                    </span>
                    <ClipboardList className="w-4 h-4 text-emerald-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-white">
                    {data.active_work_orders}
                  </div>
                </div>

                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                      Pending QC
                    </span>
                    <Activity className="w-4 h-4 text-amber-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-white">
                    {data.pending_qc}
                  </div>
                </div>

                <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm">
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-slate-400 uppercase tracking-wider font-medium">
                      Total Hours
                    </span>
                    <Clock className="w-4 h-4 text-indigo-400" />
                  </div>
                  <div className="mt-2 text-2xl font-semibold tracking-tight text-white">
                    {data.total_hours.toFixed(1)}h
                  </div>
                </div>
              </div>
            )}

            {/* Row 2: Recharts PieChart + BarChart */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm">
                <h3 className="text-sm font-semibold text-white mb-4">Project Status Breakdown</h3>
                {isLoading || !data ? (
                  <div className="h-64 bg-slate-800/50 rounded-md animate-pulse" />
                ) : data.project_status_breakdown.length === 0 ? (
                  <div className="h-64 flex items-center justify-center text-xs text-slate-400">
                    No project status records found.
                  </div>
                ) : (
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={data.project_status_breakdown}
                          dataKey="count"
                          nameKey="status"
                          cx="50%"
                          cy="50%"
                          innerRadius={52}
                          outerRadius={88}
                          paddingAngle={2}
                        >
                          {data.project_status_breakdown.map((entry, idx) => (
                            <Cell key={entry.status} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#141520',
                            borderColor: '#1e293b',
                            borderRadius: '6px',
                            fontSize: '12px',
                            color: '#f8fafc',
                          }}
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm">
                <h3 className="text-sm font-semibold text-white mb-4">Weekly Hours Logged (Last 7 Days)</h3>
                {isLoading || !data ? (
                  <div className="h-64 bg-slate-800/50 rounded-md animate-pulse" />
                ) : (
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.weekly_hours}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="day" stroke="#94a3b8" fontSize={12} />
                        <YAxis stroke="#94a3b8" fontSize={12} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#141520',
                            borderColor: '#1e293b',
                            borderRadius: '6px',
                            fontSize: '12px',
                            color: '#f8fafc',
                          }}
                        />
                        <Bar dataKey="hours" fill="#6366f1" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </div>

            {/* Row 3: Dense Recent Projects Table */}
            <div className="bg-[#141520] border border-slate-800 rounded-lg shadow-sm overflow-hidden">
              <div className="p-4 border-b border-slate-800 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">Recent Projects</h3>
                <button
                  type="button"
                  onClick={() => setSearchParams({ view: 'projects' })}
                  className="text-xs text-indigo-400 hover:text-indigo-300 font-medium inline-flex items-center gap-1"
                >
                  Open Projects Portfolio
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>

              {isLoading || !data ? (
                <div className="p-4 space-y-2 animate-pulse">
                  {Array.from({ length: 5 }).map((_, i) => (
                    <div key={i} className="h-8 bg-slate-800/60 rounded" />
                  ))}
                </div>
              ) : data.recent_projects.length === 0 ? (
                <div className="p-4 text-center space-y-2">
                  <FolderOpen className="w-8 h-8 text-slate-600 mx-auto" />
                  <div className="text-xs font-medium text-slate-300">No Projects Found</div>
                  <button
                    type="button"
                    onClick={() => setIsCreateModalOpen(true)}
                    className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs transition-colors"
                  >
                    Create Project
                  </button>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#101116] border-b border-slate-800 text-slate-400 uppercase tracking-wider">
                      <tr>
                        <th className="p-4 font-medium">Project #</th>
                        <th className="p-4 font-medium">Name</th>
                        <th className="p-4 font-medium">Status</th>
                        <th className="p-4 font-medium">Priority</th>
                        <th className="p-4 font-medium">Progress</th>
                        <th className="p-4 font-medium text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800">
                      {data.recent_projects.map((p) => (
                        <tr key={p.id} className="hover:bg-slate-800/40 transition-colors">
                          <td className="p-4 font-mono text-indigo-400 whitespace-nowrap">{p.project_number}</td>
                          <td className="p-4 text-white font-medium truncate max-w-[240px]">{p.name}</td>
                          <td className="p-4 whitespace-nowrap">
                            <StatusBadge status={p.status} />
                          </td>
                          <td className="p-4 text-slate-300 whitespace-nowrap">{p.priority}</td>
                          <td className="p-4 text-slate-300 whitespace-nowrap">{Math.round(p.progress)}%</td>
                          <td className="p-4 text-right whitespace-nowrap">
                            <Link
                              to={`/projects/${p.id}/workspace`}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium transition-colors"
                            >
                              <Eye className="w-3.5 h-3.5" />
                              View
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ══ VIEW: PROJECTS PORTFOLIO & INLINE PROJECT WORKSPACE ══ */}
        {activeView === 'projects' && (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="relative w-full sm:w-80">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5 pointer-events-none" />
                <input
                  type="text"
                  placeholder="Search projects by number, name, customer..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 bg-[#141520] border border-slate-800 rounded-md text-xs text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                />
              </div>
              <button
                type="button"
                onClick={() => setIsCreateModalOpen(true)}
                className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 shadow-sm transition-colors"
              >
                <Plus className="w-4 h-4" />
                Create Project
              </button>
            </div>

            {!canSeeFinance && (
              <div className="p-4 rounded-lg bg-[#141520] border border-slate-800 flex items-center gap-2.5 text-xs text-slate-400">
                <Lock className="w-4 h-4 text-indigo-400 shrink-0" />
                <span>Commercial contract values and budgets are restricted to Admin and Finance roles.</span>
              </div>
            )}

            <div className="bg-[#141520] border border-slate-800 rounded-lg shadow-sm overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#101116] border-b border-slate-800 text-slate-400 uppercase tracking-wider">
                    <tr>
                      <th className="p-4 font-medium">Project / Customer</th>
                      <th className="p-4 font-medium">Status</th>
                      {canSeeFinance ? (
                        <>
                          <th className="p-4 font-medium text-right">Contract Value</th>
                          <th className="p-4 font-medium text-right">Budget</th>
                        </>
                      ) : (
                        <>
                          <th className="p-4 font-medium text-center">Priority</th>
                          <th className="p-4 font-medium text-center">Progress</th>
                        </>
                      )}
                      <th className="p-4 font-medium text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800">
                    {projectsLoading ? (
                      <tr>
                        <td colSpan={5} className="p-4">
                          <div className="space-y-2 animate-pulse">
                            {Array.from({ length: 4 }).map((_, i) => (
                              <div key={i} className="h-8 bg-slate-800/60 rounded" />
                            ))}
                          </div>
                        </td>
                      </tr>
                    ) : filteredProjects.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="p-4 text-center text-slate-400">
                          No projects matched your search.
                        </td>
                      </tr>
                    ) : (
                      filteredProjects.map((proj) => {
                        const isSelected = proj.id === selectedProjectId;
                        return (
                          <tr
                            key={proj.id}
                            onClick={() => navigate(`/projects/${proj.id}/workspace`)}
                            className={`cursor-pointer transition-colors ${
                              isSelected ? 'bg-indigo-500/10' : 'hover:bg-slate-800/40'
                            }`}
                          >
                            <td className="p-4">
                              <div className="font-semibold text-white">
                                {proj.project_number} &middot; {proj.name}
                              </div>
                              <div className="text-[11px] text-slate-400 mt-0.5">
                                {proj.customer_name || 'Customer'} &middot; {proj.site_location || 'TBD'}
                              </div>
                            </td>
                            <td className="p-4 whitespace-nowrap">
                              <StatusBadge status={proj.status} />
                            </td>
                            {canSeeFinance ? (
                              <>
                                <td className="p-4 text-right font-mono text-white whitespace-nowrap">
                                  ${Number(proj.contract_value || 0).toLocaleString()}
                                </td>
                                <td className="p-4 text-right font-mono text-emerald-400 whitespace-nowrap">
                                  ${Number(proj.budget || 0).toLocaleString()}
                                </td>
                              </>
                            ) : (
                              <>
                                <td className="p-4 text-center font-mono text-white">{proj.priority}</td>
                                <td className="p-4 text-center font-mono text-indigo-400">{proj.progress}%</td>
                              </>
                            )}
                            <td className="p-4 text-right whitespace-nowrap space-x-2">
                              {isApprover && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    void handleTransitionStage(proj);
                                  }}
                                  className="px-2.5 py-1.5 rounded-md border border-slate-700 hover:border-indigo-500 text-slate-300 hover:text-white text-xs font-medium transition-colors"
                                >
                                  Advance
                                </button>
                              )}
                              <Link
                                to={`/projects/${proj.id}/workspace`}
                                onClick={(e) => e.stopPropagation()}
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium transition-colors"
                              >
                                Workspace
                              </Link>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Selected Project Quick Inspector */}
            {selectedProject && (
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-semibold text-white">
                        {selectedProject.project_number} &middot; {selectedProject.name}
                      </h3>
                      <StatusBadge status={selectedProject.workflow_state || selectedProject.status} />
                    </div>
                    <p className="text-xs text-slate-400 mt-0.5">
                      {selectedProject.customer_name || 'Customer'} &middot; {selectedProject.site_location || 'Location TBD'}
                    </p>
                  </div>
                  {isApprover && (
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setAssignModalProject({
                            id: selectedProject.id,
                            project_number: selectedProject.project_number,
                            name: selectedProject.name,
                          });
                          setIsAssignTeamModalOpen(true);
                        }}
                        className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 transition-colors"
                      >
                        <Users className="w-3.5 h-3.5" />
                        Assign Team
                      </button>
                      <StartBuildButton
                        projectId={selectedProject.id}
                        projectNumber={selectedProject.project_number}
                        workflowState={selectedProject.workflow_state}
                        status={selectedProject.status}
                        onBuildStarted={() => {
                          notify(`Build started for ${selectedProject.project_number}.`);
                          void refreshAllAdminQueries();
                        }}
                        onError={(msg) => notify(msg)}
                      />
                    </div>
                  )}
                </div>

                {/* Sub-Tabs */}
                <div className="flex items-center gap-2 border-b border-slate-800 pb-2 text-xs overflow-x-auto">
                  {(
                    [
                      { key: 'workorders', label: `Work Orders (${projectResources?.wos.length ?? 0})` },
                      { key: 'files', label: `S3 Files (${projectResources?.docs.length ?? 0})` },
                      { key: 'details', label: `Details & Team (${teamData?.members.length ?? 0})` },
                      { key: 'analytics', label: 'Analytics' },
                      { key: 'notes', label: `Notes & Activity (${projectResources?.act.length ?? 0})` },
                    ] as const
                  ).map((t) => (
                    <button
                      key={t.key}
                      type="button"
                      onClick={() => setWorkspaceTab(t.key)}
                      className={`px-3 py-1.5 rounded-md font-medium transition-colors whitespace-nowrap ${
                        workspaceTab === t.key
                          ? 'bg-indigo-500/15 text-indigo-400 border border-indigo-500/30'
                          : 'text-slate-400 hover:text-white hover:bg-slate-800/50'
                      }`}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>

                {workspaceTab === 'workorders' && (
                  <WorkOrdersTab
                    projectId={selectedProject.id}
                    projectNumber={selectedProject.project_number}
                    canManage={isApprover}
                    onNotify={notify}
                    onWorkOrdersUpdated={() => void refreshAllAdminQueries()}
                  />
                )}

                {workspaceTab === 'files' && (
                  <div className="space-y-4">
                    <ProjectFoldersPanel projectId={selectedProject.id} onNotify={notify} />
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-3 text-xs text-slate-400">
                        <span className="inline-flex items-center gap-1.5 text-emerald-400">
                          <Cloud className="w-3.5 h-3.5" />
                          {boxStatus?.connected ? 'Box Connected' : 'Box Optional'}
                        </span>
                        {!boxStatus?.connected && (
                          <button
                            type="button"
                            onClick={() => void handleConnectBox()}
                            className="text-indigo-400 hover:underline font-medium"
                          >
                            Connect Box OAuth
                          </button>
                        )}
                      </div>
                      <div>
                        <input
                          ref={fileInputRef}
                          type="file"
                          className="hidden"
                          accept=".pdf,.dwg,.dxf,.xlsx,.xls,.csv,.png,.jpg,.jpeg"
                          onChange={(e) => void handleDirectS3Upload(e)}
                        />
                        <button
                          type="button"
                          disabled={uploadingDoc}
                          onClick={() => fileInputRef.current?.click()}
                          className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs inline-flex items-center gap-1.5 transition-colors disabled:opacity-50"
                        >
                          <Upload className="w-3.5 h-3.5" />
                          {uploadingDoc ? 'Uploading...' : 'Direct S3 Upload'}
                        </button>
                      </div>
                    </div>

                    <div className="bg-[#101116] border border-slate-800 rounded-lg divide-y divide-slate-800">
                      {loadingResources ? (
                        <div className="p-4 text-xs text-slate-400">Loading documents...</div>
                      ) : !projectResources?.docs.length ? (
                        <div className="p-4 text-xs text-slate-400">No documents uploaded for this project.</div>
                      ) : (
                        projectResources.docs.map((doc) => (
                          <div key={doc.id} className="p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                            <div className="flex items-center gap-3 min-w-0">
                              <Folder className="w-4 h-4 text-indigo-400 shrink-0" />
                              <div className="min-w-0">
                                <div className="font-medium text-white truncate">{doc.file_name}</div>
                                <div className="text-[11px] text-slate-400">
                                  {doc.category} &middot; v{doc.current_version} &middot;{' '}
                                  {formatBytes(doc.latest_version?.size_bytes || 0)}
                                </div>
                              </div>
                            </div>
                            <div className="flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() => void handleOpenDocument(doc.id, doc.file_name, doc.category, 'inline')}
                                className="px-3 py-1.5 rounded-md border border-slate-700 hover:border-indigo-500 text-slate-200 text-xs font-medium inline-flex items-center gap-1"
                              >
                                <Eye className="w-3.5 h-3.5" />
                                View
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleOpenDocument(doc.id, doc.file_name, doc.category, 'attachment')}
                                className="px-3 py-1.5 rounded-md border border-slate-700 hover:border-slate-600 text-slate-300 text-xs font-medium inline-flex items-center gap-1"
                              >
                                <Download className="w-3.5 h-3.5" />
                                Download
                              </button>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                )}

                {workspaceTab === 'details' && (
                  <div className="space-y-4 text-xs">
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 p-4 rounded-lg bg-[#101116] border border-slate-800">
                      <div>
                        <span className="text-slate-400">Project Number: </span>
                        <strong className="text-white">{selectedProject.project_number}</strong>
                      </div>
                      <div>
                        <span className="text-slate-400">Type: </span>
                        <strong className="text-white">{selectedProject.project_type || '—'}</strong>
                      </div>
                      <div className="md:col-span-2">
                        <span className="text-slate-400">Description: </span>
                        <span className="text-slate-200">{selectedProject.description || '—'}</span>
                      </div>
                    </div>

                    <div className="bg-[#101116] border border-slate-800 rounded-lg p-4 space-y-2">
                      <div className="font-semibold text-white">
                        Assigned Members ({teamData?.members.length ?? 0})
                      </div>
                      {!teamData?.members.length ? (
                        <div className="text-slate-400">No active members assigned yet.</div>
                      ) : (
                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                          {teamData.members.map((m) => (
                            <div
                              key={m.user_id}
                              className="p-3 rounded-md bg-[#141520] border border-slate-800 flex items-center justify-between"
                            >
                              <div className="min-w-0">
                                <div className="font-medium text-white truncate">{m.name || m.user_id}</div>
                                <div className="text-[11px] text-slate-400 truncate">{m.email || '—'}</div>
                              </div>
                              <StatusBadge status={m.project_role} />
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {workspaceTab === 'analytics' && <ProjectAnalyticsTab projectId={selectedProject.id} />}

                {workspaceTab === 'notes' && (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
                    <div className="p-4 rounded-lg bg-[#101116] border border-slate-800 space-y-3">
                      <div className="font-semibold text-white">Shared Project Notes</div>
                      <textarea
                        rows={6}
                        value={projectNotesText}
                        onChange={(e) => setProjectNotesText(e.target.value)}
                        placeholder="Add engineering coordination notes or QC instructions..."
                        className="w-full rounded-md bg-[#141520] border border-slate-800 p-3 text-xs text-white focus:outline-none focus:border-indigo-500"
                      />
                      <button
                        type="button"
                        disabled={savingNotes}
                        onClick={async () => {
                          setSavingNotes(true);
                          try {
                            const saved = await projectWorkspaceAPI.saveNotes(selectedProject.id, projectNotesText);
                            setProjectNotesText(saved.content);
                            notify(`Saved notes for ${selectedProject.project_number}.`);
                          } catch (err) {
                            notify(err instanceof Error ? err.message : 'Failed to save notes.');
                          } finally {
                            setSavingNotes(false);
                          }
                        }}
                        className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs transition-colors disabled:opacity-50"
                      >
                        {savingNotes ? 'Saving...' : 'Save Notes'}
                      </button>
                    </div>

                    <div className="p-4 rounded-lg bg-[#101116] border border-slate-800 space-y-2">
                      <div className="font-semibold text-white">Audit Log</div>
                      {!projectResources?.act.length ? (
                        <div className="text-slate-400">No audit events recorded for this project.</div>
                      ) : (
                        <div className="space-y-2 max-h-60 overflow-y-auto">
                          {projectResources.act.map((ev) => (
                            <div
                              key={ev.id}
                              className="p-2.5 rounded-md bg-[#141520] border border-slate-800 flex items-center justify-between"
                            >
                              <span className="font-medium text-white">{ev.action}</span>
                              <span className="text-[11px] text-slate-400">
                                {ev.created_at ? new Date(ev.created_at).toLocaleString() : ''}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* ══ VIEW: WORK ORDERS ACROSS PROJECTS ══ */}
        {activeView === 'work-orders' && (
          <div className="space-y-4">
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-white">Work Orders Management</h2>
                <p className="text-xs text-slate-400">Select a project to inspect and manage live work orders.</p>
              </div>
              <select
                aria-label="Select project for work orders"
                value={selectedProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                className="bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-xs text-white focus:outline-none focus:border-indigo-500"
              >
                {projects.length === 0 ? (
                  <option value="">No projects available</option>
                ) : (
                  projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.project_number} — {p.name}
                    </option>
                  ))
                )}
              </select>
            </div>

            {selectedProject ? (
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm">
                <WorkOrdersTab
                  projectId={selectedProject.id}
                  projectNumber={selectedProject.project_number}
                  canManage={isApprover}
                  onNotify={notify}
                  onWorkOrdersUpdated={() => void refreshAllAdminQueries()}
                />
              </div>
            ) : (
              <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 text-xs text-slate-400">
                Create or select a project to manage work orders.
              </div>
            )}
          </div>
        )}

        {/* ══ VIEW: INTAKE REVIEW QUEUE & TEAM ASSIGNMENT ══ */}
        {activeView === 'review-queue' && (
          <div className="space-y-4">
            <AdminReviewQueue
              onActionSuccess={(msg) => {
                notify(msg);
                void refreshAllAdminQueries();
              }}
            />
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Left: Pending Review Queue */}
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-white">
                    Pending Review Queue ({pendingReviews.length})
                  </h2>
                  <p className="text-[11px] text-slate-400">Approve, reject, or request additional client files.</p>
                </div>
                <button
                  type="button"
                  onClick={() => void refreshAllAdminQueries()}
                  className="px-3 py-1.5 rounded-md border border-slate-800 hover:border-slate-700 text-xs text-slate-300"
                >
                  Refresh
                </button>
              </div>

              {pendingReviews.length === 0 ? (
                <div className="p-4 rounded-md bg-[#101116] border border-slate-800 text-xs text-slate-400">
                  No projects currently waiting in pending review.
                </div>
              ) : (
                <div className="space-y-2">
                  {pendingReviews.map((pr) => (
                    <button
                      key={pr.id}
                      type="button"
                      onClick={() => setSelectedReviewId(pr.id)}
                      className={`w-full text-left p-3 rounded-md border transition-colors flex items-center justify-between ${
                        selectedReviewId === pr.id
                          ? 'bg-indigo-500/10 border-indigo-500'
                          : 'bg-[#101116] border-slate-800 hover:border-slate-700'
                      }`}
                    >
                      <div>
                        <div className="text-xs font-semibold text-white">
                          {pr.project_number} &middot; {pr.name}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {pr.customer_name || pr.client_name || 'Client'}
                        </div>
                      </div>
                      <StatusBadge status={pr.workflow_state || pr.review_status} />
                    </button>
                  ))}
                </div>
              )}

              {selectedReviewDetail && (
                <div className="pt-3 border-t border-slate-800 space-y-3 text-xs">
                  <div className="font-semibold text-white">
                    Reviewing: {selectedReviewDetail.project.project_number} — {selectedReviewDetail.project.name}
                  </div>
                  <div className="space-y-1.5">
                    {selectedReviewDetail.documents.map((d) => (
                      <div
                        key={d.id}
                        className="p-2.5 rounded-md bg-[#101116] border border-slate-800 flex items-center justify-between"
                      >
                        <span className="truncate text-slate-200">{d.file_name}</span>
                        <div className="flex items-center gap-2 shrink-0">
                          <button
                            type="button"
                            onClick={() => void handleOpenDocument(d.id, d.file_name, d.category, 'inline')}
                            className="text-indigo-400 hover:underline font-medium"
                          >
                            View
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleOpenDocument(d.id, d.file_name, d.category, 'attachment')}
                            className="text-emerald-400 hover:underline font-medium"
                          >
                            Download
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                  <textarea
                    rows={2}
                    value={reviewActionNotes}
                    onChange={(e) => setReviewActionNotes(e.target.value)}
                    placeholder="Enter approval notes, rejection reason, or info request..."
                    className="w-full rounded-md bg-[#101116] border border-slate-800 p-2.5 text-xs text-white focus:outline-none focus:border-indigo-500"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={reviewBusy}
                      onClick={() => void handleReviewDecision('approve')}
                      className="px-3.5 py-2 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white font-medium text-xs transition-colors"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      disabled={reviewBusy}
                      onClick={() => void handleReviewDecision('request_info')}
                      className="px-3.5 py-2 rounded-md bg-amber-600 hover:bg-amber-500 text-white font-medium text-xs transition-colors"
                    >
                      Request Info
                    </button>
                    <button
                      type="button"
                      disabled={reviewBusy}
                      onClick={() => void handleReviewDecision('reject')}
                      className="px-3.5 py-2 rounded-md bg-red-600 hover:bg-red-500 text-white font-medium text-xs transition-colors"
                    >
                      Reject
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Right: Team Assignment & Build Activation */}
            <div className="bg-[#141520] border border-slate-800 rounded-lg p-4 shadow-sm space-y-4">
              <div className="border-b border-slate-800 pb-3">
                <h2 className="text-sm font-semibold text-white">Team Assignment &amp; Build Start</h2>
                <p className="text-[11px] text-slate-400">Assign Engineers, QC Reviewers, and PMs per project.</p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
                <select
                  aria-label="Project"
                  value={activeTeamPid}
                  onChange={(e) => setTeamProjectId(e.target.value)}
                  className="bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.project_number} — {p.name}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Member"
                  value={selectedMemberId}
                  onChange={(e) => setSelectedMemberId(e.target.value)}
                  className="bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                >
                  {assignableUsers.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.role})
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Role"
                  value={selectedMemberRole}
                  onChange={(e) => setSelectedMemberRole(e.target.value)}
                  className="bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                >
                  {['ENGINEER', 'QC', 'MANAGER', 'OPERATIONS', 'FIELD', 'VIEWER'].map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={reviewBusy || !selectedMemberId || !activeTeamPid}
                  onClick={() => void handleAssignMemberToProject()}
                  className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs transition-colors disabled:opacity-50"
                >
                  Add Member
                </button>
                <StartBuildButton
                  projectId={activeTeamPid}
                  projectNumber={projects.find((p) => p.id === activeTeamPid)?.project_number}
                  workflowState={teamData?.workflow_state}
                  onBuildStarted={() => {
                    notify('Build started — project transitioned to In Progress.');
                    void refreshAllAdminQueries();
                  }}
                  onError={(msg) => notify(msg)}
                />
              </div>

              <div className="space-y-1.5 text-xs">
                <div className="text-[11px] font-medium text-slate-400 uppercase tracking-wider">
                  Active Assigned Team ({teamData?.members.length ?? 0})
                </div>
                {!teamData?.members.length ? (
                  <div className="p-4 rounded-md bg-[#101116] border border-slate-800 text-slate-400">
                    No active team members assigned yet.
                  </div>
                ) : (
                  teamData.members.map((m) => (
                    <div
                      key={m.user_id}
                      className="px-3 py-2 rounded-md bg-[#101116] border border-slate-800 flex items-center justify-between"
                    >
                      <div className="min-w-0">
                        <span className="font-medium text-white">{m.name || m.user_id}</span>{' '}
                        <span className="text-slate-400">({m.email})</span>
                        <span className="ml-2">
                          <StatusBadge status={m.project_role} />
                        </span>
                      </div>
                      <button
                        type="button"
                        disabled={reviewBusy}
                        onClick={() => void handleRemoveTeamMember(m.user_id)}
                        className="text-red-400 hover:text-red-300 text-xs font-medium"
                      >
                        Remove
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
          </div>
        )}
      </div>

      {/* Assign Team Modal */}
      {assignModalProject && (
        <AssignTeamModal
          projectId={assignModalProject.id}
          projectNumber={assignModalProject.project_number}
          projectName={assignModalProject.name}
          isOpen={isAssignTeamModalOpen}
          onClose={() => setIsAssignTeamModalOpen(false)}
          onAssigned={(count) => {
            notify(`Assigned ${count} team members.`);
            void refreshAllAdminQueries();
          }}
          onOpenTeamManagement={() => setSearchParams({ view: 'team' })}
        />
      )}

      {/* Create Project Modal */}
      {isCreateModalOpen && (
        <div className="fixed inset-0 bg-black/75 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <form
            onSubmit={handleCreateProject}
            className="w-full max-w-lg bg-[#141520] border border-slate-800 rounded-lg p-6 shadow-sm space-y-4"
          >
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 className="text-sm font-semibold text-white">Create New Project</h3>
              <button
                type="button"
                aria-label="Close create project modal"
                onClick={() => setIsCreateModalOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-400 mb-1">Customer Account</label>
                <select
                  value={newProjCustomerId || '__new__'}
                  onChange={(e) => setNewProjCustomerId(e.target.value)}
                  className="w-full bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                >
                  {customers.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.customer_code} — {c.name}
                    </option>
                  ))}
                  <option value="__new__">+ Create new customer account</option>
                </select>
              </div>

              {(newProjCustomerId === '__new__' || customers.length === 0) && (
                <div>
                  <label className="block text-slate-400 mb-1">New Customer Name *</label>
                  <input
                    required
                    type="text"
                    value={newProjCustomerName}
                    onChange={(e) => setNewProjCustomerName(e.target.value)}
                    placeholder="Enter customer / company name"
                    className="w-full bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                  />
                </div>
              )}

              <div>
                <label className="block text-slate-400 mb-1">Project Name *</label>
                <input
                  required
                  type="text"
                  value={newProjName}
                  onChange={(e) => setNewProjName(e.target.value)}
                  placeholder="Executive Suite Millwork"
                  className="w-full bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-400 mb-1">Location</label>
                  <input
                    type="text"
                    value={newProjLocation}
                    onChange={(e) => setNewProjLocation(e.target.value)}
                    placeholder="Austin, Texas"
                    className="w-full bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-400 mb-1">Contract Value ($)</label>
                  <input
                    type="number"
                    value={newProjContractValue}
                    onChange={(e) => setNewProjContractValue(e.target.value)}
                    placeholder="250000"
                    className="w-full bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                  />
                </div>
              </div>

              <div>
                <label className="block text-slate-400 mb-1">Description</label>
                <textarea
                  rows={2}
                  value={newProjDesc}
                  onChange={(e) => setNewProjDesc(e.target.value)}
                  className="w-full bg-[#101116] border border-slate-800 rounded-md px-3 py-2 text-white"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setIsCreateModalOpen(false)}
                className="px-4 py-2 rounded-md border border-slate-800 text-xs text-slate-300 hover:text-white"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isCreatingProject}
                className="bg-indigo-600 hover:bg-indigo-500 text-white font-medium px-4 py-2 rounded-md text-xs transition-colors"
              >
                {isCreatingProject ? 'Creating...' : 'Create Project'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Presigned PDF Viewer Modal */}
      {isPdfModalOpen && viewingPdfDoc && viewingPdfUrl && (
        <div className="fixed inset-0 bg-black/85 backdrop-blur-sm flex flex-col z-50 p-4">
          <div className="bg-[#141520] border border-slate-800 rounded-lg flex flex-col h-full overflow-hidden shadow-sm">
            <div className="h-14 px-4 bg-[#101116] border-b border-slate-800 flex items-center justify-between shrink-0">
              <div className="flex items-center gap-3">
                <FileText className="w-4 h-4 text-indigo-400" />
                <div>
                  <h3 className="text-sm font-semibold text-white">{viewingPdfDoc.file_name}</h3>
                  <div className="text-[11px] text-slate-400">{viewingPdfDoc.category}</div>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close document viewer"
                onClick={() => setIsPdfModalOpen(false)}
                className="p-2 rounded-md border border-slate-800 hover:border-slate-700 text-slate-300 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 bg-[#0a0a0a] p-4 overflow-hidden">
              <iframe src={viewingPdfUrl} title={viewingPdfDoc.file_name} className="w-full h-full rounded border-0 bg-white" />
            </div>
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}
