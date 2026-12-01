import React, { useEffect, useState } from 'react';
import { FileText, Calendar, DollarSign, Layers, MessageSquare, CheckCircle2 } from 'lucide-react';
import { workflowExtAPI } from '../lib/api';

interface Props {
  projectId: string;
}

export const ClientPublishedProjectView: React.FC<Props> = ({ projectId }) => {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!projectId) return;
    setLoading(true);
    workflowExtAPI
      .getClientPublishedProject(projectId)
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((err) => setError(err.message || 'Unable to load project'))
      .finally(() => setLoading(false));
  }, [projectId]);

  if (loading) return <div className="p-6 text-sm text-slate-400">Loading published project details...</div>;
  if (error) return <div className="p-6 text-sm text-red-400">{error}</div>;
  if (!data) return null;

  const { overview, estimation, milestones, updates, documents, rooms, blocks, rfis } = data;

  return (
    <div className="space-y-6 text-slate-200">
      {/* Project Overview */}
      <div className="rounded-xl border border-[#242638] bg-[#141520] p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded bg-[#a98ae8]/20 px-2 py-0.5 text-xs font-mono text-[#a98ae8]">
                {overview.project_number}
              </span>
              <span className="rounded bg-[#36c9c0]/20 px-2 py-0.5 text-xs font-medium text-[#36c9c0]">
                {overview.status}
              </span>
            </div>
            <h2 className="mt-2 text-xl font-bold text-white">{overview.name}</h2>
            <p className="mt-1 text-sm text-slate-400">{overview.description || 'No description provided.'}</p>
          </div>
          <div className="text-right">
            <div className="text-xs text-slate-400">Project Manager</div>
            <div className="text-sm font-semibold text-white">{overview.manager_name}</div>
            <div className="mt-2 text-xs text-slate-400">Expected Completion</div>
            <div className="text-sm font-medium text-[#f0b45a]">{overview.due_date || 'TBD'}</div>
          </div>
        </div>
        <div className="mt-4">
          <div className="flex justify-between text-xs text-slate-400 mb-1">
            <span>Overall Progress</span>
            <span className="text-white font-semibold">{overview.progress}%</span>
          </div>
          <div className="w-full bg-[#1e1e28] rounded-full h-2.5">
            <div className="bg-[#36c9c0] h-2.5 rounded-full" style={{ width: `${overview.progress}%` }} />
          </div>
        </div>
      </div>

      {/* Published Estimation */}
      <div className="rounded-xl border border-[#242638] bg-[#141520] p-5">
        <div className="flex items-center gap-2 text-[#a98ae8] font-semibold mb-3">
          <DollarSign className="h-5 w-5" />
          <span>Approved Estimation & Planning</span>
        </div>
        {estimation ? (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="rounded-lg bg-[#101116] p-3 border border-[#242638]">
              <div className="text-xs text-slate-400">Material Cost</div>
              <div className="text-lg font-bold text-white">${estimation.material_cost?.toLocaleString()}</div>
            </div>
            <div className="rounded-lg bg-[#101116] p-3 border border-[#242638]">
              <div className="text-xs text-slate-400">Labour Cost</div>
              <div className="text-lg font-bold text-white">${estimation.labour_cost?.toLocaleString()}</div>
            </div>
            <div className="rounded-lg bg-[#101116] p-3 border border-[#242638]">
              <div className="text-xs text-slate-400">Total Estimated Cost</div>
              <div className="text-lg font-bold text-[#36c9c0]">${estimation.total_estimated_cost?.toLocaleString()}</div>
            </div>
            <div className="rounded-lg bg-[#101116] p-3 border border-[#242638]">
              <div className="text-xs text-slate-400">Est. Duration</div>
              <div className="text-lg font-bold text-[#f0b45a]">{estimation.estimated_duration_days} Days</div>
            </div>
          </div>
        ) : (
          <p className="text-xs text-slate-500">Estimation is currently being prepared and pending admin publish.</p>
        )}
      </div>

      {/* Milestones & Progress */}
      <div className="rounded-xl border border-[#242638] bg-[#141520] p-5">
        <div className="flex items-center gap-2 text-[#f0b45a] font-semibold mb-3">
          <Calendar className="h-5 w-5" />
          <span>Approved Milestones & Schedule ({milestones?.length || 0})</span>
        </div>
        <div className="space-y-2">
          {(milestones || []).map((m: any) => (
            <div key={m.id} className="flex items-center justify-between rounded-lg bg-[#101116] p-3 border border-[#242638]">
              <div>
                <div className="text-sm font-medium text-white">{m.title}</div>
                <div className="text-xs text-slate-400">{m.phase} • {m.start_date || 'TBD'} → {m.end_date || 'TBD'}</div>
              </div>
              <span className="text-xs font-semibold text-[#36c9c0]">{m.progress}% ({m.status})</span>
            </div>
          ))}
          {(!milestones || milestones.length === 0) && (
            <p className="text-xs text-slate-500">No published milestones yet.</p>
          )}
        </div>
      </div>

      {/* Updates & Documents */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="rounded-xl border border-[#242638] bg-[#141520] p-5">
          <div className="flex items-center gap-2 text-[#36c9c0] font-semibold mb-3">
            <CheckCircle2 className="h-5 w-5" />
            <span>Published Updates ({updates?.length || 0})</span>
          </div>
          <div className="space-y-2">
            {(updates || []).map((u: any) => (
              <div key={u.id} className="rounded-lg bg-[#101116] p-3 border border-[#242638]">
                <div className="text-sm font-semibold text-white">{u.title}</div>
                <div className="text-xs text-slate-400 mt-1">{u.content}</div>
              </div>
            ))}
            {(!updates || updates.length === 0) && <p className="text-xs text-slate-500">No updates published yet.</p>}
          </div>
        </div>

        <div className="rounded-xl border border-[#242638] bg-[#141520] p-5">
          <div className="flex items-center gap-2 text-[#a98ae8] font-semibold mb-3">
            <FileText className="h-5 w-5" />
            <span>Project Documents ({documents?.length || 0})</span>
          </div>
          <div className="space-y-2">
            {(documents || []).map((d: any) => (
              <div key={d.id} className="flex items-center justify-between rounded-lg bg-[#101116] p-3 border border-[#242638]">
                <div>
                  <div className="text-sm font-medium text-white">{d.title}</div>
                  <div className="text-xs text-slate-400">{d.category}</div>
                </div>
                <span className="text-xs text-slate-400">{Math.round((d.file_size || 0) / 1024)} KB</span>
              </div>
            ))}
            {(!documents || documents.length === 0) && <p className="text-xs text-slate-500">No documents attached.</p>}
          </div>
        </div>
      </div>

      {/* Rooms, Blocks & RFIs Summary */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="rounded-xl border border-[#242638] bg-[#141520] p-5">
          <div className="flex items-center gap-2 text-[#a98ae8] font-semibold mb-2">
            <Layers className="h-5 w-5" />
            <span>Rooms & Blocks ({rooms?.length || 0} Rooms, {blocks?.length || 0} Blocks)</span>
          </div>
          <p className="text-xs text-slate-400">
            Architectural millwork scope items associated with this project.
          </p>
        </div>
        <div className="rounded-xl border border-[#242638] bg-[#141520] p-5">
          <div className="flex items-center gap-2 text-[#f0b45a] font-semibold mb-2">
            <MessageSquare className="h-5 w-5" />
            <span>RFIs & Clarifications ({rfis?.length || 0})</span>
          </div>
          <p className="text-xs text-slate-400">
            Active client-team RFIs and design clarifications.
          </p>
        </div>
      </div>
    </div>
  );
};
