import React, { useState, useRef, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import Draggable from 'react-draggable';
import {
  Send,
  Sparkles,
  Minimize2,
  ThumbsUp,
  ThumbsDown,
  AlertTriangle,
  BookOpen,
  FileText,
  GripHorizontal,
} from 'lucide-react';
import { aiPlatformAPI, tokenManager, type AICitationItem } from '../lib/api';

interface ChatTurn {
  id: string;
  logId?: string;
  sender: 'user' | 'ai';
  text: string;
  model?: string;
  isTechnical?: boolean;
  contextCode?: string | null;
  citations?: AICitationItem[];
  uncertaintyFlagged?: boolean;
  feedbackGiven?: 1 | -1 | null;
  escalatedQuestionId?: string | null;
  timestamp: string;
}

const QUICK_PROMPTS = [
  'Good morning!',
  'Give me a motivational quote',
  'Spec for Type II cabinets?',
  'Blum soft-close hinge clearances?',
  'Countertop overhang bracket rules?',
  'How to pass the 101 QC Checklist?',
];

const FOCUS_RING =
  'focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 focus:ring-offset-[#0a0a0a] focus:outline-none transition-all duration-200';

function QuadePetAvatar({ size = 36 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className="shrink-0"
    >
      <polygon points="14,22 22,8 28,20" fill="#6366f1" />
      <polygon points="50,22 42,8 36,20" fill="#6366f1" />
      <circle cx="32" cy="36" r="20" fill="#1e293b" stroke="#6366f1" strokeWidth="2.5" />
      <ellipse cx="32" cy="44" rx="11" ry="8" fill="#0f172a" />
      <rect
        x="15"
        y="25"
        width="34"
        height="13"
        rx="6.5"
        fill="#020617"
        stroke="#22d3ee"
        strokeWidth="2.2"
      />
      <circle cx="24" cy="31.5" r="3.6" fill="#22d3ee" />
      <circle cx="25" cy="30.5" r="1.2" fill="#ffffff" />
      <circle cx="40" cy="31.5" r="3.6" fill="#22d3ee" />
      <circle cx="41" cy="30.5" r="1.2" fill="#ffffff" />
      <polygon points="29,39 35,39 32,43" fill="#f59e0b" />
    </svg>
  );
}

export default function QuadeAiPetChatbot() {
  const location = useLocation();
  const [isOpen, setIsOpen] = useState(false);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [expandedCitationKey, setExpandedCitationKey] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatTurn[]>([
    {
      id: 'welcome',
      sender: 'ai',
      isTechnical: false,
      model: 'meta-llama/Llama-3.3-70B-Instruct',
      text: "Hello. I'm QUADE AI, your millwork engineering assistant backed by RAG citations. Ask about AWI dimensions, Blum hardware clearances, Work Order status, or say hello.",
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    },
  ]);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const dragNodeRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onOpenAi = () => setIsOpen(true);
    window.addEventListener('quade:open-ai-chat', onOpenAi);
    return () => window.removeEventListener('quade:open-ai-chat', onOpenAi);
  }, []);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isOpen]);

  const isAuthPage = location.pathname.startsWith('/auth');
  if (isAuthPage || !tokenManager.get()) {
    return null;
  }

  const matchWo = location.pathname.match(/\/projects\/([^/]+)\/work-orders\/([^/]+)/);
  const activeProjectId = matchWo ? matchWo[1] : undefined;
  const activeWorkOrderId = matchWo ? matchWo[2] : undefined;

  const sendQuestion = async (questionText: string) => {
    const trimmed = questionText.trim();
    if (!trimmed || loading) return;

    const recentHistory = messages
      .filter((m) => m.id !== 'welcome')
      .slice(-5)
      .map((m) => ({
        role: (m.sender === 'user' ? 'user' : 'assistant') as 'user' | 'assistant',
        content: m.text,
      }));

    const userMsg: ChatTurn = {
      id: `u-${Date.now()}`,
      sender: 'user',
      text: trimmed,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    try {
      const res = await aiPlatformAPI.ask({
        question: trimmed,
        project_id: activeProjectId,
        work_order_id: activeWorkOrderId,
        history: recentHistory,
      });
      const aiMsg: ChatTurn = {
        id: `ai-${Date.now()}`,
        logId: res.log_id,
        sender: 'ai',
        text: res.answer,
        model: res.model,
        isTechnical: res.is_technical ?? Boolean(res.citations && res.citations.length > 0),
        contextCode: res.context_work_order_code,
        citations: res.citations || [],
        uncertaintyFlagged: res.uncertainty_flagged,
        feedbackGiven: null,
        escalatedQuestionId: null,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, aiMsg]);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          sender: 'ai',
          isTechnical: false,
          text: err?.message || 'Unable to reach the AI Gateway server.',
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleFeedback = async (turnId: string, logId: string, rating: 1 | -1) => {
    try {
      await aiPlatformAPI.submitFeedback(logId, rating);
      setMessages((prev) =>
        prev.map((m) => (m.id === turnId ? { ...m, feedbackGiven: rating } : m))
      );
    } catch {
      // ignore
    }
  };

  const handleEscalate = async (turnId: string, logId: string) => {
    try {
      const res = await aiPlatformAPI.escalateToQuestion(logId, true);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === turnId ? { ...m, escalatedQuestionId: res.question_id } : m
        )
      );
    } catch {
      // ignore
    }
  };

  return (
    <Draggable nodeRef={dragNodeRef} bounds="body" handle=".drag-handle">
      <div ref={dragNodeRef} className="fixed bottom-5 right-5 z-50 font-sans select-none flex flex-col">
        {isOpen ? (
          <div className="w-[380px] sm:w-[430px] h-[580px] backdrop-blur-md bg-[#141520]/95 border border-[#25273a] rounded-xl shadow-2xl flex flex-col overflow-hidden">
            {/* Phase 9.4 Visible Drag Handle */}
            <div className="drag-handle cursor-grab active:cursor-grabbing px-3 py-1.5 bg-[#101116] border-b border-[#25273a] flex items-center justify-center gap-1.5 text-[10px] font-medium text-slate-400 hover:text-[#a98ae8]">
              <GripHorizontal className="w-3.5 h-3.5" />
              <span>⠿ Drag Me</span>
            </div>
            {/* Header */}
            <div className="px-4 py-3 bg-[#141520] border-b border-[#25273a] flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <QuadePetAvatar size={34} />
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold tracking-tight text-slate-100">
                    QUADE AI
                  </span>
                  <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 text-[10px] font-medium">
                    Dual-Mode RAG
                  </span>
                </div>
                <p className="text-[11px] text-slate-400">
                  Cited Millwork &amp; Work Order Assistant
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setIsOpen(false)}
              aria-label="Minimize chat"
              className={`p-1.5 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800 ${FOCUS_RING}`}
              title="Minimize chat"
            >
              <Minimize2 className="w-4 h-4" />
            </button>
          </div>

          {/* Messages */}
          <div
            ref={scrollRef}
            className="flex-1 overflow-y-auto p-4 space-y-3 bg-[#101116]/90 select-text"
          >
            {messages.map((m) => {
              const needsEscalationCta =
                Boolean(m.uncertaintyFlagged) ||
                m.text.toLowerCase().includes('escalate') ||
                m.text.toLowerCase().includes("i don't have the exact");

              return (
                <div
                  key={m.id}
                  className={`flex items-start gap-2.5 ${
                    m.sender === 'user' ? 'justify-end' : 'justify-start'
                  }`}
                >
                  {m.sender === 'ai' && (
                    <div className="mt-0.5">
                      <QuadePetAvatar size={26} />
                    </div>
                  )}
                  <div
                    className={`max-w-[85%] rounded-md px-3.5 py-2.5 text-xs leading-relaxed space-y-2 ${
                      m.sender === 'user'
                        ? 'bg-indigo-600 text-white font-medium'
                        : 'bg-[#1a1b26] border border-[#25273a] text-slate-100'
                    }`}
                  >
                    {m.sender === 'ai' && (
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-medium ${
                            m.isTechnical
                              ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
                              : 'bg-indigo-500/10 text-indigo-300 border border-indigo-500/20'
                          }`}
                        >
                          {m.isTechnical ? 'Technical · RAG' : 'Conversational'}
                        </span>
                        {m.isTechnical && m.contextCode && (
                          <span className="text-[10px] font-mono font-semibold text-cyan-400">
                            WO: {m.contextCode}
                          </span>
                        )}
                      </div>
                    )}

                    <div className="whitespace-pre-line">{m.text}</div>

                    {/* Technical Citations */}
                    {m.isTechnical && m.citations && m.citations.length > 0 && (
                      <div className="pt-2 border-t border-slate-800 space-y-1.5">
                        <div className="text-[10px] font-medium text-slate-400 flex items-center gap-1">
                          <BookOpen className="w-3 h-3 text-cyan-400" />
                          <span>Verified Sources</span>
                        </div>
                        <div className="flex gap-1.5 flex-wrap">
                          {m.citations.map((c) => {
                            const key = `${m.id}-${c.chunk_id}`;
                            const isExpanded = expandedCitationKey === key;
                            return (
                              <button
                                key={c.chunk_id}
                                type="button"
                                onClick={() =>
                                  setExpandedCitationKey(isExpanded ? null : key)
                                }
                                aria-label={`Toggle source ${c.title}`}
                                className={`inline-flex items-center gap-1 text-xs bg-[#302044] text-cyan-400 px-2 py-0.5 rounded border border-cyan-400/30 hover:bg-cyan-500/10 ${FOCUS_RING}`}
                              >
                                <FileText className="w-3 h-3 shrink-0" />
                                <span>
                                  {c.title} ({c.source_location})
                                </span>
                              </button>
                            );
                          })}
                        </div>
                        {m.citations.map((c) => {
                          const key = `${m.id}-${c.chunk_id}`;
                          if (expandedCitationKey !== key) return null;
                          return (
                            <div
                              key={`${key}-detail`}
                              className="p-2 rounded-md bg-[#101116] border border-slate-800 text-[11px] text-slate-300"
                            >
                              <div className="font-semibold text-cyan-400 mb-0.5">
                                {c.title} &middot; {c.version} ({c.source_location})
                              </div>
                              <div>{c.snippet}</div>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Prominent Escalation CTA when uncertain */}
                    {m.sender === 'ai' && m.logId && needsEscalationCta && !m.escalatedQuestionId && (
                      <button
                        type="button"
                        onClick={() => void handleEscalate(m.id, m.logId!)}
                        className={`w-full mt-1 text-xs bg-red-500/10 text-red-400 border border-red-500/20 px-3 py-1.5 rounded-md font-medium flex items-center justify-center gap-1.5 hover:bg-red-500/20 ${FOCUS_RING}`}
                      >
                        <AlertTriangle className="w-3.5 h-3.5" />
                        <span>Create Support Ticket (Escalate to PE)</span>
                      </button>
                    )}

                    {/* Feedback & Doubt Escalation Controls */}
                    {m.sender === 'ai' && m.logId && (
                      <div className="pt-1.5 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[10px]">
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void handleFeedback(m.id, m.logId!, 1)}
                            aria-label="Mark answer helpful"
                            className={`p-1 rounded border ${
                              m.feedbackGiven === 1
                                ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
                                : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-slate-100'
                            } ${FOCUS_RING}`}
                            title="Helpful answer"
                          >
                            <ThumbsUp className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleFeedback(m.id, m.logId!, -1)}
                            aria-label="Mark answer needs improvement"
                            className={`p-1 rounded border ${
                              m.feedbackGiven === -1
                                ? 'bg-red-500/10 text-red-400 border-red-500/30'
                                : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-slate-100'
                            } ${FOCUS_RING}`}
                            title="Needs improvement"
                          >
                            <ThumbsDown className="w-3 h-3" />
                          </button>
                        </div>

                        {m.escalatedQuestionId ? (
                          <span className="text-emerald-400 font-medium">
                            Escalated to PM/PE Ticket
                          </span>
                        ) : !needsEscalationCta ? (
                          <button
                            type="button"
                            onClick={() => void handleEscalate(m.id, m.logId!)}
                            className={`px-2 py-0.5 rounded bg-amber-500/10 hover:bg-amber-500/20 text-amber-400 border border-amber-500/20 font-medium inline-flex items-center gap-1 ${FOCUS_RING}`}
                          >
                            <AlertTriangle className="w-2.5 h-2.5" />
                            <span>Escalate to PM/PE</span>
                          </button>
                        ) : null}
                      </div>
                    )}

                    <div
                      className={`text-[10px] text-right ${
                        m.sender === 'user' ? 'text-indigo-200' : 'text-slate-400'
                      }`}
                    >
                      {m.timestamp}
                    </div>
                  </div>
                </div>
              );
            })}

            {loading && (
              <div className="flex items-center gap-1 text-base text-cyan-400 bg-[#1a1b26] border border-slate-700 rounded-md px-3.5 py-2 w-fit">
                <span className="animate-bounce" style={{ animationDelay: '0ms' }}>
                  •
                </span>
                <span className="animate-bounce" style={{ animationDelay: '150ms' }}>
                  •
                </span>
                <span className="animate-bounce" style={{ animationDelay: '300ms' }}>
                  •
                </span>
              </div>
            )}
          </div>

          {/* Quick Prompts */}
          <div className="px-3 py-2 bg-[#141520] border-t border-slate-800 flex items-center gap-1.5 overflow-x-auto">
            {QUICK_PROMPTS.map((qp) => (
              <button
                key={qp}
                type="button"
                disabled={loading}
                onClick={() => void sendQuestion(qp)}
                className={`px-2.5 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-800 text-[11px] text-slate-300 hover:text-slate-100 whitespace-nowrap ${FOCUS_RING}`}
              >
                {qp}
              </button>
            ))}
          </div>

          {/* Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendQuestion(input);
            }}
            className="p-3 bg-[#141520] border-t border-slate-800 flex items-center gap-2"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about specs, hinges, QC, or say hello..."
              className={`flex-1 bg-slate-900 border border-slate-800 rounded-md px-3 py-2 text-xs text-slate-100 placeholder-slate-500 ${FOCUS_RING}`}
            />
            <button
              type="submit"
              disabled={!input.trim() || loading}
              className={`p-2 rounded-md bg-indigo-500 hover:bg-indigo-600 text-white font-semibold disabled:opacity-40 ${FOCUS_RING}`}
              aria-label="Send message"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      ) : (
        <div className="flex flex-col rounded-xl bg-[#141520] border border-[#25273a] shadow-xl overflow-hidden">
          <div className="drag-handle cursor-grab active:cursor-grabbing px-2 py-0.5 bg-[#101116] border-b border-[#25273a] text-[9px] text-center text-slate-400 hover:text-[#a98ae8]">
            ⠿ Drag
          </div>
          <button
            type="button"
            onClick={() => setIsOpen(true)}
            aria-label="Open QUADE AI Assistant"
            className={`flex items-center gap-2.5 pl-2.5 pr-4 py-2 bg-[#141520] hover:bg-[#1a1b26] ${FOCUS_RING}`}
            title="Ask QUADE AI Engineering Companion"
          >
            <QuadePetAvatar size={36} />
            <div className="text-left">
              <div className="text-xs font-semibold tracking-tight text-slate-100 flex items-center gap-1.5">
                <span>Ask QUADE AI</span>
                <Sparkles className="w-3.5 h-3.5 text-[#a98ae8]" />
              </div>
              <div className="text-[11px] text-slate-400">Dual-Mode RAG Assistant</div>
            </div>
          </button>
        </div>
      )}
      </div>
    </Draggable>
  );
}
