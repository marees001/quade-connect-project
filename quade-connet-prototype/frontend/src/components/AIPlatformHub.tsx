import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  BookOpen,
  Code2,
  Cpu,
  Database,
  Plus,
  Search,
  ShieldCheck,
  Terminal,
  X,
} from 'lucide-react';
import {
  aiPlatformAPI,
  tokenManager,
  type AICitationItem,
  type AIKnowledgeDocumentRecord,
  type AIMonitoringDashboardResponse,
  type RegisteredAIModelSpec,
} from '../lib/api';

interface AIPlatformHubProps {
  onNotify?: (msg: string) => void;
}

const KNOWLEDGE_SOURCES = [
  'Approved company SOPs',
  'Architectural specifications',
  'Material and finish documentation',
  'Hardware documentation',
  'Drawing standards',
  'QC checklist documentation',
  'Approved project references',
  'Employee training resources',
];

export default function AIPlatformHub({ onNotify }: AIPlatformHubProps) {
  const [subView, setSubView] = useState<'models' | 'knowledge' | 'monitoring' | 'dev_coder'>('models');
  const [models, setModels] = useState<RegisteredAIModelSpec[]>([]);
  const [knowledgeDocs, setKnowledgeDocs] = useState<AIKnowledgeDocumentRecord[]>([]);
  const [monitoring, setMonitoring] = useState<AIMonitoringDashboardResponse | null>(null);
  const [selectedModelSnippet, setSelectedModelSnippet] = useState<RegisteredAIModelSpec | null>(null);

  // Hybrid RAG search state
  const [ragQuery, setRagQuery] = useState('Check dimensions given for all required products and Blum hinge setback');
  const [ragResults, setRagResults] = useState<AICitationItem[]>([]);
  const [searchingRag, setSearchingRag] = useState(false);

  // Ingest knowledge modal state
  const [showIngestModal, setShowIngestModal] = useState(false);
  const [ingTitle, setIngTitle] = useState('');
  const [ingSourceType, setIngSourceType] = useState(KNOWLEDGE_SOURCES[0]);
  const [ingVersion, setIngVersion] = useState('v1.0');
  const [ingContent, setIngContent] = useState('');
  const [ingesting, setIngesting] = useState(false);

  // Qwen2.5-Coder-32B Dev Assistant state
  const [devTaskType, setDevTaskType] = useState('code_review');
  const [devPrompt, setDevPrompt] = useState('Review Alembic migration index coverage on work_orders and ai_gateway_logs');
  const [devResponse, setDevResponse] = useState<string | null>(null);
  const [runningDev, setRunningDev] = useState(false);

  const userRole = (tokenManager.getUserRole() || 'ENGINEER').toLowerCase();
  const canUseDevAssistant = ['admin', 'product_engineer', 'team_lead'].includes(userRole);
  const canIngestKnowledge = ['admin', 'product_engineer', 'team_lead', 'pm', 'project_manager'].includes(userRole);

  const loadHub = useCallback(async () => {
    try {
      const [mRes, kRes, monRes] = await Promise.all([
        aiPlatformAPI.listModels(),
        aiPlatformAPI.listKnowledge(),
        aiPlatformAPI.getMonitoringDashboard(),
      ]);
      setModels(mRes.models);
      setKnowledgeDocs(kRes);
      setMonitoring(monRes);
    } catch (err: any) {
      onNotify?.(err?.message || 'Could not load Multi-Model AI Platform data.');
    }
  }, [onNotify]);

  useEffect(() => {
    void loadHub();
  }, [loadHub]);

  const handleHybridSearch = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!ragQuery.trim()) return;
    setSearchingRag(true);
    try {
      const res = await aiPlatformAPI.searchKnowledge({ query: ragQuery.trim(), top_k: 4 });
      setRagResults(res.results);
    } catch (err: any) {
      onNotify?.(err?.message || 'Hybrid BGE-M3 search failed.');
    } finally {
      setSearchingRag(false);
    }
  };

  const handleIngestDocument = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ingTitle.trim() || !ingContent.trim()) return;
    setIngesting(true);
    try {
      await aiPlatformAPI.ingestKnowledge({
        title: ingTitle.trim(),
        source_type: ingSourceType,
        version: ingVersion.trim() || 'v1.0',
        content: ingContent.trim(),
      });
      setShowIngestModal(false);
      setIngTitle('');
      setIngContent('');
      onNotify?.('Indexed document with BAAI/bge-m3 dense + sparse embeddings!');
      await loadHub();
    } catch (err: any) {
      onNotify?.(err?.message || 'Knowledge ingestion failed.');
    } finally {
      setIngesting(false);
    }
  };

  const handleRunDevCoder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!devPrompt.trim()) return;
    setRunningDev(true);
    try {
      const res = await aiPlatformAPI.invokeDevAssistant({
        task_type: devTaskType,
        prompt: devPrompt.trim(),
      });
      setDevResponse(res.response);
      await loadHub();
    } catch (err: any) {
      onNotify?.(err?.message || 'Developer Assistant invocation failed.');
    } finally {
      setRunningDev(false);
    }
  };

  return (
    <div className="space-y-5 text-xs">
      {/* Top Sub-Navigation Banner */}
      <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 shadow-lg">
        <div>
          <div className="flex items-center gap-2">
            <Cpu className="w-5 h-5 text-[#a98ae8]" />
            <h2 className="text-base font-extrabold text-white">
              QUADE Multi-Model AI Architecture &amp; Gateway
            </h2>
            <span className="px-2 py-0.5 rounded bg-[#102926] text-[#36c9c0] border border-[#36c9c0]/30 font-mono text-[10px] font-bold">
              5 Models Active
            </span>
          </div>
          <p className="text-xs text-[#8c8d9e] mt-1">
            Centralized AI Gateway routing across Llama 3.3 70B Instruct, BAAI/bge-m3 Hybrid RAG,
            Qwen2.5-VL (7B/72B) Drawing Intelligence, and isolated Qwen2.5-Coder 32B.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 bg-[#101116] p-1 rounded-xl border border-[#25273a]">
          <button
            type="button"
            onClick={() => setSubView('models')}
            className={`px-3 py-1.5 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
              subView === 'models' ? 'bg-[#302044] text-[#a98ae8]' : 'text-[#8c8d9e] hover:text-white'
            }`}
          >
            <Cpu className="w-3.5 h-3.5" />
            <span>1. AI Gateway &amp; Models</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('knowledge')}
            className={`px-3 py-1.5 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
              subView === 'knowledge'
                ? 'bg-[#302044] text-[#a98ae8]'
                : 'text-[#8c8d9e] hover:text-white'
            }`}
          >
            <Database className="w-3.5 h-3.5" />
            <span>2. BGE-M3 RAG ({knowledgeDocs.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setSubView('monitoring')}
            className={`px-3 py-1.5 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
              subView === 'monitoring'
                ? 'bg-[#302044] text-[#a98ae8]'
                : 'text-[#8c8d9e] hover:text-white'
            }`}
          >
            <Activity className="w-3.5 h-3.5" />
            <span>3. Monitoring &amp; Eval</span>
          </button>
          {canUseDevAssistant && (
            <button
              type="button"
              onClick={() => setSubView('dev_coder')}
              className={`px-3 py-1.5 rounded-lg font-bold inline-flex items-center gap-1.5 transition ${
                subView === 'dev_coder'
                  ? 'bg-[#302044] text-[#a98ae8]'
                  : 'text-[#8c8d9e] hover:text-white'
              }`}
            >
              <Code2 className="w-3.5 h-3.5" />
              <span>4. Qwen2.5-Coder Sandbox</span>
            </button>
          )}
        </div>
      </div>

      {/* ─── SUBVIEW 1: AI GATEWAY & 5 REGISTERED MODELS + HF TRANSFORMERS SNIPPETS ─── */}
      {subView === 'models' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {models.map((m) => (
            <div
              key={m.model_id}
              className="bg-[#141520] border border-[#25273a] hover:border-[#a98ae8]/60 rounded-xl p-5 space-y-3 flex flex-col justify-between transition shadow-lg"
            >
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-sm font-extrabold text-[#a98ae8]">
                    {m.model_id}
                  </span>
                  <span className="px-2.5 py-0.5 rounded-full bg-[#102926] text-[#36c9c0] border border-[#36c9c0]/30 text-[10px] font-bold">
                    {m.status}
                  </span>
                </div>
                <div className="font-bold text-white">{m.role}</div>
                <div className="grid grid-cols-2 gap-2 pt-1 text-[11px] text-[#8c8d9e]">
                  <div>
                    <span className="text-[#a5a3b2] font-semibold">Revision:</span> {m.revision}
                  </div>
                  <div>
                    <span className="text-[#a5a3b2] font-semibold">License:</span> {m.license}
                  </div>
                  <div className="col-span-2">
                    <span className="text-[#a5a3b2] font-semibold">Hardware / Deployment:</span>{' '}
                    <span className="text-white">{m.vram_requirement}</span>
                  </div>
                </div>
              </div>

              <div className="pt-3 border-t border-[#25273a] flex items-center justify-between">
                <span className="text-[10.5px] font-mono text-[#36c9c0]">
                  Category: {m.category}
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedModelSnippet(m)}
                  className="px-3 py-1.5 rounded-lg bg-[#221938] hover:bg-[#302044] text-[#a98ae8] font-bold inline-flex items-center gap-1.5 transition"
                >
                  <Terminal className="w-3.5 h-3.5" />
                  <span>View Transformers / FlagEmbedding Code</span>
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ─── SUBVIEW 2: BAAI/BGE-M3 KNOWLEDGE MANAGEMENT & HYBRID RAG ─── */}
      {subView === 'knowledge' && (
        <div className="space-y-5">
          {/* Hybrid Search Bar */}
          <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <Search className="w-4 h-4 text-[#36c9c0]" />
                  <span>BAAI/bge-m3 Permission-Aware Hybrid Search (Dense + Sparse Lexical)</span>
                </h3>
                <p className="text-[11px] text-[#8c8d9e]">
                  Every chunk retains Document ID, Version, Source Location, and RBAC Access Scope.
                </p>
              </div>
              {canIngestKnowledge && (
                <button
                  type="button"
                  onClick={() => setShowIngestModal(true)}
                  className="px-3.5 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold inline-flex items-center gap-1.5"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Ingest / Update Document</span>
                </button>
              )}
            </div>

            <form onSubmit={(e) => void handleHybridSearch(e)} className="flex gap-2">
              <input
                type="text"
                value={ragQuery}
                onChange={(e) => setRagQuery(e.target.value)}
                placeholder="Test hybrid BGE-M3 retrieval across SOPs, AWI specs, hardware, and 101 checklist..."
                className="flex-1 bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3.5 py-2 text-white"
              />
              <button
                type="submit"
                disabled={searchingRag}
                className="px-4 py-2 rounded-lg bg-[#102926] hover:bg-[#153632] text-[#36c9c0] border border-[#36c9c0]/40 font-bold"
              >
                {searchingRag ? 'Searching...' : 'Hybrid Retrieve'}
              </button>
            </form>

            {ragResults.length > 0 && (
              <div className="space-y-2 pt-2">
                {ragResults.map((r) => (
                  <div
                    key={r.chunk_id}
                    className="p-3.5 rounded-lg bg-[#10111a] border border-[#25273a] space-y-1"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-bold text-white flex items-center gap-1.5">
                        <BookOpen className="w-3.5 h-3.5 text-[#a98ae8]" />
                        <span>{r.title}</span>
                      </span>
                      <span className="font-mono text-[10.5px] text-[#36c9c0]">
                        {r.version} &middot; {r.source_location} &middot; Hybrid Score: {r.score}
                      </span>
                    </div>
                    <p className="text-[#a5a3b2]">{r.snippet}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Indexed Documents Table */}
          <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden">
            <div className="px-5 py-3.5 bg-[#181926] border-b border-[#25273a] font-bold text-white">
              Authorized Knowledge Sources ({knowledgeDocs.length} Documents Indexed with BAAI/bge-m3)
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#10111a] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                  <tr>
                    <th className="py-3 px-4">Document Title</th>
                    <th className="py-3 px-4">Knowledge Source Category</th>
                    <th className="py-3 px-4">Version</th>
                    <th className="py-3 px-4">Chunks</th>
                    <th className="py-3 px-4">Embedding Model</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#202130]">
                  {knowledgeDocs.map((d) => (
                    <tr key={d.id} className="hover:bg-[#191a29]">
                      <td className="py-3 px-4 font-bold text-white">{d.title}</td>
                      <td className="py-3 px-4 text-[#a98ae8] font-semibold">{d.source_type}</td>
                      <td className="py-3 px-4 font-mono text-[#36c9c0]">{d.version}</td>
                      <td className="py-3 px-4 font-mono text-white">{d.chunk_count}</td>
                      <td className="py-3 px-4 font-mono text-[#a5a3b2]">{d.embedding_model}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ─── SUBVIEW 3: AI ADMINISTRATION & MONITORING DASHBOARD (SECTION G) ─── */}
      {subView === 'monitoring' && monitoring && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl bg-[#141520] border border-[#25273a]">
              <div className="text-[#8c8d9e]">Gateway Requests &amp; Latency</div>
              <div className="text-xl font-mono font-extrabold text-white mt-1">
                {monitoring.metrics.total_requests} reqs &middot; {monitoring.metrics.avg_latency_ms}ms
              </div>
              <div className="text-[10.5px] text-[#36c9c0] mt-1">
                Tokens: {monitoring.metrics.total_tokens} (${monitoring.metrics.estimated_cost_usd})
              </div>
            </div>

            <div className="p-4 rounded-xl bg-[#141520] border border-[#25273a]">
              <div className="text-[#8c8d9e]">BGE-M3 Retrieval &amp; Citations</div>
              <div className="text-xl font-mono font-extrabold text-[#a98ae8] mt-1">
                {monitoring.metrics.citation_accuracy_pct}% Cited
              </div>
              <div className="text-[10.5px] text-[#8c8d9e] mt-1">
                Relevance: {monitoring.metrics.retrieval_relevance_pct}% ({monitoring.metrics.indexed_bge_m3_chunks} chunks)
              </div>
            </div>

            <div className="p-4 rounded-xl bg-[#141520] border border-[#25273a]">
              <div className="text-[#8c8d9e]">Qwen2.5-VL Pre-Check Precision</div>
              <div className="text-xl font-mono font-extrabold text-[#36c9c0] mt-1">
                {monitoring.metrics.drawing_precheck_precision_pct}% /{' '}
                {monitoring.metrics.drawing_precheck_recall_pct}%
              </div>
              <div className="text-[10.5px] text-[#8c8d9e] mt-1">
                FP: {monitoring.metrics.false_positive_rate_pct}% &middot; FN:{' '}
                {monitoring.metrics.false_negative_rate_pct}%
              </div>
            </div>

            <div className="p-4 rounded-xl bg-[#141520] border border-[#25273a]">
              <div className="text-[#8c8d9e]">Employee Feedback &amp; Escalations</div>
              <div className="text-xl font-mono font-extrabold text-[#f0b45a] mt-1">
                {monitoring.metrics.positive_feedback_pct}% Positive
              </div>
              <div className="text-[10.5px] text-[#8c8d9e] mt-1">
                Uncertain: {monitoring.metrics.unanswered_or_uncertain_count} &middot; Escalated:{' '}
                {monitoring.metrics.escalation_count}
              </div>
            </div>
          </div>

          <div className="bg-[#141520] border border-[#25273a] rounded-xl overflow-hidden">
            <div className="px-5 py-3.5 bg-[#181926] border-b border-[#25273a] flex items-center justify-between">
              <span className="font-bold text-white">
                AI Gateway Audit Telemetry ({monitoring.recent_logs.length} Recent Calls)
              </span>
              <span className="font-mono text-[11px] text-[#36c9c0]">
                Benchmark: {monitoring.benchmark_dataset.name} ({monitoring.benchmark_dataset.golden_qa_pairs} QA /{' '}
                {monitoring.benchmark_dataset.annotated_shop_drawing_sheets} Sheets)
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#10111a] text-[#8c8d9e] uppercase text-[10px] font-bold border-b border-[#25273a]">
                  <tr>
                    <th className="py-3 px-4">Category</th>
                    <th className="py-3 px-4">Model ID</th>
                    <th className="py-3 px-4">Prompt Summary</th>
                    <th className="py-3 px-4">Role</th>
                    <th className="py-3 px-4 text-right">Latency / Tokens</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#202130]">
                  {monitoring.recent_logs.map((l) => (
                    <tr key={l.id} className="hover:bg-[#191a29]">
                      <td className="py-2.5 px-4 font-mono text-[#a98ae8]">{l.request_category}</td>
                      <td className="py-2.5 px-4 font-mono text-white">{l.model_id}</td>
                      <td className="py-2.5 px-4 text-[#a5a3b2] truncate max-w-md">
                        {l.prompt_summary}
                      </td>
                      <td className="py-2.5 px-4 uppercase text-[10px] font-bold text-[#36c9c0]">
                        {l.user_role}
                      </td>
                      <td className="py-2.5 px-4 text-right font-mono text-[#8c8d9e]">
                        {l.latency_ms}ms &middot; {l.tokens} tok
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ─── SUBVIEW 4: ISOLATED DEVELOPER ASSISTANT (Qwen/Qwen2.5-Coder-32B-Instruct) ─── */}
      {subView === 'dev_coder' && canUseDevAssistant && (
        <div className="bg-[#141520] border border-[#25273a] rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#25273a] pb-3">
            <div>
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Code2 className="w-4 h-4 text-[#36c9c0]" />
                <span>Isolated Developer Assistant &middot; Qwen/Qwen2.5-Coder-32B-Instruct</span>
              </h3>
              <p className="text-[11px] text-[#8c8d9e]">
                Zero access to employee AI conversations &middot; No production DB mutations &middot;
                Human review required
              </p>
            </div>
            <span className="px-2.5 py-1 rounded bg-[#102926] text-[#36c9c0] border border-[#36c9c0]/30 font-mono text-[10.5px] font-bold inline-flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Sandbox Isolated</span>
            </span>
          </div>

          <form onSubmit={(e) => void handleRunDevCoder(e)} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Capability
                </label>
                <select
                  value={devTaskType}
                  onChange={(e) => setDevTaskType(e.target.value)}
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                >
                  <option value="code_explanation">Code Explanation</option>
                  <option value="debugging">Debugging Assistance</option>
                  <option value="pytest_generation">Test Generation (pytest)</option>
                  <option value="code_review">Code Review Suggestions</option>
                  <option value="alembic_migration">Database Migration Assistance</option>
                  <option value="api_documentation">API Documentation</option>
                  <option value="refactoring">Refactoring Recommendations</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Developer Prompt
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={devPrompt}
                    onChange={(e) => setDevPrompt(e.target.value)}
                    className="flex-1 bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                  />
                  <button
                    type="submit"
                    disabled={runningDev}
                    className="px-4 py-2 rounded-lg bg-[#a98ae8] hover:bg-[#b89dee] text-[#101116] font-extrabold"
                  >
                    {runningDev ? 'Analyzing...' : 'Run Qwen-Coder'}
                  </button>
                </div>
              </div>
            </div>
          </form>

          {devResponse && (
            <div className="p-4 rounded-xl bg-[#10111a] border border-[#25273a] font-mono text-xs text-[#e2e1eb] whitespace-pre-wrap">
              {devResponse}
            </div>
          )}
        </div>
      )}

      {/* ─── MODAL: HUGGINGFACE TRANSFORMERS / FLAGEMBEDDING SNIPPETS ─── */}
      {selectedModelSnippet && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#2d2f45] rounded-2xl max-w-2xl w-full shadow-2xl overflow-hidden flex flex-col max-h-[88vh]">
            <div className="px-6 py-4 bg-[#101116] border-b border-[#25273a] flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-white font-mono">
                  {selectedModelSnippet.model_id}
                </h3>
                <p className="text-[11px] text-[#8c8d9e]">{selectedModelSnippet.role}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedModelSnippet(null)}
                className="text-[#8c8d9e] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-6 overflow-y-auto space-y-4 font-mono text-xs">
              {selectedModelSnippet.hf_cli_auth && (
                <div>
                  <div className="text-[11px] font-sans font-bold text-[#36c9c0] mb-1">
                    1. HuggingFace CLI Authentication
                  </div>
                  <pre className="p-3 rounded-lg bg-[#0d0e15] border border-[#25273a] text-[#f0b45a]">
                    {selectedModelSnippet.hf_cli_auth}
                  </pre>
                </div>
              )}
              <div>
                <div className="text-[11px] font-sans font-bold text-[#a98ae8] mb-1">
                  High-Level Pipeline / FlagEmbedding Helper
                </div>
                <pre className="p-3 rounded-lg bg-[#0d0e15] border border-[#25273a] text-white overflow-x-auto">
                  {selectedModelSnippet.pipeline_snippet}
                </pre>
              </div>
              <div>
                <div className="text-[11px] font-sans font-bold text-[#36c9c0] mb-1">
                  Direct AutoTokenizer / AutoProcessor &amp; AutoModel Loader
                </div>
                <pre className="p-3 rounded-lg bg-[#0d0e15] border border-[#25273a] text-white overflow-x-auto">
                  {selectedModelSnippet.direct_model_snippet}
                </pre>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ─── MODAL: INGEST NEW BAAI/BGE-M3 KNOWLEDGE DOCUMENT ─── */}
      {showIngestModal && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-[#141520] border border-[#2d2f45] rounded-2xl max-w-lg w-full shadow-2xl overflow-hidden">
            <div className="px-6 py-4 bg-[#101116] border-b border-[#25273a] flex items-center justify-between">
              <h3 className="text-sm font-bold text-white">
                Ingest &amp; Index Knowledge Document (BAAI/bge-m3)
              </h3>
              <button
                type="button"
                onClick={() => setShowIngestModal(false)}
                className="text-[#8c8d9e] hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleIngestDocument(e)} className="p-6 space-y-4">
              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Document Title *
                </label>
                <input
                  type="text"
                  required
                  value={ingTitle}
                  onChange={(e) => setIngTitle(e.target.value)}
                  placeholder="e.g., SOP-108: Reception Desk LED Channel Routing"
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Source Category
                  </label>
                  <select
                    value={ingSourceType}
                    onChange={(e) => setIngSourceType(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                  >
                    {KNOWLEDGE_SOURCES.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                    Version
                  </label>
                  <input
                    type="text"
                    value={ingVersion}
                    onChange={(e) => setIngVersion(e.target.value)}
                    className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white font-mono"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-[#a5a3b2] mb-1">
                  Specification Content (Paragraphs auto-chunked) *
                </label>
                <textarea
                  rows={4}
                  required
                  value={ingContent}
                  onChange={(e) => setIngContent(e.target.value)}
                  placeholder="Paste approved SOP or specification clauses..."
                  className="w-full bg-[#1b1c2b] border border-[#2a2c40] rounded-lg px-3 py-2 text-white"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2 border-t border-[#25273a]">
                <button
                  type="button"
                  onClick={() => setShowIngestModal(false)}
                  className="px-4 py-2 rounded-lg bg-[#1b1c2b] text-[#a5a3b2]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={ingesting}
                  className="px-5 py-2 rounded-lg bg-[#a98ae8] text-[#101116] font-extrabold"
                >
                  {ingesting ? 'Indexing...' : 'Index with BGE-M3'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
